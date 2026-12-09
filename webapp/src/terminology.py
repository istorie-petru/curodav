"""Playful wording for the Terminology setting.

`PLAYFUL` maps a standard phrase to its playful one. Standard mode never reads it. Server-rendered text goes
through the `phrase` template filter; toast text goes through `static/phrases.js`, which carries the same map for the
phrases that only appear in scripts (keep the two lists in step; a test checks the shared ones).
"""

from __future__ import annotations

from contextvars import ContextVar

PLAYFUL = {
    "No accounts yet": "No accounts. Your wallet is suspiciously quiet",
    "No spaces yet.": "No spaces yet. Everyone is flying solo",
    "No tags yet.": "No tags yet. Nothing here but tumbleweeds",
    "No templates yet": "No templates yet. Blank page energy",
    "No holidays configured yet": "No holidays yet. Work forever, apparently",
    "No time blocks configured yet": "No time blocks. Sleep is currently optional",
    "No documents yet": "No documents yet. The pen awaits",
    "No tasks yet": "No tasks yet. Suspiciously free",
    "No tasks": "No tasks. Enjoy it while it lasts",
    "No habits yet": "No habits yet. Future you is watching",
    "No contacts yet": "No contacts yet. A very quiet address book",
    "No journal entries yet": "No journal entries yet. The page is patient",
    "No citations yet": "No citations yet. Nobody has been quoted",
    "No terms yet": "No terms yet. The glossary is thinking",
    "No headings yet": "No headings yet. Structure is a rumour",
    "Nothing planned": "Nothing planned. Do something unexpected",
    "Nothing here yet": "Nothing here yet. Tumbleweed territory",
    "Nothing yet": "Nothing yet. Give it a moment",
    "Nothing found": "Nothing found. It is hiding well",
    "The bin is empty": "The bin is empty. Spotless",
    "No lists published yet": "No lists published yet. Nothing to brag about",
    "No semester yet": "No semester yet. Freedom, for now",
    "No disciplines yet": "No disciplines yet. Very undisciplined",
    "No entries yet": "No entries yet. A blank slate",
    "No changes in the last 7 days": "No changes in the last 7 days. A calm week",
    "Copied": "Copied. Paste responsibly",
    "Deleted": "Gone. Poof",
    "Moved": "Moved. Smooth",
    "Notification settings saved": "Got it. I'll nudge you accordingly",
    "Could not save that move. Reverted.": "That didn't stick, so it's back where it was",
    "Could not load the log": "The log is playing hide and seek",
}

GREETINGS = {
    "Good morning": "Rise and shine",
    "Good afternoon": "Afternoon",
    "Good evening": "Evening",
}
GREETING_TAILS = {"Good evening": ". Look at you, still going"}

# The same playful wording in Romanian, keyed by the English standard phrase (István, 2026-12-09).
PLAYFUL_RO = {
    "No accounts yet": "Niciun cont. Portofelul tace suspect",
    "No spaces yet.": "Niciun spațiu. Fiecare pe cont propriu",
    "No tags yet.": "Nicio etichetă. Doar tufe de scaieți pe aici",
    "No templates yet": "Niciun șablon. Energie de pagină albă",
    "No holidays configured yet": "Nicio sărbătoare. Muncă pe vecie, se pare",
    "No time blocks configured yet": "Niciun interval. Somnul e opțional deocamdată",
    "No documents yet": "Niciun document. Pana așteaptă",
    "No tasks yet": "Nicio sarcină. Suspect de liber",
    "No tasks": "Nicio sarcină. Bucură-te cât ține",
    "No habits yet": "Niciun obicei. Tu cel din viitor te privește",
    "No contacts yet": "Niciun contact. O agendă foarte liniștită",
    "No journal entries yet": "Nimic în jurnal. Pagina are răbdare",
    "No citations yet": "Nicio citare. Nimeni n-a fost citat încă",
    "No terms yet": "Niciun termen. Glosarul cugetă",
    "No headings yet": "Niciun titlu. Structura e doar un zvon",
    "Nothing planned": "Nimic planificat. Fă ceva neașteptat",
    "Nothing here yet": "Încă nimic. Teritoriu de scaieți",
    "Nothing yet": "Încă nimic. Mai dă-i un moment",
    "Nothing found": "N-am găsit nimic. Se ascunde bine",
    "The bin is empty": "Coșul e gol. Lună",
    "No lists published yet": "Nicio listă publicată. Nimic de lăudat",
    "No semester yet": "Niciun semestru. Libertate, deocamdată",
    "No disciplines yet": "Nicio disciplină. Foarte indisciplinat",
    "No entries yet": "Nicio intrare. O tablă curată",
    "No changes in the last 7 days": "Nicio schimbare în ultimele 7 zile. O săptămână calmă",
    "Copied": "Copiat. Lipește cu responsabilitate",
    "Deleted": "Dus. Puf",
    "Moved": "Mutat. Lin",
    "Notification settings saved": "Am înțeles. Te înghiontesc la momentul potrivit",
    "Could not save that move. Reverted.": "N-a ținut, așa că s-a întors de unde a plecat",
    "Could not load the log": "Jurnalul se joacă de-a v-ați ascunselea",
}
GREETINGS_RO = {"Good morning": "Bună dimineața", "Good afternoon": "Bună ziua", "Good evening": "Bună seara"}
GREETINGS_RO_PLAYFUL = {"Good morning": "Sus, că a răsărit soarele", "Good afternoon": "Salutare", "Good evening": "Seara bună"}
GREETING_TAILS_RO = {"Good evening": ". Uite-te la tine, încă în priză"}

current_request: ContextVar = ContextVar("terminology_request", default=None)


def playful_text(text: str) -> str:
    if text in PLAYFUL:
        return PLAYFUL[text]
    for standard, playful in GREETINGS.items():
        if text == standard:
            return playful
        if text.startswith(standard + ", "):
            return f"{playful}, {text[len(standard) + 2:]}{GREETING_TAILS.get(standard, '')}"
    return text


def localized(text: str, lang: str, playful: bool) -> str:
    """The wording for `text` in a language: playful or standard, greetings with the name kept."""
    from . import i18n

    if lang != "ro":
        return playful_text(text) if playful else text
    if playful and text in PLAYFUL_RO:
        return PLAYFUL_RO[text]
    for standard in GREETINGS:
        if text == standard or text.startswith(standard + ", "):
            word = (GREETINGS_RO_PLAYFUL if playful else GREETINGS_RO)[standard]
            if text == standard:
                return word
            return f"{word}, {text[len(standard) + 2:]}" + (GREETING_TAILS_RO.get(standard, "") if playful else "")
    return i18n.translate(text, lang)


KEY = "recurrence_terminology"
HABIT_KEY = "habit_streak_terminology"


def is_playful(conn) -> bool:
    """The Terminology setting as the background jobs read it (notifications have no request)."""
    from . import db

    return (db.get_app_meta(conn, KEY) or db.get_app_meta(conn, HABIT_KEY) or "standard") == "playful"


def say(conn, standard: str, playful: str) -> str:
    return playful if is_playful(conn) else standard
