"""Core rule: main.py names no module. Core apps declare their routers in module_apps.py and mount through modules.mount."""

from __future__ import annotations

import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"


def test_main_mounts_no_module_router_by_hand():
    text = (SRC / "main.py").read_text(encoding="utf-8")
    assert "modules.required(" not in text, "declare the router in module_apps.py with modules.route"
    assert not re.search(r"include_router\((notebook|finance|media_router|opds_router|university|accounts_router)", text)
