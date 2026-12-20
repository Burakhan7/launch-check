"""İş 4: web + APK tek harita. Saf birleştirme, yeni istek yok."""

import json
from unittest.mock import MagicMock

from launchcheck.active.join import (
    auto_join,
    is_dev_host,
    joined_or_original,
    keys_from_apk,
    keys_from_web,
    pick_partner,
)
from launchcheck.active.surface import build_surface
from launchcheck.collectors.platform import api_endpoints

REF = "abcdefghijklmnopqrst"
OTHER = "zzzzzzzzzzzzzzzzzzzz"
ORIGIN = "https://siten.com"


def _web(**extra: object) -> dict:
    meta = extra.pop("meta", {})
    findings = extra.pop("findings", [])
    surface = extra.pop("surface", None)
    return keys_from_web(ORIGIN, meta, None, findings, surface)  # type: ignore[arg-type]


def _apk(meta: dict | None = None, findings: list | None = None) -> dict:
    return keys_from_apk(meta, findings or [])


def _surface() -> dict:
    return {
        "mode": "observed",
        "hosts": [
            {
                "origin": "https://api.siten.com",
                "sources": ["page_request"],
                "endpoints": [
                    {
                        "method": "GET",
                        "path_template": "/v1/orders",
                        "source": "page_request",
                        "outcome": {"kind": "not_checked", "key": "seen_only", "safe": False},
                    }
                ],
                "status": {"kind": "not_checked", "key": "seen_only", "safe": False},
                "clients": [],
            }
        ],
    }


def test_env_mismatch_is_the_top_cross_when_the_scans_are_linked() -> None:
    surface = _surface()
    web = _web(surface=surface)
    apk = _apk({"api_endpoints": [{"host": "10.0.2.2", "path": "/v1/orders"}]})
    client = MagicMock()
    assert auto_join(web, apk) is False
    merged = joined_or_original(surface, web, apk, force=True, client=client)
    assert merged is not None
    assert merged["cross"][0] == {
        "key": "env_mismatch",
        "web_host": "api.siten.com",
        "apk_host": "10.0.2.2",
    }
    assert client.mock_calls == []


def test_loopback_string_in_the_apk_is_not_an_env_mismatch() -> None:
    """Flutter/Android kütüphaneleri "localhost" içerir; uygulamanın sunucusu sayılmaz."""
    surface = _surface()
    web = _web(surface=surface)
    apk = _apk({"api_endpoints": [{"host": "localhost", "path": "/v1/orders"}]})
    merged = joined_or_original(surface, web, apk, force=True, client=MagicMock())
    assert merged is not None
    assert all(c.get("key") != "env_mismatch" for c in merged.get("cross", []))


def test_same_supabase_ref_is_one_row_and_a_different_ref_does_not_merge() -> None:
    web = _web(meta={"supabase_urls": [f"https://{REF}.supabase.co"]})
    apk = _apk({"supabase_urls": [f"https://{REF}.supabase.co"]})
    merged = joined_or_original(None, web, apk)
    assert merged is not None
    shared = next(host for host in merged["hosts"] if host["origin"].endswith(".supabase.co"))
    assert shared["clients"] == ["both"]
    assert shared["status"]["key"] == "seen_only"
    assert shared["status"]["safe"] is False

    other = _apk({"supabase_urls": [f"https://{OTHER}.supabase.co"]})
    assert auto_join(web, other) is False
    assert joined_or_original({"mode": "observed", "hosts": []}, web, other) is None


def test_subdomain_auto_joins_and_an_unrelated_domain_does_not() -> None:
    web = _web()
    apk = _apk({"api_endpoints": [{"host": "api.siten.com", "path": "/v1/orders"}]})
    assert auto_join(web, apk) is True
    staging = _apk({"api_endpoints": [{"host": "staging-api.siten.com", "path": "/v1"}]})
    staged = joined_or_original(None, web, staging)
    assert staged is not None
    assert staged["cross"][0] == {
        "key": "env_mismatch",
        "web_host": "siten.com",
        "apk_host": "staging-api.siten.com",
    }
    stranger = _apk({"api_endpoints": [{"host": "api.baska.com", "path": "/v1"}]})
    assert (
        pick_partner(
            {"id": "web", "type": "web", "linked_to": "", "keys": web},
            [
                {"id": "stranger", "type": "apk", "linked_to": "", "keys": stranger},
                {"id": "own", "type": "apk", "linked_to": "", "keys": apk},
            ],
        )["id"]
        == "own"
    )
    assert (
        pick_partner(
            {"id": "web", "type": "web", "linked_to": "", "keys": web},
            [{"id": "stranger", "type": "apk", "linked_to": "", "keys": stranger}],
        )
        is None
    )


def test_explicit_link_wins_without_a_shared_identity() -> None:
    web = _web()
    stranger = _apk({"api_endpoints": [{"host": "10.0.2.2", "path": "/"}]})
    chosen = pick_partner(
        {"id": "web-1", "type": "web", "linked_to": "apk-9", "keys": web},
        [
            {"id": "apk-1", "type": "apk", "linked_to": "", "keys": stranger},
            {"id": "apk-9", "type": "apk", "linked_to": "", "keys": stranger},
        ],
    )
    assert chosen["id"] == "apk-9"


