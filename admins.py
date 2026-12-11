from pyrogram import filters
from pyrogram.types import Message
from helper.helper_func import (
    shanks_db, retry_on_flood, igrone_error, Bot,
    parse_duration_to_seconds, send_message,
    simple_encode as encode, tr_small_caps, is_not_admin
)
import asyncio
import time

from pyrogram.errors import UserIsBlocked, InputUserDeactivated
from logger import get_logger

from FORMATS import WAIT_MSG, REPLY_ERROR
from config import LOG_FILE_NAME
from os import execv
from sys import executable, argv


logger = get_logger(__name__)

_STATUS_EDIT_INTERVAL = 3.0

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _extract_user_id(message: Message) -> int | None:
    if message.reply_to_message:
        return message.reply_to_message.from_user.id

    parts = message.text.split()
    if len(parts) < 2:
        return None

    try:
        return int(parts[-1])
    except (ValueError, TypeError):
        return None


async def delete_message_after_delay(msg: Message, delay_seconds: int) -> None:
    """Delete a message after a specified delay in seconds."""
    try:
        await asyncio.sleep(delay_seconds)
        await msg.delete()
        logger.debug(f"Auto-deleted message {msg.id} for user {msg.chat.id}")
    except Exception as e:
        logger.error(f"Failed to auto-delete message {msg.id}: {e}")


# ---------------------------------------------------------------------------
# Command handlers
# ---------------------------------------------------------------------------


