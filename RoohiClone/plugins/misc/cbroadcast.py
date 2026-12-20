import asyncio
import time
import re
from roohifont import fancy
from contextlib import asynccontextmanager
from pyrogram import filters
from pyrogram.enums import ChatType
from pyrogram.errors import FloodWait, RPCError, UserDeactivated, AuthKeyUnregistered

from RoohiClone import app
from RoohiClone.misc import SUDOERS
from RoohiClone.utils.database.clonedb import (
    get_all_clones, 
    get_served_chats_clone, 
    get_served_users_clone,
    get_clonebot_owner
)
from config import API_ID, API_HASH
from RoohiClone.error_logger import ErrorLoggingClient

IS_CBROADCASTING = False
STOP_REQUESTED = False
FLAGS = {"-owner", "-user", "-group", "-all", "-pin", "-forward"}
HELP = (
    "<b>" + fancy("Clone broadcast") + "</b>\n"
    + fancy("Reply to a channel post or use its link.") + "\n"
    "<code>/cbroadcast -forward -group</code>\n"
    "<code>/cbroadcast -forward https://t.me/channel/123 -group</code>\n"
    "<code>/cbroadcast -user Hello</code>\n"
    "<code>-group  -user  -owner  -all  -pin</code>\n"
    "<code>/stopcbroadcast</code>"
)


def parse_command(message):
    parts = (message.text or message.caption or "").split(None, 1)
    args = parts[1] if len(parts) > 1 else ""
    flags = {word for word in args.split() if word in FLAGS}
    if any(re.fullmatch(r"-[A-Za-z]+", w) and w not in FLAGS for w in args.split()) and "-forward" in flags:
        raise ValueError(HELP)
    query = re.sub(r"(?<!\S)-(?:owner|user|group|all|pin|forward)(?!\S)", "", args).strip()
    reply = message.reply_to_message
    if "-forward" not in flags:
        if reply:
            query = reply.text or reply.caption
        elif not query:
            raise ValueError(HELP)
        return flags, query, None

    if query:
        match = re.fullmatch(r"(?:https?://)?t\.me/(?:s/)?([a-zA-Z][a-zA-Z0-9_]{3,31})/([1-9]\d{0,9})/?(?:\?single)?", query)
        if not match or reply:
            raise ValueError(HELP)
        return flags, None, (match[1], int(match[2]))
    if not reply:
        raise ValueError(HELP)
    if getattr(reply, "has_protected_content", False) or getattr(message.chat, "has_protected_content", False):
        raise ValueError(fancy("This chat protects its content. Forwarding is unavailable."))
    origin = getattr(reply, "forward_origin", None)
    channel = getattr(origin, "chat", None)
    post = getattr(origin, "message_id", None)
    if channel and post:
        return flags, None, (channel.username or channel.id, post)
    if message.chat.type in (ChatType.SUPERGROUP, ChatType.CHANNEL):
        return flags, None, (message.chat.username or message.chat.id, reply.id)
    raise ValueError(fancy("Forward a channel post here first, then reply with") + " <code>/cbroadcast -forward -group</code>")


@asynccontextmanager
async def broadcast_client(bot_id, token):
    # Reuse live sessions and their Telegram peer cache without stopping them.
    from sys import modules
    plugin = modules.get("RoohiClone.plugins.tools.clone")
    live = getattr(plugin, "ACTIVE_CLONES", {}).get(int(bot_id))
    if live is not None and getattr(live, "is_connected", False):
        yield live
        return
    async with ErrorLoggingClient(
        ":memory:", api_id=API_ID, api_hash=API_HASH, bot_token=token,
        in_memory=True, no_updates=True, error_logger_name=f"Clone {bot_id} broadcast",
    ) as temporary:
        yield temporary


# Stylish Progress Bar Generator
def get_progress_bar(current, total, length=15):
    if total == 0:
        return "▱" * length + " 0%"
    percentage = current / total
    filled_len = int(length * percentage)
    bar = '▰' * filled_len + '▱' * (length - filled_len)
    return f"{bar} {percentage * 100:.1f}%"

@app.on_message(filters.command("stopcbroadcast") & SUDOERS)
async def stop_clone_broadcast(client, message):
    global STOP_REQUESTED
    if not IS_CBROADCASTING:
        return await message.reply_text(fancy("No clone broadcast is running."))
    STOP_REQUESTED = True
    await message.reply_text(fancy("Stopping clone broadcast…"))


@app.on_message(filters.command("cbroadcast") & SUDOERS)
async def clone_broadcast_handler(client, message):
    global IS_CBROADCASTING, STOP_REQUESTED
    if IS_CBROADCASTING:
        return await message.reply_text(fancy("A broadcast is already running."))
    try:
        flags, query, source = parse_command(message)
    except ValueError as exc:
        return await message.reply_text(str(exc))
    IS_CBROADCASTING = True
    STOP_REQUESTED = False
    try:
        await run_broadcast(message, flags, query, source)
    finally:
        IS_CBROADCASTING = False
        STOP_REQUESTED = False


