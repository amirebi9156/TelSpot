"""Persian interface. Each person picks English or فارسی (default: their Telegram language). Screens are
written in English; in private chats the text and button labels of a Persian reader are translated here
by phrase, so one place holds every translation."""
from __future__ import annotations

import re

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from core import db

FA: dict[str, str] = {
    # buttons
    "Search songs & artists": "جستجوی آهنگ و خواننده", "Recent searches": "جستجوهای اخیر",
    "Playlists": "پلی‌لیست‌ها", "Artists": "خواننده‌ها", "Favorites": "علاقه‌مندی‌ها", "Lyrics": "متن آهنگ",
    "Collections": "کالکشن‌ها", "Status": "وضعیت", "Settings": "تنظیمات ربات", "My settings": "تنظیمات من",
    "Recommended group": "گروه پیشنهادی", "My groups": "گروه‌های من", "Connect my own group": "اتصال گروه خودم",
    "Connect another group": "اتصال گروه دیگر", "Get my own group": "گرفتن گروه شخصی", "Menu": "منو",
    "Identify the song": "شناسایی آهنگ", "More results": "نتایج بیشتر", "Search by lyrics": "جستجو با متن",
    "Clear": "پاک کردن", "Top songs": "آهنگ‌های برتر", "Albums": "آلبوم‌ها", "Add playlist": "افزودن پلی‌لیست",
    "All on this page": "همه‌ی این صفحه", "Whole album": "کل آلبوم", "Following": "دنبال می‌شود",
    "Find & follow an artist": "پیدا کردن و دنبال کردن خواننده", "Follow · auto-send new songs": "دنبال کردن · ارسال خودکار آهنگ‌های جدید",
    "Cancel": "لغو", "Save": "ذخیره", "Open the bot for lyrics": "باز کردن ربات برای متن آهنگ", "Open the bot": "باز کردن ربات",
    "Retry failed": "تلاش دوباره ناموفق‌ها", "Check connections": "بررسی اتصال‌ها", "New collection": "کالکشن جدید",
    "Join the group first": "اول عضو گروه شوید", "for new songs": "برای آهنگ‌های جدید", "Follow": "دنبال کردن",
    # texts
    "Your music, in Telegram.": "موسیقی شما، در تلگرام.", "Group:": "گروه:",
    "Find songs and lyrics right here. Want your own playlists, new-release alerts and favorites? Connect a group of yours (a supergroup with Topics).":
        "آهنگ و متن آهنگ را همین‌جا پیدا کنید. پلی‌لیست، اعلان آهنگ جدید و علاقه‌مندی‌های خودتان را می‌خواهید؟ یک گروه خودتان را وصل کنید (سوپرگروه با تاپیک).",
    "Tap one to search it again.": "روی هرکدام بزنید تا دوباره جستجو شود.",
    "Nothing yet. Search for a song and it shows up here.": "هنوز چیزی نیست. یک آهنگ جستجو کنید تا اینجا بیاید.",
    "more results": "نتایج بیشتر", "Deezer catalog. Tap a song to get it here.": "کاتالوگ Deezer. روی آهنگ بزنید تا همین‌جا بگیرید.",
    "best match": "بهترین تطابق", "Not the one? Try: Artist - Title": "این نبود؟ این‌طوری بنویسید: خواننده - آهنگ",
    "Deezer catalog (I fetch the audio for you)": "کاتالوگ Deezer (فایل صوتی را من برایتان می‌گیرم)",
    "matched by lyrics": "پیدا شده با متن آهنگ", "found on YouTube": "پیدا شده در یوتیوب",
    "your link: downloaded straight from that page (beats, remixes, anything the catalog lacks)":
        "لینک شما: مستقیم از همان صفحه دانلود می‌شود (بیت، ریمیکس و هرچه در کاتالوگ نیست)",
    "Tap a song to get it here · 👥 adds it to the group.": "روی آهنگ بزنید تا همین‌جا بگیرید · 👥 آن را به گروه اضافه می‌کند.",
    "Tap a song to get it here.": "روی آهنگ بزنید تا همین‌جا بگیرید.",
    "Nothing found for": "چیزی پیدا نشد برای",
    "Try: Artist - Title, fewer words, or send a voice message / music file / Instagram link.":
        "این‌ها را امتحان کنید: خواننده - آهنگ، کلمات کمتر، یا ویس / فایل موسیقی / لینک اینستاگرام بفرستید.",
    "Deezer songs whose lyrics contain these words.": "آهنگ‌های Deezer که متنشان این کلمات را دارد.",
    "No group connected yet.": "هنوز گروهی وصل نشده.",
    "You have no group connected yet. Add me to your own supergroup (with Topics) to use this.":
        "هنوز گروهی وصل نکرده‌اید. مرا به سوپرگروه (با تاپیک) خودتان اضافه کنید.",
    "My settings": "تنظیمات من", "Language": "زبان", "Lyrics translation": "ترجمه متن آهنگ",
    "English only": "فقط انگلیسی", "English + Persian": "انگلیسی + فارسی", "Remember my searches": "ذخیره جستجوهایم",
    "Saved": "ذخیره شد", "Stop remembering": "ذخیره نکن",
    "Lyrics are sent to you in private, so the group stays clean.": "متن آهنگ در خصوصی برایتان فرستاده می‌شود تا گروه شلوغ نشود.",
    "Your preferences. They only change what you see.": "ترجیحات شما. فقط چیزی را که خودتان می‌بینید عوض می‌کند.",
}
from i18n_fa import EXTRA  # noqa: E402

