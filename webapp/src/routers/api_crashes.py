"""POST /api/v1/crashes: the phone apps send the crashes they caught, which the server writes to its log (Settings > Logs).

Any token in force may send: every phone app has one, whatever its scopes. Body: {"reports": [{"app", "version", "device",
"at", "trace"}]}.
"""

from __future__ import annotations

from typing import Any

from fastapi import Body, Depends, HTTPException

from .. import api_contract, app_crashes
from ..api_auth import require_token
from ..api_contract import takes
from ..api_models import bodies
from ..api_models.common import Written

router = api_contract.router("/api/v1")


@router.post("/crashes", response_model=Written, operation_id="reportCrashes")
def crashes(body: takes(bodies.CrashesBody), token=Depends(require_token)):
    try:
        return {"written": app_crashes.record(body.get("reports"))}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"error": "invalid", "message": str(exc)}) from None
