"""Contacts, Finance and the Accounts vault in the explorer (features/explorer.md, Applications).

Each application is a section of the folder tree with its own folders; its items open in the application's own window, so editing
keeps everything that window does. The vault shows its entries only while it is unlocked in this browser, and never in search.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import clock, db, finance, finance_stats, modules, tags

VAULT_HEALTH = (("weak", "Weak passwords"), ("reused", "Reused passwords"), ("old", "Not changed for a year"), ("expired", "Expired"))


def _vault(conn, token: str | None):
    if not modules.is_enabled("accounts"):
        return None
    from . import vault_session

    return vault_session.current(conn, token)


def tree(conn: sqlite3.Connection, token: str | None) -> list[dict[str, Any]]:
    """The Applications section: Contacts, Finance with its accounts, the vault with its spaces, health lists and bin, and Music."""
    out: list[dict[str, Any]] = []
    if True:  # Contacts is a core application, always there
        active = db.list_contacts(conn)
        everyone = db.list_contacts(conn, include_archived=True)
        out.append({"key": "contacts", "name": "Contacts", "icon": "address-book", "count": len(active),
                    "children": [{"key": "contacts:archived", "name": "Archived", "icon": "archive", "count": len(everyone) - len(active)}]})
    if modules.is_enabled("finance"):
        accounts = finance.list_accounts(conn)
        kids = [{"key": "finance:acct:" + a["uid"], "name": a["short"], "icon": "wallet", "count": a["transaction_count"],
                 "sub": finance_stats.format_money(a["balance"], a["currency"])} for a in accounts]
        out.append({"key": "finance", "name": "Finance", "icon": "dollar-sign", "count": sum(a["transaction_count"] for a in accounts), "children": kids})
    if modules.is_enabled("accounts"):
        from . import vault_service as vs
        from . import vault_session

        state = _vault(conn, token)
        node = {"key": "vault", "name": "Accounts", "icon": "lock" if state is None else "lock-open", "count": "", "children": [], "locked": state is None,
                "exists": vault_session.exists(conn)}
        if state is not None:
            everything = vs.list_entries(state.db)
            node["count"] = len(everything)
            spaces: dict[str, int] = {}
            for e in everything:
                spaces[e["space"]] = spaces.get(e["space"], 0) + 1
            node["children"] = [{"key": "vault:space:" + s, "name": s or "No space", "icon": "layers", "count": n} for s, n in sorted(spaces.items(), key=lambda x: (not x[0], x[0].lower()))]
            report = vs.health(state.db)
            node["children"] += [{"key": "vault:health:" + k, "name": label, "icon": "shield-alert", "count": len(report[k])} for k, label in VAULT_HEALTH if report[k]]
            node["children"].append({"key": "vault:trash", "name": "Recycle bin", "icon": "trash-2", "count": len(vs.list_entries(state.db, trash=True))})
        out.append(node)
    return out


def _contact(c: dict[str, Any]) -> dict[str, Any]:
    sub = " · ".join(x for x in (c.get("title") or "", c.get("org") or "") if x) or (c.get("email") or "")
    return {"type": "contact", "uid": c["uid"], "title": c.get("full_name") or "Unnamed", "sub": sub, "icon": "user", "color": "blue",
            "tags": [t["name"] for t in c.get("tag_items") or [] if not t.get("is_space")], "space": "", "updated": c.get("updated_at") or "",
            "open_url": f"/contacts/{c['uid']}", "cover": "", "progress": "Archived" if c.get("archived_at") else "",
            "org": (c.get("org") or "").strip(), "role": (c.get("title") or "").strip(),
            "person": {"uid": c["uid"], "full_name": c.get("full_name") or "",
                       "photo_url": f"/contacts/{c['uid']}/photo?v={c.get('photo_version') or ''}" if c.get("photo_b64") else ""}}


def _money_item(t: dict[str, Any], accounts: dict[str, dict], scheduled: bool) -> dict[str, Any]:
    acct = accounts.get(t.get("account_uid"), {})
    kind = t.get("type") or ""
    amount = finance_stats.format_money(t.get("amount") or 0, acct.get("currency", ""))
    when = t.get("date") or ""
    return {"type": "scheduled" if scheduled else "txn", "uid": t["uid"], "title": t.get("description") or dict(finance_stats.TRANSACTION_TYPES).get(kind, "Transaction"),
            "sub": acct.get("short", "") + (" → " + accounts.get(t.get("to_account_uid"), {}).get("short", "") if t.get("to_account_uid") else ""),
            "icon": {"income": "arrow-down-left", "expense": "arrow-up-right", "transfer": "arrow-left-right"}.get(kind, "receipt"),
            "color": {"income": "green", "expense": "red"}.get(kind, "gray"), "tags": list(t.get("tags") or []), "space": "", "updated": when,
            "open_url": f"/finance/{'scheduled' if scheduled else 'transactions'}/{t['uid']}/edit", "cover": "",
            "progress": ("+" if kind == "income" else "−" if kind == "expense" else "") + amount, "type_name": "Scheduled" if scheduled else "Transaction",
            "amount": t.get("amount") or 0, "kind": kind}


def _vault_item(e: dict[str, Any]) -> dict[str, Any]:
    return {"type": "vault", "uid": e["uuid"], "title": e["title"], "sub": " · ".join(x for x in (e.get("username") or "", e.get("url") or "") if x),
            "icon": {"login": "key-round", "card": "credit-card", "identity": "id-card", "note": "sticky-note"}.get(e.get("type") or "", "key-round"),
            "color": "purple", "tags": e.get("tags") or [], "space": e.get("space") or "", "updated": str(e.get("modified") or "")[:10],
            "open_url": f"/accounts/entry/{e['uuid']}", "cover": "", "progress": "Expired" if e.get("expired") else ""}


def month_of(value: str) -> str:
    try:
        from datetime import date

        date.fromisoformat((value or "") + "-01")
        return value
    except ValueError:
        return clock.today().isoformat()[:7]


def items(conn: sqlite3.Connection, folder: str, token: str | None, month: str = "") -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The items of an application folder, and what the page needs around them (the month shown, the vault's state, totals)."""
    extra: dict[str, Any] = {}
    if folder in ("contacts", "contacts:archived"):
        everyone = db.list_contacts(conn, include_archived=folder == "contacts:archived")
        rows = [c for c in everyone if bool(c.get("archived_at")) == (folder == "contacts:archived")]
        return sorted((_contact(c) for c in rows), key=lambda i: i["title"].lower()), extra
    if folder == "finance" or folder.startswith("finance:"):
        accounts = {a["uid"]: a for a in finance.list_accounts(conn)}
        if folder == "finance:scheduled":
            return [_money_item(s, accounts, True) for s in finance.list_scheduled(conn)], extra
        month = month_of(month)
        account = folder[len("finance:acct:"):] if folder.startswith("finance:acct:") else ""
        rows = finance.list_transactions(conn, {"account_uid": account, "date_from": month + "-01", "date_to": finance_stats.month_end(month), "sort": "date", "dir": "desc"})
        listed = [_money_item(t, accounts, False) for t in rows]
        currency = (accounts.get(account) or next(iter(accounts.values()), {})).get("currency", "")
        income = sum(i["amount"] for i in listed if i["kind"] == "income")
        spent = sum(i["amount"] for i in listed if i["kind"] == "expense")
        extra.update(month=month, month_label=finance_stats.month_title(month), prev_month=finance_stats.month_add(month, -1), next_month=finance_stats.month_add(month, 1),
                     totals=[("Income", finance_stats.format_money(income, currency)), ("Spent", finance_stats.format_money(spent, currency)),
                             ("Net", finance_stats.format_money(income - spent, currency, signed=True))])
        if account and account in accounts:
            extra["totals"].append(("Balance", finance_stats.format_money(accounts[account]["balance"], currency)))
        return listed, extra
    if folder.startswith("music"):
        from . import explorer_music

        return explorer_music.items(conn, folder), extra
    if folder == "files" or folder.startswith("files:"):
        from . import explorer_files

        return explorer_files.items(conn, folder), extra
    if folder == "vault" or folder.startswith("vault:"):
        from . import vault_service as vs
        from . import vault_session

        state = _vault(conn, token)
        extra["vault_locked"] = state is None
        extra["vault_exists"] = vault_session.exists(conn)
        if state is None:
            return [], extra
        if folder == "vault:trash":
            rows = vs.list_entries(state.db, trash=True)
        elif folder.startswith("vault:health:"):
            report = vs.health(state.db)
            wanted = {r["uuid"] for r in report.get(folder.split(":", 2)[2], [])}
            rows = [e for e in vs.list_entries(state.db) if e["uuid"] in wanted]
        elif folder.startswith("vault:space:"):
            rows = vs.list_entries(state.db, space=folder.split(":", 2)[2])
        else:
            rows = vs.list_entries(state.db)
        return [_vault_item(e) for e in rows], extra
    return [], extra


