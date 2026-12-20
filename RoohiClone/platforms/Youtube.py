import asyncio
import glob
import html
import logging
import os
import random
import re
from pathlib import Path
from typing import Union

from dotenv import dotenv_values
import aiohttp
import yt_dlp
from pyrogram.enums import MessageEntityType
from pyrogram.types import Message

try:
    from py_yt import Playlist, VideosSearch
except ImportError:
    from youtubesearchpython.__future__ import Playlist, VideosSearch

# ----------------- CONFIGURATION -----------------
DOWNLOAD_DIR = "downloads"
LOGGER = logging.getLogger("RoohiClone")

# Keep local API defaults outside the Git checkout, even across pulls.
_key_file = Path.home() / ".config" / "roohiclone" / "youtube.env"
_local_keys = dotenv_values(_key_file, interpolate=False) if _key_file.is_file() else {}


def _api_key(name, default=""):
    return (os.getenv(name) or "").strip() or (_local_keys.get(name) or "").strip() or default


# 1. Shruti API (2 keys raced in parallel)
SHRUTI_API_URL = (os.getenv("SHRUTI_API_URL") or "https://api.shrutibots.in").rstrip("/")
_DEFAULT_SHRUTI_KEYS = "ShrutiBots8bZI7d9QPrIxVs4dlcvH,ShrutiBotsBiS8Dav4LfWKkhi83I7w"
SHRUTI_API_KEYS = [
    k.strip()
    for k in _api_key("SHRUTI_API_KEYS", _DEFAULT_SHRUTI_KEYS).split(",")
    if k.strip()
]

# 2. Ritesh API (raced in parallel with Shruti)
RITESH_API_URL = os.environ.get("RITESH_API_URL", "https://yt.riteshyt.in").rstrip("/")
RITESH_API_KEY = _api_key("RITESH_API_KEY", "riteshpermanent_6e2e564b3b37175d82acfce7")

# 3. JioSaavn API (Strict-matched 320kbps fallback for audio)
JIOSAAVN_API_URL = os.environ.get("JIOSAAVN_API_URL", "https://zwave-api.vercel.app").rstrip("/")

_YT_API_KEY = _api_key("YT_INNERTUBE_KEY", "AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8")
_YT_SEARCH_URL = "https://www.youtube.com/youtubei/v1/search"
if _YT_API_KEY:
    _YT_SEARCH_URL += f"?key={_YT_API_KEY}"
_YT_CONTEXT = {"client": {"clientName": "WEB", "clientVersion": "2.20240229.01.00", "hl": "en"}}
_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")

_SESSION: aiohttp.ClientSession | None = None


async def _get_session() -> aiohttp.ClientSession:
    global _SESSION
    if _SESSION is None or _SESSION.closed:
        connector = aiohttp.TCPConnector(limit=64, ttl_dns_cache=300)
        _SESSION = aiohttp.ClientSession(connector=connector)
    return _SESSION


def time_to_seconds(time_str) -> int:
    if not time_str or str(time_str).upper() == "LIVE":
        return 0
    try:
        return sum(int(x) * (60**i) for i, x in enumerate(reversed(str(time_str).strip().split(":"))))
    except Exception:
        return 0


def get_safe_filename(title: str, default_id: str) -> str:
    if not title:
        return default_id
    return re.sub(r'[\\/*?:"<>|]', "", title).strip()[:120] or default_id


def extract_video_id(link: str) -> str:
    if not link:
        return ""
    if _YT_ID_RE.match(link.strip()):
        return link.strip()
    m = re.search(r"(?:v=|youtu\.be/|/shorts/|/live/|/embed/)([A-Za-z0-9_-]{11})", link)
    if m:
        return m.group(1)
    if "youtu.be/" in link:
        return link.split("youtu.be/")[1].split("?")[0]
    if "v=" in link:
        return link.split("v=")[1].split("&")[0]
    return link


async def _async_run(func, *args, **kwargs):
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: func(*args, **kwargs))


def _find_cookie_file() -> str | None:
    for folder in (Path("RoohiClone/assets"), Path("cookies")):
        if folder.is_dir():
            txts = [p for p in folder.iterdir() if p.is_file() and p.suffix == ".txt"]
            if txts:
                return str(random.choice(txts))
    if Path("cookies.txt").is_file():
        return "cookies.txt"
    return None


