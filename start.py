import asyncio
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from html import escape as htmlescape

from pyrogram import filters
from pyrogram.enums import ButtonStyle as bs
from pyrogram.types import (
    Message, InlineKeyboardMarkup, InlineKeyboardButton,
    LinkPreviewOptions
)

from bot import Bot
from config import OWNER_LINK

from FORMATS import START_MSG, AUTO_DELETE_MSG, BAN_TXT
from helper.helper_func import (
    retry_on_flood, is_subscribed, decode, get_messages,
    delete_file, ensure_user, parse_duration_to_seconds, random_pic,
    calculate_time_remaining, tr_small_caps
)
from helper.listenLib import get_chat_info, get_channel_member_count
from helper.premium_emojis import tg_emoji, get_emoji_id


from logger import get_logger
from helper.database import shanks_db
from helper.my_token import new_token_system, send_user_old_token

logger = get_logger(__name__)

# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------
COPY_DELAY = 0.25          # was 0.5s; retry_on_flood already handles FloodWait
SETTINGS_TTL = 30          # seconds
KNOWN_USERS_MAX = 200_000  # bound the in-memory "already registered" set

# --------------------------------------------------------------------------
# Static strings: build once at import instead of on every update
# --------------------------------------------------------------------------
_T = tr_small_caps
_LINE = "━━━━━━━━━━━━━━━━━━━━"

TXT_WAIT = _T(f"<b><i>{tg_emoji('time', '⏳')} Please wait...</i></b>")
TXT_FETCH = _T(f"<b><i>{tg_emoji('search', '🔍')} Fetching your files from database...</i></b>")
TXT_TOKEN_INVALID = _T(f"<b><i>{tg_emoji('cross', '❌')} This token is not valid!</i></b>")
TXT_TOKEN_NOT_YOURS = _T(f"<b><i>{tg_emoji('lock', '🔒')} This token is not for you!</i></b>")
TXT_ONLY_CREDIT = _T(f"<b><i>{tg_emoji('info', 'ℹ️')} This command is only available in credit mode.</i></b>")
TXT_BAD_LINK = _T(f"<b><i>{tg_emoji('cross', '❌')} Invalid or corrupted link!</i></b>")
TXT_FETCH_FAIL = _T(f"<b><i>{tg_emoji('cross', '❌')} Something went wrong while fetching files!</i></b>")
TXT_NO_FILES = _T(f"<b><i>{tg_emoji('info', 'ℹ️')} No files found in database.</i></b>")
TXT_ERROR = _T(f"<b><i>{tg_emoji('cross', '❌')} An error occurred while processing your request!</i></b>")
TXT_BUSY = _T(f"<b><i>{tg_emoji('time', '⏳')} Your previous request is still being processed...</i></b>")
TXT_INVALID_REQ = _T(f"<b>{tg_emoji('cross', '❌')} Invalid request link!</b>")
TXT_INVALID_CHANNEL = _T(f"<b>{tg_emoji('cross', '❌')} Invalid channel ID!</b>")
TXT_INVALID_TIME = _T(f"<b>{tg_emoji('cross', '❌')} Invalid time limit!</b>")
TXT_LINK_FAIL = _T(f"<b>{tg_emoji('cross', '❌')} Failed to create invite link...</b>")
TXT_DECODE_FAIL = _T(f"<b>{tg_emoji('cross', '❌')} Failed to decode the message!</b>")
TXT_START_TMPL = _T(START_MSG)

LBL_CHANNELS = _T("Channels")
LBL_ABOUT = _T("About Me")
LBL_CLOSE = _T("Close")
LBL_OWNER = _T("Owner")
OWNER_OK = bool(OWNER_LINK) and str(OWNER_LINK).startswith(("http", "t.me", "telegram"))


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------
_bg_tasks: set = set()
_known_users: set = set()
_in_flight: set = set()


def _spawn(coro) -> asyncio.Task:
    """create_task that keeps a strong ref (bare create_task can be GC'd mid-run)."""
    task = asyncio.create_task(coro)
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)
    return task


async def _safe_delete(msg: Message | None) -> None:
    if not msg:
        return

    try:
        await retry_on_flood(msg.delete)()
    except Exception:
        pass


def _to_int(value, default: int = 0) -> int:
    try:
        return int(value) if value else default
    except (TypeError, ValueError):
        return default


