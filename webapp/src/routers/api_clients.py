"""For the API's own clients: the contract itself (GET /api/v1/openapi.json) and the failures they met (POST /api/v1/problems).

Any token in force may use both; without one they answer 401, so the API is never described to someone who is not signed in.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from fastapi import Body, Depends, HTTPException, Response

from .. import api_contract, api_problems
from ..api_auth import require_token
from ..api_contract import takes
from ..api_models import bodies
from ..api_models.common import Written

router = api_contract.router()


@lru_cache(maxsize=1)
def document() -> str:
    return api_contract.text()


@router.get("/openapi.json", response_model=dict[str, Any], operation_id="apiDocument")
def openapi(token=Depends(require_token)):
    """This document."""
    return Response(document(), media_type="application/json", headers={"Cache-Control": "private, no-cache"})


@router.post("/problems", response_model=Written, operation_id="reportProblems")
def problems(body: takes(bodies.ProblemsBody), token=Depends(require_token)):
    """Body: {"problems": [{"method", "path", "kind", "reason", "times"}]}, `kind` one of network, timeout, unreadable, token, server,
    other. Each becomes a line in Settings, Logs."""
    try:
        return {"written": api_problems.record(token.get("name") or "", body.get("problems"))}
    except ValueError as exc:
        raise HTTPException(422, detail={"error": "invalid", "message": str(exc)}) from None