def _base_ydl_opts(
    player_clients: list[str] | None = None,
    use_cookies: bool = False,
    force_ipv4: bool = True,
) -> dict:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "geo_bypass": True,
        "nocheckcertificate": True,
        "socket_timeout": 12,
        "retries": 3,
        "fragment_retries": 3,
        "concurrent_fragment_downloads": 4,
        "js_runtimes": {"deno": {}, "node": {}},
    }
    if force_ipv4:
        opts["source_address"] = "0.0.0.0"
    if use_cookies:
        cf = _find_cookie_file()
        if cf:
            opts["cookiefile"] = cf
    if player_clients:
        opts["extractor_args"] = {"youtube": {"player_client": player_clients}}
    return opts


def _find_downloaded_file(base: str, prepared_path: str | None = None) -> str | None:
    if prepared_path and os.path.exists(prepared_path) and os.path.getsize(prepared_path) > 30000:
        return prepared_path
    for p in glob.glob(f"{base}.*"):
        if p.endswith((".part", ".ytdl", ".temp")):
            continue
        if os.path.isfile(p) and os.path.getsize(p) > 30000:
            return p
    return None


# ----------------- FAST INNERTUBE SEARCH -----------------
def _walk_video_renderers(node, out: list):
    if isinstance(node, dict):
        if "videoRenderer" in node:
            out.append(node["videoRenderer"])
            return
        for v in node.values():
            _walk_video_renderers(v, out)
    elif isinstance(node, list):
        for item in node:
            _walk_video_renderers(item, out)


async def _innertube_search(query: str, limit: int = 10) -> list[dict]:
    payload = {"context": _YT_CONTEXT, "query": query}
    timeout = aiohttp.ClientTimeout(total=8, connect=4)
    session = await _get_session()
    async with session.post(_YT_SEARCH_URL, json=payload, timeout=timeout) as resp:
        if resp.status != 200:
            return []
        data = await resp.json(content_type=None)

    renderers = []
    _walk_video_renderers(data, renderers)
    results = []
    for r in renderers:
        vid = r.get("videoId")
        if not vid:
            continue
        title_runs = (r.get("title") or {}).get("runs") or []
        title = title_runs[0].get("text") if title_runs else (r.get("title") or {}).get("simpleText")
        if not title:
            continue
        dur = (r.get("lengthText") or {}).get("simpleText") or "0:00"
        thumbs = ((r.get("thumbnail") or {}).get("thumbnails")) or []
        thumb = thumbs[-1].get("url", "").split("?")[0] if thumbs else f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        results.append({
            "title": title,
            "link": f"https://www.youtube.com/watch?v={vid}",
            "vidid": vid,
            "duration_min": dur,
            "thumb": thumb,
        })
        if len(results) >= limit:
            break
    return results


async def _search_tracks(query: str, limit: int = 1) -> list[dict]:
    vid = extract_video_id(query) if ("youtube.com" in query or "youtu.be" in query or _YT_ID_RE.match(query.strip())) else None
    search_q = f"https://www.youtube.com/watch?v={vid}" if vid else query

    # 1) Direct InnerTube Search (~0.2s)
    try:
        res = await _innertube_search(vid or query, limit=limit)
        if res:
            if vid:
                exact = [x for x in res if x["vidid"] == vid]
                if exact:
                    return exact[:limit]
            return res[:limit]
    except Exception as e:
        LOGGER.warning(f"InnerTube search error: {type(e).__name__}")

    # 2) py_yt / youtube-search-python
    try:
        response = await VideosSearch(search_q, limit=limit).next()
        raw = (response or {}).get("result") or []
        out = []
        for r in raw:
            out.append({
                "title": r["title"],
                "link": r["link"],
                "vidid": r["id"],
                "duration_min": r.get("duration") or "0:00",
                "thumb": r["thumbnails"][0]["url"].split("?")[0] if r.get("thumbnails") else f"https://i.ytimg.com/vi/{r['id']}/hqdefault.jpg",
            })
        if out:
            return out
    except Exception:
        pass

    # 3) yt-dlp flat search fallback
    try:
        ydl_opts = {**_base_ydl_opts(force_ipv4=False), "extract_flat": True}
        ydl = yt_dlp.YoutubeDL(ydl_opts)
        target = search_q if ("youtube.com" in search_q or "youtu.be" in search_q) else f"ytsearch{limit}:{search_q}"
        r = await _async_run(ydl.extract_info, target, download=False)
        entries = (r.get("entries") or []) if r and "entries" in r else ([r] if r else [])
        out = []
        for entry in entries:
            if not entry or not entry.get("id"):
                continue
            vidid = entry["id"]
            dur_sec = int(entry.get("duration") or 0)
            m, s = divmod(dur_sec, 60)
            h, m = divmod(m, 60)
            out.append({
                "title": entry.get("title") or vidid,
                "link": f"https://www.youtube.com/watch?v={vidid}",
                "vidid": vidid,
                "duration_min": f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}",
                "thumb": f"https://img.youtube.com/vi/{vidid}/hqdefault.jpg",
            })
        if out:
            return out
    except Exception as e:
        LOGGER.error(f"yt-dlp search fallback failed: {e}")

    return []
