"""Settings > General > Language: the interface language and each output's own language."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form
from fastapi.responses import RedirectResponse

from .. import db, i18n
from ..deps import get_db
from ..texign import settings as texign_settings

router = APIRouter()


def language_rows(conn) -> list[dict]:
    """The Language card's rows: the interface, then one per output ("same" = same as interface)."""
    rows = [{"feature": "interface", "label": i18n.N_("Interface"), "hint": i18n.N_("Menus, pages, messages, dates and numbers"),
             "items": [{"uid": k, "name": v} for k, v in i18n.LANGS.items()], "selected": i18n.interface_language(conn)}]
    hints = {"documents": i18n.N_("Headings, captions and dates that Texign writes into a PDF; a document can still choose its own"),
             "atlas": i18n.N_("Place names, legends and titles on maps"),
             "citations": i18n.N_("Words like edited by, translated by, page and accessed in footnotes and bibliographies"),
             "exports": i18n.N_("Course packs, worksheets, year in review and other PDFs and printouts")}
    own = db.get_app_meta(conn, i18n.REGION_KEY) or ""
    rows.append({"feature": "region", "label": i18n.N_("Region format"), "hint": i18n.N_("Dates, month and day names, decimal comma or point"),
                 "items": [{"uid": "same", "name": i18n.gettext("Same as interface")}] + [{"uid": k, "name": v} for k, v in i18n.LANGS.items()],
                 "selected": own if own in i18n.LANGS else "same"})
    for feature, label in i18n.FEATURES.items():
        own = db.get_app_meta(conn, f"language_{feature}")
        if feature == "documents" and own is None:  # never set here: what Texign's own settings make new documents in
            own = texign_settings.get(conn)["lang"]
        rows.append({"feature": feature, "label": label, "hint": hints[feature],
                     "items": [{"uid": "same", "name": i18n.gettext("Same as interface")}] + [{"uid": k, "name": v} for k, v in i18n.LANGS.items()],
                     "selected": own if own in i18n.LANGS else "same"})
    return rows


@router.post("/settings/language/{feature}")
def set_language(feature: str, language: str = Form(""), conn=Depends(get_db)):
    """Stores one language choice; an unknown feature or language changes nothing."""
    if feature == "interface":
        if language in i18n.LANGS:
            db.set_app_meta(conn, i18n.INTERFACE_KEY, language)
    elif feature == "region":
        db.set_app_meta(conn, i18n.REGION_KEY, language if language in i18n.LANGS else "")
    elif feature in i18n.FEATURES:
        db.set_app_meta(conn, f"language_{feature}", language if language in i18n.LANGS else "")
        if feature == "documents":
            texign_settings.follow_language_card(conn)
    return RedirectResponse(url="/settings/general", status_code=303)
