"""Documents: builds, checks, recipes, themes and defaults. canon: 16. Documents (Texign)"""

from __future__ import annotations

from typing import Any, Literal

from .common import Model


class DocumentSpec(Model):
    """What a build makes. One made from notes has `sources` and the choices; one of the designer has `document`, its file, with
    `variant` or `exam` when the answers or every variant are printed. Switches are "1" and "0"."""

    title: str
    doc_class: str
    sources: list[str] = []
    lang: str = ""
    notes: str = ""
    citations: str = ""
    sides: str = ""
    together: str = ""
    bibliography: str = ""
    theme: str = ""
    cover: str = ""
    colophon: str = ""
    endnotes: str = ""
    notenumbers: str = ""
    document: str = ""
    variant: str = ""
    exam: str = ""


class DocumentProblem(Model):
    """`note` is the title of the note it is in, empty for a source or a citation."""

    kind: Literal["source", "empty", "heading", "caption", "link", "map", "citation"]
    note: str
    message: str


class DocumentChecks(Model):
    problems: list[DocumentProblem]
    words: int
    minutes: int
    pages: int


class DocumentJob(Model):
    """`file` is the path in Files once done; `finished_at` is empty until the build ends. `checks` is null for a document of the designer."""

    id: str
    state: Literal["queued", "running", "done", "failed"]
    error: str
    file: str
    source: str
    created_at: str
    finished_at: str
    spec: DocumentSpec
    checks: DocumentChecks | None


class DocumentJobs(Model):
    builds: list[DocumentJob]


class DocumentFront(Model):
    """The user's details that covers, colophons, letters and signatures print; empty where not given."""

    author: str
    organization: str
    department: str
    role: str
    contact: str
    version: str
    status: str
    location: str
    copyright: str
    docid: str
    address: str
    phone: str
    email: str
    logo: str
    signature: str


class DocumentFrontAnswer(Model):
    front: DocumentFront


class DocumentDefaults(Model):
    """What a new document starts from. Switches are "1" and "0"."""

    format: str
    together: str
    doc_class: str
    lang: str
    notes: str
    citations: str
    sides: str
    bibliography: str
    theme: str
    cover: str
    colophon: str
    endnotes: str
    notenumbers: str


class DocumentDefaultsAnswer(Model):
    defaults: DocumentDefaults


class DocumentChoices(Model):
    """The values each choice can have."""

    format: list[str]
    together: list[str]
    doc_class: list[str]
    lang: list[str]
    notes: list[str]
    citations: list[str]
    sides: list[str]
    bibliography: list[str]
    theme: list[str]
    cover: list[str]
    colophon: list[str]
    endnotes: list[str]
    notenumbers: list[str]


class DocumentThemeColors(Model):
    ink: str
    muted: str
    rule: str
    accent: str
    example: str
    remark: str
    warning: str
    source: str


class DocumentTheme(Model):
    key: str
    name: str
    built_in: bool
    colors: DocumentThemeColors


class DocumentThemeSaved(Model):
    name: str
    colors: DocumentThemeColors


class DocumentOptions(Model):
    options: DocumentChoices
    defaults: DocumentDefaults
    themes: list[DocumentTheme]
    front: DocumentFront
    source_forms: list[str]
    text_form: str


class DocumentRecipe(Model):
    """`spec` is the recipe's file as it stands: a DocumentSpec when saved here, perhaps only part of one when written by hand."""

    name: str
    path: str
    spec: dict[str, Any]


class DocumentRecipes(Model):
    recipes: list[DocumentRecipe]


class DocumentDeleted(Model):
    """The name of a theme, or the path of a recipe."""

    deleted: str
