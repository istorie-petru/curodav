from . import i18n
"""Plain-language phrasing for an RRULE string ("Every 2 weeks on Monday, until 12 Dec 2026").

Pure and clock-free. Feature notes: curodav-notes/documentation/features/recurrence-display.md.
"""

from datetime import date

_UNITS = {"DAILY": "day", "WEEKLY": "week", "MONTHLY": "month", "YEARLY": "year"}
_SIMPLE = {"DAILY": "Daily", "WEEKLY": "Weekly", "MONTHLY": "Monthly", "YEARLY": "Yearly"}
_DAYS = {"MO": "Monday", "TU": "Tuesday", "WE": "Wednesday", "TH": "Thursday",
         "FR": "Friday", "SA": "Saturday", "SU": "Sunday"}
_ORDINALS = {1: "first", 2: "second", 3: "third", 4: "fourth", -1: "last"}


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " " + i18n.gettext("and") + " " + items[-1]


def _parse(rrule: str) -> dict[str, str]:
    return {k.upper(): v for k, v in (p.split("=", 1) for p in rrule.split(";") if "=" in p)}


def _end_phrase(parts: dict[str, str]) -> str:
    until = parts.get("UNTIL", "")
    if until:
        digits = until.replace("-", "")[:8]
        try:
            d = date(int(digits[:4]), int(digits[4:6]), int(digits[6:8]))
            return ", " + i18n.gettext("until %(a)s", a=f"{d.day} {i18n.strftime(d, '%b %Y')}")
        except ValueError:
            return ""
    count = parts.get("COUNT", "")
    if count.isdigit():
        n = int(count)
        return ", " + (i18n.gettext("1 time") if n == 1 else i18n.gettext("%(n)s times", n=n))
    return ""


def _every(freq: str, interval: int) -> str:
    """The words the Repeats menu uses (static/ui/kit/pickers.js RULES), so the row reads the same before and after a click."""
    if interval == 1:
        return i18n.gettext(_SIMPLE[freq])
    if freq == "WEEKLY" and interval == 2:
        return i18n.gettext("Every 2 weeks")
    every = {"DAILY": i18n.N_("Every %(n)s days"), "WEEKLY": i18n.N_("Every %(n)s weeks"), "MONTHLY": i18n.N_("Every %(n)s months"),
             "YEARLY": i18n.N_("Every %(n)s years")}
    return i18n.gettext(every[freq], n=interval)


def describe(rrule: str | None, ends: bool = True) -> str:
    """Readable phrase for `rrule`, in the interface language; empty for no rule, "Custom" when it can't be read. `ends=False`
    leaves out "until …" / "… times", for a window that shows the end in its own Ends row."""
    if not rrule or rrule.strip().lower() in ("none", "nothing"):
        return ""
    parts = _parse(rrule)
    freq = parts.get("FREQ", "").upper()
    if freq not in _UNITS:
        return i18n.gettext("Custom")
    interval = int(parts["INTERVAL"]) if parts.get("INTERVAL", "").isdigit() and int(parts["INTERVAL"]) > 0 else 1
    base = _every(freq, interval)
    byday = [d.strip().upper() for d in parts.get("BYDAY", "").split(",") if d.strip()]
    qualifier = ""
    if byday:
        names, ordinals = [], set()
        for token in byday:
            ordinal, code = token[:-2], token[-2:]
            if code not in _DAYS:
                return i18n.gettext("Custom")
            if ordinal.lstrip("+-").isdigit():
                ordinals.add(int(ordinal))
            name = i18n.gettext(_DAYS[code])
            names.append(name if i18n.current() == "en" else name.lower())  # "luni și miercuri" inside a sentence
        if ordinals and len(ordinals) == 1 and freq == "MONTHLY" and (o := next(iter(ordinals))) in _ORDINALS:
            on_the = {1: i18n.N_("on the first %(a)s"), 2: i18n.N_("on the second %(a)s"), 3: i18n.N_("on the third %(a)s"),
                      4: i18n.N_("on the fourth %(a)s"), -1: i18n.N_("on the last %(a)s")}
            qualifier = " " + i18n.gettext(on_the[o], a=_join(names))
        elif not ordinals:
            qualifier = " " + i18n.gettext("on %(a)s", a=_join(names))
        else:
            return i18n.gettext("Custom")
    elif parts.get("BYMONTHDAY", "").lstrip("-").isdigit() and freq == "MONTHLY":
        qualifier = " " + (i18n.gettext("on day %(n)s", n=parts["BYMONTHDAY"]) if parts["BYMONTHDAY"] != "-1" else i18n.gettext("on the last day"))
    return base + qualifier + (_end_phrase(parts) if ends else "")
