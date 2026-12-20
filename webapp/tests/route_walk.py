"""Every route of a FastAPI app as (method, path), also the ones inside included routers: FastAPI 0.141 keeps an included router
nested in `app.routes` instead of copying its routes up, so a walk over `app.routes` alone sees almost nothing."""

from __future__ import annotations


def every_route(app) -> list[tuple[str, str]]:
    found: set[tuple[str, str]] = set()

    def walk(routes, prefix: str) -> None:
        for route in routes:
            nested = getattr(route, "original_router", None)
            if nested is not None:
                walk(nested.routes, prefix + route.include_context.prefix)
            elif hasattr(route, "methods") and hasattr(route, "path"):
                for method in route.methods or {"GET"}:
                    if method != "HEAD":
                        found.add((method, prefix + route.path))

    walk(app.routes, "")
    return sorted(found)