async def run_broadcast(message, flags, query, source):
    pin = "-pin" in flags
    send_owners = bool(flags & {"-owner", "-all"})
    send_users = bool(flags & {"-user", "-all"})
    send_groups = bool(flags & {"-group", "-all"}) or not (send_users or send_owners)
    mode = fancy("Forward" if source else "Send")
    status_msg = await message.reply_text(fancy("Checking clones…"))
    failed_deliveries = 0
    pin_failures = 0
    # --- FETCH CLONES ---
    all_clones_data = []
    try:
        async for c in get_all_clones():
            all_clones_data.append(c)
    except Exception as e:
        return await status_msg.edit_text(fancy("Could not load clones."))

    total_clones = len(all_clones_data)
    if total_clones == 0:
        return await status_msg.edit_text(fancy("No clones found."))

    # Tracking Variables
    processed_clones = 0
    success_clones = 0
    failed_clones = 0
    total_sent = 0
    
    total_targetted_groups = 0
    total_targetted_users = 0
    
    last_edit_time = time.time()
    edit_interval = 4 # Update the message every 4 seconds to avoid FloodWait

    # --- MAIN LOOP ---
    for clone in all_clones_data:
        if STOP_REQUESTED: break

        token = clone.get('token')
        bot_id = clone.get('bot_id')


        if not token or not bot_id:
            failed_clones += 1
            processed_clones += 1
            continue

        # --- A. COLLECT TARGETS ---
        target_ids = set()

        if send_owners:
            try:
                owner = await get_clonebot_owner(bot_id)
                if owner:
                    target_ids.add(int(owner))
                    total_targetted_users += 1
            except: pass

        if send_users:
            try:
                users_list = await get_served_users_clone(bot_id)
                total_targetted_users += len(users_list)
                for u in users_list:
                    target_ids.add(int(u['user_id']))
            except: pass

        if send_groups:
            try:
                chats_list = await get_served_chats_clone(bot_id)
                total_targetted_groups += len(chats_list)
                for c in chats_list:
                    target_ids.add(int(c['chat_id']))
            except: pass

        if not target_ids:
            processed_clones += 1
            continue

        # --- B. SEND MESSAGES ---
        try:
            async with broadcast_client(bot_id, token) as clone_app:
                clone_sent_count = 0
                
                try:
                    await clone_app.get_me()
                except (AuthKeyUnregistered, UserDeactivated):
                    failed_clones += 1
                    processed_clones += 1
                    continue

                for chat_id in target_ids:
                    if STOP_REQUESTED: break
                    
                    try:
                        if source:
                            sent = await clone_app.forward_messages(
                                chat_id=chat_id, from_chat_id=source[0], message_ids=source[1]
                            )
                            if not sent:
                                failed_deliveries += 1
                                continue
                        elif message.reply_to_message:
                            rep = message.reply_to_message
                            if rep.photo:
                                sent = await clone_app.send_photo(chat_id, photo=rep.photo.file_id, caption=query)
                            elif rep.video:
                                sent = await clone_app.send_video(chat_id, video=rep.video.file_id, caption=query)
                            elif rep.audio:
                                sent = await clone_app.send_audio(chat_id, audio=rep.audio.file_id, caption=query)
                            elif rep.document:
                                sent = await clone_app.send_document(chat_id, document=rep.document.file_id, caption=query)
                            elif rep.animation:
                                sent = await clone_app.send_animation(chat_id, animation=rep.animation.file_id, caption=query)
                            elif rep.sticker:
                                sent = await clone_app.send_sticker(chat_id, sticker=rep.sticker.file_id)
                            else:
                                sent = await clone_app.send_message(chat_id, text=query)
                        else:
                            sent = await clone_app.send_message(chat_id, text=query)
                        
                        if pin and sent and str(chat_id).startswith("-100"):
                            try:
                                await sent.pin(disable_notification=True)
                            except Exception: pin_failures += 1
                        
                        clone_sent_count += 1
                        total_sent += 1
                        await asyncio.sleep(0.2)
                    
                    except FloodWait as e:
                        failed_deliveries += 1
                        for _ in range(int(e.value)):
                            if STOP_REQUESTED:
                                break
                            await asyncio.sleep(1)
                    except Exception:
                        failed_deliveries += 1

                    if time.time() - last_edit_time > edit_interval:
                        progress = get_progress_bar(processed_clones, total_clones)
                        try:
                            await status_msg.edit_text(
                                f"<b>{mode}</b> · {progress}\n"
                                f"{fancy('Clones')}  {processed_clones}/{total_clones}\n"
                                f"{fancy('Sent')}  {total_sent}  ·  {fancy('Failed')}  {failed_deliveries}"
                            )
                        except RPCError:
                            pass
                        last_edit_time = time.time()

                if clone_sent_count:
                    success_clones += 1
        except Exception:
            failed_clones += 1
        if STOP_REQUESTED:
            break
        processed_clones += 1

    state = fancy("Stopped" if STOP_REQUESTED else "Finished")
    report = (
        f"<b>{mode} · {state}</b>\n"
        f"{fancy('Clones processed')}  {processed_clones}/{total_clones}\n"
        f"{fancy('Sending clones')}  {success_clones}\n"
        f"{fancy('Unavailable clones')}  {failed_clones}\n"
        f"{fancy('Sent')}  {total_sent}\n"
        f"{fancy('Failed deliveries')}  {failed_deliveries}\n"
        f"{fancy('Target users')}  {total_targetted_users}\n"
        f"{fancy('Target groups')}  {total_targetted_groups}"
    )
    if pin:
        report += f"\n{fancy('Failed pins')}  {pin_failures}"
    if source and failed_deliveries:
        report += "\n" + fancy("Check source access, forwarding restrictions and destination permissions.")
    await status_msg.edit_text(report)
