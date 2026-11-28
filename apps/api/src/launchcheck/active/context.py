"""Faz 3 check'lerinin gördüğü bağlam (§2)."""

from dataclasses import dataclass, field
from typing import Any

from launchcheck.active.engine.client import ActiveClient
from launchcheck.active.mutation.guard import MutationGuard
from launchcheck.active.ownership.scope import Scope
from launchcheck.deep.events import EventSink


@dataclass
class ActiveContext:
    scan_id: str
    scope: Scope
    level: str  # "A" | "A+B"
    # Faz 1/2'nin tespit ettikleri (platform, framework, supabase/firebase izleri): paket seçimi
    fingerprint: dict[str, Any]
    # Okuma istekleri buradan; yazma yalnızca `mutations` üzerinden (istemcinin yazma izni guard'da)
    client: ActiveClient
    mutations: MutationGuard
    events: EventSink
    cache: dict[str, Any] = field(default_factory=dict)
