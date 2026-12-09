"""Marks plain English text in the page templates for translation: `Save` becomes `{{ _("Save") }}`.

    python scripts/i18n_mark.py               # every template; safe to run again, marked text is left alone
    python scripts/i18n_mark.py a.html b.html # only these

What it marks: text between tags, the title/aria-label/placeholder/alt attributes (and a few data- ones), `{% set
ms_label = '...' %}`-style labels and `'name': '...'` / `'label': '...'` literals. What it leaves for a person:
sentences with `{{ }}` inside them (they need `_("... %(n)s ...", n=...)`), text with HTML entities in the middle,
and anything inside <script>, <style>, <pre>, <code> and <textarea>. Macros translate their label arguments
themselves (`|tr`), so `page_header_narrow("Notes")` needs nothing.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

TOKEN = re.compile(r"\{#.*?#\}|\{%.*?%\}|\{\{.*?\}\}|<script\b.*?</script>|<style\b.*?</style>|<!--.*?-->|<(?:pre|code|textarea)\b.*?</(?:pre|code|textarea)>|<[^>]*>", re.S)
ATTR = re.compile(r'(\s(?:title|aria-label|placeholder|alt|data-confirm-label|data-confirm-sheet|data-ms-empty|data-delete-undo|data-vi-empty|data-label|data-label-show|data-label-hide))="([^"{}]*[A-Za-z][^"{}]*)"')
LETTER = re.compile(r"[A-Za-z]{2,}")
skipped = []

def lit(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'

def wrap_text(seg):
    core = seg.strip()
    if not core or not LETTER.search(core):
        return seg
    if "&" in core and re.search(r"&\w+;|&#", core):
        # entities: keep them outside when they are at the edges
        m = re.fullmatch(r"((?:&[#\w]+;\s*)*)(.*?)((?:\s*&[#\w]+;)*)", core, re.S)
        if m and not re.search(r"&[#\w]+;", m.group(2)) and LETTER.search(m.group(2)):
            inner = re.sub(r"\s+", " ", m.group(2))
            new = m.group(1) + "{{ _(" + lit(inner) + ") }}" + m.group(3)
            return seg[: len(seg) - len(seg.lstrip())] + new + seg[len(seg.rstrip()):]
        skipped.append(core); return seg
    if re.search(r"[{}=;]|\b(var|const|function)\b", core):
        skipped.append(core); return seg
    inner = re.sub(r"\s+", " ", core)
    lead = seg[: len(seg) - len(seg.lstrip())]
    trail = seg[len(seg.rstrip()):]
    return lead + "{{ _(" + lit(inner) + ") }}" + trail

ATTR_JINJA = re.compile(r'(\s(?:title|aria-label|placeholder|alt|data-confirm-label|data-confirm-sheet|data-ms-empty|data-delete-undo|data-vi-empty|data-label|data-label-show|data-label-hide))="((?:[^"{]|\{\{.*?\}\})*)"')


def wrap_attr_sentence(m):
    value = m.group(2)
    if "{{" not in value:
        return m.group(0)
    done = sentence(value)
    return m.group(1) + '="' + done + '"' if done else m.group(0)


def wrap_tag(tag):
    if tag.startswith("</") or tag.startswith("<!"):
        return tag
    tag = ATTR_JINJA.sub(wrap_attr_sentence, tag)
    tag = re.sub(r"\{\{.*?\}\}", lambda m: wrap_choice(m.group(0)), tag)
    return ATTR.sub(lambda m: m.group(1) + '="{{ _(' + lit(m.group(2)) + ') }}"', tag)

SET_LIT = re.compile(r"(\{%-?\s*set\s+(?:ms_label|fd_label|st_label|ms_empty|link_label|ms_placeholder|footer_back_label)\s*=\s*)(['\"])([^'\"]*[A-Za-z][^'\"]*)\2")
NAME_LIT = re.compile(r"(['\"](?:name|label|title|aria-label|placeholder|hint|empty)['\"]\s*:\s*)(['\"])([A-Z][^'\"]*)\2")

# {{ 'Signed in' if x else 'This computer' }} and {{ names.get(key, 'New task') }}: English literals chosen in an expression.
CHOICE = re.compile(r"\{\{-? *((?:'[A-Z][^']*'|\"[A-Z][^\"]*\") if [^{}|~]+? else [^{}|~]+?|\{[^{}]*'[A-Z][^']*'[^{}]*\}\.get\([^{}|~]+?\)) *-?\}\}")


def wrap_choice(tok):
    m = CHOICE.fullmatch(tok)
    return "{{ (" + m.group(1) + ")|tr }}" if m else tok


DICT_CONCAT = re.compile(r"(['\"](?:aria-label|title|placeholder|label)['\"]\s*:\s*)'([A-Z][^'~]*?) ' ~ ([\w.]+(?:\|\w+)*)(?=\s*[,}])")


def wrap_jinja(tok):
    tok = DICT_CONCAT.sub(lambda m: m.group(1) + "_(" + lit(m.group(2) + " %(a)s") + ", a=(" + m.group(3) + "))", tok)
    if tok.startswith("{{"):
        tok = wrap_choice(tok)
        return NAME_LIT.sub(lambda m: m.group(1) + "_(" + m.group(2) + m.group(3) + m.group(2) + ")", tok)
    if not tok.startswith("{%"):
        return tok
    tok = SET_LIT.sub(lambda m: m.group(1) + "_(" + m.group(2) + m.group(3) + m.group(2) + ")", tok)
    return NAME_LIT.sub(lambda m: m.group(1) + "_(" + m.group(2) + m.group(3) + m.group(2) + ")", tok)

JINJA = re.compile(r"\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}", re.S)
MARKED = re.compile(r'\{\{ _\("((?:[^"\\]|\\.)*)"\) \}\}')


EDGE_CALL = re.compile(r"^(\s*\{\{-? *(?:icon|avatar|tag_pill|label_pill)\(.*?\) *-?\}\}\s*)+|(\s*\{\{-? *(?:icon|avatar|tag_pill|label_pill)\(.*?\) *-?\}\}\s*)+$", re.S)


def sentence(region):
    """Icons at either end stay outside the sentence."""
    head = re.match(r"(\s*\{\{-? *(?:icon|avatar|tag_pill|label_pill)\([^{}]*?\) *-?\}\}\s*)+", region)
    start = head.end() if head else 0
    tail = re.search(r"(\s*\{\{-? *(?:icon|avatar|tag_pill|label_pill)\([^{}]*?\) *-?\}\}\s*)+$", region[start:])
    end = start + tail.start() if tail else len(region)
    if start or end < len(region):
        middle = region[start:end]
        if "{{" not in middle:
            done = wrap_text(middle)
        else:
            done = _sentence(middle)
            if done is None:
                return None
        return region[:start] + done + region[end:]
    return _sentence(region)


def _sentence(region):
    """`Used in {{ n }} items` -> `{{ _("Used in %(a)s items", a=(n)) }}`: a sentence keeps its words together, so a
    translation can move the number. Only for text with output expressions and no `{% %}` in it."""
    if "{%" in region or "{#" in region or "{{" not in region:
        return None
    parts, names, text, pos = [], [], [], 0
    for m in JINJA.finditer(region):
        text.append(region[pos:m.start()].replace("%", "%%"))
        tok = m.group(0)
        marked = MARKED.fullmatch(tok)
        if marked:
            text.append(re.sub(r"\\(.)", r"\1", marked.group(1)).replace("%", "%%"))
        elif re.fullmatch(r"\{\{-? *_\(.*", tok, re.S):
            return None  # already a sentence
        else:
            name = "abcdefgh"[len(names)] if len(names) < 8 else None
            if name is None:
                return None
            expr = tok.strip("{}- ").strip()
            # a label from code is English: translate it before it goes into the sentence
            expr = re.sub(r"^((?:\w+\.)*\w*(?:label|noun|unit))(?=\||$)", r"\1|tr", expr)
            names.append((name, expr))
            text.append("%(" + name + ")s")
        pos = m.end()
    text.append(region[pos:].replace("%", "%%"))
    joined = "".join(text)
    words = re.sub(r"%\(\w\)s|%%", "", joined)
    if not names or not LETTER.search(words) or re.search(r"[{}=;<>]", words):
        return None
    core = re.sub(r"\s+", " ", joined.strip())
    if re.fullmatch(r"(%\(\w\)s\s*)+", core):
        return None
    lead = region[: len(region) - len(region.lstrip())]
    trail = region[len(region.rstrip()):]
    args = ", ".join(f"{n}=({e})" for n, e in names)
    return lead + "{{ _(" + lit(core) + ", " + args + ") }}" + trail


HTML = re.compile(r"\{#.*?#\}|<script\b.*?</script>|<style\b.*?</style>|<!--.*?-->|<(?:pre|code|textarea)\b.*?</(?:pre|code|textarea)>|<(?:[^>{]|\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\})*>", re.S)


def mark(src):
    """Text between tags as whole sentences where it can, else piece by piece."""
    out, pos = [], 0
    for m in HTML.finditer(src):
        out.append(mark_region(src[pos:m.start()]))
        tok = m.group(0)
        if not tok.startswith(("<script", "<style", "<pre", "<code", "<textarea", "<!--", "{#")):
            tok = wrap_tag(tok)
        out.append(tok)
        pos = m.end()
    out.append(mark_region(src[pos:]))
    return "".join(out)


def mark_region(src):
    whole = sentence(src)
    if whole is not None:
        return whole
    out, pos = [], 0
    for m in TOKEN.finditer(src):
        out.append(wrap_text(src[pos:m.start()]))
        tok = m.group(0)
        if tok.startswith("<") and not tok.startswith(("<script", "<style", "<pre", "<code", "<textarea", "<!--")):
            tok = wrap_tag(tok)
        elif tok.startswith(("{%", "{{")):
            tok = wrap_jinja(tok)
        out.append(tok)
        pos = m.end()
    out.append(wrap_text(src[pos:]))
    return "".join(out)

WRAPPED = re.compile(r'\{\{ _\("([^"\\]*)"\) \}\}')


def unwrap_code(src):
    """Class names and query-string pieces that sit between Jinja tags are not words: leave them bare."""
    def plain(m):
        t = m.group(1)
        if (re.fullmatch(r"[a-z0-9_=-]+(?: [a-z0-9_=-]+)*", t) and re.search(r"[-_=]", t)) or t.endswith("="):
            return t
        return m.group(0)
    src = WRAPPED.sub(plain, src)
    return re.sub(r'(\{% block (?!title)\w+ %\})\{\{ _\("([^"\\]*)"\) \}\}(\{% endblock %\})', lambda m: m.group(1) + m.group(2) + m.group(3), src)


def free_underscore(src):
    """`_` is the translation function, so a throwaway `{% set _ = list.append(...) %}` must use another name."""
    src = re.sub(r"(\{%-?\s*set) _ = ", r"\1 _void = ", src)
    src = re.sub(r"for _ in ", "for _void in ", src)
    src = re.sub(r"for ([a-z_]+), _ in ", r"for \1, _void in ", src)
    return re.sub(r"for _, ([a-z_]+) in ", r"for _void, \1 in ", src)


# Macros whose label arguments come in as English literals: they translate them with |tr where they are defined.
MACROS = {
    "_view_rows.html": [("vi_row", ["label"]), ("vf_group", ["title"]), ("vf_row", ["label"]), ("vi_link", ["title"])],
    "_page_header_narrow.html": [("page_header_narrow", ["title"])],
    "_header_bar.html": [("header_bar", ["label"])],
    "_modal.html": [("modal", ["title", "save_label", "edit_label", "save_alt_label"]), ("split_side", ["title"])],
    "_empty_state.html": [("empty_state", ["title", "text"])],
    "_detail_section.html": [("detail_section", ["title", "summary"])],
    "_settings_rows.html": [("item_row", ["label", "hint"]), ("menu_row", ["label", "hint"])],
    "_teaching_rows.html": [("uline", ["label"])],
    "finance_transactions.html": [("sum_row", ["title"])],
}


TEXT_PARAM = re.compile(r"^(label|hint|title|placeholder|empty|text|caption|subtitle|heading|summary|noun|help|aria|aria_label|\w+_label|\w+_hint|\w+_title|\w+_placeholder|label_\w+|\w+_text)$")


def macro_text_params(src):
    """Every macro's parameters that carry text (label, hint, title, placeholder ...)."""
    found = []
    for m in re.finditer(r"\{%-? macro (\w+)\((.*?)\) -?%\}", src, re.S):
        params = [p.split("=")[0].strip() for p in re.split(r",(?![^()\[\]{}]*[)\]}])", m.group(2)) if p.strip()]
        texts = [p for p in params if TEXT_PARAM.match(p)]
        if texts:
            found.append((m.group(1), texts))
    return found


