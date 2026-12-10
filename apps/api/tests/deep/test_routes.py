"""İş 2: kaynak haritası, manifesto ve istemci çağrıları. Ağ yok; fetch sahte."""

import json

from launchcheck.checks.base import TargetType
from launchcheck.deep.context import DeepContext
from launchcheck.deep.gates import finalize
from launchcheck.deep.render_data import RenderData
from launchcheck.deep.routes import (
    load_manifests,
    manifest_candidates,
    parse_client_calls,
    parse_manifest,
    parse_sourcemap,
    route_meta,
)

ORIGIN = "https://shop.example"
SECRET = "sk-proj-" + "a" * 24


def _paths(bag) -> list[str]:
    return [hit["path"] for hit in bag.hits]


def test_sourcemap_next_extracts_route_railway_and_filename() -> None:
    body = json.dumps(
        {
            "sources": [
                "webpack://app/./src/app/api/admin/route.ts",
                "src/lib/service_role.ts",
            ],
            "sourcesContent": [
                f'fetch("https://api.up.railway.app/v1/users?key={SECRET}")',
            ],
        }
    ).encode()
    parsed = parse_sourcemap(body, ORIGIN, truncated=False)
    assert "/api/admin" in _paths(parsed)
    assert parsed.files == ["service_role.ts"]
    assert parsed.offsite == [
        {"host": "api.up.railway.app", "path": "/v1/users", "source": "source_map"}
    ]
    assert SECRET not in json.dumps(parsed.offsite)


def test_sourcemap_vite_pages_api() -> None:
    body = json.dumps({"sources": ["src/pages/api/seed.ts"], "sourcesContent": [None]}).encode()
    parsed = parse_sourcemap(body, ORIGIN, truncated=False)
    assert _paths(parsed) == ["/api/seed"]


def test_sourcemap_plain_bundle_keeps_same_origin_url_and_drops_secret() -> None:
    body = json.dumps(
        {
            "sources": ["wp-content/plugins/shop/class-admin.php"],
            "sourcesContent": [
                f'const key = "{SECRET}"; fetch("https://shop.example/api/cron");',
            ],
        }
    ).encode()
    parsed = parse_sourcemap(body, ORIGIN, truncated=False)
    assert "/api/cron" in _paths(parsed)
    assert "class-admin.php" in parsed.files
    assert SECRET not in json.dumps({"hits": parsed.hits, "files": parsed.files})


def test_sourcemap_truncated_or_unreachable_is_skipped() -> None:
    body = json.dumps({"sources": ["src/app/api/admin/route.ts"]}).encode()
    assert parse_sourcemap(body, ORIGIN, truncated=True).hits == []
    assert parse_sourcemap(b"not a map", ORIGIN, truncated=False).hits == []


def test_sourcemap_node_modules_is_not_a_route() -> None:
    body = json.dumps(
        {"sources": ["node_modules/lib/src/pages/api/admin.ts"], "sourcesContent": ["isAdmin"]}
    ).encode()
    parsed = parse_sourcemap(body, ORIGIN, truncated=False)
    assert parsed.hits == []
    assert parsed.files == []


def test_next_build_manifest_and_app_paths_and_vite() -> None:
    build = (
        'self.__BUILD_MANIFEST={"/":["static/chunks/index.js"],'
        '"/about":["static/chunks/about.js"],'
        '"/api/admin":["static/chunks/api/admin.js"],'
        '"/api/seed":["static/chunks/api/seed.js"],'
        '"sortedPages":["/","/about","/api/admin","/api/seed"]}'
    )
    assert _paths(parse_manifest(build, truncated=False)) == ["/api/admin", "/api/seed"]
    app_paths = json.dumps(
        {
            "/api/cron/route": "app/api/cron/route.js",
            "/page": "app/page.js",
            "/pricing/page": "app/pricing/page.js",
        }
    )
    assert _paths(parse_manifest(app_paths, truncated=False)) == ["/api/cron"]
    vite = json.dumps(
        {
            "src/pages/api/webhooks/stripe.ts": {
                "file": "assets/stripe-abc.js",
                "src": "src/pages/api/webhooks/stripe.ts",
            },
            "src/main.tsx": {"file": "assets/index-def.js", "src": "src/main.tsx"},
        }
    )
    assert _paths(parse_manifest(vite, truncated=False)) == ["/api/webhooks/stripe"]


def test_manifest_static_assets_and_marketing_pages_are_not_routes() -> None:
    assets = json.dumps(
        {
            "index.html": {"file": "assets/index-abc.js", "src": "index.html"},
            "favicon.ico": {"file": "assets/favicon.ico"},
        }
    )
    assert parse_manifest(assets, truncated=False).hits == []
    marketing = (
        'self.__BUILD_MANIFEST={"/":[],"/pricing":[],"/about":[],"sortedPages":["/","/pricing"]}'
    )
    assert parse_manifest(marketing, truncated=False).hits == []


