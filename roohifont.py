"""Pure text helpers for the Roohi style (no bot imports, safe to import anywhere)."""
import html
import re

# ------------------------------------------------------------------ font
_MAP = dict(zip("abcdefghijklmnopqrstuvwxyz", "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ"))
_MAP.update({"ᴧ":"ᴀ", "є":"ᴇ", "η":"ɴ", "σ":"ᴏ", "ϻ":"ᴍ", "υ":"ᴜ", "ғ":"ꜰ"})
_TABLE = str.maketrans({**_MAP, **{k.upper(): v for k, v in _MAP.items() if k.isascii()}})

# parts of a string that must never be converted
_KEEP = re.compile(
    r"(<code>.*?</code>|<pre>.*?</pre>|<[^>]+>|&[#\w]+;|\{[^{}]*\}"
    r"|(?:https?|tg)://\S+|(?<![\w/])/[A-Za-z0-9_]+(?:@\w+)?|@\w+)",
    re.S,
)


def fancy(text) -> str:
    if text is None:
        return ""
    text = str(text)
    out, last = [], 0
    for m in _KEEP.finditer(text):
        out.append(text[last:m.start()].translate(_TABLE))
        out.append(m.group(0))
        last = m.end()
    out.append(text[last:].translate(_TABLE))
    return "".join(out)


def quote(text, expandable=False) -> str:
    tag = "<blockquote expandable>" if expandable else "<blockquote>"
    return f"{tag}{text}</blockquote>"


def _to_sec(t):
    try:
        return sum(int(x) * 60 ** i for i, x in enumerate(reversed(str(t).split(":"))))
    except Exception:
        return 0


def _fmt(sec):
    sec = max(0, int(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def nice_duration(dur):
    """'06:30' -> '6m 30s' (Roohi style)."""
    sec = _to_sec(dur)
    if not sec:
        return str(dur or "ʟɪᴠє")
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h:
        return fancy(f"{h}h {m}m {s}s")
    return fancy(f"{m}m {s}s" if m else f"{s}s")


def stream_type_label(video=None):
    """True -> '🎬 ᴠɪᴅєσ', anything else -> '🎵 ᴧᴜᴅɪσ'."""
    return f"🎬 {fancy('Video')}" if video else f"🎵 {fancy('Audio')}"


def player_caption(link, title, dur, user=None, video=None):
    title = html.escape(str(title or "Unknown")[:40])
    url = html.escape(str(link or ""), quote=True)
    track = f'<a href="{url}">{title}</a>' if url else title
    body = f"<b>{track}</b>\n{stream_type_label(video)}  ·  {nice_duration(dur)}"
    if user:
        body += f"\n{fancy('Requested by')}  {user}"
    return f"<b>♫  {fancy('Now playing')}  ✧</b>\n" + quote(body)


CLONE_URL = "https://t.me/clone_MUSICrobot"
CLONE_LABEL = fancy("✧ Tap to clone your bot ↗")
INTRO = fancy("Stream songs, videos, and live audio directly in your group voice chat.")


def start_caption(user, bot):
    return (
        f"<b>✧  {bot}  ♫</b>\n\n"
        f"{fancy('Hey')} {user}!\n"
        + quote(INTRO)
        + f"\n{fancy('Try')}  <code>/play Tum Hi Ho</code>\n"
        + f'<a href="{CLONE_URL}">@clone_MUSICrobot</a>  ·  {fancy("Tap to create your bot")}'
    )
