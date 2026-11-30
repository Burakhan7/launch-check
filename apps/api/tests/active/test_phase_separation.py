"""§14 Faz ayrımı: Faz 3 testi Faz 1/2 taramasında çalışmaz; Faz 3 rakip/referans kodunu çağırmaz;
Aşama 0'da `active/packs/` boştur."""

import ast
from pathlib import Path
from typing import ClassVar

import pytest

import launchcheck.active as active_pkg
from launchcheck.active.context import ActiveContext
from launchcheck.active.model import ActiveCheck, ActiveRegistry, load_active_packs
from launchcheck.checks.base import Category, Check, Finding, ScanContext, Severity, TargetType
from launchcheck.checks.registry import Registry, load_builtin_checks

ACTIVE_DIR = Path(active_pkg.__file__).parent
# Faz 3'ün kullanabileceği Faz 2 parçaları (altyapı); diğer her şey yasak
ALLOWED_DEEP_IMPORTS = {
    "launchcheck.deep.browser.egress_proxy",
    # Güvenli Chromium oturumu (altyapı): Seviye B parolalı giriş (PHASE3-ASAMA2 B2.2c)
    "launchcheck.deep.browser.launcher",
    "launchcheck.deep.external.dns",
    "launchcheck.deep.events",
}
FORBIDDEN_PREFIXES = ("launchcheck.deep", "launchcheck.collectors", "launchcheck.worker.pipeline")


class FakeActive(ActiveCheck):
    id: ClassVar[str] = "active.fake.probe"
    pack: ClassVar[str] = "fake"
    category: ClassVar[Category] = Category.SECURITY
    default_severity: ClassVar[Severity] = Severity.HIGH

    def applies_when(self, ctx: ActiveContext) -> bool:
        return True

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        return []


class SneakyPhase3(Check):
    """Faz 1 kimliğiyle kılık değiştirmiş Faz 3 check'i."""

    id: ClassVar[str] = "web.sneaky.active"
    target: ClassVar[TargetType] = TargetType.WEB
    phase: ClassVar[int] = 3
    category: ClassVar[Category] = Category.SECURITY
    default_severity: ClassVar[Severity] = Severity.HIGH

    async def run(self, ctx: ScanContext) -> list[Finding]:
        return []


def test_phase12_registry_rejects_phase3_checks() -> None:
    registry = Registry()
    with pytest.raises(ValueError):
        registry.register(FakeActive)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        registry.register(SneakyPhase3)
    assert registry.all() == []


def test_active_registry_rejects_non_phase3_and_bad_ids() -> None:
    registry = ActiveRegistry()
    registry.register(FakeActive)
    assert len(registry) == 1

    class WrongPack(FakeActive):
        id: ClassVar[str] = "active.generic.x"
        pack: ClassVar[str] = "supabase"

    class Phase2(FakeActive):
        id: ClassVar[str] = "active.fake.p2"
        phase: ClassVar[int] = 2

    class BadId(FakeActive):
        id: ClassVar[str] = "web.fake.x"

    for cls in (WrongPack, Phase2, BadId, SneakyPhase3):
        with pytest.raises(ValueError):
            registry.register(cls)  # type: ignore[arg-type]


def test_phase12_scans_contain_no_active_checks() -> None:
    registry = load_builtin_checks()
    for phase in (1, 2):
        checks = registry.for_target(TargetType.WEB, phase)
        assert checks and not any(isinstance(c, ActiveCheck) or c.phase >= 3 for c in checks)
    assert not any(c.id.startswith("active.") for c in registry.all())


def test_pack_code_never_writes_directly() -> None:
    """Paketler istemcinin yazma kapısına (`client.write`, `issue_write_permit`) dokunamaz; yazma
    yalnızca `ctx.mutations.create` (guard) üzerinden. Jenerik paketin A1.2 testleri hiç yazmaz."""
    offenders = []
    for path in (ACTIVE_DIR / "packs").rglob("*.py"):
        tree = ast.parse(path.read_text("utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in (
                "write",
                "issue_write_permit",
                "permit_holder",
                "_permit",
            ):
                offenders.append(f"{path.name}:{node.lineno} .{node.attr}")
    assert offenders == []
    registry = load_active_packs()
    assert all(c.id.startswith("active.") for c in registry.all())
    generic = [c for c in registry.all() if c.pack == "generic"]
    assert len(generic) >= 10
    assert not any(c.mutates for c in generic if not c.write_kind)


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text("utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_active_never_imports_competitor_reference_or_phase12_scan_code() -> None:
    offenders: dict[str, set[str]] = {}
    for path in ACTIVE_DIR.rglob("*.py"):
        bad = {
            name
            for name in _imports(path)
            if name.startswith(FORBIDDEN_PREFIXES) and name not in ALLOWED_DEEP_IMPORTS
        }
        if bad:
            offenders[str(path.relative_to(ACTIVE_DIR))] = bad
    assert offenders == {}


def test_phase12_code_never_imports_active() -> None:
    root = ACTIVE_DIR.parent
    offenders = []
    for package in ("checks", "collectors", "deep"):
        for path in (root / package).rglob("*.py"):
            if any(n.startswith("launchcheck.active") for n in _imports(path)):
                offenders.append(str(path.relative_to(root)))
    for name in ("pipeline.py", "settings.py", "deep_settings.py", "tasks.py"):
        if any(n.startswith("launchcheck.active") for n in _imports(root / "worker" / name)):
            offenders.append(f"worker/{name}")
    assert offenders == []
    # Tek istisna: worker-deep Faz 3 parolalı giriş işini kaydeder (tarayıcı orada). Bağlantı
    # yalnızca `worker/active_login.py` üzerinden; Faz 2 tarama kodu Faz 3'e bağlı değil.
    deep_worker = _imports(root / "worker" / "deep_settings.py")
    assert {n for n in deep_worker if "active" in n} == {"launchcheck.worker.active_login"}


def test_every_abort_reason_and_event_has_text_in_both_languages() -> None:
    from launchcheck.active.errors import AbortReason
    from launchcheck.i18n import event_text
    from launchcheck.i18n.loader import load_catalog

    for lang in ("tr", "en"):
        catalog = load_catalog(lang)
        assert set(catalog["phase3_abort_reasons"]) == {r.value for r in AbortReason}
        text = event_text("active.event.aborted", lang, {"reason": "user_abort"})
        assert "user_abort" not in text and "{" not in text
        for key in ("started", "ownership_ok", "check_started", "finished", "orphans"):
            assert f"active.event.{key}" in catalog["deep_events"]