# ----------------- FAST DOWNLOADERS (Shruti + Ritesh Race -> JioSaavn 320kbps -> yt-dlp) -----------------
async def _stream_or_json_download(url: str, params: dict, file_path: str, timeout_sec: int = 25) -> bool:
    session = await _get_session()
    timeout = aiohttp.ClientTimeout(total=timeout_sec, connect=6)
    tmp_path = f"{file_path}.part"
    try:
        async with session.get(url, params=params, timeout=timeout) as resp:
            if resp.status != 200:
                return False
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if "application/json" in ctype or "text/plain" in ctype:
                j = await resp.json(content_type=None)
                media_url = (
                    j.get("download_url")
                    or j.get("url")
                    or j.get("link")
                    or (j.get("data") or {}).get("download_url")
                    or (j.get("data") or {}).get("url")
                )
                if not media_url:
                    return False
                async with session.get(media_url, timeout=timeout) as mresp:
                    if mresp.status != 200:
                        return False
                    with open(tmp_path, "wb") as f:
                        async for chunk in mresp.content.iter_chunked(262144):
                            if chunk:
                                f.write(chunk)
            else:
                with open(tmp_path, "wb") as f:
                    async for chunk in resp.content.iter_chunked(262144):
                        if chunk:
                            f.write(chunk)

        if os.path.exists(tmp_path) and os.path.getsize(tmp_path) > 50000:
            os.replace(tmp_path, file_path)
            return True
    except asyncio.CancelledError:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass
        raise
    except Exception:
        pass

    if os.path.exists(tmp_path):
        try:
            os.remove(tmp_path)
        except Exception:
            pass
    return False


async def _shruti_single_try(video_id: str, dl_kind: str, key: str, idx: int, title: str | None) -> str | None:
    ext = "mp4" if dl_kind == "video" else "mp3"
    file_path = os.path.join(DOWNLOAD_DIR, f"shr_{idx}_{video_id}.{ext}")
    if os.path.exists(file_path) and os.path.getsize(file_path) > 50000:
        return file_path

    for params in (
        {"url": video_id, "type": dl_kind, "api_key": key},
        {"query": video_id, "dl_type": dl_kind, "quality": 720, "api_key": key},
    ):
        ok = await _stream_or_json_download(f"{SHRUTI_API_URL}/download", params, file_path, timeout_sec=30)
        if ok:
            LOGGER.info(f"SUCCESS: '{title or video_id}' via Shruti key#{idx + 1}!")
            return file_path
    return None


async def _ritesh_single_try(video_id: str, dl_kind: str, title: str | None) -> str | None:
    if not RITESH_API_URL or not RITESH_API_KEY:
        return None
    ext = "mp4" if dl_kind == "video" else "mp3"
    file_path = os.path.join(DOWNLOAD_DIR, f"rit_{video_id}.{ext}")
    if os.path.exists(file_path) and os.path.getsize(file_path) > 50000:
        return file_path

    params = {
        "query": video_id,
        "dl_type": dl_kind,
        "quality": 720,
        "api_key": RITESH_API_KEY,
    }
    ok = await _stream_or_json_download(f"{RITESH_API_URL}/download", params, file_path, timeout_sec=30)
    if ok:
        LOGGER.info(f"SUCCESS: '{title or video_id}' via Ritesh API!")
        return file_path
    return None


async def _race_shruti_and_ritesh(video_id: str, dl_kind: str, title: str | None) -> str | None:
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    tasks: list[asyncio.Task] = []
    if SHRUTI_API_URL and SHRUTI_API_KEYS:
        for idx, key in enumerate(SHRUTI_API_KEYS):
            tasks.append(asyncio.create_task(_shruti_single_try(video_id, dl_kind, key, idx, title)))
    if RITESH_API_URL and RITESH_API_KEY:
        tasks.append(asyncio.create_task(_ritesh_single_try(video_id, dl_kind, title)))

    if not tasks:
        return None

    pending = set(tasks)
    winner: str | None = None
    try:
        while pending:
            done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                try:
                    res = t.result()
                    if res and os.path.exists(res) and os.path.getsize(res) > 50000:
                        winner = res
                        break
                except Exception:
                    pass
            if winner:
                break
    finally:
        for t in pending:
            t.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

    return winner


