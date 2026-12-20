"""AAB yüklemeleri: bundletool ile evrensel APK (birim testleri araçsız, uçtan uca test araçlı)."""

import shutil
import uuid
import zipfile
from pathlib import Path
from typing import Any

import pytest

from launchcheck.checks.base import TargetType
from launchcheck.checks.registry import load_builtin_checks, run_checks
from launchcheck.collectors import apk_collector
from launchcheck.collectors.apk_collector import ApkCollector
from launchcheck.collectors.base import CollectorError
from launchcheck.collectors.tools import ToolError, tool_env
from launchcheck.config import Settings

FIXTURES = Path(__file__).parent.parent / "fixtures" / "apk"


async def test_universal_apk_from_bundletool_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    async def fake_run(args: list[str], cwd: Path, env: dict[str, str], timeout_s: float) -> None:
        calls.append(args)
        with zipfile.ZipFile(cwd / "bundle.apks", "w") as zf:
            zf.writestr("toc.pb", b"x")
            zf.writestr("universal.apk", b"PK-universal")

    monkeypatch.setattr(apk_collector, "run_tool", fake_run)
    out = await ApkCollector(Settings())._universal_apk(tmp_path / "x.aab", tmp_path)
    assert out.read_bytes() == b"PK-universal"
    assert calls[0][:2] == ["bundletool", "build-apks"]
    assert "--mode=universal" in calls[0]
    assert not (tmp_path / "bundle.apks").exists()


async def test_bundletool_failure_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def failing(*_: Any) -> None:
        raise ToolError("bundletool çıkış kodu 1")

    monkeypatch.setattr(apk_collector, "run_tool", failing)
    with pytest.raises(CollectorError) as exc:
        await ApkCollector(Settings())._universal_apk(tmp_path / "x.aab", tmp_path)
    assert exc.value.code == "aab_convert_failed"


async def test_apks_without_universal_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def wrong_output(args: list[str], cwd: Path, *_: Any) -> None:
        with zipfile.ZipFile(cwd / "bundle.apks", "w") as zf:
            zf.writestr("splits/base-master.apk", b"x")

    monkeypatch.setattr(apk_collector, "run_tool", wrong_output)
    with pytest.raises(CollectorError) as exc:
        await ApkCollector(Settings())._universal_apk(tmp_path / "x.aab", tmp_path)
    assert exc.value.code == "aab_convert_failed"


# --- uçtan uca: fixture APK → aapt2 proto → modül zip → bundletool build-bundle → collector

AAPT2 = Settings().bundletool_aapt2_path
tools = pytest.mark.skipif(
    shutil.which("bundletool") is None
    or shutil.which("apktool") is None
    or not Path(AAPT2).exists(),
    reason="bundletool/aapt2/apktool kurulu değil",
)


async def _make_aab(apk: Path, work: Path) -> Path:
    proto = work / "proto.apk"
    env = tool_env(work, "512m")
    await apk_collector.run_tool(
        [AAPT2, "convert", "--output-format", "proto", "-o", str(proto), str(apk)], work, env, 120
    )
    module = work / "base.zip"
    with zipfile.ZipFile(proto) as src, zipfile.ZipFile(module, "w") as dst:
        for name in src.namelist():
            if name == "AndroidManifest.xml":
                target = "manifest/AndroidManifest.xml"
            elif name.endswith(".dex"):
                target = f"dex/{name}"
            elif name == "resources.pb" or name.startswith(("res/", "assets/", "lib/")):
                target = name
            elif name.startswith("META-INF/"):
                continue
            else:
                target = f"root/{name}"
            dst.writestr(target, src.read(name))
    aab = work / f"{uuid.uuid4().hex}.apk"  # yükleme klasöründe .apk adıyla durur
    await apk_collector.run_tool(
        ["bundletool", "build-bundle", f"--modules={module}", f"--output={work / 'b.aab'}"],
        work,
        env,
        180,
    )
    shutil.move(str(work / "b.aab"), aab)
    return aab


@pytest.mark.tools
@tools
async def test_aab_end_to_end(tmp_path: Path) -> None:
    upload, work, build = tmp_path / "u", tmp_path / "w", tmp_path / "b"
    for d in (upload, work, build):
        d.mkdir()
    aab = await _make_aab(FIXTURES / "native_release.apk", build)
    shutil.move(str(aab), upload / aab.name)
    settings = Settings(upload_dir=str(upload), scan_tmp_dir=str(work), play_min_target_sdk=36)

    ctx = await ApkCollector(settings).collect(uuid.uuid4(), {"upload_path": aab.name})
    try:
        assert ctx.package == "app.lcfixture.nativeapp"
        checks = load_builtin_checks().for_target(TargetType.APK, 1)
        result = await run_checks(ctx, checks)
    finally:
        await ctx.aclose()
    assert result.failed == []
    # Yayın APK'sıyla aynı sonuç: imzasız evrensel APK debug sertifikası sayılmaz
    assert {f.check_id for f in result.findings} == set()