def _to_seconds(value) -> int:
    if not value:
        return 0

    try:
        return int(parse_duration_to_seconds(str(value)) or 0)
    except (TypeError, ValueError):
        return 0


async def _ensure_user(user_id: int) -> None:
    """Skip the DB write for users we already registered in this process."""

    if user_id in _known_users:
        return

    await ensure_user(user_id)

    if len(_known_users) >= KNOWN_USERS_MAX:
        _known_users.clear()

    _known_users.add(user_id)


def _div_exact(value: str, divisor: int) -> int:
    """Integer division (no float precision loss); reject tampered values."""
    q, r = divmod(int(value), divisor)

    if r:
        raise ValueError("not a multiple of channel id")

    return q


def _parse_ids(decoded: str, channel_abs: int) -> list:
    parts = decoded.split("-")

    try:

        if len(parts) == 3:
            start = _div_exact(parts[1], channel_abs)
            end = _div_exact(parts[2], channel_abs)
            step = 1 if start <= end else -1
            return list(
                range(
                    start,
                    end + step,
                    step
                )
            )

        if len(parts) == 2:
            return [_div_exact(parts[1], channel_abs)]
    except (ValueError, ZeroDivisionError):
        pass

    return []


# --------------------------------------------------------------------------
# Settings cache
# --------------------------------------------------------------------------
@dataclass(slots=True)
class BotData:
    shortner_mode: str | None
    multi_shornter: int | None
    shortner_credit: int | None
    sh_time_limit: int | None
    custom_caption: str | None
    protect_content: bool | None
    auto_delete_time: int | None


_SETTING_KEYS = (
    "shortner_mode", "multi_shornter", "shortner_credit", "sh_time_limit",
    "custom_caption", "protect_content", "auto_delete_time",
)
_settings_cache: BotData | None = None
_settings_cache_ts: float = 0.0
_settings_lock = asyncio.Lock()


async def get_cached_settings(force: bool = False) -> BotData:
    """Return bot settings, hitting the DB at most once per TTL window."""
    global _settings_cache, _settings_cache_ts

    if (
        not force
        and _settings_cache is not None
        and (time.monotonic() - _settings_cache_ts) < SETTINGS_TTL
    ):
        return _settings_cache

    async with _settings_lock:

        if (
            not force
            and _settings_cache is not None
            and (time.monotonic() - _settings_cache_ts) < SETTINGS_TTL
        ):
            return _settings_cache

        values = await asyncio.gather(
            *(shanks_db.get_settings(k) for k in _SETTING_KEYS)
        )
        _settings_cache = BotData(**dict(zip(_SETTING_KEYS, values)))
        _settings_cache_ts = time.monotonic()
        return _settings_cache


def invalidate_settings() -> None:
    """Call this right after an admin changes any setting."""
    global _settings_cache, _settings_cache_ts
    _settings_cache = None
    _settings_cache_ts = 0.0


# --------------------------------------------------------------------------
# Token / shortener flow
# --------------------------------------------------------------------------
async def token_system(
    client, message: Message,
    decode_string: str,
    bs_settings: BotData,
    temp_msg: Message
):
    user_id = message.from_user.id

    parts = decode_string.split(":", 1)

    if len(parts) < 2:
        return

    current_token = await shanks_db.get_token(parts[1])

    if not current_token:
        await retry_on_flood(temp_msg.edit_text)(TXT_TOKEN_INVALID)
        return

    if current_token.get("user_id", 0) != user_id:
        await retry_on_flood(temp_msg.edit_text)(TXT_TOKEN_NOT_YOURS)
        return

    time_use = current_token.get("time_use", 0)

    try:
        created_at = float(current_token.get("created_at", 0))
    except (TypeError, ValueError):
        created_at = 0.0

    if created_at and (created_at + 70) > time.time():
        await asyncio.gather(
            _safe_delete(temp_msg),
            send_user_old_token(
                client,
                message,
                current_token,
                True
            )
        )
        return

    multi = bs_settings.multi_shornter

    if multi in (0, 1) or time_use >= (multi or 1):
        mode = bs_settings.shortner_mode

        if not mode:
            await _safe_delete(temp_msg)
            return

        db_op, text = None, None

        if mode == "credit":
            credit = _to_int(bs_settings.shortner_credit, 3)
            db_op = shanks_db.add_credits(user_id, credit)
            text = _T(
                f"<b><i>{tg_emoji('gift', '🎁')} You received {credit} credits "
                f"for bypassing the shortner link!</i></b>"
            )

        elif mode == "time":
            seconds = _to_seconds(bs_settings.sh_time_limit) or 3600
            db_op = shanks_db.update_verfiy(user_id, seconds + time.time())
            label = parse_duration_to_seconds(str(seconds), return_to_format=True)
            text = _T(
                f"<b>{tg_emoji('time', '⏳')} You received {label} access "
                f"for bypassing the shortner link!</b>"
            )

        if db_op is not None:
            await asyncio.gather(db_op, retry_on_flood(temp_msg.edit_text)(text))

        await asyncio.gather(
            shanks_db.delete_token(current_token.get("_id", "")),
            retry_on_flood(message.delete)(),
            return_exceptions=True
        )

        await send_user_files(
            client,
            current_token.get("refer_link", ""),
            message,
            temp_msg,
            bs_settings
        )
        return

    await send_user_old_token(
        client,
        message,
        current_token
    )


