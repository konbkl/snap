"""Roohi-style UI kit shared by the main bot and every clone.

    from RoohiClone.utils.roohi import fancy, btn, rows_to_kb, player_markup, quote

* fancy()          -> small-caps font (ᴀ ᴇ ᴏ ɴ ...) that keeps HTML, links,
                      {placeholders}, /commands and @mentions untouched
* btn()            -> InlineKeyboardButton with a consistent action colour
* player_markup()  -> now-playing keyboard (progress bar, ▷ II ↻ ‣‣I ▢,
                      seek, autoplay, close, clone)
* thumbnails on/off per chat (/nothumb)
"""

import random
import re

from pyrogram.enums import ButtonStyle
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

import config

# ------------------------------------------------------------------ colours
STYLES = (ButtonStyle.PRIMARY, ButtonStyle.SUCCESS, ButtonStyle.DANGER)


def rstyle():
    return random.choice(STYLES)


from roohifont import fancy, quote, nice_duration, player_caption, _to_sec, _fmt  # noqa: F401


# ------------------------------------------------------------------ buttons
def btn(text, cb=None, url=None, user_id=None, style=None, font=True, **extra):
    kw = {"text": fancy(text) if font else str(text), "style": style or rstyle()}
    if url:
        kw["url"] = url
    elif user_id:
        kw["user_id"] = int(user_id)
    else:
        kw["callback_data"] = cb or "roohi_none"
    # premium icons only when explicitly enabled (they fail for normal bots)
    icon = extra.pop("icon_custom_emoji_id", None)
    if icon and getattr(config, "BUTTON_ICONS", False):
        kw["icon_custom_emoji_id"] = str(icon)
    return InlineKeyboardButton(**kw)


def rows_to_kb(rows):
    return InlineKeyboardMarkup(rows)


def tg_link(val, fallback=None):
    """'@chat', 'chat', 't.me/chat' or full url -> https url."""
    if not val or str(val).strip().lower() in ("", "none"):
        return fallback or config.SUPPORT_CHAT
    val = str(val).strip()
    if " " in val:  # e.g. "No support chat set."
        return fallback or config.SUPPORT_CHAT
    if val.startswith(("https://", "http://", "tg://")):
        return val
    if val.startswith("t.me/"):
        return "https://" + val
    return f"https://t.me/{val.lstrip('@')}"


# ------------------------------------------------------------------ player
SEEK_STEP = 15


def progress_bar(played, dur, size=9):
    p, d = _to_sec(played), _to_sec(dur)
    pos = min(size, max(0, int(size * p / d))) if d else 0
    wave = "▂▄▆▃▇▅▂▅▃"
    line = wave[:pos] + "●" + "┄" * (size - pos)
    return f"{_fmt(p)} {line} {_fmt(d) if d else dur}"


def _autoplay_state(chat_id):
    try:
        from RoohiClone.utils.database.database import autoplay
        return bool(autoplay.get(int(chat_id), False))
    except Exception:
        return False


def _now(chat_id):
    try:
        from RoohiClone.misc import db
        q = db.get(int(chat_id))
        if q:
            return q[0].get("played", 0), q[0].get("dur", "00:00")
    except Exception:
        pass
    return 0, "00:00"


from roohifont import CLONE_LABEL, CLONE_URL, player_font


def _player_btn(text, *args, font=True, **kwargs):
    kwargs.setdefault("style", ButtonStyle.PRIMARY)
    return btn(player_font(text) if font else text, *args, font=False, **kwargs)


def clone_button():
    return _player_btn(CLONE_LABEL, url=CLONE_URL, style=ButtonStyle.SUCCESS)




def player_markup(_=None, chat_id=0, played=None, dur=None, **__):
    """Main now-playing keyboard. Returns a list of rows."""
    if played is None or dur is None:
        p, d = _now(chat_id)
        played = p if played is None else played
        dur = d if dur is None else dur
    rows = []
    if _to_sec(dur):
        rows.append([_player_btn(progress_bar(played, dur), cb="GetTimer", font=False)])
    rows.append([
        _player_btn(f"−{SEEK_STEP}s", cb=f"ADMIN SeekBack|{chat_id}"),
        _player_btn("Ⅱ Pause", cb=f"ADMIN Pause|{chat_id}"),
        _player_btn("▶ Resume", cb=f"ADMIN Resume|{chat_id}", style=ButtonStyle.SUCCESS),
        _player_btn(f"+{SEEK_STEP}s", cb=f"ADMIN SeekForward|{chat_id}"),
    ])
    rows.append([
        _player_btn("↻ Replay", cb=f"ADMIN Replay|{chat_id}"),
        _player_btn("Skip ▸", cb=f"ADMIN Skip|{chat_id}"),
        _player_btn("■ Stop", cb=f"ADMIN Stop|{chat_id}", style=ButtonStyle.DANGER),
    ])
    ap = _autoplay_state(chat_id)
    rows.append([
        _player_btn("Auto · " + ("On" if ap else "Off"), cb=f"ADMIN Autoplay|{chat_id}",
            style=ButtonStyle.SUCCESS if ap else ButtonStyle.PRIMARY),
        _player_btn("× Close", cb="close"),
    ])
    rows.append([clone_button()])
    return rows


