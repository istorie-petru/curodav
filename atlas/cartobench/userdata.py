"""What Cartobench learns about you, kept in ~/.config/cartobench/memory.yaml (local only).

  choices   place names you disambiguated once ("Alexandria" -> Pleiades 727070); later
            maps reuse them, so needs-you.yaml asks less over time
  defaults  page, style and layout you used last; `carto new` starts from them
  hints     how often each tip was shown; tips stop after you have seen them a few times
  contact   optional e-mail or URL sent to online gazetteers that ask clients to identify

Delete the file at any time to start fresh. Tokens are never stored here (see secrets.py).
"""

from __future__ import annotations

from pathlib import Path

import yaml

from .secrets import _config_dir

HINT_LIMIT = 3


def _path() -> Path:
    return _config_dir() / "memory.yaml"


def load() -> dict:
    p = _path()
    try:
        return yaml.safe_load(p.read_text()) or {} if p.exists() else {}
    except Exception:
        return {}


def save(data: dict) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("# Cartobench remembers your choices here. Safe to delete.\n"
                 + yaml.safe_dump(data, sort_keys=True, allow_unicode=True))


def _key(source: str, name: str) -> str:
    from .gazetteers import norm
    return f"{source}:{norm(name)}"


def remembered_choice(source: str, name: str):
    return (load().get("choices") or {}).get(_key(source, name))


def remember_choice(source: str, name: str, place_id) -> None:
    data = load()
    data.setdefault("choices", {})[_key(source, name)] = place_id
    save(data)


def defaults() -> dict:
    return load().get("defaults") or {}


def remember_defaults(**kw) -> None:
    data = load()
    data.setdefault("defaults", {}).update({k: v for k, v in kw.items() if v is not None})
    save(data)


def hint(hint_id: str, text: str, out=print) -> None:
    """Show a tip only the first few times."""
    data = load()
    seen = (data.get("hints") or {}).get(hint_id, 0)
    if seen >= HINT_LIMIT:
        return
    out(f"  tip: {text}")
    data.setdefault("hints", {})[hint_id] = seen + 1
    save(data)