def _clean_title_tokens(text: str) -> set[str]:
    text = html.unescape(text or "").lower()
    text = re.sub(
        r"\(.*?\)|\[.*?\]|official\s*(?:music\s*)?video|lyric(?:al)?\s*video|full\s*song|audio|4k|hd|remix|lofi|slowed|reverb",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    words = re.findall(r"[a-z0-9]{2,}", text)
    stop = {"the", "and", "feat", "ft", "by", "from", "with", "song", "video", "official", "new", "latest"}
    return {w for w in words if w not in stop}


def _title_matches(query_title: str, candidate_title: str) -> bool:
    q_toks = _clean_title_tokens(query_title)
    c_toks = _clean_title_tokens(candidate_title)
    if not q_toks or not c_toks:
        return False
    overlap = len(q_toks & c_toks)
    return overlap >= max(1, int(len(q_toks) * 0.6))


async def jiosaavn_download(title: str, video_id: str) -> str | None:
    if not title or not JIOSAAVN_API_URL:
        return None

    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    file_path = os.path.join(DOWNLOAD_DIR, f"js_{video_id}.mp4")
    if os.path.exists(file_path) and os.path.getsize(file_path) > 50000:
        return file_path

    clean_q = re.sub(
        r"\(.*?\)|\[.*?\]|official\s*(?:music\s*)?video|lyric(?:al)?\s*video|full\s*song|audio",
        "",
        title,
        flags=re.IGNORECASE,
    ).strip() or title

    try:
        session = await _get_session()
        timeout = aiohttp.ClientTimeout(total=8, connect=3)
        async with session.get(f"{JIOSAAVN_API_URL}/search/songs", params={"q": clean_q}, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            payload = await resp.json(content_type=None)

        data_block = payload.get("data") if isinstance(payload, dict) else payload
        results = []
        if isinstance(data_block, dict):
            results = data_block.get("results") or []
        elif isinstance(data_block, list):
            results = data_block

        if not results:
            return None

        dl_link = None
        for item in results[:5]:
            item_name = item.get("name") or item.get("title") or ""
            if not _title_matches(clean_q, item_name):
                continue
            urls = item.get("download_url") or item.get("downloadUrl") or []
            if not isinstance(urls, list) or not urls:
                continue
            by_q = {
                str(u.get("quality", "")).lower(): (u.get("link") or u.get("url"))
                for u in urls
                if isinstance(u, dict)
            }
            dl_link = (
                by_q.get("320kbps")
                or by_q.get("160kbps")
                or by_q.get("96kbps")
                or (urls[-1].get("link") or urls[-1].get("url") if isinstance(urls[-1], dict) else None)
            )
            if dl_link:
                break

        if not dl_link:
            return None

        dl_timeout = aiohttp.ClientTimeout(total=15, connect=4)
        async with session.get(dl_link, timeout=dl_timeout) as audio_resp:
            if audio_resp.status != 200:
                return None
            with open(file_path, "wb") as f:
                async for chunk in audio_resp.content.iter_chunked(262144):
                    if chunk:
                        f.write(chunk)

        if os.path.exists(file_path) and os.path.getsize(file_path) > 50000:
            LOGGER.info(f"SUCCESS: Downloaded '{title}' (320kbps) from JioSaavn!")
            return file_path
        if os.path.exists(file_path):
            os.remove(file_path)
    except Exception as e:
        LOGGER.warning(f"JioSaavn fallback skipped for '{title}': {e}")
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except Exception:
                pass
    return None


def _ytdlp_sync_download(video_id: str, download_type: str) -> tuple[str | None, str | None]:
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    tag = "a" if download_type == "audio" else "v"
    base = os.path.join(DOWNLOAD_DIR, f"yt_{tag}_{video_id}")

    existing = _find_downloaded_file(base)
    if existing:
        return existing, None

    if download_type == "audio":
        fmt = "bestaudio[ext=m4a]/bestaudio[acodec=opus]/bestaudio/best"
    else:
        fmt = "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]/best[height<=720]/best"
    target_url = f"https://www.youtube.com/watch?v={video_id}"

    has_cookie = bool(_find_cookie_file())
    strategies: list[tuple[list[str] | None, bool, bool]] = []
    if has_cookie:
        strategies.append((["web", "mweb"], True, True))
        strategies.append((None, True, True))
    strategies.extend([
        (["android_vr", "tv_embedded"], False, True),
        (["android", "ios"], False, True),
        (None, False, True),
    ])

    for clients, use_cookies, force_ipv4 in strategies:
        opts = {
            **_base_ydl_opts(clients, use_cookies=use_cookies, force_ipv4=force_ipv4),
            "format": fmt,
            "outtmpl": base + ".%(ext)s",
        }
        if download_type == "video":
            opts["merge_output_format"] = "mp4"
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(target_url, download=True)
                prepared = ydl.prepare_filename(info) if info else None
                real_title = (info or {}).get("title")
            path = _find_downloaded_file(base, prepared)
            if path:
                return path, real_title
        except Exception as e:
            LOGGER.warning(f"yt-dlp attempt failed for {video_id}: {e}")
    return None, None


async def ytdlp_download(video_id: str, download_type: str, title: str = None) -> str | None:
    try:
        path, _ = await _async_run(_ytdlp_sync_download, video_id, download_type)
        if path:
            LOGGER.info(f"SUCCESS: Downloaded '{title or video_id}' via yt-dlp!")
        return path
    except Exception as e:
        LOGGER.warning(f"yt-dlp Download Error for '{title or video_id}': {e}")
        return None


async def _download_chain(video_id: str, kind: str, title: str = None) -> str | None:
    if not title:
        try:
            tracks = await _search_tracks(video_id, limit=1)
            if tracks:
                title = tracks[0].get("title")
        except Exception:
            pass

    # 1. Race Shruti + Ritesh API in parallel (exact YouTube track, fastest wins)
    path = await _race_shruti_and_ritesh(video_id, kind, title)

    # 2. Strict-matched JioSaavn 320kbps fallback for audio
    if not path and kind == "audio":
        path = await jiosaavn_download(title, video_id)

    # 3. Final yt-dlp fallback
    if not path:
        path = await ytdlp_download(video_id, kind, title)

    return path


async def download_song(link: str, title: str = None) -> str | None:
    video_id = extract_video_id(link)
    if not video_id or len(video_id) < 3:
        return None
    return await _download_chain(video_id, "audio", title)


async def download_video(link: str, title: str = None) -> str | None:
    video_id = extract_video_id(link)
    if not video_id or len(video_id) < 3:
        return None
    return await _download_chain(video_id, "video", title)
# ----------------- YOUTUBE API CLASS -----------------
class YouTubeAPI:
    def __init__(self):
        self.base = "https://www.youtube.com/watch?v="
        self.regex = r"(?:youtube\.com|youtu\.be)"
        self.status = "https://www.youtube.com/oembed?url="
        self.listbase = "https://youtube.com/playlist?list="
        self.reg = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")

    async def exists(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        return bool(re.search(self.regex, link))

    async def url(self, message_1: Message) -> Union[str, None]:
        messages = [message_1]
        if message_1.reply_to_message:
            messages.append(message_1.reply_to_message)
        for message in messages:
            if message.entities:
                for entity in message.entities:
                    if entity.type == MessageEntityType.URL:
                        text = message.text or message.caption
                        return text[entity.offset : entity.offset + entity.length]
            elif message.caption_entities:
                for entity in message.caption_entities:
                    if entity.type == MessageEntityType.TEXT_LINK:
                        return entity.url
        return None

    async def details(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        tracks = await _search_tracks(link, limit=1)
        if tracks:
            t = tracks[0]
            return t["title"], t["duration_min"], time_to_seconds(t["duration_min"]), t["thumb"], t["vidid"]
        return None, None, None, None, None

    async def title(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        tracks = await _search_tracks(link, limit=1)
        return tracks[0]["title"] if tracks else "Unknown Title"

    async def duration(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        tracks = await _search_tracks(link, limit=1)
        return tracks[0]["duration_min"] if tracks else "0:00"

    async def thumbnail(self, link: str, videoid: Union[bool, str] = None):
        vid_id_str = link if videoid else extract_video_id(link)
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        tracks = await _search_tracks(link, limit=1)
        if tracks:
            return tracks[0]["thumb"]
        if vid_id_str and len(vid_id_str) > 5:
            return f"https://img.youtube.com/vi/{vid_id_str}/hqdefault.jpg"
        return "https://telegra.ph/file/2e3d368e77c449c287430.jpg"

    async def video(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        try:
            downloaded_file = await download_video(link)
            if downloaded_file:
                return 1, downloaded_file
            return 0, "Video download failed"
        except Exception as e:
            return 0, f"Video download error: {e}"

    async def playlist(self, link, limit, user_id, videoid: Union[bool, str] = None):
        if videoid:
            link = self.listbase + link
        if "&" in link:
            link = link.split("&")[0]
        try:
            plist = await Playlist.get(link)
            videos = (plist or {}).get("videos") or []
            ids = [data["id"] for data in videos[:limit] if data and data.get("id")]
            if ids:
                return ids
        except Exception:
            pass
        try:
            opts = {**_base_ydl_opts(force_ipv4=False), "noplaylist": False, "extract_flat": True, "playlistend": limit}
            r = await _async_run(yt_dlp.YoutubeDL(opts).extract_info, link, download=False)
            return [e["id"] for e in (r or {}).get("entries", [])[:limit] if e and e.get("id")]
        except Exception:
            return []

    async def track(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        tracks = await _search_tracks(link, limit=1)
        if tracks:
            t = tracks[0]
            return t, t["vidid"]
        return None, None

    async def formats(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        ydl = yt_dlp.YoutubeDL(_base_ydl_opts(["android_vr", "web"]))
        formats_available = []
        try:
            r = await _async_run(ydl.extract_info, link, download=False)
            for fmt in (r or {}).get("formats", []):
                if "dash" not in str(fmt.get("format", "")).lower():
                    formats_available.append({
                        "format": fmt.get("format"),
                        "filesize": fmt.get("filesize"),
                        "format_id": fmt.get("format_id"),
                        "ext": fmt.get("ext"),
                        "format_note": fmt.get("format_note"),
                        "yturl": link,
                    })
        except Exception:
            pass
        return formats_available, link

    async def slider(self, link: str, query_type: int, videoid: Union[bool, str] = None):
        raw_vid_str = link if videoid else extract_video_id(link)
        if videoid:
            link = self.base + link
        if "&" in link:
            link = link.split("&")[0]
        tracks = await _search_tracks(link, limit=10)
        if tracks and 0 <= query_type < len(tracks):
            t = tracks[query_type]
            return t["title"], t["duration_min"], t["thumb"], t["vidid"]
        fallback_thumb = (
            f"https://img.youtube.com/vi/{raw_vid_str}/hqdefault.jpg"
            if raw_vid_str and len(raw_vid_str) > 5
            else "https://telegra.ph/file/2e3d368e77c449c287430.jpg"
        )
        return "Unknown Title", "0:00", fallback_thumb, "None"

    async def download(
        self,
        link: str,
        mystic,
        video: Union[bool, str] = None,
        videoid: Union[bool, str] = None,
        songaudio: Union[bool, str] = None,
        songvideo: Union[bool, str] = None,
        format_id: Union[bool, str] = None,
        title: Union[bool, str] = None,
    ):
        if videoid:
            link = self.base + link
        try:
            file_title = title if isinstance(title, str) else None
            is_video = bool(video or songvideo)
            downloaded_file = (
                await download_video(link, title=file_title)
                if is_video
                else await download_song(link, title=file_title)
            )
            if downloaded_file:
                return downloaded_file, True
            return None, False
        except Exception as e:
            LOGGER.error(f"Error in YouTubeAPI.download: {e}")
            return None, False

    async def autoplay(self, last_vidid: str, title: str, max_duration: int = None):
        try:
            search_query = f"{title} official audio"
            tracks = await _search_tracks(search_query, limit=15)
            valid_choices = []
            for t in tracks:
                vidid = str(t.get("vidid") or "")
                if not vidid or vidid == "None" or vidid == last_vidid:
                    continue
                dur_str = str(t.get("duration_min") or "0:00")
                dur_sec = time_to_seconds(dur_str)
                if dur_sec < 30 or (max_duration and dur_sec > max_duration):
                    continue
                valid_choices.append({
                    "vidid": vidid,
                    "title": str(t.get("title", "Unknown Title")).title(),
                    "duration_min": dur_str,
                    "duration_sec": dur_sec,
                })
            return random.choice(valid_choices) if valid_choices else None
        except Exception as e:
            LOGGER.error(f"YouTube Autoplay Function Error: {e}")
            return None


YouTube = YouTubeAPI()