# --------------------------------------------------------------------------
# /req link
# --------------------------------------------------------------------------
async def req_cmd(message: Message, decode_string: str, b24_string: str):
    try:
        parts = decode_string.split(":")

        if len(parts) != 3:
            await retry_on_flood(message.reply_text)(TXT_INVALID_REQ)
            return

        try:
            channel_id = int(parts[1])
        except ValueError:
            await retry_on_flood(message.reply_text)(TXT_INVALID_CHANNEL)
            return

        try:
            time_seconds = int(parts[2])
        except ValueError:
            time_seconds = 0

        if time_seconds <= 0:
            await retry_on_flood(message.reply_text)(TXT_INVALID_TIME)
            return

        invite_link, chat_info, member_count = await asyncio.gather(
            Bot.create_chat_invite_link(
                channel_id,
                creates_join_request=True,
                expire_date=datetime.now() + timedelta(seconds=time_seconds)
            ),
            get_chat_info(Bot, channel_id),
            get_channel_member_count(Bot, channel_id),
            return_exceptions=True
        )

        if isinstance(invite_link, BaseException):
            raise invite_link

        if not invite_link:
            await retry_on_flood(message.reply_text)(TXT_LINK_FAIL)
            return

        if isinstance(chat_info, BaseException):
            chat_info = None

        if isinstance(member_count, BaseException):
            member_count = "N/A"

        channel_name = htmlescape(chat_info.title) if chat_info and chat_info.title else "This Channel"
        time_remaining = calculate_time_remaining(invite_link.start_date, time_seconds)
        caption = (
            f"<b>{tg_emoji('link', '🔗')} ʜᴇʀᴇ ɪs ʏᴏᴜʀ ʟɪɴᴋ ꜰᴏʀ {channel_name}!</b>\n"
            f"{_LINE}\n"
            f"<b>{tg_emoji('stats', '📊')} sᴜʙs ➜</b> <code>{member_count}</code>\n\n"
            f"<blockquote><b>{tg_emoji('time', '⏳')} ʟɪɴᴋ ᴇxᴘɪʀᴇs ɪɴ {time_remaining}\n"
            f"ᴄʟɪᴄᴋ ʀᴇʟᴏᴀᴅ ɪꜰ ɪᴛ ᴇxᴘɪʀᴇs.</b></blockquote>"
        )

        buttons = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    _T("Join Channel"),
                    url=invite_link.invite_link,
                    style=bs.SUCCESS,
                    icon_custom_emoji_id=get_emoji_id('link')
                )
            ],
            [
                InlineKeyboardButton(
                    _T("Reload"),
                    callback_data=f"rd_lk_{b24_string}",
                    style=bs.PRIMARY,
                    icon_custom_emoji_id=get_emoji_id('reset')
                ),
                InlineKeyboardButton(
                    _T("Close"),
                    callback_data="close",
                    style=bs.DANGER,
                    icon_custom_emoji_id=get_emoji_id('cross')
                ),
            ],
        ])
        await retry_on_flood(message.reply_photo)(
            photo=random_pic(),
            caption=caption,
            reply_markup=buttons
        )

    except Exception as e:
        logger.error("req_cmd error: %s", e)

        try:
            await retry_on_flood(message.reply)(TXT_INVALID_REQ)
        except Exception:
            pass


