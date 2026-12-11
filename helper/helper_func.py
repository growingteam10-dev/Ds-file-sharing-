from datetime import datetime, timedelta, timezone

import re
import asyncio
import time

from pyrogram import filters
from pyrogram.enums import ChatMemberStatus, ButtonStyle
from pyrogram.types import (
    Chat, InlineKeyboardButton, Message,
    InlineKeyboardMarkup, LinkPreviewOptions
)
from config import LOG_CHANNEL, OWNER_ID, SECRET_KEY
from pyrogram.errors.exceptions.bad_request_400 import UserNotParticipant
from pyrogram.errors import FloodWait

from logger import get_logger
from .database import shanks_db
from bot import Bot

from zoneinfo import ZoneInfo
from typing import Optional

import base64
import hashlib
import functools
from functools import lru_cache

from FORMATS import FORCE_MSG, PICS, AUTO_DEL_SUCCESS_MSG
import random


logger = get_logger(__name__)

SECRET_KEY = str(SECRET_KEY)
NEPAL_TZ = ZoneInfo('Asia/Kathmandu')
_DERIVED_KEY: bytes = hashlib.sha256(SECRET_KEY.encode()).digest()

# ---------------------------------------------------------------------------
# Tunables (seconds)
# ---------------------------------------------------------------------------
ADMIN_TTL = 15        # admin list cache
FSB_TTL = 15          # force-sub channel list cache
MEMBER_TTL = 120      # "user already joined" cache (positive results only)
CHAT_TTL = 300        # get_chat() cache
INVITE_TTL_MAX = 300  # request-mode invite link reuse
_CACHE_MAX = 100_000  # hard bound for per-user dict/set caches

_bg_tasks: set = set()


def _spawn_bg(coro) -> None:
    """create_task with a strong ref (bare create_task can be GC'd mid-run)."""
    task = asyncio.create_task(coro)
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)


# ---------------------------------------------------------------------------
# Utility helpers
# ---------------------------------------------------------------------------

def split_list(input_list, pagination: int = 0, chunk_size: int = 2):
    if pagination > 0:
        return input_list[(pagination - 1) * chunk_size:pagination * chunk_size]

    return [input_list[i:i + chunk_size] for i in range(0, len(input_list), chunk_size)]


def calculate_time_remaining(link_created_time: datetime, link_expiry_seconds: int) -> str:
    """Calculate time remaining until link expires. Shows seconds if < 60s, minutes if >= 60s."""
    try:
        if isinstance(link_created_time, datetime) and link_created_time.tzinfo is None:
            link_created_time = link_created_time.replace(tzinfo=timezone.utc) #noqa

        expiry_time = link_created_time + timedelta(seconds=link_expiry_seconds)
        seconds_remaining = int((expiry_time - datetime.now(timezone.utc)).total_seconds()) #noqa

        if seconds_remaining <= 0:
            return "0 sᴇᴄ"

        if seconds_remaining < 60:
            return f"{seconds_remaining} sᴇᴄ"

        return f"{seconds_remaining // 60} ᴍɪɴ"
    except Exception as e:
        logger.exception(f"Error calculating time remaining: {e}")
        return f"{link_expiry_seconds // 60} ᴍɪɴ"


_STYLES = (ButtonStyle.PRIMARY, ButtonStyle.DANGER, ButtonStyle.SUCCESS)


def random_pic():
    try:
        return random.choice(PICS) if PICS else None  # was IndexError on empty PICS
    except Exception:
        return None


def random_style():
    return random.choice(_STYLES)


# ---------------------------------------------------------------------------
# Small caps
# ---------------------------------------------------------------------------
_SMALL_CAPS_TABLE = str.maketrans(
    "abcdefghijklmnopqrstuvwxyz",
    "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ",
)

# group 1 = {placeholder} or <tag> (kept as-is), group 2 = plain text (converted)
_PATTERN = re.compile(r"(\{[^}]*\}|<[^>]*>)|([^{}<>]+)")


def _sc_repl(m) -> str:
    return m[1] or m[2].lower().translate(_SMALL_CAPS_TABLE)


