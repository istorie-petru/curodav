"""Documents preview examples (István 2026-12-18: "see better examples for preview"): what the v2 page model can make, ready to
open and change. Since 2026-12-20 only kinds New still offers: slides, a worksheet for the projector and a long article. seed_preview_documents.py draws the pictures and saves each document; this file holds only the pictures' drawing
and the documents, written as recipes of parts (designer.build_parts), every name in them made up.
"""

from __future__ import annotations

import math
from pathlib import Path

# the pictures each document uses, by the file name seed_preview_documents.py saves them under in Home/Pictures
SCHOOL, OLYMPIAD, CLUB = "Sigla școlii.png", "Sigla olimpiadei.png", "Sigla cercului de istorie.png"
TEMPLE, MAP, CASTLE = "Templu grec.png", "Harta României 1918.png", "Cetate medievală.png"


def draw(path: Path, name: str) -> None:
    from PIL import Image, ImageDraw

    def gradient(w: int, h: int, top: tuple, bottom: tuple) -> Image.Image:
        img = Image.new("RGBA", (w, h))
        d = ImageDraw.Draw(img)
        for y in range(h):
            t = y / (h - 1)
            d.line([(0, y), (w, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(top, bottom, strict=True)) + (255,))
        return img

    if name == OLYMPIAD:  # a gold ring of laurel leaves around a star
        img = Image.new("RGBA", (480, 480), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        gold, deep = (196, 154, 52, 255), (138, 109, 31, 255)
        d.ellipse((20, 20, 460, 460), outline=deep, width=10)
        for side in (-1, 1):
            for k in range(9):
                a = math.radians(115 + k * 17) if side < 0 else math.radians(65 - k * 17)
                cx, cy = 240 + 168 * math.cos(a), 250 + 168 * math.sin(a)
                leaf = Image.new("RGBA", (70, 30), (0, 0, 0, 0))
                ImageDraw.Draw(leaf).ellipse((0, 0, 69, 29), fill=gold)
                leaf = leaf.rotate(-math.degrees(a) + 90 * side, expand=True)
                img.alpha_composite(leaf, (round(cx - leaf.width / 2), round(cy - leaf.height / 2)))
        star = [(240 + r * math.cos(math.radians(-90 + i * 36)), 235 + r * math.sin(math.radians(-90 + i * 36))) for i, r in
                zip(range(10), [92, 38] * 5, strict=True)]
        d.polygon(star, fill=deep)
    elif name == CLUB:  # a navy shield with a column on it
        img = Image.new("RGBA", (480, 480), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        navy = (29, 53, 105, 255)
        d.polygon([(60, 40), (420, 40), (420, 250), (240, 450), (60, 250)], fill=navy)
        d.polygon([(80, 60), (400, 60), (400, 244), (240, 422), (80, 244)], outline=(255, 255, 255, 255), width=6)
        d.rectangle((170, 120, 310, 140), fill="white")
        d.rectangle((160, 300, 320, 322), fill="white")
        for x in (190, 228, 266):
            d.rectangle((x, 146, x + 24, 294), fill="white")
        d.polygon([(150, 120), (240, 84), (330, 120)], fill="white")
    elif name == TEMPLE:  # a temple on a hill at noon
        img = gradient(1200, 800, (120, 178, 222), (226, 238, 245))
        d = ImageDraw.Draw(img)
        d.ellipse((900, 70, 1010, 180), fill=(255, 236, 170, 255))
        d.polygon([(0, 640), (300, 560), (700, 590), (1200, 540), (1200, 800), (0, 800)], fill=(132, 150, 96, 255))
        d.polygon([(0, 700), (500, 650), (1200, 690), (1200, 800), (0, 800)], fill=(104, 124, 74, 255))
        stone, shade = (238, 228, 204, 255), (196, 184, 158, 255)
        for i, (x0, x1) in enumerate(((300, 900), (320, 880), (340, 860))):
            d.rectangle((x0, 600 - i * 18, x1, 618 - i * 18), fill=stone if i % 2 == 0 else shade)
        for k in range(8):
            x = 362 + k * 66
            d.rectangle((x, 330, x + 34, 564), fill=stone)
            d.rectangle((x + 24, 330, x + 34, 564), fill=shade)
        d.rectangle((340, 300, 860, 330), fill=shade)
        d.rectangle((330, 280, 870, 302), fill=stone)
        d.polygon([(320, 282), (600, 180), (880, 282)], fill=stone)
        d.polygon([(370, 270), (600, 200), (830, 270)], fill=shade)
    elif name == MAP:  # Greater Romania drawn very simply: the old kingdom and the lands that joined in 1918, in four colours
        img = Image.new("RGBA", (1200, 800), (214, 230, 240, 255))
        d = ImageDraw.Draw(img)
        lands = [((230, 140, 25), [(330, 330), (470, 250), (610, 250), (660, 330), (620, 440), (470, 470), (360, 430)]),  # Transylvania
                 ((214, 106, 61), [(170, 380), (330, 330), (360, 430), (330, 560), (190, 560), (140, 470)]),  # Banat and the west
                 ((61, 120, 170), [(610, 250), (700, 150), (780, 180), (760, 270), (660, 330)]),  # Bukovina
                 ((122, 90, 160), [(780, 180), (880, 230), (960, 420), (920, 560), (850, 520), (790, 380), (760, 270)]),  # Bessarabia
                 ((21, 159, 81), [(660, 330), (760, 270), (790, 380), (850, 520), (880, 600), (800, 640), (620, 640), (420, 620),
                                  (330, 560), (360, 430), (470, 470), (620, 440)])]  # the old kingdom
        for colour, pts in lands:
            d.polygon(pts, fill=colour + (255,), outline=(255, 255, 255, 255))
            d.line(pts + [pts[0]], fill=(255, 255, 255, 255), width=5)
        d.polygon([(880, 600), (960, 560), (1020, 640), (930, 700)], fill=(21, 159, 81, 255))  # Dobruja
        d.line([(330, 600), (500, 650), (700, 660), (840, 650), (890, 610)], fill=(140, 180, 210, 255), width=10)  # the Danube
        d.ellipse((470, 355, 490, 375), fill=(255, 255, 255, 255))  # Alba Iulia
        d.ellipse((640, 600, 660, 620), fill=(255, 255, 255, 255))  # Bucharest
    else:  # CASTLE: a hill fort against an evening sky
        img = gradient(1200, 800, (64, 52, 110), (242, 156, 104))
        d = ImageDraw.Draw(img)
        d.polygon([(0, 620), (260, 470), (560, 430), (860, 480), (1200, 600), (1200, 800), (0, 800)], fill=(48, 40, 70, 255))
        wall = (34, 28, 52, 255)
        d.rectangle((380, 330, 820, 470), fill=wall)
        for x in range(380, 820, 40):
            d.rectangle((x, 314, x + 22, 332), fill=wall)
        for x0, top in ((350, 220), (560, 160), (790, 240)):
            d.rectangle((x0, top, x0 + 80, 470), fill=wall)
            for k in range(3):
                d.rectangle((x0 + k * 30, top - 18, x0 + k * 30 + 20, top), fill=wall)
            d.rectangle((x0 + 32, top + 50, x0 + 48, top + 80), fill=(250, 200, 120, 255))
        d.rectangle((575, 400, 625, 470), fill=(250, 200, 120, 255))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)


PICTURES = (TEMPLE, MAP, CASTLE)  # the diploma, poster, invitation and letter went with their kinds (2026-12-20)


def _cols(widths, cols, align="top", cells=None):
    return ("columns", {"mode": "side", "widths": widths, "align": align, "cell_align": cells or ["left"] * len(cols), "cols": cols})


def _q(n, kind, q, **more):
    return {"id": f"q{n}", "type": kind, "q": q, "a": more.pop("a", ""), "lines": more.pop("lines", 0), "space": "lines",
            "points": more.pop("points", 1.0), "keywords": [], **more}


def _choice(n, q, right, *wrong):
    options = [{"t": right, "ok": True}] + [{"t": w, "ok": False} for w in wrong]
    options = options[n % 4:] + options[:n % 4]  # the right answer is not always first
    return _q(n, "choice", q, choices=options)


ARTICLE_1848 = {
    "Cauzele revoluției": (
        "Revoluția de la 1848 din Țările Române nu a fost un ecou întâmplător al evenimentelor de la Paris. Ea a crescut dintr-o "
        "nemulțumire adunată în deceniile de după Regulamentele Organice: boierimea mare păstra puterea politică, țăranii purtau "
        "povara clăcii și a dărilor, iar o generație tânără, formată la Paris și la Berlin, aducea acasă ideile liberale și naționale.\n\n"
        "Criza economică din 1846–1847, cu recolte slabe și prețuri mari, a ascuțit tensiunile. Vestea revoluțiilor din Franța, "
        "din statele germane și din Imperiul Habsburgic a arătat că vechea ordine putea fi răsturnată. Pentru români, la acestea se "
        "adăuga dorința de a înlătura protectoratul rusesc și de a apropia cele trei provincii românești."),
    "Moldova: o mișcare oprită repede": (
        "La 27 martie 1848, la hotelul Petersburg din Iași, o adunare de boieri, negustori și tineri liberali a redactat o "
        "petiție-proclamație în 35 de puncte. Cererile erau moderate: respectarea Regulamentului Organic, siguranța persoanei, "
        "o gardă națională, o reformă a învățământului.\n\n"
        "Domnul Mihail Sturdza a răspuns cu arestări și exiluri. Programul revoluționarilor moldoveni a continuat însă în exil: "
        "*Principiile noastre pentru reformarea patriei* (Brașov, mai 1848) și *Dorințele partidei naționale în Moldova*, scrise de "
        "Mihail Kogălniceanu la Cernăuți în august 1848, cereau deja unirea Moldovei cu Țara Românească."),
    "Țara Românească: guvernul provizoriu": (
        "Aici revoluția a ajuns la putere. La 9 iunie 1848, la Islaz, Ion Heliade Rădulescu a citit în fața mulțimii o proclamație "
        "în 21 de puncte, care a devenit programul revoluției. Domnul Gheorghe Bibescu a abdicat câteva zile mai târziu, iar la "
        "București s-a format un guvern provizoriu.\n\n"
        "Guvernul a desființat rangurile boierești și pedeapsa cu bătaia, a eliberat robii, a creat garda națională și a adoptat "
        "tricolorul. Cea mai grea problemă a rămas cea agrară: Comisia proprietății, unde au stat față în față proprietari și "
        "țărani, nu a ajuns la o înțelegere.\n\n"
        "În septembrie 1848 trupele otomane au intrat în București; pompierii conduși de căpitanul Pavel Zăgănescu s-au luptat cu ele "
        "în Dealul Spirii. Au urmat trupele rusești, iar revoluția s-a încheiat."),
    "Transilvania: națiunea română la Blaj": (
        "În Transilvania, problema națională a trecut în prim-plan. La 3/15 mai 1848, pe Câmpia Libertății de la Blaj, zeci de mii "
        "de români au adoptat *Petiția națională* în 16 puncte: recunoașterea națiunii române, desființarea iobăgiei fără "
        "despăgubire, școli în limba română.\n\n"
        "Dieta de la Cluj a votat totuși, la sfârșitul lui mai, unirea Transilvaniei cu Ungaria. A urmat un război civil, în care "
        "moții lui Avram Iancu au apărat Munții Apuseni. Târziu, în vara lui 1849, Nicolae Bălcescu a mijlocit o înțelegere cu "
        "Lajos Kossuth, dar revoluția maghiară a fost înfrântă la scurt timp de armatele austriacă și rusă."),
    "Urmările": (
        "Revoluția a fost înfrântă în toate cele trei provincii. Convenția de la Balta-Liman (1849) a lăsat Principatele sub "
        "ocupație străină, iar domnii au fost numiți pe șapte ani.\n\n"
        "Programul ei a rămas însă viu. Generația pașoptistă — Kogălniceanu, Bălcescu, frații Brătianu, Rosetti, Cuza — a condus "
        "Unirea din 1859 și reformele care au urmat. Desființarea clăcii, egalitatea în fața legii și statul național au fost "
        "obținute pe rând în următoarele decenii."),
}


def documents(pics: dict[str, str]) -> list[dict]:
    """The showcase documents: {title, subtitle, kind, look, design, recipe}. pics maps a picture's file name to its uid."""
    article = [("title", {}), ("contents", {})]
    for heading, body in ARTICLE_1848.items():
        article.append(("text", {"heading": heading, "body": body}))
        if heading.startswith("Țara Românească"):
            article.append(("quote", {"body": "Domn responsabil, ales pe cinci ani și căutat în toate stările societății.",
                                      "ref": "Proclamația de la Islaz, 9 iunie 1848, punctul 6"}))
        if heading.startswith("Moldova"):
            article.append(("table", {"caption": "Cele trei programe principale", "headings": True, "rows": [
                ["Program", "Locul și data", "Cereri care le deosebesc"],
                ["Petiția-proclamație", "Iași, 27 martie 1848", "respectarea Regulamentului Organic, gardă națională"],
                ["Proclamația de la Islaz", "Islaz, 9 iunie 1848", "domn responsabil, desființarea rangurilor, eliberarea robilor"],
                ["Petiția națională", "Blaj, 3/15 mai 1848", "națiunea română recunoscută, iobăgia desființată fără despăgubire"]]}))
        if heading.startswith("Transilvania"):
            article.append(("picture", {"src": pics.get(CASTLE, ""), "caption": "O cetate transilvăneană la apus (ilustrație)"}))
    article.append(("dated", {"title": "Cronologie", "rows": [
        {"when": "27 martie 1848", "what": "Adunarea de la hotelul Petersburg", "where": "Iași", "more": ""},
        {"when": "3/15 mai 1848", "what": "Adunarea de pe Câmpia Libertății", "where": "Blaj", "more": ""},
        {"when": "9 iunie 1848", "what": "Proclamația de la Islaz", "where": "Islaz", "more": ""},
        {"when": "13 septembrie 1848", "what": "Lupta din Dealul Spirii", "where": "București", "more": ""},
        {"when": "1 mai 1849", "what": "Convenția de la Balta-Liman", "where": "", "more": ""}]}))
    article.append(("callout", {"label": "De discutat", "body": "De ce a reușit revoluția să ajungă la putere în Țara Românească, dar nu și în Moldova?"}))

    return [
        {"title": "Marea Unire din 1918", "subtitle": "Lecția 21 · clasa a XII-a", "kind": "slides", "look": {"style": "classroom"},
         "recipe": [("title", {}),
                    ("section", {"frame": "none", "numbering": "none", "children": [
                        ("bigtext", {"text": "1918: anul unirilor", "size": "large"}),
                        _cols("1:2", [[("picture", {"src": pics.get(MAP, ""), "caption": "România după 1918 (schiță)"})],
                                      [("text", {"body": "- **Basarabia**: 27 martie / 9 aprilie\n- **Bucovina**: 15/28 noiembrie\n"
                                                         "- **Transilvania, Banat, Crișana, Maramureș**: 18 noiembrie / 1 decembrie"})]], "middle")]}),
                    ("section", {"frame": "none", "numbering": "none", "children": [
                        ("bigtext", {"text": "Cine a hotărât", "size": "large"}),
                        ("dated", {"title": "", "rows": [
                            {"when": "27 martie 1918", "what": "Sfatul Țării votează unirea", "where": "Chișinău", "more": ""},
                            {"when": "28 noiembrie 1918", "what": "Congresul General al Bucovinei", "where": "Cernăuți", "more": ""},
                            {"when": "1 decembrie 1918", "what": "Marea Adunare Națională", "where": "Alba Iulia", "more": ""}]})]}),
                    ("section", {"frame": "none", "numbering": "none", "children": [
                        ("bigtext", {"text": "Rezoluția de la Alba Iulia", "size": "large"}),
                        ("quote", {"body": "Adunarea Națională a tuturor Românilor din Transilvania, Banat și Țara Ungurească […] decretează "
                                           "unirea acelor Români și a tuturor teritoriilor locuite de dânșii cu România.",
                                   "ref": "Rezoluția Adunării de la Alba Iulia, art. I"})]}),
                    ("section", {"frame": "none", "numbering": "none", "children": [
                        ("bigtext", {"text": "Discutăm", "size": "large"}),
                        _cols("1:1", [[("text", {"heading": "Ce a ajutat", "body": "- sfârșitul Primului Război Mondial\n- destrămarea "
                                                                                   "Austro-Ungariei și a Rusiei\n- principiul autodeterminării"})],
                                      [("text", {"heading": "Întrebare", "body": "De ce s-au unit provinciile **pe rând**, nu toate deodată?"})]])]})]},
        {"title": "Fișă: Atena și Sparta (pe ecran)", "kind": "worksheet", "look": {"style": "classroom", "face": "screen"},
         "recipe": [("title", {}),
                    _cols("1:2", [[("picture", {"src": pics.get(TEMPLE, ""), "caption": "Un templu doric (ilustrație)"})],
                                  [("text", {"body": "Citiți lecția despre polis-ul grec, apoi lucrați pe ecran, în perechi. "
                                                     "Scrieți răspunsurile în caiet."})]], "middle"),
                    ("table", {"caption": "Două cetăți, două regimuri", "headings": True, "rows": [
                        ["", "Atena", "Sparta"], ["Regim", "democrație", "oligarhie militară"], ["Cine conduce", "Adunarea poporului",
                        "doi regi, Gerousia, eforii"], ["Educație", "școală, gimnaziu, retorică", "agoge, pregătire militară"]]}),
                    ("exercises", {"title": "Alegeți răspunsul corect", "items": [
                        _choice(1, "Adunarea poporului la Atena se numea:", "Ecclesia", "Gerousia", "Areopag", "Senat"),
                        _choice(2, "La Sparta, educația militară a tinerilor se numea:", "agoge", "paideia", "efebie", "palestra"),
                        _choice(3, "Sfatul de la Atena, după reformele lui Clistene, avea:", "500 de membri", "300 de membri",
                                "100 de membri", "28 de membri")]}),
                    ("exercises", {"title": "Adevărat sau fals", "items": [
                        _q(4, "truefalse", "La Atena unii magistrați erau aleși prin tragere la sorți.", a="true"),
                        _q(5, "truefalse", "Sparta era condusă de un singur rege.", a="false"),
                        _q(6, "truefalse", "Femeile ateniene votau în Ecclesia.", a="false")]}),
                    ("answers", {})]},
        {"title": "Revoluția de la 1848 în Țările Române", "subtitle": "Dosar de lucru pentru clasa a XI-a", "kind": "article",
         "look": {"style": "academic"}, "recipe": article},
    ]
