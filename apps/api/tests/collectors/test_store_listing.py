"""Mağaza modülü: Play sayfası ayrıştırma, gizlilik politikası ve assetlinks.json (respx)."""

from pathlib import Path

import httpx
import respx

from launchcheck.collectors.apk_collector import ApkCollector
from launchcheck.collectors.store_listing import (
    APP_LINKS_CHECK_ID,
    STORE_CHECK_IDS,
    app_link_hosts,
    parse_play_listing,
    parse_policy,
)
from launchcheck.config import Settings
from launchcheck.security.ssrf import UrlGuard
from tests.checks.apk_helpers import PACKAGE, make_apk_ctx, manifest
from tests.conftest import FakeResolver

LISTING_URL = f"https://play.google.com/store/apps/details?id={PACKAGE}&hl=en&gl=US"
POLICY_URL = "https://sites.example.org/view/app-privacy"
# Play detay sayfasının metin yapısı (2026-12): Veri güvenliği özeti + "App support" bağlantıları
LISTING_NONE = f"""<html><body>
<h2>Data safety</h2>
<ul><li><div>No data shared with third parties<a href="https://support.google.com/x">Learn more</a>
about how developers declare sharing</div></li>
<li><div>No data collected<a href="https://support.google.com/x">Learn more</a></div></li>
<li>Data is encrypted in transit</li></ul>
<h2>App support</h2>
<a aria-label="Support email mailto:help@myapp.example will open in a new window or tab."
   href="mailto:help@myapp.example"><div>Support email</div><div>help@myapp.example</div></a>
<a aria-label="Privacy Policy {POLICY_URL} will open in a new window or tab." href="{POLICY_URL}">
  <span>shield</span><div>Privacy Policy</div></a>
<a href="https://policies.google.com/privacy">Privacy</a>
</body></html>"""
LISTING_DECLARED = """<html><body><h2>Data safety</h2>
<div>This app may share these data types with third parties<div>Location</div></div>
<div>This app may collect these data types<div>Personal info</div></div>
<a href="mailto:dev@myapp.example">Support email</a></body></html>"""


def test_parse_listing_without_declared_data() -> None:
    store = parse_play_listing(LISTING_NONE)
    assert store["data_collected"] == "none"
    assert store["data_shared"] == "none"
    assert store["support_emails"] == ["help@myapp.example"]
    assert store["privacy_policy_url"] == POLICY_URL  # Google'ın kendi gizlilik linki değil


def test_parse_listing_with_declared_data_and_no_policy() -> None:
    store = parse_play_listing(LISTING_DECLARED)
    assert store["data_collected"] == "declared"
    assert store["data_shared"] == "declared"
    assert store["privacy_policy_url"] == ""


def test_parse_policy_markers() -> None:
    tr = parse_policy("<p>KVKK kapsamında veri sorumlusu: Örnek Ltd. iletisim@myapp.example</p>")
    assert tr["mentions_kvkk"] and not tr["mentions_gdpr"]
    assert tr["emails"] == ["iletisim@myapp.example"]
    plain = parse_policy("<p>We respect your privacy. Contact us.</p>")
    assert not plain["mentions_kvkk"] and not plain["mentions_gdpr"]


APP_LINKS_MANIFEST = manifest(
    body='<activity android:name=".Links" android:exported="true">'
    '<intent-filter android:autoVerify="true"><action android:name="android.intent.action.VIEW"/>'
    '<data android:scheme="https" android:host="links.myapp.example"/>'
    '<data android:host="*.myapp.example"/></intent-filter>'
    '<intent-filter><data android:scheme="https" android:host="plain.myapp.example"/>'
    "</intent-filter></activity>"
)


def test_app_link_hosts_only_auto_verified_and_not_wildcards(tmp_path: Path) -> None:
    ctx = make_apk_ctx(tmp_path, APP_LINKS_MANIFEST)
    assert app_link_hosts(ctx.manifest, 3) == ["links.myapp.example"]


def _collector() -> ApkCollector:
    return ApkCollector(Settings(), UrlGuard(FakeResolver()))  # type: ignore[arg-type]


async def test_store_lookup_end_to_end(tmp_path: Path) -> None:
    ctx = make_apk_ctx(tmp_path, APP_LINKS_MANIFEST)
    assetlinks = [
        {
            "relation": ["delegate_permission/common.handle_all_urls"],
            "target": {"namespace": "android_app", "package_name": "other.app"},
        }
    ]
    with respx.mock(assert_all_called=True) as router:
        router.get(LISTING_URL).mock(return_value=httpx.Response(200, text=LISTING_NONE))
        router.get(POLICY_URL).mock(return_value=httpx.Response(200, text="<p>Contact a@b.co</p>"))
        router.get("https://links.myapp.example/.well-known/assetlinks.json").mock(
            return_value=httpx.Response(200, json=assetlinks)
        )
        await _collector()._store(ctx)
    store = ctx.meta["store"]
    assert store["status"] == "found"
    assert store["policy"]["status"] == "ok"
    assert ctx.meta["app_links"] == [{"host": "links.myapp.example", "status": "no_package"}]
    assert "checks_skipped" not in ctx.meta


async def test_store_lookup_not_published_or_no_guard(tmp_path: Path) -> None:
    ctx = make_apk_ctx(tmp_path)
    with respx.mock:
        respx.get(LISTING_URL).mock(return_value=httpx.Response(404))
        await _collector()._store(ctx)
    assert ctx.meta["store"] == {"status": "not_found"}
    assert ctx.meta["checks_skipped"] == list(STORE_CHECK_IDS)

    offline = make_apk_ctx(tmp_path / "offline")
    await ApkCollector(Settings())._store(offline)  # guard yok: ağa çıkılmaz
    assert "store" not in offline.meta
    assert offline.meta["checks_skipped"] == [*STORE_CHECK_IDS, APP_LINKS_CHECK_ID]


async def test_policy_http_error_is_recorded(tmp_path: Path) -> None:
    ctx = make_apk_ctx(tmp_path)
    with respx.mock:
        respx.get(LISTING_URL).mock(return_value=httpx.Response(200, text=LISTING_NONE))
        respx.get(POLICY_URL).mock(return_value=httpx.Response(404))
        await _collector()._store(ctx)
    assert ctx.meta["store"]["policy"] == {"status": "http_error", "http_status": 404}