def test_endpoint_clients_mark_apk_web_and_both() -> None:
    surface = _surface()
    surface["hosts"][0]["endpoints"].append(
        {
            "method": "GET",
            "path_template": "/v1/web-only",
            "source": "page_request",
            "outcome": {"kind": "not_checked", "key": "seen_only", "safe": False},
        }
    )
    web = _web(surface=surface)
    apk = _apk(
        {
            "api_endpoints": [
                {"host": "api.siten.com", "path": "/v1/orders"},
                {"host": "api.siten.com", "path": "/v1/mobile"},
            ]
        }
    )
    merged = joined_or_original(surface, web, apk)
    assert merged is not None
    host = next(item for item in merged["hosts"] if item["origin"] == "https://api.siten.com")
    by_path = {item["path_template"]: item["clients"] for item in host["endpoints"]}
    assert by_path["/v1/orders"] == ["both"]
    assert by_path["/v1/web-only"] == ["web"]
    assert by_path["/v1/mobile"] == ["apk"]
    assert host["clients"] == ["both"]
    assert "apk_only" in [item["key"] for item in merged["cross"]]


def test_merge_makes_no_request_and_drops_the_secret_value() -> None:
    masked = "sk-abc…wxyz"
    web = _web()
    apk = _apk(
        {"api_endpoints": [{"host": "api.siten.com", "path": "/v1"}]},
        [
            {
                "check_id": "apk.secrets.leaked_key",
                "evidence": {"kind": "openai", "masked": masked},
            }
        ],
    )
    client = MagicMock()
    merged = joined_or_original(None, web, apk, client=client)
    assert merged is not None
    dumped = json.dumps(merged)
    assert masked not in dumped
    assert "sk-" not in dumped
    secret = next(item for item in merged["cross"] if item["key"] == "secret_only")
    assert secret == {"key": "secret_only", "client": "apk", "kind": "openai", "service": "OpenAI"}
    assert client.mock_calls == []
    assert client.get.call_count == 0


def test_web_only_scan_leaves_the_existing_map_unchanged() -> None:
    surface = _surface()
    before = json.dumps(surface)
    web = _web(surface=surface)
    apk = _apk({"api_endpoints": [{"host": "api.baska.com", "path": "/v1"}]})
    assert joined_or_original(surface, web, apk) is None
    assert json.dumps(surface) == before
    built = build_surface(
        mode="observed",
        site_origin=ORIGIN,
        gates={"api_endpoints": [{"method": "GET", "host": "siten.com", "path": "/api/users"}]},
    ).to_json()
    assert built["hosts"]
    assert all(host["clients"] == [] for host in built["hosts"])
    assert "cross" not in built


def test_dev_host_labels_and_collected_api_endpoints() -> None:
    assert is_dev_host("10.0.2.2")
    assert is_dev_host("staging-api.siten.com")
    assert is_dev_host("dev.to") is False
    found = api_endpoints(
        [
            "POST https://api.siten.com/v1/orders?token=sekret",
            "https://api.siten.com/logo.png",
            "https://evil.example/sk-abcdefghijklmnopqrstuvwxyz",
        ]
    )
    assert found == [{"host": "api.siten.com", "path": "/v1/orders"}]


def test_docs_and_library_urls_are_not_endpoints() -> None:
    """Kütüphanelere gömülü doküman, hata takipçisi ve OAuth kapsam adresleri sunucu değildir."""
    found = api_endpoints(
        [
            '"https://github.com/flutter/flutter/issues/1" "https://docs.flutter.dev/deploy" '
            '"https://developer.android.com/reference/View" "https://ns.adobe.com/xap/1.0/" '
            '"https://issuetracker.google.com/issues/new" "https://www.recaptcha.net/recaptcha" '
            '"https://www.googleapis.com/auth/games" "https://play.google.com/store/search" '
            '"https://youtrack.jetbrains.com/issue/KT-1" "https://api.openweathermap.org/data" '
            '"https://firebasestorage.googleapis.com/v0" "https://api.luviaapp.uk/v1"'
        ]
    )
    assert [e["host"] for e in found] == [
        "api.openweathermap.org",
        "firebasestorage.googleapis.com",
        "api.luviaapp.uk",
    ]
    # Bu adresleri kaydetmiş eski raporlarda da harita onları göstermez
    old = _apk({"api_endpoints": [{"host": "github.com", "path": "/x"}, {"host": "api.x.com"}]})
    assert old["hosts"] == ["api.x.com"]


def test_apk_joined_with_an_api_scan_of_its_backend() -> None:
    """Luvia: APK raporu, aynı sunucunun API modundaki taramasıyla eşleşir. Ortada site yoktur;
    üçüncü taraf adresleri "eksik" sayılmaz ve kökü ortak tarama zaten istemiştir."""
    web = keys_from_web("https://api.luviaapp.uk", {"scan_mode": "api"}, None, [], None)
    apk = _apk(
        {
            "backend_hosts": ["api.luviaapp.uk"],
            "api_endpoints": [
                {"host": "api.luviaapp.uk", "path": "/"},
                {"host": "api.luviaapp.uk", "path": "/wardrobe/items"},
                {"host": "api.luviaapp.uk", "path": "/outfits/evaluate"},
                {"host": "firebasestorage.googleapis.com", "path": "/v0"},
                {"host": "api.openweathermap.org", "path": "/data/2.5/weather"},
            ],
        }
    )
    merged = joined_or_original(None, web, apk, force=True)
    assert merged is not None
    assert merged["partner_mode"] == "api"
    only = next(item for item in merged["cross"] if item["key"] == "apk_only")
    assert only == {"key": "apk_only", "count": 2, "host": "api.luviaapp.uk"}
    host = next(h for h in merged["hosts"] if h["origin"] == "https://api.luviaapp.uk")
    root = next(e for e in host["endpoints"] if e["path_template"] == "/")
    assert root["clients"] == ["both"] and root["outcome"] is None
    # Site taraması ortağında API modu işareti yok
    plain = joined_or_original(None, _web(), apk, force=True)
    assert plain is not None and "partner_mode" not in plain