# --------------------------------------------------------------------------
# Handlers
# --------------------------------------------------------------------------
@Bot.on_message(filters.command("testemoji") & filters.private)
async def test_emoji(client, message: Message):
    _txt = str(message.text).split(maxsplit=1)

    if await client.test_emoji(message):
        result = f"{tg_emoji('check', '✅')} Custom emoji accepted"
    else:
        result = f"{tg_emoji('cross', '❌')} Telegram stripped the custom emoji (only the fallback is shown)"

    await retry_on_flood(message.reply_text)(_T(f"<b><i>{result}</i></b>"))


@Bot.on_message(filters.command('get_credits') & filters.private)
async def get_credits(client, message: Message):
    user_id = message.from_user.id
    ban, settings = await asyncio.gather(
        shanks_db.get_ban_status(user_id), get_cached_settings()
    )

    if ban:
        await retry_on_flood(message.reply_text)(BAN_TXT)
        return

    if settings.shortner_mode == "credit":
        await _ensure_user(user_id)
        await new_token_system(
            message,
            "",
            client.username
        )
        return

    await retry_on_flood(message.reply_text)(TXT_ONLY_CREDIT)


async def get_decode_string(text: str) -> tuple:
    argument = text.split(maxsplit=1)[-1]

    try:
        return await decode(argument), argument
    except Exception:
        return None, argument


@Bot.on_message(filters.command('start') & filters.private)
@is_subscribed
async def start_command(client, message: Message):
    temp_msg = await retry_on_flood(message.reply_text)(TXT_WAIT)

    user_id = message.from_user.id
    text = message.text

    if len(text.split()) == 1:
        ban, _ = await asyncio.gather(
            shanks_db.get_ban_status(user_id), _ensure_user(user_id)
        )

        if ban:
            await retry_on_flood(temp_msg.edit_text)(BAN_TXT)
            return

        await show_start_message(message, temp_msg)
        return

    # ---- Deep link ----
    argument = text.split(maxsplit=1)[1]
    key = (user_id, argument)

    if key in _in_flight:
        await retry_on_flood(temp_msg.edit_text)(TXT_BUSY)
        return

    _in_flight.add(key)

    try:

        if user_id not in _known_users:
            await _ensure_user(user_id)

        prefetch = asyncio.ensure_future(asyncio.gather(
            shanks_db.get_ban_status(user_id),
            get_decode_string(text),
            get_cached_settings(),
            shanks_db.is_premuim(user_id),
            shanks_db.is_verify(user_id),
            shanks_db.get_credits(user_id)
        ))

        ban, (decoded_string, _), settings, is_premium, is_verify, credit_raw = await prefetch

        if ban:
            await retry_on_flood(temp_msg.edit)(BAN_TXT)
            return

        if not decoded_string or not isinstance(decoded_string, str):
            await retry_on_flood(temp_msg.edit)(TXT_DECODE_FAIL)
            return

        if decoded_string.startswith("req:"):
            await _safe_delete(temp_msg)
            await req_cmd(
                message,
                decoded_string,
                text
            )
            return

        mode = settings.shortner_mode
        user_credit = _to_int(credit_raw)

        if not mode or mode == "default" or is_premium or is_verify:
            await send_user_files(
                client,
                argument,
                message,
                temp_msg,
                settings,
                decoded=decoded_string
            )

        elif decoded_string.startswith("tk:"):
            await token_system(
                client,
                message,
                decoded_string,
                settings,
                temp_msg
            )

        elif user_credit > 0:
            await shanks_db.add_credits(user_id, -1)
            await send_user_files(
                client,
                argument,
                message,
                temp_msg,
                settings,
                decoded=decoded_string
            )

        elif decoded_string.startswith("s-"):
            await _safe_delete(temp_msg)
            await new_token_system(
                message,
                decoded_string,
                client.username
            )

        else:
            await _safe_delete(temp_msg)
            await new_token_system(
                message,
                argument,
                client.username
            )

    except Exception:
        logger.exception("Error in start_command")

        try:
            await retry_on_flood(message.reply_text)(TXT_ERROR)
        except Exception:
            pass

        await _safe_delete(temp_msg)

    finally:
        _in_flight.discard(key)


