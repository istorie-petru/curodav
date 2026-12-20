"""Documents v2 (István 2026-12-17 21:16): the pieces of the page model kept apart from designer.py. Each theme's Paper and Screen
faces, the blocks Add a part offers (ready-made sets of parts), the page as the preview draws it, true to its paper, and Fit on
one page, which fits each page's parts to it in print as in the preview.
"""

from __future__ import annotations

import io

from .. import i18n

# Two faces of every theme (István 2026-12-17 21:16: themes should differ radically from print to digital). Made for Print: white
# paper, the theme's colours (and the user's colour theme), rules instead of fills. Made for Screen: the theme's own coloured page,
# light or dark, for a PDF read on a screen or shown on a projector. A face lists the colours it sets; None keeps the colour theme.
FACES = {
    "texign": {"print": None, "screen": {"paper": "#1E2127", "ink": "#ECEFF1", "muted": "#A6AFB8", "rule": "#3A414A", "accent": "#E58F9A", "example": "#E58F9A",
                                         "remark": "#A6AFB8", "warning": "#E6B866", "source": "#E58F9A", "write": "#6B747D"}},
    # Academic's Screen page is a cool grey, never beige (István 2026-12-20: "I don't want beige books at all")
    "academic": {"print": None, "screen": {"paper": "#F1F3F6", "ink": "#1D2330", "muted": "#5B6576", "rule": "#D3D9E1", "accent": "#7B2E2E", "example": "#7B2E2E",
                                           "remark": "#5B6576", "warning": "#8A5A12", "source": "#7B2E2E", "write": "#98A2B0"}},
    "classroom": {"print": None, "screen": {"paper": "#203A2F", "ink": "#F2F0E6", "muted": "#B8C5BC", "rule": "#3D5A4C", "accent": "#F2C94C", "example": "#F2C94C",
                                            "remark": "#B8C5BC", "warning": "#F29E4C", "source": "#9AD1B5", "write": "#7E9488"}},
    "ceremony": {"print": {"ink": "#22201C", "muted": "#6A6256", "rule": "#CDBF9C", "accent": "#8A6D1F", "example": "#8A6D1F", "remark": "#6A6256",
                           "warning": "#8A5A12", "source": "#8A6D1F"},
                 "screen": {"paper": "#2A0F19", "ink": "#F6ECDA", "muted": "#CDB9A0", "rule": "#5A2E3D", "accent": "#E4C36C", "example": "#E4C36C",
                            "remark": "#CDB9A0", "warning": "#E4C36C", "source": "#E4C36C", "write": "#8C6E5A"}},
    "bold": {"print": {"ink": "#111111", "muted": "#4A4A4A", "rule": "#BDBDBD", "accent": "#D7263D", "example": "#D7263D", "remark": "#4A4A4A",
                       "warning": "#B35C00", "source": "#D7263D"},
             "screen": {"paper": "#111111", "ink": "#FAFAFA", "muted": "#BDBDBD", "rule": "#333333", "accent": "#FFD23F", "example": "#FFD23F",
                        "remark": "#BDBDBD", "warning": "#FF8A3D", "source": "#FFD23F", "write": "#777777"}},
}

# Blocks (István 2026-12-17 21:16): ready-made sets of parts. Add a block simply adds its parts, which are then parts like any other;
# nothing remembers that they came as a block. Columns are what place things side by side: logos, signatures, a picture and its text.
def _cols(widths: str, cols: list, align: str = "top", cells: list | None = None) -> tuple:
    return ("columns", {"mode": "side", "widths": widths, "align": align, "cell_align": cells or ["left"] * len(cols), "cols": cols})


