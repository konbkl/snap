from pyrogram import filters
from pyrogram.types import Message

from RoohiClone import app
from RoohiClone.core.call import ROOHI
from RoohiClone.utils.database import is_music_playing, music_on
from RoohiClone.utils.decorators import AdminRightsCheck
from RoohiClone.utils.inline import close_markup
from config import BANNED_USERS


@app.on_message(filters.command(["resume", "cresume"]) & filters.group & ~BANNED_USERS)
@AdminRightsCheck
async def resume_com(cli, message: Message, _, chat_id):
    if not await ROOHI.resume_stream(chat_id):
        return await message.reply_text("Playback did not change. Check the voice chat.")

    await message.reply_text(
        _["admin_4"].format(message.from_user.mention), reply_markup=close_markup(_)
    )