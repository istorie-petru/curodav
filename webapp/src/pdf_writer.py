"""A small PDF writer: A4 pages, text in an embedded TrueType font (Liberation Sans, already shipped with the reader), lines, rectangles and circles.

Text is measured with the font's own widths, so a caller can wrap and align it. Coordinates are in millimetres from the top left of the page.
Everything stays in memory; `Document.save()` returns the bytes. Used by the Teaching module for worksheets, answer sheets and scoresheets.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

FONT_DIR = Path(__file__).resolve().parent / "static" / "foliate" / "vendor" / "pdfjs" / "standard_fonts"
FILES = {"regular": "LiberationSans-Regular.ttf", "bold": "LiberationSans-Bold.ttf", "italic": "LiberationSans-Italic.ttf",
         "bolditalic": "LiberationSans-BoldItalic.ttf"}
PT = 72 / 25.4
A4 = (210.0, 297.0)


class Font:
    """The parts of a TrueType file needed to measure and embed text: character to glyph, advance widths, unit size."""

    _cache: dict[str, "Font"] = {}

    def __init__(self, key: str):
        self.key = key
        self.data = (FONT_DIR / FILES[key]).read_bytes()
        d = self.data
        count = struct.unpack(">H", d[4:6])[0]
        t = {d[12 + 16 * i:16 + 16 * i].decode(): struct.unpack(">II", d[20 + 16 * i:28 + 16 * i]) for i in range(count)}
        self.units = struct.unpack(">H", d[t["head"][0] + 18:t["head"][0] + 20])[0]
        self.ascent, self.descent = struct.unpack(">hh", d[t["hhea"][0] + 4:t["hhea"][0] + 8])
        n = struct.unpack(">H", d[t["hhea"][0] + 34:t["hhea"][0] + 36])[0]
        base = t["hmtx"][0]
        self.advance = [struct.unpack(">H", d[base + 4 * i:base + 4 * i + 2])[0] for i in range(n)]
        self.cmap = self._read_cmap(t["cmap"][0])

    @classmethod
    def get(cls, key: str) -> "Font":
        if key not in cls._cache:
            cls._cache[key] = cls(key)
        return cls._cache[key]

    def _read_cmap(self, off: int) -> dict[int, int]:
        d = self.data
        tables = [struct.unpack(">HHI", d[off + 4 + 8 * i:off + 12 + 8 * i]) for i in range(struct.unpack(">H", d[off + 2:off + 4])[0])]
        pick = next((t for t in tables if t[0] == 3 and t[1] == 1), None) or next(t for t in tables if t[0] == 0)
        o = off + pick[2]
        segs = struct.unpack(">H", d[o + 6:o + 8])[0] // 2
        ends = struct.unpack(f">{segs}H", d[o + 14:o + 14 + 2 * segs])
        starts = struct.unpack(f">{segs}H", d[o + 16 + 2 * segs:o + 16 + 4 * segs])
        deltas = struct.unpack(f">{segs}h", d[o + 16 + 4 * segs:o + 16 + 6 * segs])
        range_base = o + 16 + 6 * segs
        ranges = struct.unpack(f">{segs}H", d[range_base:range_base + 2 * segs])
        out: dict[int, int] = {}
        for i in range(segs):
            for c in range(starts[i], ends[i] + 1):
                if c == 0xFFFF:
                    continue
                if ranges[i] == 0:
                    g = (c + deltas[i]) & 0xFFFF
                else:
                    p = range_base + 2 * i + ranges[i] + 2 * (c - starts[i])
                    g = struct.unpack(">H", d[p:p + 2])[0] if p + 2 <= len(d) else 0
                    g = (g + deltas[i]) & 0xFFFF if g else 0
                if g:
                    out[c] = g
        return out

    def glyph(self, ch: str) -> int:
        return self.cmap.get(ord(ch)) or self.cmap.get(0x3F) or 0

    def width(self, text: str, size: float) -> float:
        """The width of the text in millimetres at `size` points."""
        total = 0
        for ch in text:
            g = self.glyph(ch)
            total += self.advance[min(g, len(self.advance) - 1)]
        return total / self.units * size / PT

    def has(self, ch: str) -> bool:
        return ord(ch) in self.cmap


def wrap(text: str, font: str, size: float, width: float) -> list[str]:
    """Breaks text into lines no wider than `width` mm; explicit newlines are kept and a word longer than a line is split."""
    f = Font.get(font)
    lines: list[str] = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split(" "):
            trial = (line + " " + word) if line else word
            if f.width(trial, size) <= width:
                line = trial
                continue
            if line:
                lines.append(line)
            while f.width(word, size) > width and len(word) > 1:
                cut = len(word) - 1
                while cut > 1 and f.width(word[:cut], size) > width:
                    cut -= 1
                lines.append(word[:cut])
                word = word[cut:]
            line = word
        lines.append(line)
    return lines


def _num(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


class Page:
    def __init__(self, doc: "Document"):
        self.doc = doc
        self.ops: list[str] = []
        self.fonts: set[str] = set()
        self.images: set[str] = set()

    def text(self, x: float, y: float, s: str, font: str = "regular", size: float = 10.5, gray: float = 0.0) -> None:
        """Draws one line with its baseline at y (mm from the top)."""
        if not s:
            return
        f = Font.get(font)
        glyphs = [f.glyph(ch) for ch in s]
        self.doc.used.setdefault(font, set()).update(glyphs)
        self.fonts.add(font)
        hexed = "".join(f"{g:04X}" for g in glyphs)
        self.ops.append(f"BT /F{list(FILES).index(font)} {_num(size)} Tf {_num(gray)} g {_num(x * PT)} {_num((A4[1] - y) * PT)} Td <{hexed}> Tj ET 0 g")

    def line(self, x1: float, y1: float, x2: float, y2: float, width: float = 0.3, gray: float = 0.0, dash: tuple[float, float] | None = None) -> None:
        d = f"[{_num(dash[0] * PT)} {_num(dash[1] * PT)}] 0 d " if dash else ""
        self.ops.append(f"q {d}{_num(width * PT)} w {_num(gray)} G {_num(x1 * PT)} {_num((A4[1] - y1) * PT)} m {_num(x2 * PT)} {_num((A4[1] - y2) * PT)} l S Q")

    def rect(self, x: float, y: float, w: float, h: float, width: float = 0.3, fill: float | None = None, stroke: bool = True, gray: float = 0.0) -> None:
        paint = ("B" if stroke else "f") if fill is not None else "S"
        fill_op = f"{_num(fill)} g " if fill is not None else ""
        self.ops.append(f"q {fill_op}{_num(width * PT)} w {_num(gray)} G {_num(x * PT)} {_num((A4[1] - y - h) * PT)} {_num(w * PT)} {_num(h * PT)} re {paint} Q")

    def circle(self, cx: float, cy: float, r: float, width: float = 0.3, fill: float | None = None) -> None:
        k = 0.5523 * r
        pts = [(cx + r, cy), (cx, cy + r), (cx - r, cy), (cx, cy - r)]
        ctrl = [((cx + r, cy + k), (cx + k, cy + r)), ((cx - k, cy + r), (cx - r, cy + k)), ((cx - r, cy - k), (cx - k, cy - r)), ((cx + k, cy - r), (cx + r, cy - k))]
        p = lambda a: f"{_num(a[0] * PT)} {_num((A4[1] - a[1]) * PT)}"
        path = f"{p(pts[0])} m " + " ".join(f"{p(c1)} {p(c2)} {p(pts[(i + 1) % 4])} c" for i, (c1, c2) in enumerate(ctrl))
        fill_op = f"{_num(fill)} g " if fill is not None else ""
        self.ops.append(f"q {fill_op}{_num(width * PT)} w {path} h {'B' if fill is not None else 'S'} Q")


    def image(self, x: float, y: float, w: float, h: float, key: str) -> None:
        """Places a picture added with `Document.add_image`, its top left corner at (x, y) mm, w by h mm."""
        self.images.add(key)
        self.ops.append(f"q {_num(w * PT)} 0 0 {_num(h * PT)} {_num(x * PT)} {_num((A4[1] - y - h) * PT)} cm /Im{key} Do Q")


class Document:
    def __init__(self, title: str = ""):
        self.title = title
        self.pages: list[Page] = []
        self.used: dict[str, set[int]] = {}
        self.pictures: dict[str, tuple[bytes, int, int]] = {}  # key -> (JPEG bytes, width px, height px)

    def add_image(self, jpeg: bytes, width: int, height: int) -> str:
        """A JPEG picture for `Page.image`; the same picture on many pages is stored once."""
        import hashlib

        key = hashlib.sha1(jpeg).hexdigest()[:12]
        self.pictures.setdefault(key, (jpeg, width, height))
        return key

    def new_page(self) -> Page:
        page = Page(self)
        self.pages.append(page)
        return page

    def append(self, other: "Document") -> None:
        self.pages.extend(other.pages)
        for k, v in other.used.items():
            self.used.setdefault(k, set()).update(v)
        for k, v in other.pictures.items():
            self.pictures.setdefault(k, v)

    def _font_objects(self, add, key: str) -> int:
        f = Font.get(key)
        used = sorted(self.used.get(key, ()))
        stream = zlib.compress(f.data)
        file_id = add(b"<< /Length %d /Length1 %d /Filter /FlateDecode >>\nstream\n" % (len(stream), len(f.data)) + stream + b"\nendstream")
        name = "Liberation" + key.capitalize()
        desc = add(f"<< /Type /FontDescriptor /FontName /{name} /Flags 32 /FontBBox [-200 -300 1200 1000] /ItalicAngle {-12 if 'italic' in key else 0} "
                   f"/Ascent {round(f.ascent * 1000 / f.units)} /Descent {round(f.descent * 1000 / f.units)} /CapHeight 700 /StemV 80 /FontFile2 {file_id} 0 R >>".encode())
        widths = " ".join(f"{g} [{round(f.advance[min(g, len(f.advance) - 1)] * 1000 / f.units)}]" for g in used)
        cid = add(f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /{name} /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
                  f"/FontDescriptor {desc} 0 R /CIDToGIDMap /Identity /DW 600 /W [{widths}] >>".encode())
        reverse = {g: c for c, g in f.cmap.items()}
        pairs = [f"<{g:04X}> <{reverse[g]:04X}>" for g in used if g in reverse and reverse[g] < 0x10000]
        blocks = "\n".join(f"{len(pairs[i:i + 100])} beginbfchar\n" + "\n".join(pairs[i:i + 100]) + "\nendbfchar" for i in range(0, len(pairs), 100))
        cmap = ("/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /Adobe-Identity-UCS def /CMapType 2 def "
                f"1 begincodespacerange <0000> <FFFF> endcodespacerange\n{blocks}\nendcmap CMapName currentdict /CMap defineresource pop end end").encode()
        packed = zlib.compress(cmap)
        uni = add(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(packed) + packed + b"\nendstream")
        return add(f"<< /Type /Font /Subtype /Type0 /BaseFont /{name} /Encoding /Identity-H /DescendantFonts [{cid} 0 R] /ToUnicode {uni} 0 R >>".encode())

    def save(self) -> bytes:
        objects: list[bytes] = []

        def add(body: bytes) -> int:
            objects.append(body)
            return len(objects)

        add(b"")  # catalog, filled below
        add(b"")  # page tree, filled below
        used_fonts = sorted({k for p in self.pages for k in p.fonts}, key=list(FILES).index)
        font_ids = {k: self._font_objects(add, k) for k in used_fonts}
        fonts_res = " ".join(f"/F{list(FILES).index(k)} {i} 0 R" for k, i in font_ids.items())
        image_ids = {}
        for key in sorted({k for p in self.pages for k in p.images}):
            data, w, h = self.pictures[key]
            image_ids[key] = add(f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceRGB /BitsPerComponent 8 "
                                 f"/Filter /DCTDecode /Length {len(data)} >>\nstream\n".encode() + data + b"\nendstream")
        page_ids = []
        for page in self.pages:
            content = zlib.compress("\n".join(page.ops).encode("latin-1"))
            cid = add(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(content) + content + b"\nendstream")
            xobjects = " ".join(f"/Im{k} {image_ids[k]} 0 R" for k in sorted(page.images))
            resources = f"/Font << {fonts_res} >>" + (f" /XObject << {xobjects} >>" if xobjects else "")
            page_ids.append(add(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_num(A4[0] * PT)} {_num(A4[1] * PT)}] /Resources << {resources} >> /Contents {cid} 0 R >>".encode()))
        info = add(("<< /Title <FEFF" + self.title.encode("utf-16-be").hex().upper() + "> /Producer (Curodav) >>").encode())
        objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
        objects[1] = f"<< /Type /Pages /Kids [{' '.join(f'{i} 0 R' for i in page_ids)}] /Count {len(page_ids)} >>".encode()
        out = bytearray(b"%PDF-1.5\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for i, body in enumerate(objects, 1):
            offsets.append(len(out))
            out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
        start = len(out)
        out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
        for o in offsets:
            out += f"{o:010d} 00000 n \n".encode()
        out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info {info} 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
        return bytes(out)