_SIGN_ROW = _cols("1:1", [[("placedate", {})], [("signature", {})]], "bottom", ["left", "right"])
BLOCKS = {  # key: (name, icon, what it is, its parts)
    "placesign": (i18n.N_("Place, date and signature"), "signature", i18n.N_("Place and date on the left, your signature on the right"), [_SIGN_ROW]),
    "placesign_blank": (i18n.N_("Date to write and signature"), "pen-line", i18n.N_("A line for the date on the left, a signature on the right"),
                        [_cols("1:1", [[("placedate", {"date_mode": "blank"})], [("signature", {})]], "bottom", ["left", "right"])]),
    "signatures2": (i18n.N_("Two signatures"), "users", i18n.N_("Two people side by side, each with a line to sign on"),
                    [_cols("1:1", [[("signature", {"who": "other", "role": i18n.N_("Headteacher")})], [("signature", {})]], "bottom", ["center", "center"])]),
    "logos3": (i18n.N_("Three logos"), "badge", i18n.N_("Logos on the left, in the middle and on the right"),
               [_cols("1:1:1", [[("logo", {"size": "small"})], [("logo", {"size": "small"})], [("logo", {"size": "small"})]], "middle", ["left", "center", "right"])]),
    "letterhead": (i18n.N_("Letterhead"), "panel-top", i18n.N_("Your logo beside who the letter is from"),
                   [_cols("1:3", [[("logo", {"size": "small"})], [("addresses", {})]], "middle")]),
    "pictext": (i18n.N_("Picture and text"), "image", i18n.N_("A picture with its text beside it"), [_cols("1:1", [[("picture", {})], [("text", {})]], "middle")]),
    "twotext": (i18n.N_("Text in two columns"), "columns-2", i18n.N_("Two texts side by side"), [_cols("1:1", [[("text", {})], [("text", {})]])]),
    "diploma": (i18n.N_("Diploma"), "award", i18n.N_("Three logos, a big title, its text, two signatures, then the place and date"),
                [_cols("1:1:1", [[("logo", {"size": "small"})], [("logo", {"size": "small"})], [("logo", {"size": "small"})]], "middle", ["left", "center", "right"]),
                 ("bigtext", {"align": "center", "size": "giant", "text": i18n.N_("Diploma")}), ("text", {"align": "center"}),
                 _cols("1:1", [[("signature", {"who": "other", "role": i18n.N_("Headteacher")})], [("signature", {})]], "bottom", ["center", "center"]),
                 ("placedate", {"align": "center"})]),
    "slide": (i18n.N_("A slide"), "presentation", i18n.N_("A heading in big letters and its text, on a page of its own"),
              [("section", {"frame": "none", "numbering": "none", "children": [("bigtext", {"size": "large"}), ("text", {})]})]),
}


def recipe_types(recipe) -> set:
    out = set()
    for kind_, extra in recipe:
        out.add(kind_)
        out |= recipe_types(extra.get("children") or [])
        for col in extra.get("cols") or []:
            out |= recipe_types(col)
    return out



PAPER_MM = {"a4": (210, 297), "a5": (148, 210), "letter": (215.9, 279.4), "slides": (254, 142.875)}
MARGIN_MM = {"normal": (22, 26, 27), "narrow": (16, 20, 16), "wide": (30, 32, 38)}  # top, bottom, sides, as texign-layout and MARGINS set them
PX_PER_MM = 560 / 210  # the preview's A4 is 560 px wide at 100 %


def page_box(look: dict, doc_class: str = "article") -> dict:
    """The page as the preview draws it, true to the paper (István 2026-12-17: a diploma is an A4 landscape, not a sheet that
    grows): its width and height and its margins in the preview's pixels at 100 %."""
    w, h = PAPER_MM[look["paper"]]
    if look["orientation"] == "landscape" and look["paper"] != "slides":
        w, h = h, w
    top, bottom, side = MARGIN_MM[look["margins"]]
    if doc_class == "book" and look["margins"] == "normal":
        top, bottom, side = 24, 28, (w - 118) / 2
    return {k: round(v * PX_PER_MM, 1) for k, v in (("w", w), ("h", h), ("top", top), ("bottom", bottom), ("side", side))}


def fit_pages(modules: list[dict]) -> list[list[dict]]:
    """The top-level parts page by page, for Fit on one page: a page break, or a section that starts a new page (a slide), begins the next."""
    pages: list[list[dict]] = [[]]
    for m in modules:
        if m["type"] == "pagebreak" or (m["type"] == "section" and m.get("newpage")):
            if pages[-1]:
                pages.append([])
            if m["type"] == "pagebreak":
                continue
            m = {**m, "newpage": False}
        pages[-1].append(m)
    return [p for p in pages if p] or [[]]


