"""Arka yüz haritası: saf kurucu, üç müşteri cümlesi, salt görünüş (İş 1)."""

from unittest.mock import MagicMock

from launchcheck.active.discovery import SupabaseProject
from launchcheck.active.surface import build_surface, discovery_view

SITE = "https://siten.com"


def _host(surface: dict, origin: str) -> dict:
    return next(h for h in surface["hosts"] if h["origin"] == origin)


def test_build_surface_is_pure_and_does_not_call_the_client() -> None:
    client = MagicMock()
    kwargs = {
        "mode": "active",
        "site_origin": SITE,
        "discovery": {"endpoints": [f"{SITE}/api/health"]},
        "client": client,
    }
    first = build_surface(**kwargs).to_json()
    second = build_surface(**kwargs).to_json()
    assert first == second
    assert client.mock_calls == []


def test_next_list_without_login() -> None:
    surface = build_surface(
        site_origin=SITE,
        discovery={"endpoints": [f"{SITE}/api/users"]},
        findings=[
            {
                "check_id": "active.generic.api_unauth_data",
                "evidence": {
                    "endpoints": [{"path": "/api/users", "records": 4, "fields": ["email"]}],
                    "response": {"status": 200},
                },
            }
        ],
    ).to_json()
    host = _host(surface, SITE)
    outcome = host["endpoints"][0]["outcome"]
    assert outcome["key"] == "no_auth_list" and outcome["safe"] is False
    assert host["status"]["kind"] == "tested"


def test_wordpress_database_error() -> None:
    surface = build_surface(
        site_origin=SITE,
        discovery={"endpoints": [f"{SITE}/wp-json/wp/v2/posts"]},
        findings=[
            {
                "check_id": "active.generic.verbose_errors",
                "evidence": {
                    "path": "/wp-json/wp/v2/posts",
                    "kinds": ["sql_error"],
                    "request": {"method": "GET", "url": f"{SITE}/wp-json/wp/v2/posts"},
                    "response": {"status": 500},
                },
            }
        ],
    ).to_json()
    outcome = _host(surface, SITE)["endpoints"][0]["outcome"]
    assert outcome["key"] == "db_error_leak" and outcome["safe"] is False


def test_spa_admin_is_two_lines_and_lock_is_not_a_hard_stop() -> None:
    surface = build_surface(
        site_origin=SITE,
        discovery={
            "endpoints": [f"{SITE}/api/admin/users", f"{SITE}/api/me"],
        },
        findings=[
            {
                "check_id": "active.generic.api_unauth_data",
                "evidence": {
                    "endpoints": [
                        {"path": "/api/admin/users", "records": 2, "status": 200},
                        {"path": "/api/me", "status": 401},
                    ]
                },
            },
            {
                "check_id": "web.security.client_only_admin_route",
                "evidence": {"routes": [{"path": "/admin", "signals": ["admin_heading"]}]},
            },
        ],
    ).to_json()
    host = _host(surface, SITE)
    by_path = {e["path_template"]: e["outcome"]["key"] for e in host["endpoints"]}
    assert by_path["/api/admin/users"] == "lock_missing_one"
    note = host["admin_note"]
    assert note["page"] == "/admin"
    assert note["path"] == "/api/admin/users" and note["looked"] is True
    assert "severity" not in host
    assert host["status"]["safe"] is False


def test_supabase_names_only_is_not_safe() -> None:
    surface = build_surface(
        site_origin=SITE,
        discovery={
            "supabase": [
                {
                    "ref": "abcd" * 5,
                    "url": "https://abcdabcdabcdabcdabcd.supabase.co",
                    "tables": [f"t{i}" for i in range(11)],
                    "buckets": ["a", "b"],
                    "rpcs": ["f1", "f2", "f3"],
                    "anon_key": "should-not-leak",
                }
            ]
        },
        backend_status={"supabase": "backend_ownership_missing"},
    ).to_json()
    host = _host(surface, "https://abcdabcdabcdabcdabcd.supabase.co")
    assert host["vendor_summary"] == {"tables": 11, "buckets": 2, "rpcs": 3}
    assert host["status"]["kind"] == "names_only" and host["status"]["safe"] is False
    assert "should-not-leak" not in str(surface)


def test_session_skip_is_not_safe() -> None:
    surface = build_surface(
        site_origin=SITE,
        discovery={"endpoints": [f"{SITE}/api/orders"]},
        results={"active.authz.idor_read": {"reason": "b_skipped_by_user"}},
    ).to_json()
    host = _host(surface, SITE)
    assert host["status"]["key"] == "session_not_given"
    assert host["status"]["safe"] is False
    assert host["endpoints"][0]["outcome"]["safe"] is False


