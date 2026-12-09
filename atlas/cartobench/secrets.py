"""Local storage for API tokens (World Historical Gazetteer, GeoNames, ...).

Where tokens live, in order of preference:
  1. the system keyring, if the optional `keyring` package and a secret service
     (GNOME Keyring, KWallet) are available;
  2. otherwise ~/.config/cartobench/secrets, readable by your user only (mode 600),
     outside every project folder, so it is never committed, built or shared.
An environment variable CARTOBENCH_<NAME>_TOKEN overrides both for one run.

Tokens are typed in without echo (`carto token set whg`) and no command ever prints one:
`carto token list` shows only which services have a token and its last 2 characters.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

SERVICE = "cartobench"
KNOWN = {
    "whg": "World Historical Gazetteer API token (free account: whgazetteer.org, Profile page)",
    "geonames": "GeoNames username (free account: geonames.org/login, then enable web services)",
}


def _config_dir() -> Path:
    from .paths import config_dir
    return config_dir()


def _file() -> Path:
    return _config_dir() / "secrets"


def _keyring():
    try:
        import keyring  # optional
        from keyring.backends import fail
        kr = keyring.get_keyring()
        return None if isinstance(kr, fail.Keyring) else keyring
    except Exception:
        return None


def backend_name() -> str:
    return "system keyring" if _keyring() else f"{_file()} (only your user can read it)"


def _read_file() -> dict[str, str]:
    p = _file()
    if not p.exists():
        return {}
    out = {}
    for line in p.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _write_file(data: dict[str, str]) -> None:
    d = _config_dir()
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, stat.S_IRWXU)
    p = _file()
    tmp = p.with_suffix(".tmp")
    # create with 600 from the start, so the token is never briefly world-readable
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write("# Cartobench tokens. Do not share or commit this file.\n")
        for k, v in sorted(data.items()):
            fh.write(f"{k} = {v}\n")
    os.replace(tmp, p)
    os.chmod(p, 0o600)


def get(name: str) -> str | None:
    env = os.environ.get(f"CARTOBENCH_{name.upper()}_TOKEN")
    if env:
        return env
    kr = _keyring()
    if kr:
        v = kr.get_password(SERVICE, name)
        if v:
            return v
    return _read_file().get(name)


def set_(name: str, value: str) -> str:
    kr = _keyring()
    if kr:
        kr.set_password(SERVICE, name, value)
        return "system keyring"
    data = _read_file()
    data[name] = value
    _write_file(data)
    return str(_file())


def remove(name: str) -> bool:
    found = False
    kr = _keyring()
    if kr:
        try:
            kr.delete_password(SERVICE, name)
            found = True
        except Exception:
            pass
    data = _read_file()
    if name in data:
        del data[name]
        _write_file(data)
        found = True
    return found


def status() -> list[tuple[str, str, str]]:
    """(name, description, 'set …xy' or 'not set') — never the token itself."""
    rows = []
    for name, desc in KNOWN.items():
        v = get(name)
        rows.append((name, desc, f"set (…{v[-2:]})" if v and len(v) > 4 else ("set" if v else "not set")))
    return rows


def require(name: str) -> str:
    v = get(name)
    if not v:
        raise MissingToken(name)
    return v


class MissingToken(Exception):
    def __init__(self, name: str):
        super().__init__(f"No {KNOWN.get(name, name)} saved. Run `carto token set {name}` and paste it "
                         "(it is not shown while you type).")
        self.name = name