FIT_LATEX = [  # Fit on one page: the macro that fits a page's parts to it
    r"\usepackage{tikz}", r"\makeatletter", r"\newsavebox\texign@fitbox\newlength\texign@fitw\newlength\texign@fith",
    # the parts are set several times to measure them: every counter goes back to where it was before each time
    r"\def\texign@fitsave{\begingroup\def\@elt##1{\expandafter\xdef\csname texign@fit@##1\endcsname{\the\value{##1}}}\cl@@ckpt\endgroup}",
    r"\def\texign@fitload{\begingroup\def\@elt##1{\setcounter{##1}{\csname texign@fit@##1\endcsname}}\cl@@ckpt\endgroup}",
    r"\def\texign@fitmeasure{\setlength\texign@fith{\ht\texign@fitbox}\addtolength\texign@fith{\dp\texign@fitbox}\addtolength\texign@fith{0.01pt}}",
    # the parts set at the width the scale s gives them (\linewidth/s), measured; counters back as they were
    r"\newcommand\texign@fitat[2]{\pgfmathsetlength\texign@fitw{\linewidth/#1}"
    r"\sbox\texign@fitbox{\begin{minipage}[t]{\texign@fitw}\texignboxed #2\end{minipage}}\texign@fitload\texign@fitmeasure}",
    r"\def\texign@fitroom{(\textheight-4\baselineskip)}",
    # one halving: is the middle scale still on the page? (narrower set text grows taller, so the best scale is searched for)
    (r"\newcommand\texign@fithalve[1]{\pgfmathsetmacro\texign@fitmid{(\texign@fitlo+\texign@fithi)/2}\texign@fitat{\texign@fitmid}{#1}"
     r"\pgfmathtruncatemacro\texign@fitok{(\texign@fitmid*\texign@fith<=\texign@fitroom)?1:0}"
     r"\ifnum\texign@fitok=1 \let\texign@fitlo\texign@fitmid\else\let\texign@fithi\texign@fitmid\fi}"),
    # Fit on one page: the largest scale (0.35 to 2.5) at which the parts, set to the matching width, fill the page
    (r"\newcommand\texignfit[1]{\par\texign@fitsave\texign@fitat{1}{#1}"
     r"\pgfmathsetmacro\texign@fithi{min(2.5,max(0.35,\texign@fitroom/\texign@fith))}\texign@fitat{\texign@fithi}{#1}"
     r"\pgfmathsetmacro\texign@fitlo{min(\texign@fithi,\texign@fitroom/\texign@fith)}"
     r"\texign@fithalve{#1}\texign@fithalve{#1}\texign@fithalve{#1}\texign@fithalve{#1}\texign@fithalve{#1}"
     r"\texign@fitat{\texign@fitlo}{#1}"
     r"\vspace*{\fill}\noindent\makebox[\linewidth]{\scalebox{\texign@fitlo}{\usebox\texign@fitbox}}\par\vspace*{\fill}}"),
    r"\makeatother"]


def face_latex(style: dict, faced: dict, look: dict, screen: bool) -> list[str]:
    """What the theme's face adds beyond colours: the coloured page of a Screen face, Ceremony's double frame round every page,
    Bold's large heavy headings, a Screen face's tinted blocks and live links, and the macro that fits a page's parts to it."""
    out = [r"\tcbset{coltext=ink}"]  # boxes write in the page's ink, not tcolorbox's black (a Screen face's page is dark)
    out.append(r"\providecommand\texignbigfont{" + (r"\rmfamily\color{accent}" if style.get("frame") else r"\sffamily") + "}")  # Big text's face
    if faced.get("paper", "#ffffff").lower() != "#ffffff":
        out.append(r"\pagecolor{paper}")
    if look.get("fit") and not any(look.get("header", []) + look.get("footer", [])):
        out += [r"\pagestyle{empty}", r"\AddToHook{cmd/maketitle/after}{\thispagestyle{empty}}"]  # a fitted page (a diploma, a slide) has no running head or number unless asked for
    if style.get("frame"):
        out += [r"\usepackage{tikz}", (r"\AddToHook{shipout/background}{\put(0,0){\begin{tikzpicture}[overlay]"
                                         r"\draw[accent,line width=1.4pt] (9mm,-9mm) rectangle (\paperwidth-9mm,-\paperheight+9mm);"
                                         r"\draw[accent,line width=0.4pt] (11.5mm,-11.5mm) rectangle (\paperwidth-11.5mm,-\paperheight+11.5mm);\end{tikzpicture}}}")]
    if style.get("heavy"):
        out += [r"\addtokomafont{disposition}{\bfseries}", r"\addtokomafont{section}{\LARGE}", r"\addtokomafont{subsection}{\Large}"]
    if screen:  # read on a screen (István 2026-12-20, "colour, links, more coloured-background spacing"):
        # tinted, roomier blocks; numbers and links in the accent; every link and the contents clickable; the outline opens
        out += [r"\tcbset{texign/box/.style={enhanced,breakable,frame hidden,boxrule=0pt,arc=4pt,colback=accent!12!paper,"
                r"left=12pt,right=12pt,top=8pt,bottom=8pt,before skip=1.4\texigngap,after skip=1.4\texigngap,"
                r"fontupper=\small,parbox=false,coltext=ink}}",
                r"\tcbset{texign/callout bar/.style={frame hidden,arc=4pt,colback=accent!12!paper,left=12pt,right=12pt,top=8pt,bottom=8pt},"
                r"texign/callout box/.style={frame hidden,arc=4pt,colback=accent!12!paper,left=12pt,right=12pt,top=8pt,bottom=8pt}}",
                r"\texignnumbers{accent}",
                r"\AtBeginDocument{\hypersetup{linktoc=all,urlcolor=accent,citecolor=accent,bookmarksopen=true,pdfpagemode=UseOutlines}}"]
    if look.get("fit"):
        out += FIT_LATEX
    return list(dict.fromkeys(out))