@lru_cache(maxsize=2048)
def _tr_cached(text: str) -> str:
    return _PATTERN.sub(_sc_repl, text)


def tr_small_caps(text: str) -> str:
    if not text:
        return ""
    return _tr_cached(text if type(text) is str else str(text))


# ---------------------------------------------------------------------------
# Encode / decode  (same algorithm + same output; only the XOR loop is faster)
# ---------------------------------------------------------------------------

@lru_cache(maxsize=16)
def _get_key(secret_key: str) -> bytes:
    return _DERIVED_KEY if secret_key == SECRET_KEY else hashlib.sha256(secret_key.encode()).digest()


def _xor(data: bytes, key: bytes) -> bytes:
    """Repeating-key XOR done as one big-int XOR (C speed instead of a Python loop)."""
    n = len(data)
    if not n:
        return b""
    reps, rem = divmod(n, len(key))
    stream = key * reps + key[:rem]
    return (int.from_bytes(data, "big") ^ int.from_bytes(stream, "big")).to_bytes(n, "big")


async def encode(string: str, secret_key: str = SECRET_KEY) -> str:
    """Encode a string using an XOR cipher with a SHA-256 derived key."""
    encrypted = _xor(string.encode('utf-8'), _get_key(secret_key))
    return base64.urlsafe_b64encode(encrypted).decode('ascii').rstrip('=')


async def decode(encoded_string: str) -> str:
    try:
        return await sc_decode(encoded_string)
    except Exception:
        return await simple_decode(encoded_string)


async def sc_decode(encoded_string: str, secret_key: str = SECRET_KEY) -> str:
    """Decode a string using an XOR cipher with a SHA-256 derived key."""
    padded = encoded_string + '=' * (-len(encoded_string) % 4)
    encrypted = base64.urlsafe_b64decode(padded)
    return _xor(encrypted, _get_key(secret_key)).decode('utf-8')


async def simple_encode(string: str):
    string_bytes = string.encode("ascii")
    base64_bytes = base64.urlsafe_b64encode(string_bytes)
    base64_string = (base64_bytes.decode("ascii")).strip("=")
    return base64_string


async def simple_decode(base64_string: str):
    base64_string = base64_string.strip("=")
    base64_bytes = (base64_string + "=" * (-len(base64_string) % 4)).encode("ascii")
    string_bytes = base64.urlsafe_b64decode(base64_bytes)
    string = string_bytes.decode("ascii")
    return string


# ---------------------------------------------------------------------------
# Error suppression decorator
# ---------------------------------------------------------------------------
def igrone_error(func, sync=False):
    @functools.wraps(func)
    async def wrapper(*args, **kwargs):
        try:
            if sync:
                return await asyncio.to_thread(func, *args, **kwargs)
            return await func(*args, **kwargs)
        except Exception as e:
            logger.debug("igrone_error(%s): %r", getattr(func, "__name__", func), e)
            return
    return wrapper


# ---------------------------------------------------------------------------
# Admin filter
# ---------------------------------------------------------------------------
_admins_cache: tuple = (0.0, frozenset())


async def _get_admin_ids() -> frozenset:
    global _admins_cache
    ts, ids = _admins_cache
    if ts and (time.monotonic() - ts) < ADMIN_TTL:
        return ids
    ids = frozenset(await shanks_db.get_admins() or ())
    _admins_cache = (time.monotonic(), ids)
    return ids


def invalidate_admins() -> None:
    """Call after adding/removing an admin."""
    global _admins_cache
    _admins_cache = (0.0, frozenset())


async def is_admins_(filter, client, update):
    user = getattr(update, "from_user", None)
    if not user:
        return False
    if user.id == OWNER_ID:
        return True
    try:
        return user.id in await _get_admin_ids()
    except Exception:
        logger.exception("is_admins_ failed")
        return False

is_admins = filters.create(is_admins_)

_NOT_ADMIN_TXT = "<b><blockquote>Yᴏᴜʀ ɴᴏᴛ ᴍʏ Sᴇɴᴘᴀɪ, sᴏ ғᴜᴄᴋ ᴏғғ !</blockquote></b>"


