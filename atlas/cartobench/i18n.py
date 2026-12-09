"""Words printed on the map itself, in the map's language (`map: {language: ro}`; default en).

Only what appears on the page is translated (legend, notes, panel headings, credits). Messages
in the terminal stay in English.
"""

from __future__ import annotations

TEXT = {
    "en": {
        "legend": "Legend", "scale": "Scale", "about": "About this map",
        "area_uncertain": "Extent uncertain", "inset": "Detail", "inset_legend": "Area shown in the detail map", "main_map": "Main map",
        "rank1": "Major city", "rank2": "Other city", "states": "States", "places": "Places",
        "border": "Border ({c})", "route": "{label} ({c})", "route_default": "Route",
        "river_border": "Border along a river", "river": "River (modern course)", "range": "Mountain range", "peak": "Peak",
        "lake": "Lake", "desert": "Desert, plain (name)", "relief": "Relief (shaded)", "heights": "Height above sea level",
        "rank_of": "{layer}: {rank}", "rank2_of": "other places",
        "sea_today": "Sea today", "sea_model": "Sea (modelled extent)", "shore_model": "Modelled shoreline",
        "attested": "attested", "approximate": "approximate", "reconstructed": "reconstructed", "uncertain": "uncertain",
        "note_shore": ("The shoreline is modelled: land that is today less than {off:g} m above sea level and connected to "
                       "the sea is drawn as water. It ignores silting and subsidence, so it is indicative only."),
        "note_borders": ("Borders after {title} ({file}), a world-scale dataset whose authors mark them approximate; "
                         "they are drawn dashed.{own}"),
        "note_own_borders": " Your own borders replace it where you gave them.",
        "note_styles": ("Line style shows how certain a border is: solid attested, dashed approximate, long dashes "
                        "reconstructed, dotted uncertain."),
        "note_snap": ("Where a border runs within {km} km of a river, it is moved onto the river and drawn as dots "
                      "along it."),
        "note_cite": "{kinds} after {cite}.", "kind_borders": "borders", "kind_routes": "routes",
        "kind_water": "water", "kind_data": "data", "and": " and ",
        "note_towns": "Towns are shown at the location of the modern city of the same name (Natural Earth).",
        "src_projection": "Projection: {name}. Scale 1:{scale} at {page}.", "src_data": "Data: {data}.",
        "src_made": "Made with Cartobench {v}.",
        "proj_tmerc": "Transverse Mercator, centred {lon}°E", "proj_lcc": "Lambert Conformal Conic",
        "proj_laea": "Lambert Azimuthal Equal Area",
    },
    "ro": {
        "legend": "Legendă", "scale": "Scară", "about": "Despre hartă",
        "area_uncertain": "Întindere incertă", "inset": "Detaliu", "inset_legend": "Zona din harta de detaliu", "main_map": "Harta principală",
        "rank1": "Oraș principal", "rank2": "Alt oraș", "states": "State", "places": "Localități",
        "border": "Graniță ({c})", "route": "{label} ({c})", "route_default": "Rută",
        "river_border": "Graniță de-a lungul unui râu", "river": "Râu (cursul actual)", "range": "Lanț muntos", "peak": "Vârf",
        "lake": "Lac", "desert": "Deșert, câmpie (nume)", "relief": "Relief (umbrire)", "heights": "Altitudine",
        "rank_of": "{layer}: {rank}", "rank2_of": "alte locuri",
        "sea_today": "Marea astăzi", "sea_model": "Marea (întindere modelată)", "shore_model": "Țărm modelat",
        "attested": "atestată", "approximate": "aproximativă", "reconstructed": "reconstituită", "uncertain": "incertă",
        "note_shore": ("Țărmul este modelat: terenul aflat astăzi la mai puțin de {off:g} m deasupra nivelului mării și "
                       "legat de mare este desenat ca apă. Modelul ignoră aluvionarea și tasarea, deci este doar "
                       "orientativ."),
        "note_borders": ("Granițe după {title} ({file}), un set de date la scară mondială, ale cărui granițe autorii le "
                         "marchează ca aproximative; sunt desenate cu linie întreruptă.{own}"),
        "note_own_borders": " Granițele date de autorul hărții le înlocuiesc pe acestea acolo unde există.",
        "note_styles": ("Linia arată cât de sigură este o graniță: continuă = atestată, întreruptă = aproximativă, "
                        "liniuțe lungi = reconstituită, punctată = incertă."),
        "note_snap": ("Acolo unde o graniță trece la mai puțin de {km} km de un râu, este mutată pe râu și desenată "
                      "cu puncte de-a lungul lui."),
        "note_cite": "{kinds} după {cite}.", "kind_borders": "granițele", "kind_routes": "rutele",
        "kind_water": "apele", "kind_data": "datele", "and": " și ",
        "note_towns": ("Localitățile sunt plasate în locul orașului modern cu același nume (Natural Earth)."),
        "src_projection": "Proiecție: {name}. Scară 1:{scale} la format {page}.", "src_data": "Date: {data}.",
        "src_made": "Realizată cu Cartobench {v}.",
        "proj_tmerc": "Mercator transversală, centrată pe {lon}°E", "proj_lcc": "conică conformă Lambert",
        "proj_laea": "azimutală echivalentă Lambert",
    },
}


def T(lang: str | None, key: str, **kw) -> str:
    table = TEXT.get(lang or "en", TEXT["en"])
    s = table.get(key, TEXT["en"].get(key, key))
    return s.format(**kw) if kw else s


def number(n: float, lang: str | None) -> str:
    s = f"{n:,.0f}"
    return s.replace(",", ".") if lang == "ro" else s


def projection_name(proj_name: str, lang: str | None) -> str:
    if lang in (None, "en"):
        return proj_name
    if proj_name.startswith("Transverse Mercator"):
        lon = proj_name.rsplit(" ", 1)[-1].replace("°E", "")
        return T(lang, "proj_tmerc", lon=lon.replace(".", ","))
    return {"Lambert Conformal Conic": T(lang, "proj_lcc"),
            "Lambert Azimuthal Equal Area": T(lang, "proj_laea")}.get(proj_name, proj_name)