@Bot.on_message(filters.command("update"))
async def update_bot(client, message):
    if await is_not_admin(message):
        return

    msg = await retry_on_flood(message.reply_text)(
        tr_small_caps("<b><blockquote>🔄 Updating bot...\n\nPulling latest changes...</blockquote></b>")
    )

    try:
        process = await asyncio.create_subprocess_exec(
            "git",
            "pull",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        stdout, stderr = await process.communicate()

        output = (stdout or stderr).decode(errors="replace").strip()

        if process.returncode != 0:
            await retry_on_flood(msg.edit_text)(
                f"❌ Git pull failed:\n<pre>{output}</pre>",
            )
            return

        await retry_on_flood(msg.edit_text)(
            f"✅ Git pull completed:\n\n<pre>{output}</pre>\n\n"
            "♻️ Restarting bot...",
        )

    except Exception as e:
        await retry_on_flood(msg.edit_text)(f"❌ Update failed:\n<code>{e}</code>")
        return

    execv(
        executable,
        [executable, *argv[1:]],
    )




@Bot.on_message(filters.command('logs'))
async def logs_(client, message: Message):
    if await is_not_admin(message):
        return

    await retry_on_flood(message.reply_document)(LOG_FILE_NAME)


@Bot.on_message(filters.command('req'))
async def req_(client, message: Message):
    if await is_not_admin(message):
        return

    if len(message.command) != 3:
        return await message.reply("**Usage:** `/req channel_id time_limit`")

    channel_id = str(message.command[1])
    try:
        time_limit = parse_duration_to_seconds(message.command[2])
        time_limit = int(time_limit) if time_limit else 0
    except Exception:
        time_limit = 0

    encode_txt = await encode(f"req:{channel_id}:{time_limit}")
    link = f"https://t.me/{client.username}?start={encode_txt}"
    return await retry_on_flood(message.reply)(f"**Request Link:** {link}")



@Bot.on_message(filters.command('users') & filters.private)
async def get_users(client, message: Message):
    if await is_not_admin(message):
        return

    msg = await client.send_message(chat_id=message.chat.id, text=WAIT_MSG)
    users = await shanks_db.full_userbase()
    await msg.edit(f"<b>Total Users: <code>{len(users)}</code></b>")


# ---------------------------------------------------------------------------
# Broadcast
# ---------------------------------------------------------------------------

@Bot.on_message(filters.private & filters.command(['broadcast', 'b']))
async def send_text(client, message: Message):
    if await is_not_admin(message):
        return

    if not message.reply_to_message:
        await retry_on_flood(message.reply)(REPLY_ERROR)
        return

    # Parse optional broadcast flags: /broadcast [type] [auto_delete_duration]
    b_type: str | None = None
    time_period: int | None = None

    try:
        parts = message.text.split()
        if len(parts) == 3:
            b_type = parts[1].strip().lower()
            parsed = parse_duration_to_seconds(parts[2].strip().lower())
            time_period = int(parsed) if parsed else None
        elif len(parts) == 2:
            b_type = parts[1].strip().lower()
    except Exception as e:
        logger.error(f"Error parsing broadcast args: {e}")

    broadcast_msg = message.reply_to_message

    try:
        query: list[int] = await shanks_db.full_userbase()
    except Exception as e:
        logger.error(f"Failed to fetch userbase: {e}")
        await retry_on_flood(message.reply_text)(tr_small_caps(f"**❌ Failed to fetch users:** `{e}`"))
        return

    total = len(query)
    successful = 0
    blocked = 0
    deleted = 0
    unsuccessful = 0
    _last_edit: float = 0.0   # tracks last status-edit timestamp

    def _status_text() -> str:
        return (
            "<b><u>📤 Broadcasting...</u>\n\n"
            f"📊 Total: <code>{total}</code>\n"
            f"✅ Successful: <code>{successful}</code>\n"
            f"🚫 Blocked: <code>{blocked}</code>\n"
            f"🗑️ Deleted: <code>{deleted}</code>\n"
            f"❌ Failed: <code>{unsuccessful}</code></b>"
        )

    async def edit_status(pls_wait: Message, force: bool = False) -> None:
        """
        Edit the status message. Throttled to _STATUS_EDIT_INTERVAL seconds
        unless force=True, to avoid hitting Telegram edit flood limits.
        """
        nonlocal _last_edit
        now = time.monotonic()
        if not force and (now - _last_edit) < _STATUS_EDIT_INTERVAL:
            return
        _last_edit = now
        try:
            await pls_wait.edit(_status_text())
        except Exception:
            pass

    async def send_one(chat_id: int) -> None:
        """Send broadcast message to a single user and update counters."""
        nonlocal successful, blocked, deleted, unsuccessful

        try:
            c_msg: Message | None = None
            p_msg: Message | None = None

            if b_type in (None, 's', 'p', 'pf', 'a') or b_type.startswith('a'):
                silent = b_type == 's'
                c_msg = await retry_on_flood(broadcast_msg.copy)(
                    chat_id=chat_id,
                    disable_notification=silent,
                )
            elif b_type in ('f', 'pf'):
                c_msg = await retry_on_flood(broadcast_msg.forward)(chat_id=chat_id)
            else:
                c_msg = await retry_on_flood(broadcast_msg.copy)(chat_id=chat_id)

            # Pin if requested
            if b_type in ('p', 'pf') and c_msg:
                p_msg = await retry_on_flood(c_msg.pin)(
                    both_sides=True, disable_notification=True
                )

            successful += 1

            effective_delay = time_period
            if (b_type and b_type.startswith('a')) and ((not isinstance(effective_delay, int)) or effective_delay < 1):
                effective_delay = 86400

            if isinstance(effective_delay, int) and effective_delay > 0:
                if c_msg:
                    asyncio.create_task(delete_message_after_delay(c_msg, effective_delay))
                if p_msg:
                    asyncio.create_task(delete_message_after_delay(p_msg, effective_delay))

        except UserIsBlocked:
            await shanks_db.del_user(chat_id)
            blocked += 1

        except InputUserDeactivated:
            await shanks_db.del_user(chat_id)
            deleted += 1

        except Exception as e:
            logger.error(f"Broadcast error for {chat_id}: {e}")
            unsuccessful += 1

    pls_wait = await retry_on_flood(message.reply)(
        "<i>📤 Broadcasting... This may take a while.</i>"
    )


    CHUNK = 20
    for i in range(0, total, CHUNK):
        chunk = query[i:i + CHUNK]
        await asyncio.gather(*(send_one(uid) for uid in chunk), return_exceptions=True)
        await edit_status(pls_wait)
        await asyncio.sleep(1)

    # Final update — always force-edit so the completed status is shown
    final_status = (
        "<b><u>✅ Broadcast Completed</u>\n\n"
        f"📊 Total: <code>{total}</code>\n"
        f"✅ Successful: <code>{successful}</code>\n"
        f"🚫 Blocked: <code>{blocked}</code>\n"
        f"🗑️ Deleted: <code>{deleted}</code>\n"
        f"❌ Failed: <code>{unsuccessful}</code></b>"
    )
    try:
        await pls_wait.edit(final_status)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Ban / Unban
# ---------------------------------------------------------------------------

@Bot.on_message(filters.command('ban') & filters.private )
async def ban_user(client, message: Message):
    if await is_not_admin(message):
        return

    user_id = _extract_user_id(message)
    if not user_id:
        return await retry_on_flood(message.reply_text)(
            tr_small_caps("__Give me a user id / reply to a user__")
        )

    # Run DB update, lookup, and notification concurrently
    user, _ = await asyncio.gather(
        igrone_error(client.get_users)(user_id),
        shanks_db.update_ban_user(user_id, True),
    )

    await asyncio.gather(
        send_message(user, mode_text="User Banned", by_user=message.from_user),
        retry_on_flood(message.reply_text)(f"<i>✅ Banned User {user_id}</i>"),
        igrone_error(client.send_message)(user_id, "<i>❌ You are Banned from this Bot.</i>"),
    )


@Bot.on_message(filters.command('unban') & filters.private )
async def unban_user(client, message: Message):
    if await is_not_admin(message):
        return

    user_id = _extract_user_id(message)
    if not user_id:
        return await retry_on_flood(message.reply_text)(
            "__Give me a user id / reply to a user__"
        )

    user, _ = await asyncio.gather(
        igrone_error(client.get_users)(user_id),
        shanks_db.update_ban_user(user_id, False),
    )

    await asyncio.gather(
        send_message(user, mode_text="User UnBanned", by_user=message.from_user),
        retry_on_flood(message.reply_text)(f"**✅ UnBanned User {user_id}**"),
        igrone_error(client.send_message)(
            user_id, "**__✅ You are UnBanned from this Bot. Please Follow Rules__**"
        ),
    )


# ---------------------------------------------------------------------------
# Admin management
# ---------------------------------------------------------------------------

@Bot.on_message(filters.command(['add_admin', 'addadmin']) & filters.private )
async def add_admin(client, message: Message):
    if await is_not_admin(message):
        return

    user_id = _extract_user_id(message)
    if not user_id:
        return await retry_on_flood(message.reply_text)(
            "__Give me a user id / reply to a user__"
        )

    user, _ = await asyncio.gather(
        igrone_error(client.get_users)(user_id),
        shanks_db.add_admin(user_id),
    )

    await asyncio.gather(
        send_message(user, mode_text="Added As Admin", by_user=message.from_user),
        retry_on_flood(message.reply_text)(f"**__✅ Promoted User {user_id} as Admin__**"),
        igrone_error(client.send_message)(user_id, "**__✅ You are now an Admin of this Bot__**"),
    )


# ---------------------------------------------------------------------------
# Credits management
# ---------------------------------------------------------------------------

@Bot.on_message(filters.command('add_credits') & filters.private )
async def add_credits(client, message: Message):
    if await is_not_admin(message):
        return

    user_id: int | None = None
    credits: int | None = None

    if message.reply_to_message:
        user_id = message.reply_to_message.from_user.id
        try:
            credits = int(message.text.split()[-1])
        except (ValueError, IndexError):
            credits = None
    else:
        try:
            parts = message.text.split()
            user_id = int(parts[-2])
            credits = int(parts[-1])
        except (ValueError, IndexError):
            pass

    if user_id is None or credits is None:
        return await retry_on_flood(message.reply_text)(tr_small_caps(
            "__Give me a user id and credits / reply to a user and credit__\n\n"
            "__Example:__ `/add_credits 123456789 10`"
        ))

    user, _ = await asyncio.gather(
        igrone_error(client.get_users)(user_id),
        shanks_db.add_credits(user_id, credits),
    )

    await asyncio.gather(
        send_message(user, mode_text=f"Added {credits} Credits", by_user=message.from_user),
        retry_on_flood(client.send_message)(
            user_id, tr_small_caps(f"**__✅ You have been credited with {credits} credits__**")
        ),
        retry_on_flood(message.reply_text)(
            f"**__✅ Credited {credits} credits to user {user_id}__**"
        ),
    )