def photo_look(data: bytes) -> tuple[bytes | None, dict]:
    """How the Photo cover sets its type over a picture (István 2026-12-20: "adapt depending on a lighter or darker photo, and
    auto adjust levels depending on the contrast"). The picture is looked at as the cover crops it (A4, centred): from the
    brightness behind the title (the top 45%) and the foot (the last 20%) it picks white type on a dark fade or dark type on a
    light fade, and makes each fade just strong enough for the type to read, stronger where the picture is busy. A flat, grey
    picture gets its levels stretched first. Gives the picture to print (None: as it is) and the look: tone, top and foot fades."""
    from PIL import Image, ImageFilter, ImageOps

    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception:  # noqa: BLE001 -- an unreadable picture keeps the plain look
        return None, {"tone": "light", "top": 0.55, "foot": 0.5, "levels": False}
    img = ImageOps.exif_transpose(img).convert("RGB")
    grey = ImageOps.fit(img.convert("L"), (180, 255))  # as the cover crops it
    lo, hi = (x / 255 for x in grey.getextrema())
    levels = hi - lo < 0.75  # a flat picture: stretch its levels a little, keeping 1% at each end
    out = None
    if levels:
        img = ImageOps.autocontrast(img, cutoff=1)
        grey = ImageOps.fit(img.convert("L"), (180, 255))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=90)
        out = buf.getvalue()

    def region(top: float, bottom: float) -> tuple[float, float, float]:
        """The mean, and the bright and dark ends (85th and 15th centiles) of a band: a busy picture's bright bits are what white
        type loses against, its dark bits what dark type loses against."""
        hist = grey.crop((0, int(255 * top), 180, int(255 * bottom))).histogram()
        total, seen, lo_c, hi_c = sum(hist), 0, None, None
        for v, n in enumerate(hist):
            seen += n
            if lo_c is None and seen >= 0.15 * total:
                lo_c = v / 255
            if hi_c is None and seen >= 0.85 * total:
                hi_c = v / 255
        mean = sum(v * n for v, n in enumerate(hist)) / total / 255
        return mean, lo_c, hi_c

    (tm, tlo, thi), (fm, flo, fhi) = region(0, 0.45), region(0.8, 1)
    edges = grey.crop((0, 0, 180, int(255 * 0.4))).filter(ImageFilter.FIND_EDGES).histogram()
    busy = min(1.0, sum(v * n for v, n in enumerate(edges)) / sum(edges) / 255 * 6)  # 0 calm .. 1 many edges behind the title
    clamp = lambda x: round(min(0.9, max(0.15, x)), 2)  # noqa: E731
    if tm > 0.62:  # a light picture: dark type on a light fade, its darker bits lifted enough
        tone = "dark"
        fade = lambda lo: (0.8 - lo) / (1 - lo) if lo < 0.8 else 0.0  # noqa: E731
        top, foot = fade(tlo), fade(flo)
    else:  # a dark or middle picture: white type on a dark fade, its brighter bits brought down enough
        tone = "light"
        fade = lambda hi: 1 - 0.28 / hi if hi > 0.28 else 0.0  # noqa: E731
        top, foot = fade(thi), fade(fhi)
    # the top fade holds its strength over the title (the top third) and then runs out; a busy picture gets up to 0.25 more
    # behind the title; never less than 0.4
    return out, {"tone": tone, "top": max(0.4, clamp(top + 0.25 * busy)), "foot": clamp(foot), "levels": levels, "busy": round(busy, 2)}
