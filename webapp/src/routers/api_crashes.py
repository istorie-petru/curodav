"""POST /api/v1/crashes: the phone apps send the crashes they caught, which the server writes to its log (Settings > Logs).

Any token in force may send: every phone app has one, whatever its scopes. Body: {"reports": [{"app", "version", "device",
"at", "trace"}]}.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException

from .. import app_crashes
from ..api_auth import require_token

router = APIRouter(prefix="/api/v1", tags=["api-v1"])


@router.post("/crashes")
def crashes(body: Annotated[dict[str, Any], Body()], token=Depends(require_token)):
    try:
        return {"written": app_crashes.record(body.get("reports"))}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"error": "invalid", "message": str(exc)}) from None