def current_markup(_, chat_id, message=None):
    return player_markup(_, chat_id)


async def seek_player(chat_id, delta=None, to=None):
    """Seek the running stream. Returns (ok, text)."""
    from RoohiClone import YouTube
    from RoohiClone.core.call import ROOHI
    from RoohiClone.misc import db

    playing = db.get(chat_id)
    if not playing:
        return False, fancy("Nothing is playing.")
    total = int(playing[0].get("seconds", 0) or 0)
    played = int(playing[0].get("played", 0) or 0)
    if total == 0:
        return False, fancy("Can't seek a live stream.")
    target = to if to is not None else played + delta
    target = max(0, min(target, total - 3))
    file_path = playing[0].get("file", "")
    if playing[0].get("speed_path"):
        file_path = playing[0]["speed_path"]
    elif "vid_" in file_path:
        n, file_path = await YouTube.video(playing[0]["vidid"], True)
        if n == 0:
            return False, fancy("Seek failed, try again.")
    elif "index_" in file_path:
        file_path = playing[0]["vidid"]
    try:
        await ROOHI.seek_stream(chat_id, file_path, _fmt(target),
                                 playing[0].get("dur", "00:00"),
                                 playing[0].get("streamtype", "audio"))
    except Exception:
        return False, fancy("Seek failed, try again.")
    if db.get(chat_id):
        db[chat_id][0]["played"] = target
    return True, f"⏱ {_fmt(target)} / {playing[0].get('dur', '')}"


# ------------------------------------------------------------------ thumbnail on/off
_thumb_cache = {}


def _thumbdb():
    from RoohiClone.core.mongo import mongodb
    return mongodb.thumbmode


async def is_thumb_on(chat_id) -> bool:
    chat_id = int(chat_id)
    if chat_id not in _thumb_cache:
        try:
            doc = await _thumbdb().find_one({"chat_id": chat_id})
            _thumb_cache[chat_id] = not bool(doc and doc.get("off"))
        except Exception:
            _thumb_cache[chat_id] = True
    return _thumb_cache[chat_id]


async def set_thumb(chat_id, on: bool):
    chat_id = int(chat_id)
    _thumb_cache[chat_id] = on
    try:
        if on:
            await _thumbdb().delete_one({"chat_id": chat_id})
        else:
            await _thumbdb().update_one({"chat_id": chat_id}, {"$set": {"off": True}}, upsert=True)
    except Exception:
        pass


async def send_card(client, chat_id=None, photo=None, caption="", reply_markup=None, **kw):
    """Drop-in for client.send_photo() on now-playing cards.
    Respects /nothumb and falls back to a text message if the photo fails."""
    kw.pop("has_spoiler", None)
    if isinstance(photo, (list, tuple)):
        photo = random.choice(photo) if photo else None
    if photo and await is_thumb_on(chat_id):
        try:
            return await client.send_photo(chat_id, photo=photo, caption=caption,
                                           reply_markup=reply_markup, **kw)
        except Exception as e:
            print(f"[ROOHI] photo card failed, sending text: {e}")
    return await client.send_message(chat_id, caption, reply_markup=reply_markup,
                                     disable_web_page_preview=True)


send_player = send_card