def test_observed_phase2_never_claims_a_test() -> None:
    surface = build_surface(
        mode="observed",
        site_origin=SITE,
        gates={
            "api_endpoints": [{"method": "GET", "host": "siten.com", "path": "/api/users"}],
            "supabase": {"projects": [], "tables": [], "buckets": []},
            "admin_unverified": ["/admin"],
        },
        findings=[
            {
                "check_id": "active.generic.api_unauth_data",
                "evidence": {"endpoints": [{"path": "/api/users", "records": 9}]},
            },
            {
                "check_id": "web.security.client_only_admin_route",
                "evidence": {"routes": [{"path": "/admin"}]},
            },
        ],
    ).to_json()
    assert surface["mode"] == "observed"
    host = _host(surface, "https://siten.com")
    assert host["status"]["key"] == "seen_only" and host["status"]["safe"] is False
    assert all(e["outcome"]["key"] == "seen_only" for e in host["endpoints"])


def test_discovered_routes_are_names_only_and_low_confidence_is_dropped() -> None:
    surface = build_surface(
        mode="observed",
        site_origin=SITE,
        gates={"api_endpoints": [{"method": "GET", "host": "siten.com", "path": "/api/notes"}]},
        routes={
            "endpoints": [
                {
                    "path": "/api/admin",
                    "method": "GET",
                    "source": "manifest",
                    "confidence": "high",
                    "origin": SITE,
                },
                {
                    "path": "/api/maybe",
                    "method": "GET",
                    "source": "manifest",
                    "confidence": "low",
                    "origin": SITE,
                },
            ],
            "headline": {"unlinked": 1, "sensitive": 1},
            "offsite": [
                {"host": "api.up.railway.app", "path": "/v1/users", "source": "source_map"}
            ],
            "file_signals": ["service_role.ts"],
        },
    ).to_json()
    host = _host(surface, SITE)
    by_path = {item["path_template"]: item for item in host["endpoints"]}
    assert "/api/maybe" not in by_path
    assert by_path["/api/notes"]["outcome"]["key"] == "seen_only"
    assert by_path["/api/admin"]["source"] == "manifest"
    assert by_path["/api/admin"]["outcome"] == {
        "kind": "names_only",
        "key": "names_only",
        "safe": False,
    }
    assert surface["headline"] == {"unlinked": 1, "sensitive": 1}
    assert surface["offsite"][0]["host"] == "api.up.railway.app"
    assert surface["file_signals"] == ["service_role.ts"]
    assert "manifest" in host["sources"]


def test_audit_statuses_without_a_list_are_not_a_lock_finding() -> None:
    surface = build_surface(
        site_origin=SITE,
        discovery={"endpoints": [f"{SITE}/api/users", f"{SITE}/api/admin"]},
        audit=[
            {"method": "GET", "url_template": f"{SITE}/api/users", "status": 200},
            {"method": "GET", "url_template": f"{SITE}/api/admin", "status": 401},
        ],
    ).to_json()
    keys = {e["outcome"]["key"] for e in _host(surface, SITE)["endpoints"]}
    assert keys.isdisjoint({"no_auth_list", "lock_missing_one", "db_error_leak"})


def test_sql_error_below_500_is_not_a_leak() -> None:
    surface = build_surface(
        site_origin=SITE,
        findings=[
            {
                "check_id": "active.generic.verbose_errors",
                "evidence": {
                    "path": "/api/search",
                    "kinds": ["sql_error"],
                    "response": {"status": 400},
                },
            }
        ],
    ).to_json()
    assert surface["hosts"] == [] or all(
        e["outcome"]["key"] != "db_error_leak"
        for h in surface["hosts"]
        for e in h["endpoints"]
        if e["outcome"]
    )


def test_discovery_view_drops_secrets() -> None:
    from launchcheck.active.discovery import Discovery

    project = SupabaseProject("a" * 20, "https://aaaaaaaaaaaaaaaaaaaa.supabase.co")
    project.anon_key = "secret-anon"
    project.tables = ["profiles"]
    view = discovery_view(Discovery(supabase=[project]))
    assert view["supabase"] == [
        {
            "ref": "a" * 20,
            "url": "https://aaaaaaaaaaaaaaaaaaaa.supabase.co",
            "tables": ["profiles"],
            "buckets": [],
            "rpcs": [],
        }
    ]
    assert "secret-anon" not in str(view)
