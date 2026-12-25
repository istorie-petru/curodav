"""What the calls of /api/v1/sync take. bodies.py says how these are read. canon: 23. Spheres and the ecosystem"""

from pydantic import Field

from ..api_contract import Body
from .bodies import Text


class SyncDeviceBody(Body):
    device_id: str = Field(examples=["MFZWI3D-BONSGYC-YLTMRWG-C43ENR5-QXGZDMM-FZWI3DP-BONSGYY-LTMRWAD"])
    name: Text = Field(default=None, examples=["Laptop"])


class SyncFolderBody(Body):
    """A folder the device offers: `kind` takes it as a library folder, `volume` as a volume of that name."""

    folder_id: str
    device_id: str
    kind: Text = Field(default=None, examples=["music"])
    volume: Text = None


class SyncShareBody(Body):
    kind: str = Field(examples=["music"], description="music, videos, notes, calibre, pineart, photos, or home for α")
    device_id: str