def in_space(conn: sqlite3.Connection, space: str) -> list[dict[str, Any]]:
    """Contacts kept in a space, for the space's folder."""
    uids = set(tags.items_in_space(conn, space, "contact"))
    return [_contact(c) for c in db.list_contacts(conn) if c["uid"] in uids]


def delete(conn: sqlite3.Connection, picked: list[dict[str, str]], token: str | None) -> int:
    """Deletes contacts, transactions, scheduled payments and vault entries (into the vault's bin) among the picked items."""
    done = 0
    vault_ids = []
    for p in picked:
        kind, uid = p.get("type"), p.get("uid") or ""
        if kind == "file":
            from . import explorer_files

            done += 1 if explorer_files.to_bin(conn, uid) else 0
            continue
        if kind == "contact" and db.get_contact(conn, uid):
            db.delete_contact(conn, uid)
        elif kind == "txn":
            finance.delete_transaction(conn, uid)
        elif kind == "scheduled":
            finance.delete_scheduled(conn, uid)
        elif kind == "vault":
            vault_ids.append(uid)
            continue
        else:
            continue
        done += 1
    if vault_ids:
        from . import vault_service as vs
        from . import vault_session

        state = _vault(conn, token)
        if state is not None:
            moved, removed = vs.delete_entries(state.db, vault_ids)
            vault_session.save(conn, state)
            done += moved + removed
    return done