async def show_start_message(message: Message, temp_msg: Message | None = None):
    """Display the start message with photo or text."""
    button = [
        [
            InlineKeyboardButton(
                LBL_CHANNELS,
                callback_data="zchannelzzzz",
                style=bs.PRIMARY,
                icon_custom_emoji_id=get_emoji_id('channel')
            ),
            InlineKeyboardButton(
                LBL_ABOUT,
                callback_data="about",
                style=bs.PRIMARY,
                icon_custom_emoji_id=get_emoji_id('info')
            ),
        ],
        [
            InlineKeyboardButton(
                LBL_CLOSE,
                callback_data="close",
                style=bs.DANGER,
                icon_custom_emoji_id=get_emoji_id('cross')
            )
        ],
    ]

    if OWNER_OK:
        button.insert(0, [
            InlineKeyboardButton(
                LBL_OWNER,
                url=OWNER_LINK,
                style=bs.SUCCESS,
                icon_custom_emoji_id=get_emoji_id('crown')
            )
        ])

    reply_markup = InlineKeyboardMarkup(button)

    user = message.from_user
    caption_text = TXT_START_TMPL.format(
        first=user.first_name,
        last=user.last_name,
        username=f"@{user.username}" if user.username else None,
        mention=user.mention,
        id=user.id
    )

    if temp_msg:
        _spawn(_safe_delete(temp_msg))

    start_pic = random_pic()

    if start_pic:
        try:
            await retry_on_flood(message.reply)(
                link_preview_options=LinkPreviewOptions(url=start_pic, show_above_text=True),
                text=caption_text,
                reply_markup=reply_markup
            )
            return
        except Exception:
            logger.warning("bad start pic: %s", start_pic)

    await retry_on_flood(message.reply_text)(text=caption_text, reply_markup=reply_markup)


async def send_user_files(
    client,
    text: str,
    message: Message,
    temp_msg: Message,
    bs_settings: BotData | None = None,
    decoded: str | None = None,
):
    """Send files to user based on the decoded link."""
    edit = retry_on_flood(temp_msg.edit_text)

    try:
        string = decoded if decoded is not None else await decode(text)
    except Exception:
        await edit(TXT_BAD_LINK)
        return

    ids = _parse_ids(string, abs(client.db_channel.id))

    if not ids:
        await edit(TXT_BAD_LINK)
        return

    try:
        _, messages = await asyncio.gather(
            edit(TXT_FETCH),
            get_messages(client, ids),
            return_exceptions=True
        )

        if isinstance(messages, BaseException):
            logger.error("Error getting messages: %s", messages)
            await edit(TXT_FETCH_FAIL)
            return

        if not messages:
            await edit(TXT_NO_FILES)
            return

        bs = bs_settings or await get_cached_settings()
        custom_caption = bs.custom_caption
        protect_content = bs.protect_content
        auto_delete_time = _to_seconds(bs.auto_delete_time)
        chat_id = message.from_user.id

        tracked = []
        last = len(messages) - 1

        for i, msg in enumerate(messages):

            if getattr(
                msg,
                "empty",
                False
            ):
                continue

            kwargs = {}

            if custom_caption and msg.document:
                try:
                    kwargs["caption"] = str(custom_caption).format(
                        previouscaption=msg.caption.html if msg.caption else "",
                        filename=msg.document.file_name,
                    )
                except (KeyError, IndexError, ValueError):
                    pass

            try:
                copied = await retry_on_flood(msg.copy)(
                    chat_id=chat_id,
                    protect_content=protect_content,
                    reply_markup=None,
                    **kwargs
                )

                if copied and auto_delete_time > 0:
                    tracked.append(copied)
            except Exception as e:
                logger.error("Error copying message: %s", e)
                continue

            if i < last:
                await asyncio.sleep(COPY_DELAY)

        _spawn(_safe_delete(temp_msg))

        if tracked:
            label = parse_duration_to_seconds(str(auto_delete_time), return_to_format=True)
            notice = await retry_on_flood(client.send_message)(
                chat_id=chat_id, text=AUTO_DELETE_MSG.format(time=label),
            )
            _spawn(delete_file(
                tracked,
                notice,
                auto_delete_time,
                decode_string=string
            ))

    except Exception:
        logger.exception("Error in send_user_files")
        await retry_on_flood(message.reply_text)(TXT_ERROR)
        await _safe_delete(temp_msg)
