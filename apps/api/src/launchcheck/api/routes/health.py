from typing import Any

from fastapi import APIRouter, Request, Response

from launchcheck.api.health_status import collect
from launchcheck.config import get_settings
from launchcheck.db.session import get_sessionmaker
from launchcheck.deep.perf.crux import PROBE_DISABLED

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(request: Request, response: Response) -> dict[str, Any]:
    """Dış izleme (uptime) ve Docker healthcheck. Ayrıntı: api/health_status.py.
    db veya redis yoksa 503; bir worker yoksa 200 + status "degraded"."""
    state = request.app.state
    # crux: Google API anahtarının durumu (ok|unauthorized|quota|error|disabled|pending)
    crux = getattr(
        state, "crux_status", "pending" if get_settings().google_api_key else PROBE_DISABLED
    )
    sm = getattr(state, "sessionmaker", None) or get_sessionmaker()
    body = await collect(sm, getattr(state, "redis", None), crux)
    if body["status"] == "down":
        response.status_code = 503
    return body
