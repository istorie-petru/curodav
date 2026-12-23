"""The note_guide text for the AI connector: every feature of Curodav Markdown a note can hold, so the AI writes notes as the
editor does (callouts, coloured quotes, timelines, citations of every kind, wikilinks, mentions...). Each form here is read by
notebook_markdown and written back the same; tests/test_mcp_secretary_and_more.py checks them.
"""

from __future__ import annotations

GUIDE = """Curodav notes are Markdown with a few additions. Everything below survives saving and reads back the same.

BLOCKS
- Headings: # to ##### (5 levels). edit_note finds sections by heading text.
- Paragraphs, separated by a blank line. A line break inside one: a backslash at the end of the line.
- Lists: - item, 1. item, nested by indenting; checklists: - [ ] open, - [x] done.
- Quote: > text, with an optional last line > -- Who said it. A coloured quote starts with > [!quote|red] on its own line
  (red, orange, yellow, green, teal, purple, pink, gray; plain > is blue).
- Callouts: > [!note] Optional title, then > lines of text. Kinds: note, tip, warning, danger, important.
- Code: ``` with a language name.
- Rules: *** (stars), --- (line), ___ (dots).
- Tables: GitHub tables (| a | b |, then |---|---|, :---: to centre); an optional line {widths=30,70} right under sets column widths.
- Timeline: ::: timeline (add 'dates' to show the dates, and a colour), one '- 1848: Title' line per event with an indented
  description line under it, closed by :::.
- Pictures: ![alt](address "caption"), {50%} after it for its width; ::: figure 50% numbered ... ::: holds several pictures in a row
  with a caption and a '-- credit' line. Only pictures already on the server or on the web can be shown; none can be uploaded here,
  and pictures cannot be removed through edit_note.

INLINE
- **bold**, *italic*, ~~strike~~, `code`, ~sub~, ^sup^, [a link](https://...).
- ==highlighted== (yellow); [words]{.red} colours words (red, orange, green, teal, blue, purple, pink, gray); [words]{.underline}.
- [[Note title]] links a note, [[Note title#Heading]] a heading in it, [[Note title|shown words]] with other words. A note that does
  not exist yet is linked by its title and the link works once it does. [[Entry name]] links a notebook entry (list_entries).
- @[Full name] mentions a contact (list_contacts), $[Task title] a task, $[Event title, 2026-12-31] an event on that day.

ENDNOTES AND CITATIONS
Endnotes are footnotes: [^1] in the text, and a definition line [^1]: ... with the endnote's words, after the text. Number them from 1
in each piece of Markdown you send: they are renumbered in the note. A [^n] with no definition in your Markdown points at the note's own
endnote n.
To cite, write the definition as a citation, never type the reference by hand:
- [^1]: [@handle, 45]            the source with a page (or a range: 45-47, or 'chap. 3')
- [^1]: [@handle]                the whole work
- [^1]: [full @handle, 45]       the full reference even when it was cited before
- [^1]: [cf. @handle, 45]        Cf. ...
- [^1]: [idem @handle, 45]       Idem, for another work by the same author
- [^1]: [passim @handle]         passim
- [^1]: [apud @original in @secondary, 45]   a work quoted through another
- [^1]: [@handle, 45] Words after the bracket are kept as a comment after the reference.
handle is a source's handle from list_sources or get_source (such as hobsbawm1994); a source's ref or a Plack item's uid works too and
is shown by the item's handle (citing a Plack book makes its source). The note is set in the user's citation style (Chicago or
Academia Română): a source cited again right after becomes Ibid., later op. cit., by itself; every cited source joins the note's
bibliography. To cite a work that is not in Sources yet, add it first with save_source.

AROUND THE BODY
- Title: create_note's title, rename_note later. Tag: one tag (set_note_tag; list_organisation lists them). Properties: front matter
  fields of the note's type (set_note_properties). note_type such as person. Templates: create_note with template_uid.
- Entries (terms, people, places) are their own things: save_entry, and [[Entry name]] in a note links one.
- Every change keeps a version first (list_note_versions, restore_note_version). Notes cannot be deleted.
"""


def guide() -> dict:
    return {"guide": GUIDE}
