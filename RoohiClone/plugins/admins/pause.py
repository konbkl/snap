from pyrogram import filters, Client
from pyrogram.types import Message
from RoohiClone import app
from RoohiClone.core.call import ROOHI
from RoohiClone.utils.database import is_music_playing, music_off
from RoohiClone.utils.decorators import AdminRightsCheck
from RoohiClone.utils.inline import close_markup
from config import BANNED_USERS

@app.on_message(filters.command(["pause", "cpause"]) & filters.group & ~BANNED_USERS)
@AdminRightsCheck
async def pause_admin(cli: Client, message: Message, _, chat_id):
    if not await ROOHI.pause_stream(chat_id):
        return await message.reply_text("Playback did not change. Check the voice chat.")

    
    # Success message
    await message.reply_text(
        _["admin_2"].format(message.from_user.mention), reply_markup=close_markup(_)
    )
