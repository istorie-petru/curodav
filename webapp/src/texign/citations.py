"""A document's library citations as Texign `\\cite` commands, and the `.bib` file holding just the sources it cites.

Nothing written in a note reaches the LaTeX unescaped; a source's key is its citation handle, which is limited to safe characters.
"""

from __future__ import annotations

import json
import sqlite3

from .. import biblatex, citation_handles
from ..notebook_latex import escape
from ..notebook_markdown import CITE_KINDS, MODE_OF_KIND


def spec_of(attrs: dict) -> dict | None:
    """What an endnote marker cites, as {mode, ref, secondary, page, comment}; None for a plain note."""
    comment = (attrs.get("data-note-comment") or "").strip()
    try:
        if attrs.get("data-cite"):
            spec = json.loads(attrs["data-cite"])
            return {"mode": spec.get("mode") or "auto", "ref": spec.get("uid") or "", "secondary": spec.get("secondary") or "",
                    "page": str(spec.get("page") or "").strip(), "comment": comment}
        kind = attrs.get("data-footnote-kind") or ""
        if kind not in CITE_KINDS:
            return None
        data = json.loads(attrs.get("data-footnote-data") or "{}")
        if kind == "apud":
            pair = data.get("citations") or {}
            ref, secondary = (pair.get("original") or {}).get("uid", ""), (pair.get("secondary") or {}).get("uid", "")
        else:
            ref, secondary = (data.get("citation") or {}).get("uid", ""), ""
        return {"mode": MODE_OF_KIND.get(kind, "auto"), "ref": ref, "secondary": secondary, "page": str(data.get("page") or "").strip(), "comment": comment}
    except (ValueError, AttributeError):
        return None


class Citer:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.refs: list[str] = []
        self.unknown: list[str] = []

    def _key(self, text: str) -> str:
        ref = citation_handles.resolve_ref(self.conn, text) if text else None
        if ref is None:
            return ""
        handle = citation_handles.ensure(self.conn, ref)
        if handle and ref not in self.refs:
            self.refs.append(ref)
        return handle

    def __call__(self, attrs: dict) -> str | None:
        """The LaTeX for one endnote marker, or None when it should be set as the plain note it holds."""
        spec = spec_of(attrs)
        if spec is None:
            return None
        key = self._key(spec["ref"])
        secondary = self._key(spec["secondary"]) if spec["secondary"] else ""
        if not key or (spec["secondary"] and not secondary):
            self.unknown.append(spec["secondary"] if key else spec["ref"])
            if attrs.get("data-note"):
                return None
            written = "@" + spec["ref"] + (f" in @{spec['secondary']}" if spec["secondary"] else "") + (f", {spec['page']}" if spec["page"] else "")
            return r"\note{" + escape(f"[{written}]{spec['comment']}") + "}"
        mode, page, comment = spec["mode"], escape(spec["page"]), escape(spec["comment"])
        post = f"[{{{page}}}]" if page else ""
        if mode == "apud" and secondary:
            return rf"\note{{\fullcite{{{key}}}, apud \fullcite{post}{{{secondary}}}.{' ' + comment if comment else ''}}}"
        if mode == "cf.":
            cite = rf"\cite[Cf.][{{{page}}}]{{{key}}}"
        elif mode == "passim":
            cite = rf"\cite[{{{page + ', ' if page else ''}passim}}]{{{key}}}"
        else:
            cite = rf"\cite{post}{{{key}}}"
        if mode == "full":
            return rf"\note{{\full{cite[1:]}.{' ' + comment if comment else ''}}}"
        if comment:  # joins the postnote, so the endnote stays one citation in the chosen style
            pages = rf"\pnfmt{{{page}}}\adddot\ " if page else ""
            return rf"\cite[{{{pages}{comment}}}]{{{key}}}"
        return cite

    def in_text(self, spec: dict) -> str | None:
        """A citation written in the running text, set as an endnote like any other; None when a source is unknown."""
        refs = [spec["uid"], spec["secondary"]] if spec["secondary"] else [spec["uid"]]
        if any(citation_handles.resolve_ref(self.conn, r) is None for r in refs):
            return None
        return self({"data-cite": json.dumps(spec)})

    def bib(self) -> str:
        return biblatex.bib(self.conn, self.refs) if self.refs else ""
