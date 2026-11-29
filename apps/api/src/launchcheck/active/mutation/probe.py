"""Kimlik denemesi probları (A1.5, docs/PHASE3-ASAMA1.md §8; düzeltme 6).

Login ve e-posta OTP/şifre sıfırlama uçları POST ister. Bunlar kayıt OLUŞTURMAZ, bu yüzden guard'ın
`create` yolu (sentinel + telafi) uygun değil; ayrı, dar bir yol:

- Yalnızca POST, kapsam içinde.
- Gövde, guard'ın ürettiği SAHTE kimliği içermek ZORUNDA: `nonexistent-<nonce>@test.invalid` (RFC
  2606: hiçbir zaman teslim edilmez) ve rastgele parola. Gövdede başka bir e-posta adresi ya da
  telefon numarasına benzeyen bir değer varsa istek GÖNDERİLMEZ: gerçek bir hesabı kilitlemek,
  gerçek birine e-posta/SMS göndermek imkânsız.
- Amaç başına deneme tavanı guard'da zorlanır: `auth_attempt` (login) ≤
  `LC_PHASE3_RATELIMIT_FREE_ATTEMPTS`, `otp_request` (para/e-posta harcatan uçlar) ≤
  `LC_PHASE3_RATELIMIT_COST_ATTEMPTS`, uç başına.
- Kuru modda istek gitmez, plana yazılır. Her istek denetim loguna düşer (istemci).
"""

import json
import re
import secrets
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from launchcheck.active.audit import url_template
from launchcheck.active.engine.client import ActiveClient, ActiveResponse
from launchcheck.active.errors import MutationError
from launchcheck.active.mutation.dryrun import DryRunPlan, PlannedWrite
from launchcheck.active.mutation.sentinel import payload_contains
from launchcheck.config import get_settings

Purpose = Literal["auth_attempt", "otp_request"]
FAKE_DOMAIN = "test.invalid"
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
PHONE_RE = re.compile(r"\+?\d[\d\s().-]{6,}\d")


@dataclass(frozen=True)
class FakeIdentity:
    email: str
    username: str
    password: str


def fake_identity() -> FakeIdentity:
    nonce = secrets.token_hex(6)
    return FakeIdentity(
        email=f"nonexistent-{nonce}@{FAKE_DOMAIN}",
        username=f"nonexistent-{nonce}",
        password=f"Lc-{secrets.token_urlsafe(12)}",
    )


@dataclass(frozen=True)
class ProbeRequest:
    url: str
    json: Any = None
    form: dict[str, str] | None = None


@dataclass(frozen=True)
class ProbeSpec:
    label: str
    purpose: Purpose
    build: Callable[[FakeIdentity], ProbeRequest]


def _body_text(request: ProbeRequest) -> str:
    if request.form is not None:
        return " ".join(f"{k}={v}" for k, v in request.form.items())
    return json.dumps(request.json, ensure_ascii=False)


def validate(request: ProbeRequest, identity: FakeIdentity) -> None:
    body = _body_text(request)
    if not payload_contains(body, identity.email) and not payload_contains(body, identity.username):
        raise MutationError("prob gövdesi sahte kimliği taşımalı")
    others = [e for e in EMAIL_RE.findall(body) if e.lower() != identity.email]
    if others:
        raise MutationError("prob gövdesinde sahte kimlik dışında e-posta olamaz")
    without_identity = body
    for part in (identity.email, identity.username, identity.password):
        without_identity = without_identity.replace(part, "")
    if PHONE_RE.search(without_identity):
        raise MutationError("prob gövdesinde telefon numarası olamaz (SMS gönderilmez)")


class ProbeLimiter:
    def __init__(self) -> None:
        self.counts: Counter[tuple[str, str]] = Counter()

    def take(self, purpose: Purpose, url: str) -> None:
        settings = get_settings()
        limit = (
            settings.phase3_ratelimit_cost_attempts
            if purpose == "otp_request"
            else settings.phase3_ratelimit_free_attempts
        )
        key = (purpose, url_template(url))
        if self.counts[key] >= limit:
            raise MutationError(f"{purpose} deneme tavanı ({limit}) aşılamaz")
        self.counts[key] += 1


async def send_probe(
    client: ActiveClient,
    permit: Any,
    limiter: ProbeLimiter,
    plan: DryRunPlan,
    spec: ProbeSpec,
    dry_run: bool,
) -> tuple[ActiveResponse | None, FakeIdentity]:
    identity = fake_identity()
    request = spec.build(identity)
    if not client.scope.is_in_scope(request.url):
        raise MutationError("kapsam dışı prob")
    validate(request, identity)
    limiter.take(spec.purpose, request.url)
    if dry_run:
        plan.add(PlannedWrite(spec.label, "POST", url_template(request.url)))
        return None, identity
    headers = {"Accept": "application/json"}
    content = None
    if request.form is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        content = "&".join(f"{k}={v}" for k, v in request.form.items()).encode()
    response = await client.write(
        permit,
        "POST",
        request.url,
        json=None if request.form is not None else request.json,
        content=content,
        headers=headers,
    )
    return response, identity