async def is_not_admin(update: Message) -> bool:
    user = getattr(update, "from_user", None)
    if user:
        if user.id == OWNER_ID:
            return False
        try:
            if user.id in await _get_admin_ids():
                return False
        except Exception:
            logger.exception("is_not_admin failed")

    # Not an admin: a failed reply must NOT turn into "allowed" (it used to).
    try:
        target = update if isinstance(update, Message) else update.message
        await retry_on_flood(target.reply_text)(_NOT_ADMIN_TXT)
    except Exception:
        pass
    return True


# ---------------------------------------------------------------------------
# Logging helpers
# ---------------------------------------------------------------------------
@igrone_error
async def send_message(user, mode_text="User Added", by_user=None):
    current_time = datetime.now(NEPAL_TZ).strftime('%Y-%m-%d %I:%M:%S %p %Z')
    await retry_on_flood(Bot.send_message)(
        LOG_CHANNEL,
        text=(
            f"👤 <b>{mode_text}</b>\n\n"
            f"🆔 <b>User ID:</b> <code>{user.id}</code>\n"
            f"👤 <b>Name:</b> {user.mention}\n"
            f"📅 <b>Time:</b> {current_time}\n"
            f"👤 <b>By:</b> {by_user.mention if by_user else 'Unknown'}"
        )
    )
    return


_known_users: set = set()


async def _log_new_user(user_id: int) -> None:
    user = await Bot.get_users(user_id)
    await send_message(user)


@igrone_error
async def ensure_user(user_id: int):
    if user_id in _known_users:
        return

    if not await shanks_db.present_user(user_id):
        await shanks_db.add_user(user_id)
        _spawn_bg(igrone_error(_log_new_user)(user_id))

    if len(_known_users) >= _CACHE_MAX:
        _known_users.clear()
    _known_users.add(user_id)


# ---------------------------------------------------------------------------
# Duration parsing  (tables/regex built once, not on every call)
# ---------------------------------------------------------------------------
_UNIT_SECONDS = {
    's': 1, 'sec': 1, 'second': 1, 'seconds': 1,
    'm': 60, 'min': 60, 'minute': 60, 'minutes': 60,
    'h': 3600, 'hr': 3600, 'hour': 3600, 'hours': 3600,
    'd': 86400, 'day': 86400, 'days': 86400,
    'w': 604800, 'wk': 604800, 'week': 604800, 'weeks': 604800,
    'mo': 2592000, 'month': 2592000, 'months': 2592000, "mon": 2592000,
    'y': 31536000, 'yr': 31536000, 'year': 31536000, 'years': 31536000,
}

_UNIT_NAMES = {
    31536000: ('year', 'years'),
    2592000: ('month', 'months'),
    604800: ('week', 'weeks'),
    86400: ('day', 'days'),
    3600: ('hour', 'hours'),
    60: ('minute', 'minutes'),
    1: ('second', 'seconds'),
}
_UNIT_NAMES_DESC = tuple(sorted(_UNIT_NAMES.items(), reverse=True))
_DURATION_RE = re.compile(r'([+-]?\d*\.?\d+)\s*([a-zA-Z]+)')


def parse_duration_to_seconds(duration_str: str, return_to_format: bool = False) -> int | str | None:
    """
    Parse a duration string and return the equivalent number of seconds.

    Supported formats:
    - Single units: 1s, 1 sec, 1 second, 1seconds
    - Combined units: "1h30m", "2d4h30m10s"
    - Decimal values: "1.5h", "0.5 day"
    - Negative values: "-1h", "-30m"

    Args:
        duration_str (str): String containing duration (e.g., "1d", "2 hours", "30m", "1h30m")
        return_to_format (bool): If True, returns a human-readable string.

    Returns:
        int | str | None
    """
    duration_str = str(duration_str).strip()
    if not duration_str:
        return None

    if duration_str.replace('.', '', 1).replace('-', '', 1).isdigit():
        seconds = float(duration_str)
        if return_to_format:
            return format_duration(seconds)
        return int(seconds)

    matches = _DURATION_RE.findall(duration_str)
    if not matches:
        return None

    total_seconds = 0.0
    for value_str, unit_str in matches:
        try:
            value = float(value_str)
        except ValueError:
            return None

        unit_str = unit_str.lower()
        # Exact match first (fixes "mo"/"month(s)" being read as minutes),
        # then the old fuzzy prefix match ("hrs", "mins", "secs"...).
        mult = _UNIT_SECONDS.get(unit_str)
        if mult is None:
            for unit, s in _UNIT_SECONDS.items():
                if unit_str.startswith(unit) or unit.startswith(unit_str):
                    mult = s
                    break
            else:
                return None

        total_seconds += value * mult

    if return_to_format:
        return format_duration(total_seconds)

    return int(total_seconds)