# ------------------------------------------------------------------ player buttons
async def player_action(client, cq, _, command, chat_id):
    """Handles the Roohi player buttons (permission checks are done by the caller).
    Returns True when the command was handled here."""
    from RoohiClone.core.call import ROOHI
    from RoohiClone.misc import db
    from RoohiClone.utils.database import (
        autoplay_off, autoplay_on, get_loop, is_autoplay_on, is_music_playing,
        music_off, music_on, set_loop,
    )

    mention = cq.from_user.mention
    base_cmd = str(command).partition(":")[0]

    async def refresh():
        try:
            await cq.edit_message_reply_markup(InlineKeyboardMarkup(current_markup(_, chat_id, cq.message)))
        except Exception:
            pass

    # Old player messages may still contain retired buttons.
    if base_cmd in {"More", "Back", "EqPanel", "TrackMode", "EqSet", "VolPanel",
                    "VolBack", "VolSet", "AudioReset", "Mute", "Unmute", "Loop", "Thumb"}:
        await cq.answer(fancy("Player updated"))
        await refresh()
        return True

    if command in ("Pause", "Resume"):
        pause = command == "Pause"
        action = ROOHI.pause_stream if pause else ROOHI.resume_stream
        if not await action(chat_id):
            await cq.answer(fancy("Playback did not change. Check the voice chat."), show_alert=True)
            return True
        try:
            await cq.answer(fancy("Stream paused" if pause else "Stream resumed"))
        except Exception:
            pass
        try:
            await cq.message.reply_text(_["admin_2" if pause else "admin_4"].format(mention))
        except Exception:
            pass
        return True

    if command in ("Stop", "End"):
        await cq.answer(fancy("Stream stopped."))
        await ROOHI.stop_stream(chat_id)
        await set_loop(chat_id, 0)
        try:
            await cq.message.reply_text(_["admin_5"].format(mention))
            await cq.message.delete()
        except Exception:
            pass
        return True

    if command == "Autoplay":
        if await is_autoplay_on(chat_id):
            await autoplay_off(chat_id)
            await cq.answer(fancy("Autoplay disabled"), show_alert=False)
        else:
            await autoplay_on(chat_id)
            await cq.answer(fancy("Autoplay enabled"), show_alert=False)
        await refresh()
        return True

    if command in ("SeekBack", "SeekForward", "1", "2"):
        delta = -SEEK_STEP if command in ("SeekBack", "1") else SEEK_STEP
        ok, text = await seek_player(chat_id, delta=delta)
        await cq.answer(text, show_alert=not ok)
        if ok:
            await refresh()
        return True

    if command == "Replay":
        ok, text = await seek_player(chat_id, to=0)
        await cq.answer(fancy("Replaying from start ↻") if ok else text, show_alert=not ok)
        if ok:
            await refresh()
        return True

    if command == "Skip":
        if not db.get(chat_id):
            return await cq.answer(fancy("Queue is empty."), show_alert=True) or True
        await cq.answer(fancy("Skipped ‣‣I"))
        await set_loop(chat_id, 0)
        try:
            await cq.message.delete()
        except Exception:
            pass
        clients = await ROOHI.get_active_clients(chat_id)
        await ROOHI.change_stream(clients[0] if clients else ROOHI.one, chat_id)
        return True

    try:
        await cq.answer()
    except Exception:
        pass
    return False


# ------------------------------------------------------------------ live progress updater
_last = {}


