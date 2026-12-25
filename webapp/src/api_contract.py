"""The typed contract of /api/v1: every route names the model of its answer and an operation id, and the OpenAPI document made from
them is committed as webapp/api/openapi.json, from which scripts/build_api_clients.py writes the browser's and the phone's clients.

The models only describe. An answer is sent as the handler made it, never rebuilt from its model, so typing a route cannot drop or
change a field a phone reads. Each JSON answer is then checked against its model: a mismatch is a warning in Settings, Logs, and an
error in the tests (STRICT). `binary` marks a route that sends bytes, `nothing` one that sends no body.

What a call sends is described the same way: `body: takes(TaskBody)` names the model of the JSON body, and the handler still gets the
JSON as it came. Input that cannot be used is a 422 with `error` and `message`, never a 500.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, FastAPI, HTTPException, Request, params, routing
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import Response
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from . import api_log

PREFIX = "/api/v1"
PAGE = "x-page-media"  # in the document: a page's media cookie opens this file too
SHAPE = "x-model"  # only while the document is made: the model of a body, which FastAPI would write out in the call itself
MEDIA_COOKIE = "cdv_media_"
STRICT = "CURODAV_API_STRICT"  # set by the tests: a mismatch is an error there
MOST_CHECKED = 256 * 1024  # a longer answer (a whole library) is checked by the tests only

Number = Annotated[int | float, Field(description="a number, whole or not")]
# A field older callers fill with text and the server reads either way: the phones' generated client sends the number (x-sent-as).
WholeOrText = Annotated[str | int, Field(json_schema_extra={"x-sent-as": "integer"})]
NumberOrText = Annotated[str | int | float, Field(json_schema_extra={"x-sent-as": "number"})]


class Model(BaseModel):
    """The shape of an answer. A field that has no default is always there; one with a default may be left out."""


class Body(BaseModel):
    """The shape of what a call sends. A field without a default must be sent; the others may be left out."""

    model_config = ConfigDict(populate_by_name=False)


class _Shape:
    """Carries a body's model in its annotation: the document shows the model, the handler gets the JSON untouched."""

    def __init__(self, model: type[Body]):
        self.model = model

    def __get_pydantic_json_schema__(self, _schema, handler):
        return {**handler.resolve_ref_schema(handler(self.model.__pydantic_core_schema__)), SHAPE: self.model.__name__}


def takes(model: type[Body], *, optional: bool = False) -> Any:
    """`body: takes(TaskBody)` for a call that sends JSON; `optional` (with `= None`) when it may send nothing."""
    return Annotated[dict[str, Any] | None if optional else dict[str, Any], _Shape(model), params.Body()]


class Ok(Model):
    ok: bool


class EmptyAnswer(Model):
    """An empty object. Not called Nothing in the contract: the phones' Kotlin has a Nothing of its own."""


Nothing = EmptyAnswer  # the routers' older name for it


class ContractError(AssertionError):
    """In the tests: an answer that is not what its route promises."""


class ApiRoute(APIRoute):
    """A route that promises `response_model` and sends exactly what its handler returned."""

    def get_route_handler(self) -> Callable:
        context = routing._effective_route_context_var.get()
        effective = context if context is not None and context.original_route is self else self
        field, effective.response_field = effective.response_field, None  # no rebuilding from the model; nothing awaits in between
        try:
            handler = super().get_route_handler()
        finally:
            effective.response_field = field
        return self._checked(handler)

    def _checked(self, handler: Callable) -> Callable:
        sends = next((m.model for p in self.dependant.body_params for m in p.field_info.metadata if isinstance(m, _Shape)), None)

        async def answer(request):
            path = request.scope.get("path", self.path)
            try:
                response = await handler(request)
            except RequestValidationError as exc:
                raise invalid(_wrong(exc.errors())) from None
            except (HTTPException, ContractError):
                raise
            except Exception as exc:
                # Told from a fault of the server by the body: what does not fit its model could not be used.
                found = mismatch(sends, await request.body(), extra=None) if sends else ""
                if not found:
                    raise
                api_log.failed(request.method, path, 422, f"{type(exc).__name__} on a body that does not fit")
                raise invalid(found) from exc
            if sends and response.status_code < 300 and os.environ.get(STRICT):
                sent = await request.body()
                found = mismatch(sends, sent) if sent else ""
                if found:
                    raise ContractError(f"{request.method} {path} ({self.operation_id}) took a body its model does not describe: {found}")
            check(self, path, response)
            return response

        return answer


def invalid(message: str) -> HTTPException:
    return HTTPException(422, detail={"error": "invalid", "message": message})


def check(route: APIRoute, path: str, response: Response) -> None:
    """Compares a JSON answer with its route's model. Never changes or refuses the answer outside the tests."""
    body = getattr(response, "body", None)
    if route.response_model is None or not isinstance(body, bytes) or not body or response.status_code >= 300:
        return
    if not response.headers.get("content-type", "").startswith("application/json"):
        return
    strict = bool(os.environ.get(STRICT))
    if not strict and len(body) > MOST_CHECKED:
        return
    found = mismatch(route.response_model, body)
    if found:
        method = next(iter(route.methods or {"GET"}))
        if strict:
            raise ContractError(f"{method} {path} ({route.operation_id}): {found}")
        api_log.failed(method, path, response.status_code, f"the answer is not what the API promises: {found}")