def format_duration(seconds: float, unit_names: dict | None = None) -> str:
    """Format a number of seconds into a human-readable duration string."""
    if seconds == 0:
        return "0 seconds"

    items = _UNIT_NAMES_DESC if unit_names is None else sorted(unit_names.items(), reverse=True)

    is_negative = seconds < 0
    seconds = abs(seconds)

    parts = []
    for unit_val, (singular, plural) in items:
        if seconds >= unit_val:
            count = int(seconds // unit_val)
            seconds %= unit_val
            parts.append(f"{count} {singular if count == 1 else plural}")

    if seconds > 0:
        formatted = f"{seconds:.3f}".rstrip('0').rstrip('.')
        parts.append(f"{formatted} {'second' if formatted == '1' else 'seconds'}")

    result = ", ".join(parts)
    return f"-{result}" if is_negative else result


# ---------------------------------------------------------------------------
# Chat helpers
# ---------------------------------------------------------------------------

async def get_chat(chat_id: int) -> Optional[Chat]:
    try:
        return await retry_on_flood(Bot.get_chat)(chat_id)
    except Exception:
        return None


_MEMBER_STATUSES = frozenset((
    ChatMemberStatus.OWNER,
    ChatMemberStatus.ADMINISTRATOR,
    ChatMemberStatus.MEMBER,
))

_member_ok: dict = {}      # (chat_id, user_id) -> expiry   (joined users only)
_chat_cache: dict = {}     # chat_id -> (expiry, Chat)
_invite_cache: dict = {}   # (chat_id, time_limit) -> (expiry, link)


async def _cached_chat(chat_id: int) -> Optional[Chat]:
    hit = _chat_cache.get(chat_id)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    chat = await get_chat(chat_id)
    if isinstance(chat, Chat):
        _chat_cache[chat_id] = (time.monotonic() + CHAT_TTL, chat)
    return chat


async def check_chat_status(chat_id: int, user_id: int) -> tuple[Optional[str], Optional[str]]:
    key = (chat_id, user_id)
    exp = _member_ok.get(key)
    if exp and exp > time.monotonic():
        return None, None

    async def is_user_in_chat() -> bool:
        try:
            member = await retry_on_flood(Bot.get_chat_member)(chat_id=chat_id, user_id=user_id)
            if (member is not None) and ( member.status in _MEMBER_STATUSES ):
                if len(_member_ok) >= _CACHE_MAX:
                    _member_ok.clear()

                _member_ok[key] = time.monotonic() + MEMBER_TTL
                return True

            if await shanks_db.is_user_in_db(chat_id, user_id):
                return True

        except (Exception, UserNotParticipant):
            return False

    if await is_user_in_chat():
        return None, None

    try:
        channel, fsb_data = await asyncio.gather(
            _cached_chat(chat_id), shanks_db.get_fsb(chat_id)
        )
        if not isinstance(channel, Chat) or not fsb_data:
            return None, None

        if user_id in fsb_data.get('users', []):
            return None, None

        if not fsb_data.get("request_mode", False):
            return channel.title, channel.invite_link

        raw_limit = fsb_data.get("time_limit", 0)
        try:
            time_limit_secs = int(raw_limit) if raw_limit else 0
        except (TypeError, ValueError):
            time_limit_secs = 0

        ckey = (chat_id, time_limit_secs)
        hit = _invite_cache.get(ckey)
        now = time.monotonic()
        if hit and hit[0] > now:
            return channel.title, hit[1]

        kwargs = {"creates_join_request": True}
        if time_limit_secs > 0:
            kwargs["expire_date"] = datetime.now() + timedelta(seconds=time_limit_secs)

        invite = await retry_on_flood(Bot.create_chat_invite_link)(channel.id, **kwargs)

        ttl = INVITE_TTL_MAX if time_limit_secs <= 0 else min(INVITE_TTL_MAX, time_limit_secs / 2)
        _invite_cache[ckey] = (now + ttl, invite.invite_link)
        return channel.title, invite.invite_link

    except Exception as er:
        logger.exception(er)
        return None, None


# ---------------------------------------------------------------------------
# Force-subscribe decorator
# ---------------------------------------------------------------------------
_fsb_list_cache: tuple = (0.0, ())
_FORCE_TMPL = tr_small_caps(FORCE_MSG)          # translated once, not per update
_LBL_TRY = tr_small_caps(" Try Again ")
_LBL_CLOSE = tr_small_caps(" Close ")


async def _get_fsb_channels() -> tuple:
    global _fsb_list_cache
    ts, chans = _fsb_list_cache
    if ts and (time.monotonic() - ts) < FSB_TTL:
        return chans
    chans = tuple(await shanks_db.get_all_fsb() or ())
    _fsb_list_cache = (time.monotonic(), chans)
    return chans


def invalidate_fsb_cache() -> None:
    """Call after adding/removing/editing a force-sub channel."""
    global _fsb_list_cache
    _fsb_list_cache = (0.0, ())
    _invite_cache.clear()
    _chat_cache.clear()


def is_subscribed(func):
    @functools.wraps(func)
    async def wrapper(client, update, *args, **kwargs):
        channels = await _get_fsb_channels()
        if not channels:
            return await func(client, update, *args, **kwargs)

        user = update.from_user
        results = await asyncio.gather(
            *(check_chat_status(ch, user.id) for ch in channels),
            return_exceptions=True,
        )

        inline_button = []
        for result in results:
            if not isinstance(result, tuple) or len(result) != 2:
                continue

            channel_title, invite_link = result
            if invite_link and channel_title:
                inline_button.append([
                    InlineKeyboardButton(
                        f" {channel_title} ",
                        url=invite_link,
                        style=ButtonStyle.PRIMARY
                    )
                ])

        if not inline_button:
            return await func(client, update, *args, **kwargs)

        text = update.text or ""
        parts = text.split(" ", 1)
        xtext = parts[1].strip() if len(parts) > 1 else text.replace("/", "").strip()

        inline_button.append([
            InlineKeyboardButton(
                _LBL_TRY,
                url=f"https://t.me/{client.username}?start={xtext}",
                style=ButtonStyle.SUCCESS
            ),
            InlineKeyboardButton(
                _LBL_CLOSE,
                callback_data="close",
                style=ButtonStyle.DANGER
            ),
        ])
        reply_markup = InlineKeyboardMarkup(inline_button)

        force_msg = _FORCE_TMPL.format(
            first=user.first_name,
            last=user.last_name,
            username=f"@{user.username}" if user.username else None,
            mention=user.mention,
            id=user.id,
        )

        rand_pic = random_pic()
        if rand_pic:
            try:
                await retry_on_flood(update.reply)(
                    link_preview_options=LinkPreviewOptions(
                        url=rand_pic, show_above_text=True
                    ),
                    text=force_msg,
                    reply_markup=reply_markup,
                )
                return
            except Exception:
                pass

        await retry_on_flood(update.reply_text)(
            text=force_msg,
            reply_markup=reply_markup,
        )
        return

    return wrapper


# ---------------------------------------------------------------------------
# Flood-wait retry decorator
# ---------------------------------------------------------------------------

def retry_on_flood(func):
    """Wrap an async callable so it retries indefinitely on FloodWait."""
    @functools.wraps(func)
    async def wrapped(*args, **kwargs):
        while True:
            try:
                return await func(*args, **kwargs)
            except FloodWait as e:
                wait = int(e.value) + 2
                logger.warning(f"FloodWait: sleeping {wait}s")
                await asyncio.sleep(wait)
            except UserNotParticipant:
                return


    return wrapped


# ---------------------------------------------------------------------------
# Message fetching
# ---------------------------------------------------------------------------
_fetch_sem = asyncio.Semaphore(4)


async def get_messages(client, message_ids: list) -> list[Message]:
    """Fetch messages in batches of 200 (in parallel, order kept), filtering out empty stubs."""
    if not message_ids:
        return []

    chat_id = client.db_channel.id

    async def fetch(batch_ids):
        async with _fetch_sem:
            try:
                msgs = await retry_on_flood(client.get_messages)(
                    chat_id=chat_id, message_ids=batch_ids,
                )
                return msgs if isinstance(msgs, list) else [msgs]
            except Exception as e:
                logger.error(f"Error fetching batch {batch_ids[:3]}…: {e}")
                return []

    batches = [message_ids[i:i + 200] for i in range(0, len(message_ids), 200)]
    results = await asyncio.gather(*(fetch(b) for b in batches))

    return [
        msg for batch in results for msg in batch
        if not getattr(msg, 'empty', False)
    ]


_TME_RE = re.compile(r"https://t.me/(?:c/)?(.*)/(\d+)")


async def get_message_id(client, message: Message | str) -> int:
    is_str = isinstance(message, str)
    if not is_str and message.forward_from_chat:
        if message.forward_from_chat.id == client.db_channel.id:
            return message.forward_from_message_id
        return 0

    if not is_str and message.forward_sender_name:
        return 0

    msg_text = message.text if not is_str else message
    if msg_text:
        matches = _TME_RE.match(msg_text)
        if not matches:
            return 0

        channel_id = matches.group(1)
        msg_id = int(matches.group(2))

        if channel_id.isdigit():
            if f"-100{channel_id}" == str(client.db_channel.id):
                return msg_id

        else:
            if channel_id == client.db_channel.username:
                return msg_id

    return 0


# ---------------------------------------------------------------------------
# Uptime formatter
# ---------------------------------------------------------------------------

def get_readable_time(seconds: int) -> str:
    count = 0
    up_time = ""
    time_list = []
    time_suffix_list = ["s", "m", "h", "days"]

    while count < 4:
        count += 1
        remainder, result = divmod(seconds, 60) if count < 3 else divmod(seconds, 24)
        if seconds == 0 and remainder == 0:
            break
        time_list.append(int(result))
        seconds = int(remainder)

    for x in range(len(time_list)):
        time_list[x] = str(time_list[x]) + time_suffix_list[x]

    if len(time_list) == 4:
        up_time += f"{time_list.pop()}, "

    time_list.reverse()
    up_time += ":".join(time_list)

    return up_time


# ---------------------------------------------------------------------------
# Auto-delete task
# ---------------------------------------------------------------------------
_LBL_AGAIN = tr_small_caps(" Get Your File Again! ")


@igrone_error
async def delete_file(
    messages,
    process,
    sleep_time: int = 0,
    del_msg=AUTO_DEL_SUCCESS_MSG,
    decode_string: str = "",
) -> None:
    await asyncio.sleep(sleep_time)

    messages = messages if isinstance(messages, list) else [messages]

    by_chat: dict = {}
    for m in messages:
        by_chat.setdefault(m.chat.id, []).append(m.id)

    async def delete_chunk(chat_id, ids):
        try:
            await retry_on_flood(Bot.delete_messages)(chat_id=chat_id, message_ids=ids)
        except Exception:
            return

    await asyncio.gather(*(
        delete_chunk(chat_id, ids[i:i + 100])
        for chat_id, ids in by_chat.items()
        for i in range(0, len(ids), 100)
    ))

    if del_msg and process:
        keyboard = None

        if decode_string:
            encode_string = await encode(decode_string)
            tg_link = f"https://t.me/{Bot.username}?start={encode_string}"
            keyboard = InlineKeyboardMarkup(
                [[InlineKeyboardButton(_LBL_AGAIN, url=tg_link)]]
            )

        await retry_on_flood(process.edit_text)(del_msg, reply_markup=keyboard)

    return