FA.update(EXTRA)
EXACT = {"on": "روشن", "off": "خاموش", "optional": "اختیاری", "mandatory": "اجباری",
         "open to everyone": "باز برای همه", "secret question required": "نیازمند سؤال مخفی",
         "English only": "فقط انگلیسی", "English + Persian": "انگلیسی + فارسی"}  # only when a whole <b>..</b> says exactly this
def _multi(k: str) -> bool:
    """Plain message text only uses phrases (several words), so a lone word inside a lyric or a title is safe."""
    return k != k.strip() or " " in k.strip() or k.endswith(":") or "(" in k or k.startswith(" ")


_RE = re.compile("(?<![A-Za-z])(" + "|".join(re.escape(k) for k in sorted(FA, key=len, reverse=True)) + ")(?![A-Za-z])")
_RE_MULTI = re.compile("(?<![A-Za-z])(" + "|".join(re.escape(k) for k in sorted((k for k in FA if _multi(k)), key=len, reverse=True)) + ")(?![A-Za-z])")
_BOLD = re.compile(r"<b>(.*?)</b>", re.S)
_USER = re.compile(r"(<a [^>]*>.*?</a>|<code>.*?</code>)", re.S)  # names and links are never translated
SKIP_CB = ("t:", "g:", "w:", "wg:", "a:", "at:", "ab:", "al:", "hq:", "lg:", "sw:", "pl:rm", "ar:rm", "co:rm", "f:", "fc:", "cfg:g:", "cfg:gd:")


def lang(uid: int | None) -> str:
    if not uid:
        return "en"
    r = db.execute("SELECT value FROM meta WHERE key=?", (f"pref:{uid}:lang",)).fetchone()
    return r[0] if r else "en"


def set_lang(uid: int, code: str) -> None:
    db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (f"pref:{uid}:lang", code))
    db.commit()


def init_lang(uid: int, language_code: str | None) -> None:
    """First contact: a Telegram client in Persian gets the Persian interface (changeable in My settings)."""
    if db.execute("SELECT 1 FROM meta WHERE key=?", (f"pref:{uid}:lang",)).fetchone():
        return
    set_lang(uid, "fa" if (language_code or "").lower().startswith("fa") else "en")


def hist_on(uid: int) -> bool:
    r = db.execute("SELECT value FROM meta WHERE key=?", (f"pref:{uid}:hist",)).fetchone()
    return not r or r[0] != "0"


def set_hist(uid: int, on: bool) -> None:
    db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (f"pref:{uid}:hist", "1" if on else "0"))
    db.commit()


def fa(text: str) -> str:
    """Translate the fixed phrases of a screen. Text in <b>..</b> is only touched when it is a known heading
    (it may be a song or a search query); links and <code> are left alone."""
    if not text:
        return text

    if text.strip() in FA:  # a whole short text (alert, button) is exactly one phrase
        return FA[text.strip()]

    def tr(plain: str) -> str:
        return _RE_MULTI.sub(lambda m: FA[m.group(1)], plain)

    def bold(m: re.Match) -> str:
        inner = m.group(1)
        if inner in EXACT:
            return f"<b>{EXACT[inner]}</b>"
        return f"<b>{FA[inner] if inner in FA else inner}</b>"

    parts = _USER.split(_BOLD.sub(lambda m: "\x00" + bold(m) + "\x01", text))
    out = []
    for i, part in enumerate(parts):
        if i % 2:  # a link / code block
            out.append(part)
        else:  # bold blocks were wrapped in \x00..\x01 and are already final
            chunks = re.split("(\x00.*?\x01)", part, flags=re.S)
            out.append("".join(c[1:-1] if c.startswith("\x00") else tr(c) for c in chunks))
    return "".join(out)


def fa_button(b: InlineKeyboardButton) -> InlineKeyboardButton:
    if (b.callback_data or "").startswith(SKIP_CB):
        return b
    return b.model_copy(update={"text": _RE.sub(lambda m: FA[m.group(1)], b.text)})


def _skip(text: str) -> bool:
    """Lyrics and other long free text must never be touched."""
    return len(text) > 1500 or (text.startswith("🎵 ") and not text.startswith("🎵 <b>"))


def tx(uid: int | None, text: str, markup=None):
    """(text, markup) translated for a Persian reader, unchanged for everybody else."""
    if lang(uid) != "fa":
        return text, markup
    if isinstance(markup, InlineKeyboardMarkup):
        rows = [[fa_button(b) if isinstance(b, InlineKeyboardButton) else b for b in row]
                for row in markup.inline_keyboard]
        markup = InlineKeyboardMarkup(inline_keyboard=rows)
    return (text if _skip(text or "") else fa(text)), markup


# ---------------------------------------------------------------- every outgoing message
import contextvars  # noqa: E402

CUR: contextvars.ContextVar[int] = contextvars.ContextVar("cur_uid", default=0)
TEXT_METHODS = ("SendMessage", "EditMessageText", "EditMessageReplyMarkup")


def localize(method) -> None:
    """Translate an outgoing call in place when it goes to a Persian reader in private (alerts: whoever pressed)."""
    name = type(method).__name__
    if name == "AnswerCallbackQuery":
        uid = CUR.get()
        if method.text:
            method.text, _ = tx(uid, method.text)
        return
    if name not in TEXT_METHODS:
        return
    chat = getattr(method, "chat_id", None)
    if not isinstance(chat, int) or chat <= 0:
        return
    if hasattr(method, "text"):
        method.text, method.reply_markup = tx(chat, method.text, method.reply_markup)
    else:
        _, method.reply_markup = tx(chat, "", method.reply_markup)


from aiogram import Bot  # noqa: E402


class TelBot(Bot):
    async def __call__(self, method, request_timeout=None):
        try:
            localize(method)
        except Exception:  # a translation problem must never stop a message
            pass
        return await super().__call__(method, request_timeout=request_timeout)