def info(conn: sqlite3.Connection, type_: str, uid: str, token: str | None) -> dict[str, Any] | None:
    """What the information pane shows for a contact, a transaction or payment, or a vault entry; editing happens in its window."""
    if type_ == "contact":
        c = db.get_contact(conn, uid)
        if c is None:
            return None
        item = _contact(c)
        facts = [("Role", c.get("title") or ""), ("Organisation", c.get("org") or ""), ("Email", ", ".join(e.get("value", "") if isinstance(e, dict) else str(e) for e in (c.get("emails") or [])) or (c.get("email") or "")),
                 ("Phone", ", ".join(p.get("value", "") if isinstance(p, dict) else str(p) for p in (c.get("phones") or [])) or (c.get("phone") or "")),
                 ("Space", tags.item_space(conn, "contact", uid) or ""), ("Tags", ", ".join(item["tags"]))]
    elif type_ in ("txn", "scheduled"):
        rows = finance.list_scheduled(conn) if type_ == "scheduled" else finance.list_transactions(conn, {})
        t = next((r for r in rows if r["uid"] == uid), None)
        if t is None:
            return None
        accounts = {a["uid"]: a for a in finance.list_accounts(conn)}
        item = _money_item(t, accounts, type_ == "scheduled")
        facts = [("Amount", item["progress"]), ("Date", t.get("date") or ""), ("Account", accounts.get(t.get("account_uid"), {}).get("name", "")),
                 ("To account", accounts.get(t.get("to_account_uid"), {}).get("name", "") if t.get("to_account_uid") else ""), ("Type", dict(finance_stats.TRANSACTION_TYPES).get(t.get("type"), "")),
                 ("Tags", ", ".join(item["tags"]))]
    elif type_ == "file":
        from . import explorer_files

        return explorer_files.info(conn, uid)
    elif type_ == "track":
        from . import explorer_music

        return explorer_music.info(conn, uid)
    elif type_ == "vault":
        from . import vault_service as vs

        state = _vault(conn, token)
        if state is None:
            return None
        row = next((e for e in vs.list_entries(state.db) + vs.list_entries(state.db, trash=True) if e["uuid"] == uid), None)
        if row is None:
            return None
        item = _vault_item(row)
        facts = [("User name", row.get("username") or ""), ("Address", row.get("url") or ""), ("Space", row.get("space") or ""), ("Tags", ", ".join(row.get("tags") or [])),
                 ("Expires", row.get("expires") or ""), ("Modified", str(row.get("modified") or "")[:10])]
    else:
        return None
    item["facts"] = [(k, v) for k, v in facts if v]
    item["app"] = True
    return item


