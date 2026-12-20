from pyrogram import filters, Client
from pyrogram.types import Message, InlineKeyboardButton, InlineKeyboardMarkup

from RoohiClone import app
from RoohiClone.core.call import ROOHI
from RoohiClone.utils.inline import close_markup
from config import BANNED_USERS
# Hum Database functions import kar rahe hain taaki state save rahe
from RoohiClone.utils.database import is_music_playing, music_on

# ✅ IMPORT NEW ADMIN CHECKER (For Clone Support)
from RoohiClone.cplugin.utils.decorators.admins import AdminRightsCheck

@Client.on_message(
    filters.command(["resume", "cresume"]) & filters.group & ~BANNED_USERS
)
@AdminRightsCheck # <-- Ab ye Clone Owner/Sudo ko allow karega
async def resume_com(cli, message: Message, _, chat_id):
    if not await ROOHI.resume_stream(chat_id):
        return await message.reply_text("Playback did not change. Check the voice chat.")

    
    buttons_resume = [
        [
            InlineKeyboardButton(text="ꜱᴋɪᴘ", callback_data=f"ADMIN Skip|{chat_id}"),
            InlineKeyboardButton(text="ꜱᴛᴏᴘ", callback_data=f"ADMIN Stop|{chat_id}"),
        ],
        [
            InlineKeyboardButton(
                text="ᴘᴀᴜꜱᴇ",
                callback_data=f"ADMIN Pause|{chat_id}",
            ),
        ],
    ]
    await message.reply_text(
        _["admin_4"].format(message.from_user.mention),
        reply_markup=InlineKeyboardMarkup(buttons_resume),
    )