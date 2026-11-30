"""Sahte Supabase (PostgREST + Storage + Auth ayarları + kanıt fonksiyonu). Dış ağ yok."""

import json
import re
import uuid
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote

import httpx

REF = "abcdefghijklmnopqrst"
ORIGIN = f"https://{REF}.supabase.co"
ANON = "sb_publishable_FakeFakeFakeFakeFake123"


@dataclass
class FakeSupabase:
    tables: dict[str, list[dict[str, Any]]] = field(default_factory=dict)  # anon ile okunabilir
    definitions: dict[str, Any] = field(default_factory=dict)  # OpenAPI (boşsa şema gizli)
    rpcs: dict[str, Any] = field(default_factory=dict)  # ad → dönen veri ya da 405
    buckets: list[dict[str, Any]] | None = None  # None: listeleme kapalı
    settings: dict[str, Any] = field(default_factory=dict)
    proof: str | None = None  # launchcheck_verify'ın döndürdüğü token
    insertable: set[str] = field(default_factory=set)
    deletable: set[str] = field(default_factory=set)
    # Şema gizliyken de PostgREST sütunları bilir: bilinmeyen sütun seçimi/eklemesi 400
    columns: dict[str, list[str]] = field(default_factory=dict)
    # Herkese açık nesne yolu (/object/public/<b>/...): ad → bucket herkese açık mı
    object_buckets: dict[str, bool] = field(default_factory=dict)
    calls: list[tuple[str, str]] = field(default_factory=list)
    keys_seen: set[str] = field(default_factory=set)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = unquote(request.url.path)
        self.calls.append((request.method, path))
        self.keys_seen.add(request.headers.get("apikey", ""))
        if request.headers.get("apikey") != ANON:
            return httpx.Response(401, json={"message": "No API key"})
        if path == "/rest/v1/":
            if not self.definitions:
                return httpx.Response(401, json={"message": "schema hidden"})
            paths = {f"/{t}": {} for t in self.definitions} | {f"/rpc/{r}": {} for r in self.rpcs}
            return httpx.Response(200, json={"definitions": self.definitions, "paths": paths})
        if path.startswith("/rest/v1/rpc/"):
            name = path.removeprefix("/rest/v1/rpc/")
            if name == "launchcheck_verify":
                return httpx.Response(200, json=self.proof) if self.proof else httpx.Response(404)
            if name not in self.rpcs:
                return httpx.Response(404)
            value = self.rpcs[name]
            return httpx.Response(405) if value == 405 else httpx.Response(200, json=value)
        if m := re.fullmatch(r"/rest/v1/([\w-]+)", path):
            return self._table(request, m.group(1))
        if path == "/storage/v1/bucket":
            return httpx.Response(200, json=self.buckets) if self.buckets else httpx.Response(400)
        if m := re.fullmatch(r"/storage/v1/bucket/([\w-]+)", path):
            bucket = next((b for b in self.buckets or [] if b["name"] == m.group(1)), None)
            return httpx.Response(200, json=bucket) if bucket else httpx.Response(400)
        if m := re.fullmatch(r"/storage/v1/object/public/([\w-]+)/.+", path):
            if self.object_buckets.get(m.group(1)):
                body = {"statusCode": "404", "error": "not_found", "message": "Object not found"}
                return httpx.Response(400, json=body | {"code": "NoSuchKey"})
            body = {"statusCode": "404", "error": "Bucket not found", "message": "Bucket not found"}
            return httpx.Response(400, json=body | {"code": "NoSuchBucket"})
        if path == "/auth/v1/settings":
            return httpx.Response(200, json=self.settings)
        return httpx.Response(404)

    def _table(self, request: httpx.Request, table: str) -> httpx.Response:
        rows = self.tables.get(table)
        params = dict(request.url.params)
        known = self.columns.get(table)
        if known is not None:
            asked = set(params.get("select", "").split(",")) - {""}
            if request.method == "POST":
                asked |= set(json.loads(request.content))
            if asked - set(known):
                return httpx.Response(
                    400, json={"code": "42703", "message": "column does not exist"}
                )
        if request.method == "GET":
            if rows is None:
                return httpx.Response(200, json=[])  # RLS: boş
            for key, value in params.items():
                if value.startswith("eq."):
                    rows = [r for r in rows if str(r.get(key)) == value[3:]]
            return httpx.Response(200, json=rows[:1] if params.get("limit") == "1" else rows)
        if request.method == "POST":
            if table not in self.insertable:
                return httpx.Response(401, json={"message": "new row violates row-level security"})
            row = {"id": str(uuid.uuid4()), **json.loads(request.content)}
            self.tables.setdefault(table, []).append(row)
            return httpx.Response(201, json=[row])
        if request.method == "DELETE":
            if table not in self.deletable:
                return httpx.Response(200, json=[])  # RLS: hiçbir satır silinmez (sessiz)
            key, value = next(iter(params.items()))
            self.tables[table] = [
                r for r in self.tables.get(table, []) if str(r.get(key)) != value[3:]
            ]
            return httpx.Response(204)
        return httpx.Response(405)


def definition(columns: dict[str, str], required: list[str], pk: str = "id") -> dict[str, Any]:
    props = {
        name: {"type": "string", **({"format": fmt} if fmt else {})}
        | ({"description": "Note:\nThis is a Primary Key.<pk/>"} if name == pk else {})
        for name, fmt in columns.items()
    }
    return {"properties": props, "required": required}
