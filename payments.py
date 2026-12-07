"""Telegram Stars: a personal group (own playlists, artists, favorites, collections) is a paid feature.
Search, lyrics and song recognition stay free for everybody. The owner is never charged.

Flow: person adds the bot to a group (or taps "Connect my own group") -> not paid -> paywall text with a
"Pay ⭐" button -> invoice in Stars (currency XTR, no provider token) -> pre_checkout -> successful_payment ->
plan extended, the waiting group is connected. When the time runs out, the groups of that person pause
(data is kept) and wake up again after the next payment."""
from __future__ import annotations

import asyncio
import html
import time

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    CallbackQuery, InlineKeyboardButton as B, InlineKeyboardMarkup as KB, LabeledPrice, Message, PreCheckoutQuery,
)

from core import (
    FOREVER, PRO_DAYS, PRO_PRICE_STARS, USER_MAX_ARTISTS, USER_MAX_GROUPS, USER_MAX_PLAYLISTS, db, grant_pro,
    is_owner, is_pro, log, paywall_on, pro_until, revoke_pro,
)

router = Router()
PRIVATE = F.chat.type == "private"


def esc(s) -> str:
    return html.escape(str(s or ""), quote=False)


def period_en() -> str:
    return "forever" if PRO_DAYS <= 0 else f"{PRO_DAYS} days"


def period_fa() -> str:
    return "برای همیشه" if PRO_DAYS <= 0 else f"{PRO_DAYS} روز"


def paywall_text(uid: int | None = None) -> str:
    left = ""
    if uid and pro_until(uid) > time.time():
        left = "\n✅ " + status_line(uid) + "\n"
    return (
        f"⭐ <b>Personal group — {PRO_PRICE_STARS} Stars / {period_en()}</b>{left}\n"
        "Search, lyrics and song recognition are <b>free</b> for everyone. A personal group unlocks:\n"
        f"• 📁 Your own Topics group, managed by me\n"
        f"• 🎵 Up to {USER_MAX_PLAYLISTS} Spotify playlists, auto-synced into topics\n"
        f"• 🎤 Follow up to {USER_MAX_ARTISTS} artists with new-release alerts\n"
        "• ❤️ Favorites topic (react ❤️ on any song)\n"
        "• 🗂 Emoji collections (react 🔥 etc. to file songs into topics)\n"
        "• ➕ Songs you search can be added to the group in one tap\n"
        f"• Up to {USER_MAX_GROUPS} groups\n"
        "\n"
        f"⭐ <b>گروه شخصی — {PRO_PRICE_STARS} استار / {period_fa()}</b>\n"
        "جستجو، متن آهنگ و تشخیص آهنگ <b>رایگان</b> است. با پرداخت این‌ها را می‌گیرید:\n"
        f"• گروه تاپیک‌دار مخصوص خودتان که من مدیریتش می‌کنم\n"
        f"• تا {USER_MAX_PLAYLISTS} پلی‌لیست اسپاتیفای با همگام‌سازی خودکار\n"
        f"• دنبال کردن تا {USER_MAX_ARTISTS} خواننده و اعلان آهنگ‌های جدید\n"
        "• تاپیک علاقه‌مندی‌ها (با ری‌اکشن ❤️)\n"
        "• کالکشن‌های ایموجی (با ری‌اکشن 🔥 و ...)\n"
        "• اضافه کردن آهنگِ سرچ‌شده به گروه با یک کلیک\n"
        f"• تا {USER_MAX_GROUPS} گروه\n"
        "\nRefunds / پشتیبانی: /paysupport · /terms"
    )


def status_line(uid: int) -> str:
    u = pro_until(uid)
    if u >= FOREVER:
        return "Active forever / فعال برای همیشه"
    return f"Active until {time.strftime('%Y-%m-%d', time.gmtime(u))} / فعال تا همین تاریخ"


def pay_kb(label: str = "") -> KB:
    return KB(inline_keyboard=[[B(text=label or f"⭐ Pay {PRO_PRICE_STARS} Stars / پرداخت", callback_data="pay:buy")]])


async def offer(bot: Bot, uid: int, chat_id: int | None = None) -> None:
    """Show the paywall in private. chat_id = the group waiting to be connected (remembered for after payment)."""
    if chat_id:
        db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (f"pay_wait:{uid}", str(chat_id)))
        db.commit()
    try:
        await bot.send_message(uid, paywall_text(uid), reply_markup=pay_kb(), parse_mode="HTML")
    except Exception as e:
        log.info("cannot DM paywall to %s: %s", uid, e)