_adapters: dict[Any, TypeAdapter] = {}


def _wrong(errors: Any) -> str:
    return "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in list(errors)[:8])


def mismatch(model: Any, body: bytes, extra: str | None = "forbid") -> str:
    """What is wrong with a JSON body, field by field, without its values; empty when it fits. Unknown fields count too, unless
    `extra` is None."""
    adapter = _adapters.get(model)
    if adapter is None:
        adapter = _adapters[model] = TypeAdapter(model)
    try:
        adapter.validate_json(body, strict=True, extra=extra)
    except ValidationError as exc:
        return _wrong(exc.errors(include_input=False, include_url=False))
    return ""


def router(prefix: str = PREFIX, **kwargs) -> APIRouter:
    return APIRouter(prefix=prefix, tags=["api-v1"], route_class=ApiRoute, **kwargs)


def binary(*kinds: str, page: bool = False) -> dict[str, Any]:
    """`@router.get(path, **binary("image/webp"))`: the route sends a file, not JSON. With `page` a web app's <img>, <audio> or <video>
    may load it: those cannot send a header, so the route also opens to the app's media cookie (`media_cookie`)."""
    return {"response_model": None, "response_class": Response, **({"openapi_extra": {PAGE: True}} if page else {}),
            "responses": {200: {"description": "The file", "content": {kind: {"schema": {"type": "string", "format": "binary"}} for kind in kinds}}}}


def media_cookie(request: Request, app: str) -> str:
    """The media cookie of a page of `app`, "" where it may not be used. It is no sign-in: it only reads, only the files marked
    `binary(page=True)`, only for pages of this address, and a request that brings a token is judged by the token alone."""
    route = request.scope.get("route")
    if request.method not in ("GET", "HEAD") or not (getattr(route, "openapi_extra", None) or {}).get(PAGE):
        return ""
    if request.headers.get("authorization") or request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        return ""
    return request.cookies.get(MEDIA_COOKIE + app, "")


def set_media_cookie(response: Response, app: str, path: str, secret: str, seconds: int, secure: bool) -> None:
    """Out of reach of scripts, never in an address or a log, and sent only to the app's own part of the API."""
    response.set_cookie(MEDIA_COOKIE + app, secret, max_age=seconds, path=path, httponly=True, samesite="strict", secure=secure)


def takes_bytes(kind: str = "application/octet-stream") -> dict[str, Any]:
    """The body is a file's bytes as they are, which the handler reads from the request itself."""
    return {"openapi_extra": {"requestBody": {"required": True, "content": {kind: {"schema": {"type": "string", "format": "binary"}}}}}}


def nothing() -> dict[str, Any]:
    """`@router.delete(path, **nothing())`: 204, no body."""
    return {"response_model": None, "status_code": 204}


# ---------------------------------------------------------------- the document

def _routers() -> list[APIRouter]:
    """Every router under /api/v1, those of modules that are switched off and of the apps beside the hub too: the contract does not
    depend on what one server has on."""
    from .apps.captures.api import router as captures
    from .apps.kit import signin
    from .routers import (api_art, api_clients, api_contacts, api_crashes, api_feeds, api_habits, api_hub, api_images, api_music, api_music_care,
                          api_notebook, api_notifications, api_plack, api_sync, api_teaching, api_v1, api_video)
    from .texign import api as documents

    return [m.router for m in (api_clients, api_v1, api_crashes, api_contacts, api_feeds, api_music, api_music_care, api_video, api_plack, api_habits, api_teaching,
                               api_art, api_images, api_notebook, api_notifications, api_hub, api_sync, documents)] + [signin.device_router("captures"), captures]


def document() -> dict[str, Any]:
    """The OpenAPI document of /api/v1, the same on every server."""
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    for r in _routers():
        app.include_router(r)
    doc = get_openapi(title="Curodav API", version="1", description="Everything under /api/v1 needs `Authorization: Bearer` with a token from "
                      "Settings, Connections, API access. Errors are {\"detail\": {\"error\", \"message\"}}.", routes=app.routes)
    schemas = doc["components"]["schemas"]
    for call in (call for ways in doc["paths"].values() for call in ways.values()):
        for content in call.get("requestBody", {}).get("content", {}).values():
            if name := content["schema"].pop(SHAPE, ""):
                schemas[name], content["schema"] = {**content["schema"], "title": name}, {"$ref": f"#/components/schemas/{name}"}
    doc["components"].setdefault("securitySchemes", {})["token"] = {"type": "http", "scheme": "bearer"}
    doc["security"] = [{"token": []}]
    return doc


def text(doc: dict[str, Any] | None = None) -> str:
    """The document as committed: stable order, one key per line, so a change reads well in a diff."""
    return json.dumps(doc or document(), indent=1, sort_keys=True, ensure_ascii=False) + "\n"