def translate_macro_args(name, src):
    for macro, args in MACROS.get(name, []) + macro_text_params(src):
        m = re.search(r"\{%-? macro " + macro + r"\(.*?\) -?%\}", src, re.S)
        if not m:
            continue
        ins = "".join("{%% set %s = %s|tr %%}" % (a, a) for a in args)
        if "{%% set %s = %s|tr %%}" % (args[0], args[0]) not in src[m.end(): m.end() + 400]:
            src = src[: m.end()] + ins + src[m.end():]
    return src


# Labels that code hands to a template (menus, views, header buttons, the sidebar's apps) are English text from code.
LABEL_EXPR = re.compile(r"\{\{ ((?:[\w]+\.)+(?:label|hint|desc|caption|tooltip|summary_text)|label|app\.name|a\.title) \}\}")
# On settings pages and in the app's frame, names and titles are features and apps, not the user's own data.
NAME_EXPR = re.compile(r"\{\{ ((?:[\w]+\.)+(?:name|title|description)) \}\}")
NAME_PAGES = re.compile(r"^(settings|_settings|base|_header|_look|_mobile|_quick|_page_header)")


def translate_labels(src, name=""):
    src = LABEL_EXPR.sub(lambda m: "{{ " + m.group(1) + "|tr }}", src)
    if NAME_PAGES.match(name):
        src = NAME_EXPR.sub(lambda m: "{{ " + m.group(1) + "|tr }}", src)
    return src


def process(path: Path) -> bool:
    src = path.read_text()
    src = src.replace('<html lang="en"', '<html lang="{{ language() }}"')
    new = translate_labels(translate_macro_args(path.name, unwrap_code(mark(free_underscore(src)))), path.name)
    if new != src:
        path.write_text(new)
        return True
    return False


if __name__ == "__main__":
    templates = Path(__file__).resolve().parent.parent / "src" / "templates"
    paths = [Path(p) for p in sys.argv[1:]] or sorted(templates.glob("*.html"))
    changed = sum(process(p) for p in paths)
    print(f"{changed} templates changed")
    for s in sorted(set(skipped)):
        print("left for a person:", s[:100].replace("\n", " "), file=sys.stderr)
