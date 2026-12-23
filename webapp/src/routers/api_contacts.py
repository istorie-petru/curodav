"""Contacts over /api/v1 (read:contacts, write:contacts): the phone app's contact list and edits.

Feature document: curodav-notes/documentation/features/contacts.md
"""

from __future__ import annotations


from fastapi import Depends, HTTPException, Request, Response

from .. import api_contract, access_tokens, api_activity, api_contacts
from ..api_auth import require
from ..api_contract import takes
from ..api_models import bodies
from ..api_models import contacts as m
from ..api_write import EditError
from ..deps import get_db

router = api_contract.router("/api/v1/contacts")
_STATUS = {"conflict": 409, "not_found": 404, "invalid": 422, "forbidden": 403}


def _run(run, *args, **kwargs):
    try:
        return run(*args, **kwargs)
    except EditError as exc:
        raise HTTPException(status_code=_STATUS[exc.code], detail={"error": exc.code, "message": str(exc)}) from None


def _log(conn, token, request: Request) -> None:
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, request.method, request.url.path))


@router.get("", response_model=m.Contacts, operation_id="listContacts")
def list_contacts(request: Request, q: str = "", updated_since: str = "", include_archived: bool = False,
                  conn=Depends(get_db), token=Depends(require("read:contacts"))):
    _log(conn, token, request)
    return {"items": api_contacts.list_contacts(conn, q, updated_since, include_archived)}


@router.get("/{uid}", response_model=m.Contact, operation_id="getContact")
def get_contact(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("read:contacts"))):
    _log(conn, token, request)
    return _run(api_contacts.get_contact, conn, uid)


@router.get("/{uid}/photo", operation_id="contactPhoto", **api_contract.binary("image/jpeg"))
def contact_photo(uid: str, conn=Depends(get_db), token=Depends(require("read:contacts"))):
    """Add `?v=` with the contact's `photo_version` so the phone can keep it."""
    data, media_type = _run(api_contacts.photo, conn, uid)
    return Response(data, media_type=media_type, headers={"Cache-Control": "private, max-age=31536000"})


@router.post("", status_code=201, response_model=m.Contact, operation_id="createContact")
def create_contact(request: Request, body: takes(bodies.ContactBody), conn=Depends(get_db),
                   token=Depends(require("write:contacts"))):
    _log(conn, token, request)
    return _run(api_contacts.save_contact, conn, fields=body)


@router.patch("/{uid}", response_model=m.Contact, operation_id="changeContact")
def change_contact(request: Request, uid: str, body: takes(bodies.ContactBody), conn=Depends(get_db),
                   token=Depends(require("write:contacts"))):
    _log(conn, token, request)
    return _run(api_contacts.save_contact, conn, uid=uid, fields=body)


@router.delete("/{uid}", response_model=m.ContactDeleted, operation_id="deleteContact")
def delete_contact(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("write:contacts"))):
    _log(conn, token, request)
    return _run(api_contacts.delete_contact, conn, uid)