GROUPINGS = {
    "contacts": (("letter", "A to Z"), ("org", "Organisation"), ("role", "Role"), ("tag", "Tag")),
    "finance": (("type", "Income and expenses"), ("account", "Account"), ("day", "Day"), ("none", "No grouping")),
}


def group(items: list[dict[str, Any]], app: str, mode: str, currency_of=None) -> list[dict[str, Any]]:
    """The list's sections for an application folder: contacts by letter, organisation, role or tag; transactions as a ledger
    (income, then expenses, then transfers, each with its total), by account or by day. One section, unnamed, when not grouped."""
    if mode == "none" or app not in GROUPINGS:
        return [{"name": "", "rows": items, "total": ""}]
    buckets: dict[str, list[dict[str, Any]]] = {}
    if app == "contacts":
        for i in items:
            if mode == "org":
                key = i.get("org") or ""
            elif mode == "role":
                key = i.get("role") or ""
            elif mode == "tag":
                key = (i.get("tags") or [""])[0]
            else:
                first = (i["title"] or "#")[:1].upper()
                key = first if first.isalpha() else "#"
            buckets.setdefault(key, []).append(i)
        named = sorted((k for k in buckets if k), key=str.lower)
        out = [{"name": k, "rows": buckets[k], "total": ""} for k in named]
        if "" in buckets:
            out.append({"name": "None", "rows": buckets[""], "total": ""})
        return out
    order = {"type": ["income", "expense", "transfer"]}.get(mode)
    names = {"income": "Income", "expense": "Expenses", "transfer": "Transfers"}
    for i in items:
        key = i.get("kind") if mode == "type" else (i["sub"].split(" · ")[0] if mode == "account" else i["updated"])
        buckets.setdefault(key or "", []).append(i)
    keys = [k for k in order if k in buckets] if order else sorted(buckets, reverse=mode == "day")
    out = []
    for k in keys:
        rows = buckets[k]
        total = ""
        if mode == "type" and k in ("income", "expense") and currency_of:
            total = finance_stats.format_money(sum(r["amount"] for r in rows), currency_of)
        out.append({"name": names.get(k, k) if mode == "type" else k, "rows": rows, "total": total})
    return out


def move(conn: sqlite3.Connection, picked: list[dict[str, str]], space: str, token: str | None) -> int:
    """Contacts and vault entries dropped on a space folder are filed in that space."""
    space = "" if space == "~" else space
    done = 0
    vault_ids = []
    for p in picked:
        if p.get("type") == "contact" and db.get_contact(conn, p.get("uid") or ""):
            tags.set_item_space(conn, "contact", p["uid"], space or None)
            done += 1
        elif p.get("type") == "vault":
            vault_ids.append(p.get("uid") or "")
    if vault_ids:
        from . import vault_service as vs
        from . import vault_session

        state = _vault(conn, token)
        if state is not None:
            done += sum(1 for u in vault_ids if vs.move_entry(state.db, u, space))
            vault_session.save(conn, state)
    return done