async def send_invoice(bot: Bot, uid: int) -> None:
    await bot.send_invoice(
        chat_id=uid, title="Tel Spot — personal group",
        description=f"Own Topics group with playlists, artists, favorites and collections for {period_en()}.",
        payload=f"pro:{uid}", currency="XTR", provider_token="",
        prices=[LabeledPrice(label=f"Personal group ({period_en()})", amount=PRO_PRICE_STARS)],
    )


@router.callback_query(F.data == "pay:buy")
async def on_buy(cb: CallbackQuery, bot: Bot) -> None:
    if is_owner(cb.from_user.id) or not paywall_on():
        return await cb.answer("Free for you ✅", show_alert=True)
    await cb.answer()
    await send_invoice(bot, cb.from_user.id)


@router.callback_query(F.data == "pay:info")
async def on_info(cb: CallbackQuery, bot: Bot) -> None:
    await cb.answer()
    await offer(bot, cb.from_user.id)


@router.message(PRIVATE, Command("buy", "pro", "upgrade"))
async def cmd_buy(m: Message, bot: Bot) -> None:
    if not paywall_on():
        return await m.answer("Personal groups are free right now ✅ / فعلاً رایگان است")
    if is_owner(m.from_user.id):
        return await m.answer("You are the owner: everything is free for you ✅")
    await offer(bot, m.from_user.id)


@router.pre_checkout_query()
async def on_pre_checkout(q: PreCheckoutQuery) -> None:
    ok = q.currency == "XTR" and (q.invoice_payload or "").startswith("pro:") and q.total_amount == PRO_PRICE_STARS
    await q.answer(ok=ok, error_message=None if ok else "The price changed, please open the payment again.")


@router.message(F.successful_payment)
async def on_paid(m: Message, bot: Bot) -> None:
    sp = m.successful_payment
    uid = m.from_user.id
    try:
        db.execute("INSERT INTO payments (uid, stars, charge_id, ts, days) VALUES (?,?,?,?,?)",
                   (uid, sp.total_amount, sp.telegram_payment_charge_id, int(time.time()), PRO_DAYS))
    except Exception:  # same charge delivered twice
        return
    until = grant_pro(uid, PRO_DAYS)
    db.commit()
    log.info("payment: %s paid %s stars", uid, sp.total_amount)
    until_txt = "forever" if until >= FOREVER else time.strftime("%Y-%m-%d", time.gmtime(until))
    text = f"✅ Thank you! Personal group active until <b>{until_txt}</b>.\nرسید پرداخت ثبت شد ✅"
    r = db.execute("SELECT value FROM meta WHERE key=?", (f"pay_wait:{uid}",)).fetchone()
    if r:
        db.execute("DELETE FROM meta WHERE key=?", (f"pay_wait:{uid}",))
        db.commit()
        import workspaces
        await m.answer(text, parse_mode="HTML")
        try:
            chat = await bot.get_chat(int(r[0]))
            await workspaces.evaluate(bot, int(r[0]), chat.title or str(r[0]), uid)
            return
        except Exception as e:
            log.info("waiting group not reachable after payment: %s", e)
    import ui
    await m.answer(text + "\nNow add me to your supergroup (with Topics) / حالا مرا به گروه خود اضافه کنید:",
                   parse_mode="HTML",
                   reply_markup=KB(inline_keyboard=[[B(text="➕ Connect my group", url=await ui.connect_url(bot))]]))
    # groups that were paused wake up by themselves: ws_ids() looks at the plan
    owner = _owner()
    if owner:
        try:
            await bot.send_message(owner, f"⭐ {sp.total_amount} Stars from {uid}")
        except Exception:
            pass


def _owner() -> int:
    from core import owner_id
    return owner_id()


@router.message(PRIVATE, Command("paysupport"))
async def cmd_paysupport(m: Message) -> None:
    await m.answer(
        "💬 <b>Payment support</b>\nProblem with a Stars payment? Send the owner a message with your Telegram "
        "payment receipt. Refunds are possible for payments that were not delivered. Buying via Telegram is "
        "handled by Telegram; I only receive the Stars.\n\n"
        "مشکل در پرداخت؟ رسید پرداخت را برای مدیر ربات بفرستید؛ پرداخت‌هایی که سرویسشان تحویل نشده برگردانده می‌شود.",
        parse_mode="HTML")


