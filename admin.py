"""Owner tools: a free "friends" list (no payment needed for their personal groups) and /usage to see how much
each group admin / user uses the bot."""
from __future__ import annotations

import html
import time

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

import playlists
from core import FOREVER, CHAT_ID, db, grant_pro, is_owner, pro_until, revoke_pro, ws_all, ws_row

router = Router()
PRIVATE = F.chat.type == "private"


def esc(s) -> str:
    return html.escape(str(s or ""), quote=False)


def _owner(m: Message) -> bool:
    return bool(m.from_user) and is_owner(m.from_user.id)


def who(uid: int) -> str:
    r = db.execute("SELECT username, name FROM users WHERE uid=?", (uid,)).fetchone()
    if r and r[0]:
        return f"@{esc(r[0])}"
    if r and r[1]:
        return f"{esc(r[1])} ({uid})"
    return str(uid)


def resolve(arg: str) -> int | None:
    arg = arg.strip()
    if arg.lstrip("-").isdigit():
        return int(arg)
    r = db.execute("SELECT uid FROM users WHERE lower(username)=?", (arg.lstrip("@").lower(),)).fetchone()
    return r[0] if r else None


def plan_label(uid: int) -> str:
    until = pro_until(uid)
    if until >= FOREVER:
        return "🤝 friend"
    if until > time.time():
        return "⭐ paid until " + time.strftime("%Y-%m-%d", time.gmtime(until))
    return "⛔ no plan"


@router.message(PRIVATE, Command("friend"))
async def cmd_friend(m: Message, command: CommandObject) -> None:
    if not _owner(m):
        return
    uid = resolve(command.args or "")
    if uid is None:
        return await m.answer("Usage: /friend <user id or @username>\nThe @username works only for people who already started the bot.\n"
                              "A friend can connect personal groups for free, forever. /unfriend removes it, /friends lists them.")
    grant_pro(uid, 0)
    await m.answer(f"🤝 {who(uid)} is a friend now: free personal groups, forever.", parse_mode="HTML")


@router.message(PRIVATE, Command("unfriend"))
async def cmd_unfriend(m: Message, command: CommandObject) -> None:
    if not _owner(m):
        return
    uid = resolve(command.args or "")
    if uid is None:
        return await m.answer("Usage: /unfriend <user id or @username>")
    revoke_pro(uid)
    await m.answer(f"✅ {who(uid)} is not a friend anymore (their groups pause unless they pay).", parse_mode="HTML")


@router.message(PRIVATE, Command("friends"))
async def cmd_friends(m: Message) -> None:
    if not _owner(m):
        return
    rows = db.execute("SELECT uid FROM plans WHERE until>=? ORDER BY uid", (FOREVER,)).fetchall()
    if not rows:
        return await m.answer("No friends yet. Add one with /friend <id or @username>.")
    await m.answer("🤝 <b>Friends</b> (free forever)\n" + "\n".join(f"• {who(r[0])}" for r in rows), parse_mode="HTML")


def _sum(days: int, kind: str, who_id: int | None = None) -> int:
    since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - (days - 1) * 86400))
    q, a = "SELECT COALESCE(SUM(n),0) FROM usage WHERE day>=? AND kind=?", [since, kind]
    if who_id is not None:
        q += " AND who=?"
        a.append(who_id)
    return db.execute(q, a).fetchone()[0]


@router.message(PRIVATE, Command("usage"))
async def cmd_usage(m: Message, command: CommandObject) -> None:
    """/usage [days]: how much the bot is used, per group (admin) and per user."""
    if not _owner(m):
        return
    a = (command.args or "").strip()
    days = int(a) if a.isdigit() and 1 <= int(a) <= 365 else 7
    since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - (days - 1) * 86400))
    users = db.execute("SELECT COUNT(DISTINCT who) FROM usage WHERE day>=? AND kind IN ('search','dl')", (since,)).fetchone()[0]
    out = [f"📊 <b>Usage · last {days} day(s)</b>",
           f"🔎 searches {_sum(days, 'search')} · 📥 downloads {_sum(days, 'dl')} · 🎶 songs synced {_sum(days, 'sync')} · "
           f"➕ added {_sum(days, 'add')} · 👤 active users {users}", "", "<b>Groups</b>"]
    groups = []
    for ws in ws_all():
        sync, add = _sum(days, "sync", ws), _sum(days, "add", ws)
        row = ws_row(ws)
        owner = row[1] if row else None
        title = row[2] if row else "main group"
        last = db.execute("SELECT MAX(day) FROM usage WHERE who=? AND kind IN ('sync','add')", (ws,)).fetchone()[0] or "-"
        try:
            pls = len(playlists.read_playlist_ids(ws))
        except Exception:
            pls = 0
        groups.append((sync + add, ws, title, owner, sync, add, pls, last))
    for _, ws, title, owner, sync, add, pls, last in sorted(groups, reverse=True)[:15]:
        who_s = f"{who(owner)} · {plan_label(owner)}" if owner else "owner"
        out.append(f"• <b>{esc(title)}</b> — {who_s}\n   🎶 {sync} synced · ➕ {add} · 📚 {pls} playlists · last {last}")
    if len(groups) == 1 and not db.execute("SELECT 1 FROM ws").fetchone():
        out.append("(no personal groups yet)")
    rows = db.execute("SELECT who, SUM(CASE WHEN kind='search' THEN n END), SUM(CASE WHEN kind='dl' THEN n END), SUM(n) "
                      "FROM usage WHERE day>=? AND kind IN ('search','dl') GROUP BY who ORDER BY SUM(n) DESC LIMIT 10",
                      (since,)).fetchall()
    out += ["", "<b>Top users</b>"]
    for uid, s, d, _ in rows:
        out.append(f"• {who(uid)} — 🔎 {s or 0} · 📥 {d or 0}")
    if not rows:
        out.append("• nothing yet")
    out.append("\n<i>Use /usage 30 for a month.</i>")
    await m.answer("\n".join(out), parse_mode="HTML")
