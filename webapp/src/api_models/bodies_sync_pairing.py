"""What the in-person pairing and the Bin calls take (api_sync.py, canon 5.1). bodies.py says how these are read.
canon: 23. Spheres and the ecosystem"""

from ..api_contract import Body
from .bodies import Text


class SyncPairBody(Body):
    code: Text = None
    password: Text = None
    name: Text = None
    public_key: Text = None
    syncthing_id: Text = None
    folders: list[str] | None = None


class SyncRestoreBody(Body):
    folder_id: Text = None
    since: int | None = None


class SyncExpectBody(Body):
    folder_id: Text = None
    deleted: list[str] | None = None
    rewritten: list[str] | None = None
