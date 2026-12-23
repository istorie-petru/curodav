"""Small answers many routes share."""

from __future__ import annotations

from ..api_contract import Model, Nothing, Number, Ok

__all__ = ["Model", "NoteMade", "Nothing", "Number", "Ok", "Uid", "Written"]


class Uid(Model):
    uid: str


class NoteMade(Model):
    uid: str
    url: str


class Written(Model):
    written: int
