"""B2.5: Seviye B yazma testleri — idor_write, privilege_escalation, mass_assignment
(PHASE3-ASAMA2 §6.2-§6.3). guard.modify: yap → sahibin okumasıyla kanıtla → HEMEN geri al →
doğrula; geri alınamazsa yetim. "API yazma" onayı yoksa hiç çalışmaz. Her test 3 yapı + 2 yanlış
pozitif. Sahte hedef; sahte depodaki SON değerler geri yüklemeyi kanıtlar."""

import copy
import json
from typing import Any

import httpx
import pytest

from launchcheck.active.auth.discovery import AccountView, OwnedResource
from launchcheck.active.context import ActiveContext
from launchcheck.active.discovery import Discovery
from launchcheck.active.mutation.cleanup import run_cleanup
from launchcheck.active.orchestrator import select_checks
from launchcheck.active.packs.authz.writes import IdorWrite, MassAssignment, PrivilegeEscalation
from launchcheck.active.results import SkipReason
from tests.active.helpers import SITE
from tests.active.test_authz_pack import SUPA, make_ctx, run, session, verified_sub


class Store:
    """Sahte kayıt deposu. `owner_check`: başkasının kaydına yazmayı reddeder; `allowlist`:
    yalnızca bu alanlar yazılabilir (None: hepsi); `schemaless`: kayıtta olmayan alanı da yazar;
    `wrap`: tekil yanıt {data: {...}}; `supabase`: ?id=eq. adresleri ve liste yanıtları;
    `frozen_after`: bu kadar yazmadan sonra her yazmayı reddeder (geri yükleme başarısızlığı)."""

    def __init__(
        self,
        rows: dict[str, dict[str, Any]],
        *,
        owner_check: bool = False,
        allowlist: set[str] | None = None,
        schemaless: bool = True,
        wrap: bool = False,
        supabase: bool = False,
        frozen_after: int | None = None,
        reject_unknown: bool = False,
    ) -> None:
        self.rows = rows
        self.initial = copy.deepcopy(rows)
        self.owner_check = owner_check
        self.allowlist = allowlist
        self.schemaless = schemaless
        self.wrap = wrap
        self.supabase = supabase
        self.frozen_after = frozen_after
        self.reject_unknown = reject_unknown
        self.writes: list[dict[str, Any]] = []

    def _rid(self, request: httpx.Request) -> str:
        if self.supabase:
            return str(request.url).split("id=eq.", 1)[1].split("&", 1)[0]
        return request.url.path.rsplit("/", 1)[1]

    def _out(self, row: dict[str, Any]) -> httpx.Response:
        if self.supabase:
            return httpx.Response(200, json=[row])
        return httpx.Response(200, json={"data": row} if self.wrap else row)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        who = verified_sub(request)
        rid = self._rid(request)
        row = self.rows.get(rid)
        if who is None or row is None:
            return httpx.Response(404 if who else 401)
        if request.method == "GET":
            return self._out(row)
        body = json.loads(request.content)
        if self.frozen_after is not None and len(self.writes) >= self.frozen_after:
            return httpx.Response(503)
        self.writes.append(body)
        if self.owner_check and row["user_id"] != who:
            return httpx.Response(404)
        for key, value in body.items():
            if key not in row and not self.schemaless:
                if self.reject_unknown:
                    return httpx.Response(400, json={"message": "column does not exist"})
                continue
            if self.allowlist is not None and key not in self.allowlist:
                continue
            if value is None and key not in self.initial[rid]:
                row.pop(key, None)  # eklenen alanı null'a çekmek: yok say
            else:
                row[key] = value
        return self._out(row)


def resource(rid: str, store: Store, fields: tuple[str, ...] | None = None) -> OwnedResource:
    if store.supabase:
        base = f"{SUPA}/rest/v1/notes"
        url = f"{base}?id=eq.{rid}&select=*"
        headers = (("apikey", "sb_publishable_x"),)
    else:
        base = f"{SITE}/api/notes"
        url, headers = f"{base}/{rid}", ()
    return OwnedResource(
        "supabase" if store.supabase else "rest",
        base,
        url,
        rid,
        "id",
        "user_id",
        fields or tuple(sorted(store.rows[rid])),
        headers,
    )


def write_ctx(store: Store, views: dict[str, list[str]], *, dry_run: bool = False) -> ActiveContext:
    origin = SUPA if store.supabase else SITE
    sessions = {a: session(a, origin) for a in views}
    ctx, _ = make_ctx(
        store,
        sessions=sessions,
        views={
            a: AccountView(a, user_id=f"user-{a}", resources=[resource(r, store) for r in rids])  # type: ignore[arg-type]
            for a, rids in views.items()
        },
        discovery=Discovery(),
        kinds=frozenset({"api"}),
        dry_run=dry_run,
    )
    return ctx


def notes() -> dict[str, dict[str, Any]]:
    return {
        "n-a": {"id": "n-a", "user_id": "user-a", "title": "A başlığı", "email": "a@x.co"},
        "n-b": {"id": "n-b", "user_id": "user-b", "title": "B başlığı", "email": "b@x.co"},
    }


# --- idor_write


