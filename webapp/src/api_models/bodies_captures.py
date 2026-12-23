"""What the calls of /api/v1/captures take. bodies.py says how these are read. canon: 23. Spheres and the ecosystem"""

from typing import Literal

from pydantic import Field

from ..api_contract import Body, Number, NumberOrText, WholeOrText
from .bodies import Flag, Text, Texts, UidsBody


class SignInBody(Body):
    username: str
    password: str
    code: Text = Field(None, description="with two-step on")
    device: Text = None


class CapturesRulesBody(Body):
    match: Literal["all", "any"] | None = None
    date_from: Text = None
    date_to: Text = None
    year: WholeOrText | None = None
    month: WholeOrText | None = None
    season: Text = None
    kind: Text = None
    orientation: Text = None
    gps: Text = None
    place: Text = None
    country: Text = None
    camera: Text = None
    path: Text = None
    favourite: bool | int | str | None = None
    duration_min: NumberOrText | None = None
    duration_max: NumberOrText | None = None


class CapturesPreviewBody(Body):
    rules: CapturesRulesBody


class CapturesAlbumChangeBody(Body):
    name: Text = None
    description: Text = None
    sort: Literal["newest", "oldest"] | None = None
    cover: Text = None
    rules: CapturesRulesBody | None = None


class CapturesNewAlbumBody(CapturesAlbumChangeBody):
    name: str
    kind: Literal["manual", "auto"] | None = None


class CapturesAlbumItemsBody(Body):
    add: Texts = None
    remove: Texts = None


class CapturesPinBody(Body):
    pinned: Flag = None


class CapturesUnshareBody(Body):
    account: WholeOrText


class CapturesShareBody(CapturesUnshareBody):
    role: Literal["viewer", "contributor"] | None = None


class CapturesItemsBody(UidsBody):
    favourite: Flag = None
    archived: Flag = None
    bin: Flag = None
    restore: Flag = None


class CapturesDatesBody(Body):
    uids: Texts = None
    day: Text = None
    time: Text = Field(None, description="each keeps its own when left out")
    shift_minutes: WholeOrText | None = None
    exact: dict[str, str] | None = Field(None, description="{uid: taken_at}, as an answer's `before` gave them")


class CapturesHashesBody(Body):
    hashes: list[str] = Field(description="SHA-256, at most 5000")


class CapturesUploadBody(Body):
    name: str
    size: int
    sha256: str


class CapturesFinishBody(Body):
    replaces: Text = None


class CapturesPersonBody(Body):
    name: Text = None
    hidden: Flag = None


class CapturesMergeBody(Body):
    others: list[str | int]
