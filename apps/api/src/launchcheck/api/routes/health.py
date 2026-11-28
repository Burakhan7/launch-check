from fastapi import APIRouter, Request

from launchcheck.config import get_settings
from launchcheck.deep.perf.crux import PROBE_DISABLED

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(request: Request) -> dict[str, str]:
    # crux: Google API anahtarının durumu (ok|unauthorized|quota|error|disabled|pending)
    default = "pending" if get_settings().google_api_key else PROBE_DISABLED
    return {"status": "ok", "crux": getattr(request.app.state, "crux_status", default)}