def test_manifest_server_action_comes_from_the_manifest_key() -> None:
    text = json.dumps({"serverActions": {"exportUsers": "app/actions/export.ts"}})
    parsed = parse_manifest(text, truncated=False)
    assert parsed.hits[0]["path"] == "/action/exportUsers"
    assert parsed.hits[0]["method"] == "POST"


def test_client_calls_need_a_structural_anchor() -> None:
    supabase = 'supabase.from("payments").select(); client.rpc("is_admin");'
    assert _paths(parse_client_calls(supabase)) == ["/rest/v1/payments", "/rest/v1/rpc/is_admin"]
    trpc = "trpc.user.delete.useMutation(); trpc.admin.export.useQuery();"
    hits = parse_client_calls(trpc).hits
    assert [(h["path"], h["method"]) for h in hits] == [
        ("/api/trpc/user.delete", "POST"),
        ("/api/trpc/admin.export", "GET"),
    ]
    plain = 'db.from("orders"); db.rpc("charge");'
    assert "/rest/v1/orders" in _paths(parse_client_calls(plain))


def test_client_calls_ignore_bare_names_and_obfuscated_bundles() -> None:
    bare = (
        'const isAdmin = true; const label = "isAdmin"; Array.from(items); Array.from("payments");'
    )
    assert parse_client_calls(bare).hits == []
    obfuscated = 'sb["from"](name); sb.from(tableName); trpc[prop].useQuery();'
    assert parse_client_calls(obfuscated).hits == []


def test_headline_counts_only_high_confidence_unlinked_paths() -> None:
    report = route_meta(
        hits=[
            {"path": "/api/admin", "source": "manifest", "confidence": "high"},
            {"path": "/api/seed", "source": "source_map", "confidence": "high"},
            {"path": "/api/maybe", "source": "manifest", "confidence": "low"},
            {"path": "/api/users", "source": "client_calls", "confidence": "high"},
        ],
        files=["service_role.ts"],
        offsite=[{"host": "api.up.railway.app", "path": "/v1/users", "source": "source_map"}],
        seen=["/api/users"],
        origin=ORIGIN,
    )
    assert report["headline"] == {"unlinked": 2, "sensitive": 2}
    assert [item["path"] for item in report["endpoints"]] == [
        "/api/admin",
        "/api/seed",
        "/api/users",
    ]
    assert SECRET not in json.dumps(report)


def test_manifest_candidates_stay_on_the_site() -> None:
    html = [
        '<script src="https://api.up.railway.app/_buildManifest.js"></script>'
        '<script src="/_next/static/abc/chunks/main.js"></script>'
        '<link href="https://cdn.example/manifest.json">'
    ]
    urls = manifest_candidates(html, ["https://api.up.railway.app/app.js"], ORIGIN)
    assert urls == [f"{ORIGIN}/_next/static/abc/_buildManifest.js"]
    assert all("railway" not in url for url in urls)


async def test_offsite_manifest_is_not_fetched_and_oversize_is_skipped() -> None:
    called: list[str] = []

    async def fetch(url: str) -> bytes | None:
        called.append(url)
        if "/big/" in url:
            return b"x" * 80
        return None

    html = [
        '<script src="https://api.up.railway.app/_buildManifest.js"></script>'
        '<script src="/_next/static/abc/_buildManifest.js"></script>'
        '<script src="/_next/static/big/huge.js"></script>'
    ]
    parsed = await load_manifests(ORIGIN, fetch, html=html, script_urls=[], max_bytes=40)
    assert called
    assert all(url.startswith(ORIGIN) for url in called)
    assert all("railway" not in url for url in called)
    assert parsed.hits == []


def test_finalize_stores_routes_without_growing_the_gate_count() -> None:
    ctx = DeepContext(target_type=TargetType.WEB, target_label=ORIGIN, target_url=ORIGIN)
    ctx.render = RenderData(
        route_hits=[
            {"path": "/api/admin", "source": "manifest", "confidence": "high", "method": "GET"}
        ],
        route_files=["service_role.ts"],
        route_offsite=[{"host": "api.up.railway.app", "path": "/v1", "source": "source_map"}],
    )
    finalize(ctx)
    assert ctx.meta["gates"]["total"] == 0
    assert ctx.meta["routes"]["headline"] == {"unlinked": 1, "sensitive": 1}
    assert ctx.meta["routes"]["endpoints"][0]["source"] == "manifest"
    assert "sourcesContent" not in json.dumps(ctx.meta["routes"])