async def refresh_players():
    """One loop for main + clones: keeps the progress bar / autoplay label fresh."""
    import asyncio
    from pyrogram.errors import FloodWait
    from RoohiClone.misc import db
    from RoohiClone.utils.database import get_active_chats, is_music_playing

    while True:
        await asyncio.sleep(10)
        try:
            chats = await get_active_chats()
        except Exception:
            continue
        for chat_id in chats:
            try:
                if not await is_music_playing(chat_id):
                    continue
                q = db.get(chat_id)
                if not q or not int(q[0].get("seconds", 0) or 0):
                    continue
                mystic = q[0].get("mystic")
                if not mystic:
                    continue
                key = (mystic.chat.id, mystic.id)
                stamp = (int(q[0].get("played", 0)) // 10, _autoplay_state(chat_id))
                if _last.get(key) == stamp:
                    continue
                _last[key] = stamp
                await mystic.edit_reply_markup(InlineKeyboardMarkup(current_markup(None, chat_id, mystic)))
            except FloodWait as e:
                await asyncio.sleep(min(int(e.value), 30))
            except Exception:
                continue
        if len(_last) > 2000:
            _last.clear()


_started = False


def start_refresher():
    global _started
    if _started:
        return
    _started = True
    import asyncio
    try:
        asyncio.get_event_loop().create_task(refresh_players())
    except Exception:
        _started = False


# ------------------------------------------------------------------ help menu
CLONE_HIDDEN = ("restrict",)  # these commands only exist on the main bot


def help_markup(is_clone=False, show_clone_settings=False, back_cb=None):
    from strings.roohihelp import SECTIONS

    keys = [k for k in SECTIONS if not (is_clone and k in CLONE_HIDDEN)]
    rows, row = [], []
    for k in keys:
        row.append(btn(SECTIONS[k][0], cb=f"roohihelp {k}"))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    if is_clone:
        if show_clone_settings:
            rows.append([btn("⚙️ Clone Settings", cb="roohihelp csettings")])
    else:
        rows.append([btn("Clone Feature", cb="roohihelp clonefeat")])
    rows.append([btn("⟵", cb=back_cb or ("settingsback_home" if is_clone else "roohi_home"), font=False)])
    return InlineKeyboardMarkup(rows)


def back_markup(cb="roohihelp home"):
    return InlineKeyboardMarkup([[btn("⟵", cb=cb, font=False)]])


def clone_settings_markup():
    from strings.roohihelp import CLONE_SETTINGS

    keys = list(CLONE_SETTINGS)
    rows = []
    for i in range(0, len(keys), 2):
        rows.append([btn(CLONE_SETTINGS[k][0], cb=f"roohihelp {k}") for k in keys[i:i + 2]])
    rows.append([btn("⟵", cb="roohihelp home", font=False)])
    return InlineKeyboardMarkup(rows)


async def roohi_edit(cq, text, markup):
    """Edit a menu message whether it is a photo/video (caption) or plain text."""
    from pyrogram.errors import MessageNotModified

    m = cq.message
    try:
        if m.photo or m.video or m.animation or m.document:
            await cq.edit_message_caption(text, reply_markup=markup)
        else:
            await cq.edit_message_text(text, reply_markup=markup, disable_web_page_preview=True)
    except MessageNotModified:
        pass


async def help_router(client, cq, key, is_clone, is_owner, support_link):
    """Shared handler for 'roohihelp <key>' callbacks."""
    from strings.roohihelp import (CLONE_FEATURE, CLONE_SETTINGS,
                                  CLONE_SETTINGS_HOME, HELP_HOME, SECTIONS)
    try:
        await cq.answer()
    except Exception:
        pass
    if key == "home":
        return await roohi_edit(cq, HELP_HOME.format(support_link),
                               help_markup(is_clone, is_owner))
    if key in SECTIONS:
        return await roohi_edit(cq, SECTIONS[key][1], back_markup())
    if key == "clonefeat" and not is_clone:
        return await roohi_edit(cq, CLONE_FEATURE, back_markup())
    if key == "csettings" and is_clone:
        if not is_owner:
            return await cq.answer(fancy("Only the bot owner can open this."), show_alert=True)
        return await roohi_edit(cq, CLONE_SETTINGS_HOME, clone_settings_markup())
    if key in CLONE_SETTINGS and is_clone:
        if not is_owner:
            return await cq.answer(fancy("Only the bot owner can open this."), show_alert=True)
        markup = back_markup("roohihelp csettings")
        if key == "c_string":
            markup.inline_keyboard.insert(0, [
                btn("Remove assistant", cb="assistant_remove:ask", style=ButtonStyle.DANGER)
            ])
        return await roohi_edit(cq, CLONE_SETTINGS[key][1], markup)


# ------------------------------------------------------------------ start buttons
def community_row(channel=None, support=None, updates_label="Updates ↗", support_label="Support ↗"):
    row = []
    for label, link, fallback in (
        (updates_label, channel, config.SUPPORT_CHANNEL),
        (support_label, support, config.SUPPORT_CHAT),
    ):
        if label and label != "HIDDEN":
            row.append(btn(label, url=tg_link(link, fallback)))
    return row


def main_start_markup(bot_username):
    return InlineKeyboardMarkup([
        [btn("✧₊ Add me to your chat ₊✧", url=f"https://t.me/{bot_username}?startgroup=true")],
        [btn("Help & Commands", cb="settings_back_helper")],
        [btn("Updates", url=config.SUPPORT_CHANNEL), btn("Support", url=config.SUPPORT_CHAT)],
        [btn("How to clone", cb="roohihelp clonefeat")],
    ])


def thumb_markup(chat_id):
    return InlineKeyboardMarkup([
        [btn("Enable", cb=f"roohithumb on|{chat_id}"), btn("Disable", cb=f"roohithumb off|{chat_id}")],
        [btn("Close", cb="close")],
    ])


def thumb_text(on: bool):
    state = fancy("Enabled") if on else fancy("Disabled")
    return (
        f"⦿ <b><u>{fancy('Thumbnail settings')} :</u></b>\n\n"
        f"<blockquote>🎨 <b>{fancy('Album art display')} :</b> {state}</blockquote>\n"
        f"<blockquote expandable>• <b>{fancy('Enable')}</b> : {fancy('display artwork with stream info.')}\n"
        f"• <b>{fancy('Disable')}</b> : {fancy('send pure text-based updates.')}\n"
        f"• <b>{fancy('Close')}</b> : {fancy('dismiss the configuration.')}\n\n"
        f"❏ {fancy('Settings are saved individually per chat.')}</blockquote>"
    )


# ------------------------------------------------------------------ clone owner filter
async def _clone_owner_check(_, client, update):
    user = getattr(update, "from_user", None)
    if not user:
        return False
    if user.id == config.OWNER_ID:
        return True
    try:
        from RoohiClone.utils.database.clonedb import get_owner_id_from_db
        me = client.me or await client.get_me()
        return user.id == await get_owner_id_from_db(me.id)
    except Exception:
        return False


def _make_owner_filter():
    from pyrogram import filters as _f
    return _f.create(_clone_owner_check, "CloneOwner")


clone_owner = _make_owner_filter()