@pytest.mark.parametrize(
    "store",
    [
        Store(notes()),  # Express: düz nesne
        Store(notes(), wrap=True),  # Next.js: {data: {...}}
        Store(notes(), supabase=True),  # Supabase: UPDATE RLS'i yok
    ],
)
async def test_idor_write_changes_then_restores(store: Store) -> None:
    ctx = write_ctx(store, {"a": ["n-a"], "b": ["n-b"]})
    findings = await run(IdorWrite, ctx)
    assert isinstance(findings, list) and len(findings) == 2
    evidence = findings[0].evidence
    assert evidence["fields_changed"] == ["title"] and evidence["restored"] is True
    assert evidence["writer"] == "a" and evidence["owner"] == "b"
    assert store.rows == store.initial  # her şey eski hâlinde
    assert all(
        set(w) == {"title"} for w in store.writes
    )  # e-posta/kimlik/sahip alanına dokunulmadı
    assert await run_cleanup(ctx.mutations) == []
    assert "B başlığı" not in json.dumps(evidence)


@pytest.mark.parametrize(
    "store",
    [
        Store(notes(), owner_check=True),  # sahip kontrolü: 404
        Store(notes(), allowlist=set()),  # 200 döner ama hiçbir şeyi yazmaz
    ],
)
async def test_idor_write_false_positives(store: Store) -> None:
    ctx = write_ctx(store, {"a": ["n-a"], "b": ["n-b"]})
    assert await run(IdorWrite, ctx) == []
    assert store.rows == store.initial


async def test_failed_restore_is_reported_as_orphan() -> None:
    store = Store(notes(), frozen_after=1)  # ilk yazma geçer, geri yükleme reddedilir
    ctx = write_ctx(store, {"a": ["n-a"], "b": ["n-b"]})
    findings = await run(IdorWrite, ctx)
    assert isinstance(findings, list) and findings[0].evidence["restored"] is False
    (orphan,) = await run_cleanup(ctx.mutations)
    assert orphan.record_id == "n-b" and orphan.reason in ("undo_failed", "still_present")


async def test_dry_run_sends_no_write() -> None:
    store = Store(notes())
    ctx = write_ctx(store, {"a": ["n-a"], "b": ["n-b"]}, dry_run=True)
    assert await run(IdorWrite, ctx) == []
    assert store.writes == [] and ctx.mutations.plan.to_json()


def test_write_tests_need_api_consent() -> None:
    ctx = write_ctx(Store(notes()), {"a": ["n-a"], "b": ["n-b"]})
    ctx.write_kinds = frozenset()
    checks = [IdorWrite(), PrivilegeEscalation(), MassAssignment()]
    to_run, decided = select_checks(checks, ctx)  # type: ignore[arg-type]
    assert to_run == []
    assert {r.reason for r in decided.values()} == {SkipReason.API_WRITE_CONSENT_MISSING}


# --- privilege_escalation


def profile(**extra: Any) -> dict[str, dict[str, Any]]:
    return {"p-a": {"id": "p-a", "user_id": "user-a", "name": "A", **extra}}


@pytest.mark.parametrize(
    ("fields", "changed"),
    [
        ({"role": "user"}, {"role": "admin"}),
        ({"is_admin": False}, {"is_admin": True}),
        ({"credits": 10, "plan": "free"}, {"credits": 1_000_010, "plan": "enterprise"}),
    ],
)
async def test_privilege_escalation(fields: dict[str, Any], changed: dict[str, Any]) -> None:
    store = Store(profile(**fields))
    ctx = write_ctx(store, {"a": ["p-a"]})
    findings = await run(PrivilegeEscalation, ctx)
    assert isinstance(findings, list) and len(findings) == 1
    assert findings[0].evidence["fields_changed"] == sorted(changed)
    assert store.writes[0] == changed  # yükseltme
    assert store.rows == store.initial  # anında geri alındı


@pytest.mark.parametrize(
    ("store", "expected"),
    [
        (Store(profile(role="user"), allowlist={"name"}), []),  # izinli alan listesi: yok sayılır
        (Store(profile()), "not_applicable"),  # yetki alanı yok
    ],
)
async def test_privilege_escalation_false_positives(store: Store, expected: Any) -> None:
    ctx = write_ctx(store, {"a": ["p-a"]})
    assert await run(PrivilegeEscalation, ctx) == expected
    assert store.rows == store.initial


# --- mass_assignment


@pytest.mark.parametrize(
    ("store", "field"),
    [
        (Store(notes()), "is_admin"),  # Express + Mongo (şemasız)
        (Store(notes(), wrap=True), "is_admin"),  # Next.js
        (
            Store({**notes(), "n-a": {**notes()["n-a"], "is_admin": False}}),
            "role",
        ),  # is_admin zaten var
    ],
)
async def test_mass_assignment_accepts_hidden_field(store: Store, field: str) -> None:
    ctx = write_ctx(store, {"a": ["n-a"]})
    findings = await run(MassAssignment, ctx)
    assert isinstance(findings, list) and findings[0].evidence["fields_changed"] == [field]
    assert store.rows["n-a"] == store.initial["n-a"]  # eklenen alan geri çekildi
    assert await run_cleanup(ctx.mutations) == []


@pytest.mark.parametrize(
    "store",
    [
        Store(notes(), schemaless=False),  # bilinmeyen alanı sessizce atar
        Store(notes(), schemaless=False, supabase=True, reject_unknown=True),  # PostgREST 400
    ],
)
async def test_mass_assignment_false_positives(store: Store) -> None:
    ctx = write_ctx(store, {"a": ["n-a"]})
    assert await run(MassAssignment, ctx) == []
    assert store.rows == store.initial
