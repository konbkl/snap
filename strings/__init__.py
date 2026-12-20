import os
from typing import List

import yaml

languages = {}
languages_present = {}


def get_string(lang: str):
    return languages[lang]


for filename in os.listdir(r"./strings/langs/"):
    if "en" not in languages:
        languages["en"] = yaml.safe_load(
            open(r"./strings/langs/en.yml", encoding="utf8")
        )
        languages_present["en"] = languages["en"]["name"]
    if filename.endswith(".yml"):
        language_name = filename[:-4]
        if language_name == "en":
            continue
        languages[language_name] = yaml.safe_load(
            open(r"./strings/langs/" + filename, encoding="utf8")
        )
        for item in languages["en"]:
            if item not in languages[language_name]:
                languages[language_name][item] = languages["en"][item]
    try:
        languages_present[language_name] = languages[language_name]["name"]
    except:
        print("There is some issue with the language file inside bot.")
        exit()


# =====================================================================
# ROOHI STYLE overrides (applied to every language)
# =====================================================================
class _PlayerCaption(str):
    """_["stream_1"].format(link, title, duration, user) -> Roohi player caption."""

    def format(self, link="", title="", dur="", user=None, *args, video=None, **kwargs):
        from roohifont import player_caption
        return player_caption(link, title, dur, user, video=video)


class _LiveCaption(str):
    """_["stream_2"].format(user, video=bool) -> live / index stream caption."""

    def format(self, user="", *args, video=None, **kwargs):
        from roohifont import fancy, quote, stream_type_label
        return f"<b>●  {fancy('Live now')}</b>\n" + quote(
            f"{stream_type_label(video)}\n{fancy('Requested by')}  {user}")


class _QueueCaption(str):
    """_["queue_4"].format(position, title, duration, user)."""

    def format(self, pos="", title="", dur="", user="", *args, **kwargs):
        import html
        from roohifont import fancy, nice_duration, quote
        return f"<b>✓  {fancy('Queued')}  ·  #{pos}</b>\n" + quote(
            f"<b>{html.escape(str(title))}</b>  ·  {nice_duration(dur)}\n"
            f"{fancy('Requested by')}  {user}")


def _roohi_overrides():
    from roohifont import fancy, quote

    def q(t, exp=False):
        return quote(t, exp)

    o = {
        "stream_1": _PlayerCaption("stream_1"),
        "stream_2": _LiveCaption("stream_2"),
        "queue_4": _QueueCaption("queue_4"),
        "admin_2": q(f"<b>II {fancy('Stream paused')}</b>\n└ <b>{fancy('By')} :</b> {{0}}"),
        "admin_4": q(f"<b>▷ {fancy('Stream resumed')}</b>\n└ <b>{fancy('By')} :</b> {{0}}"),
        "admin_5": q(f"<b>▢ {fancy('Stream ended / stopped')}</b>\n└ <b>{fancy('By')} :</b> {{0}}"),
        "start_3": q(f"<b>🎵 {fancy('Thanks for adding me! Use')} /play [{fancy('song')}] {fancy('to start playing music.')}</b>"),
        "start_4": q(f"<b>{fancy('This chat is not a supergroup yet.')}</b>")
        + "\n" + q(f"<b>⚠️ {fancy('Please convert this group into a supergroup, then add me again as an admin.')}</b>\n\n"
                   f"<b>{fancy('How to convert?')}</b> {fancy('Make chat history visible for new members once.')}"),
        "CLOSE_BUTTON": "ᴄʟᴏꜱᴇ",
        "CLOSEMENU_BUTTON": "ᴄʟᴏꜱᴇ",
        "BACK_BUTTON": "⟵",
        "S_B_1": "+ ᴀᴅᴅ ᴛᴏ ɢʀᴏᴜᴘ",
        "S_B_2": "ꜱᴜᴘᴘᴏʀᴛ",
        "S_B_3": fancy("+ Add to group"),
        "S_B_4": fancy("≡ Help & commands"),
        "S_B_6": fancy("Updates ↗"),
        "S_B_9": fancy("Support ↗"),
        "help_2": q(f"<b>{fancy('Click the button below to get my help menu in your PM.')}</b>"),
        "NO_CLONE_MSG": fancy("Tap below to create your bot with") + " @clone_MUSICrobot",
        "start_1": "<b>♫ {0}</b>  ·  " + fancy("Online") + "  {1}\n" + q(__import__("roohifont").INTRO),
        "start_2": __import__("roohifont").start_caption("{0}", "{1}"),
        "help_1": __import__("strings.roohihelp", fromlist=["HELP_HOME"]).HELP_HOME,
        "play_1": q(f"<b>🔎 {fancy('Searching your song...')}</b>"),
    }
    for key, text in languages["en"].items():
        if key != "name" and type(text) is str and key not in o:
            languages["en"][key] = fancy(text)
    for lang in languages.values():
        lang.update(o)


try:
    _roohi_overrides()
except Exception as _e:  # never break the bot because of styling
    print(f"[ROOHI] string overrides skipped: {_e}")