@router.message(PRIVATE, Command("terms"))
async def cmd_terms(m: Message) -> None:
    await m.answer(
        f"📄 <b>Terms</b>\n• {PRO_PRICE_STARS} Stars give a personal group for {period_en()}.\n"
        "• When the time ends your group is paused (your data stays) and resumes after you pay again.\n"
        "• Search, lyrics and recognition are free.\n• Songs come from public sources; use it responsibly.\n\n"
        f"شرایط: {PRO_PRICE_STARS} استار = گروه شخصی {period_fa()}. پس از پایان مدت گروه متوقف می‌شود (داده‌ها می‌مانند) "
        "و با پرداخت دوباره ادامه می‌یابد. جستجو، متن آهنگ و تشخیص آهنگ رایگان است.", parse_mode="HTML")


# ---------------------------------------------------------- owner commands
def _owner_only(m: Message) -> bool:
    return bool(m.from_user) and is_owner(m.from_user.id)


@router.message(PRIVATE, Command("grant"))
async def cmd_grant(m: Message, command: CommandObject) -> None:
    if not _owner_only(m):
        return
    a = (command.args or "").split()
    if not a or not a[0].lstrip("-").isdigit():
        return await m.answer("Usage: /grant <user id> [days]  (days 0 = forever, default PRO_DAYS)")
    days = int(a[1]) if len(a) > 1 and a[1].isdigit() else PRO_DAYS
    until = grant_pro(int(a[0]), days)
    await m.answer(f"✅ {a[0]} active until {'forever' if until >= FOREVER else time.strftime('%Y-%m-%d', time.gmtime(until))}")


@router.message(PRIVATE, Command("revoke"))
async def cmd_revoke(m: Message, command: CommandObject) -> None:
    if not _owner_only(m):
        return
    a = (command.args or "").strip()
    if not a.isdigit():
        return await m.answer("Usage: /revoke <user id>")
    revoke_pro(int(a))
    await m.answer(f"✅ {a}: personal groups paused")


@router.message(PRIVATE, Command("refund"))
async def cmd_refund(m: Message, command: CommandObject, bot: Bot) -> None:
    if not _owner_only(m):
        return
    cid = (command.args or "").strip()
    r = db.execute("SELECT uid, days, refunded FROM payments WHERE charge_id=?", (cid,)).fetchone()
    if not r or r[2]:
        return await m.answer("Usage: /refund <charge id> (see /payments). Unknown or already refunded.")
    try:
        await bot.refund_star_payment(user_id=r[0], telegram_payment_charge_id=cid)
    except Exception as e:
        return await m.answer(f"❌ {esc(e)}")
    db.execute("UPDATE payments SET refunded=1 WHERE charge_id=?", (cid,))
    db.commit()
    revoke_pro(r[0])
    await m.answer("✅ Refunded; that person's groups are paused.")


@router.message(PRIVATE, Command("payments"))
async def cmd_payments(m: Message) -> None:
    if not _owner_only(m):
        return
    rows = db.execute("SELECT uid, stars, charge_id, ts, refunded FROM payments ORDER BY id DESC LIMIT 15").fetchall()
    total = db.execute("SELECT COALESCE(SUM(stars),0) FROM payments WHERE refunded=0").fetchone()[0]
    act = db.execute("SELECT COUNT(*) FROM plans WHERE until>?", (int(time.time()),)).fetchone()[0]
    lines = [f"⭐ <b>Payments</b> · total {total} Stars · {act} active plan(s)"]
    for u, s, c, ts, rf in rows:
        lines.append(f"{time.strftime('%m-%d', time.gmtime(ts))} · {u} · {s}⭐{' (refunded)' if rf else ''}\n<code>{esc(c)}</code>")
    if not rows:
        lines.append("No payments yet.")
    await m.answer("\n".join(lines), parse_mode="HTML")


# ------------------------------------------------------------ expiry loop
async def expiry_loop(bot: Bot) -> None:
    """DM a reminder 2 days before a plan ends and a note when it ended (groups pause by themselves)."""
    while True:
        try:
            now = int(time.time())
            for uid, until in db.execute("SELECT uid, until FROM plans WHERE until<?", (now + 2 * 86400,)).fetchall():
                if until >= FOREVER:
                    continue
                stage = "end" if until <= now else "soon"
                key = f"remind:{uid}:{until}:{stage}"
                if db.execute("SELECT 1 FROM meta WHERE key=?", (key,)).fetchone():
                    continue
                db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, "1"))
                db.commit()
                if db.execute("SELECT 1 FROM ws WHERE owner_uid=?", (uid,)).fetchone():
                    txt = ("⏳ Your personal group ends in less than 2 days. Renew to keep it running."
                           if stage == "soon" else
                           "⏸ Your personal group is paused (data is kept). Renew to resume.")
                    try:
                        await bot.send_message(uid, txt, reply_markup=pay_kb())
                    except Exception:
                        pass
        except Exception as e:
            log.warning("expiry loop: %s", e)
        await asyncio.sleep(3600)
