"""İş 3: platformun ikinci adresi. Yeni istek yok; canlılık pasif."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from launchcheck.active.errors import OutOfScopeError
from launchcheck.active.ownership.scope import Scope
from launchcheck.active.surface import build_surface
from launchcheck.checks.base import Category, Finding, Severity, TargetType
from launchcheck.checks.registry import load_builtin_checks
from launchcheck.checks.web.deep.second_host import SecondHost
from launchcheck.config import get_settings
from launchcheck.deep.browser.render import PageRecorder
from launchcheck.deep.context import DeepContext, ParentFinding
from launchcheck.deep.external_data import ExternalData
from launchcheck.deep.gates import finalize
from launchcheck.deep.render_data import RenderData
from launchcheck.deep.second_host import (
    CHECK_ID,
    classify_second_hosts,
    platform_certs_from_ct,
)
from launchcheck.i18n import finding_text, fragment_fn

NOW = datetime(2026, 12, 10, tzinfo=UTC)
ORIGIN = "https://siten.com"


def _domains() -> list[str]:
    return list(get_settings().web_platform_default_domains)


def _classify(**kwargs: object) -> list[dict]:
    base = {
        "origin_host": "siten.com",
        "platform_domains": _domains(),
        "loaded": [],
        "mentioned": [],
        "certs": [],
        "now": NOW,
        "cert_recent_days": 90,
    }
    base.update(kwargs)
    return classify_second_hosts(**base)  # type: ignore[arg-type]


def test_page_load_marks_railway_up_and_skips_the_real_site() -> None:
    rows = _classify(loaded=["proje.up.railway.app", "siten.com", "www.siten.com"])
    assert rows == [
        {
            "host": "proje.up.railway.app",
            "sources": ["page_request"],
            "alive": True,
            "seen": "page_request",
        }
    ]
    assert all(row["alive"] is not False for row in rows)


def test_sourcemap_preview_is_seen_but_not_called_up() -> None:
    rows = _classify(mentioned=[("proje-git-main-team.vercel.app", "source_map")])
    assert rows[0]["host"] == "proje-git-main-team.vercel.app"
    assert rows[0]["alive"] is None
    assert rows[0]["sources"] == ["source_map"]
    assert rows[0]["seen"] == "source_map"


def test_recent_cert_on_the_customer_certificate_is_up() -> None:
    payload = [
        {
            "name_value": "siten.com\napi.fly.dev",
            "not_before": "2026-11-01T00:00:00",
        },
        {
            "name_value": "siten.com\nproje-git-main-team.vercel.app",
            "not_before": "2026-11-20T00:00:00",
        },
        {"name_value": "evil.vercel.app", "not_before": "2026-11-01T00:00:00"},
        {"dns_names": ["siten.com", "abc.supabase.co"], "not_before": "2026-11-01T00:00:00Z"},
        {"name_value": "not-json"},
    ]
    found = platform_certs_from_ct(payload, "siten.com", _domains())
    assert [row["host"] for row in found] == ["api.fly.dev", "proje-git-main-team.vercel.app"]
    rows = _classify(certs=[(row["host"], row["not_before"]) for row in found])
    by_host = {row["host"]: row for row in rows}
    assert by_host["api.fly.dev"]["alive"] is True
    assert by_host["api.fly.dev"]["sources"] == ["certificate"]
    old = _classify(certs=[("api.onrender.com", NOW - timedelta(days=400))])
    assert old[0]["alive"] is None
    assert platform_certs_from_ct("nope", "siten.com", _domains()) == []


def test_third_parties_are_not_second_addresses() -> None:
    rows = _classify(
        loaded=["cdn.cloudfront.net", "proj.firebaseio.com"],
        mentioned=[
            ("abc.supabase.co", "js_bundle"),
            ("firebasestorage.googleapis.com", "js_bundle"),
            ("cdn.jsdelivr.net", "source_map"),
        ],
    )
    assert rows == []


def test_a_site_already_on_the_platform_has_no_second_address() -> None:
    rows = _classify(
        origin_host="app.vercel.app",
        loaded=["other.up.railway.app"],
        mentioned=[("proje.fly.dev", "source_map")],
    )
    assert rows == []


def test_phase3_does_not_request_the_second_host() -> None:
    scope = Scope([ORIGIN])
    with pytest.raises(OutOfScopeError):
        scope.require("https", "proje.up.railway.app", 443)
    client = MagicMock()
    surface = build_surface(
        mode="observed",
        site_origin=ORIGIN,
        routes={
            "offsite": [
                {
                    "host": "proje.up.railway.app",
                    "path": "/v1/users?token=sekret",
                    "source": "source_map",
                }
            ]
        },
        second_hosts=[
            {
                "host": "proje.up.railway.app",
                "sources": ["page_request"],
                "alive": True,
                "seen": "page_request",
            }
        ],
        client=client,
    ).to_json()
    assert client.method_calls == []
    host = next(row for row in surface["hosts"] if row["origin"] == "https://proje.up.railway.app")
    assert host["status"] == {
        "kind": "not_checked",
        "key": "second_host",
        "safe": False,
        "check_id": CHECK_ID,
    }
    assert host["alive"] is True
    assert host["endpoints"] == []
    assert "offsite" not in surface
    dumped = json.dumps(surface)
    assert "sekret" not in dumped
    assert "güvenli" not in dumped


def test_finding_sentence_never_reads_as_safe() -> None:
    check = SecondHost()
    evidence = {
        "site": "siten.com",
        "host": "proje.up.railway.app",
        "alive": True,
        "seen": "page_request",
        "hosts": [],
    }
    text = finding_text(CHECK_ID, "tr", check.text_params(evidence, fragment_fn(CHECK_ID, "tr")))
    assert "siten.com" in text.description
    assert "proje.up.railway.app" in text.description
    assert "ayakta" in text.description
    assert "güvenli" not in text.description
    assert "güvenli" not in text.why_it_matters
    unseen = dict(evidence, alive=None)
    quiet = finding_text(CHECK_ID, "tr", check.text_params(unseen, fragment_fn(CHECK_ID, "tr")))
    assert "doğrulanamadı" in quiet.description
    assert check.default_severity == Severity.MEDIUM
    assert check.phase == 2
    assert (
        asyncio.run(check.run(DeepContext(target_type=TargetType.WEB, target_label=ORIGIN))) == []
    )


def test_check_is_absent_from_phase1() -> None:
    registry = load_builtin_checks()
    phase1 = {item.id for item in registry.for_target(TargetType.WEB, 1)}
    assert CHECK_ID not in phase1
    assert registry.get(CHECK_ID) is not None


def test_recorder_keeps_only_the_host_of_a_successful_load() -> None:
    class Page:
        def on(self, *_args: object, **_kwargs: object) -> None:
            return None

    class Request:
        resource_type = "script"

    class Response:
        def __init__(self, url: str, status: int) -> None:
            self.url = url
            self.status = status
            self.request = Request()
            self.headers: dict[str, str] = {}

    recorder = PageRecorder(Page())  # type: ignore[arg-type]
    recorder._on_response(
        Response("https://proje.up.railway.app/app.js?token=secret", 200)  # type: ignore[arg-type]
    )
    recorder._on_response(Response("https://proje.up.railway.app/missing.js", 404))  # type: ignore[arg-type]
    assert recorder.loaded_hosts == ["proje.up.railway.app"]


def test_finalize_stores_one_finding_and_does_not_grow_gates() -> None:
    ctx = DeepContext(target_type=TargetType.WEB, target_label=ORIGIN, target_url=ORIGIN)
    ctx.render = RenderData(
        loaded_hosts=["proje.up.railway.app"],
        route_offsite=[
            {
                "host": "proje-git-main-team.vercel.app",
                "path": "/api/admin",
                "source": "source_map",
            }
        ],
    )
    ctx.external = ExternalData(
        host="siten.com",
        domain="siten.com",
        shared_host=False,
        platform_certs=[
            {"host": "api.fly.dev", "not_before": datetime.now(UTC) - timedelta(days=10)}
        ],
    )
    ctx.parent_findings = [
        ParentFinding(
            "web.infra.origin_exposed",
            Severity.MEDIUM,
            Category.SECURITY,
            {"host": "cdn.netlify.app"},
        )
    ]
    finalize(ctx)
    assert ctx.meta["gates"]["total"] == 0
    by_host = {row["host"]: row for row in ctx.meta["second_hosts"]}
    assert by_host["proje.up.railway.app"]["alive"] is True
    assert by_host["proje-git-main-team.vercel.app"]["alive"] is None
    assert by_host["api.fly.dev"]["alive"] is True
    assert by_host["cdn.netlify.app"]["sources"] == ["js_bundle"]
    finding = ctx.cache["second_host_finding"]
    assert isinstance(finding, Finding)
    assert finding.check_id == CHECK_ID
    assert finding.severity == Severity.MEDIUM
    dumped = json.dumps(ctx.meta["second_hosts"])
    assert "false" not in dumped
    assert "?" not in dumped
    assert "sk-" not in dumped
