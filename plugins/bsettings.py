from pyrogram import filters
from pyrogram.types import (
    InlineKeyboardMarkup, InlineKeyboardButton,
    CallbackQuery, InputMediaPhoto, Message,
)
from config import LOG_CHANNEL
from helper.helper_func import (
    igrone_error, is_admins, Bot, retry_on_flood,
    send_message, parse_duration_to_seconds, split_list,
    tr_small_caps, is_not_admin
)
from helper.database import shanks_db
from helper.premium_emojis import tg_emoji, get_emoji_id

from FORMATS import (
    db_editor, PICS, ADD_CHANNEL_MSG, TIME_SET_MSG,
    SW_SHORNTER_TXT, ADD_SHORNTER_MSG,
)

import random
from html import escape as htmlescape
from logger import get_logger
from .private import user_job_stuff
import asyncio
from pyrogram.enums import ButtonStyle as bs

logger = get_logger(__name__)

_LINE = "━━━━━━━━━━━━━━━━━━━━"


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _rand_pic() -> str | None:
    """Return a random pic or None — never raises on empty PICS."""
    return random.choice(PICS) if PICS else None


def _is_timeout_error(er: Exception) -> bool:
    s = str(er)
    return "TimeoutError" in s or "timed out" in s.lower()


_BACK_BTN = InlineKeyboardButton(
    tr_small_caps('« Back'),
    callback_data="main_settings",
    style=bs.SUCCESS,
    icon_custom_emoji_id=get_emoji_id('back')
)

_CLOSE_BTN = InlineKeyboardButton(
    tr_small_caps('✕ Close'),
    callback_data="close",
    style=bs.DANGER,
    icon_custom_emoji_id=get_emoji_id('cross')
)

_DOWN_BTNS = [_BACK_BTN, _CLOSE_BTN]


# ---------------------------------------------------------------------------
# Settings panel helpers
# ---------------------------------------------------------------------------

async def get_settings_stuff():
    keys_list = list(db_editor.keys())

    settings_values = await asyncio.gather(
        *(shanks_db.get_settings(key) for key in keys_list)
    )

    reply_parts = [tr_small_caps(
        f"<b>{tg_emoji('settings', '⚙️')} Bot Settings {tg_emoji('settings', '⚙️')}\n"
        f"{_LINE}\n\n"
    )]
    per_setting_buttons: list[InlineKeyboardButton] = []
    kwargs = {
        "style": bs.PRIMARY,
        "icon_custom_emoji_id": get_emoji_id()
    }

    for key, value in zip(keys_list, settings_values):
        raw_txt = db_editor[key].get("text", None)

        if raw_txt:
            key_txt = str(raw_txt).split(":-")[0] if ":-" in str(raw_txt) else raw_txt

        else:
            key_txt = key.replace("_", " ").title()

        display_value = htmlescape(str(value)) or "None"
        reply_parts.append(
            f"{tg_emoji('star', '🔹')} {tr_small_caps(key_txt)} ➜ <code>{display_value}</code>\n"
        )

        per_setting_buttons.append(InlineKeyboardButton(
            tr_small_caps(key_txt),
            callback_data=f"sw_{key}",
            **kwargs
        ))

    reply_parts.append(
        f"\n{_LINE}\n{tg_emoji('info', 'ℹ️')} {tr_small_caps('Tap a button below to edit a setting')}"
    )
    reply_parts.append("</b>")

    inline_button = split_list(per_setting_buttons)
    inline_button.extend([
        [
            InlineKeyboardButton(
                tr_small_caps("Admins"),
                callback_data="sw_admins",
                icon_custom_emoji_id=get_emoji_id('crown'),
                style=bs.SUCCESS
            ),
            InlineKeyboardButton(
                tr_small_caps("Channels"),
                callback_data="sw_channels",
                icon_custom_emoji_id=get_emoji_id('channel'),
                style=bs.SUCCESS
            ),
        ],
        [
            InlineKeyboardButton(
                tr_small_caps("Shortners"),
                callback_data="sw_shortners",
                icon_custom_emoji_id=get_emoji_id('link'),
                style=bs.SUCCESS
            ),
            InlineKeyboardButton(
                tr_small_caps("Payment Method"),
                callback_data="PAY_MTN__UPDATE",
                icon_custom_emoji_id=get_emoji_id('wallet'),
                style=bs.SUCCESS
            )
        ],
        [
            _CLOSE_BTN
        ]
    ])

    return "".join(reply_parts), inline_button


# ---------------------------------------------------------------------------
# /settings  +  main_settings callback
# ---------------------------------------------------------------------------

@Bot.on_callback_query(filters.regex(r"^main_settings") & is_admins)
@Bot.on_message(filters.command('settings') & filters.private)
async def settings(_, message):
    if await is_not_admin(message):
        return

    try:
        reply_text, inline_button = await get_settings_stuff()

        rand_pic = _rand_pic()
        markup = InlineKeyboardMarkup(inline_button)
        cbk = isinstance(message, CallbackQuery)

        if cbk:
            await igrone_error(message.answer)()

        if rand_pic and cbk:
            await retry_on_flood(message.edit_message_media)(
                InputMediaPhoto(rand_pic, caption=reply_text),
                reply_markup=markup,
            )

        elif cbk:
            await retry_on_flood(message.edit_message_caption)(
                reply_text, reply_markup=markup
            )

        elif rand_pic:
            await retry_on_flood(message.reply_photo)(
                rand_pic,
                caption=reply_text,
                reply_markup=markup,
            )

        else:
            await retry_on_flood(message.reply_text)(
                reply_text, reply_markup=markup,
            )
    except Exception as er:
        logger.exception(er)
    return


# ---------------------------------------------------------------------------
# Admins panel
# ---------------------------------------------------------------------------

async def get_admins_btn_txt(client, page: int = 1):
    admins = await shanks_db.get_admins()
    paged = split_list(admins, pagination=page, chunk_size=20)

    user_results = await asyncio.gather(
        *(igrone_error(client.get_users)(admin_id) for admin_id in paged),
        return_exceptions=True,
    )

    reply_text = (
        f"<b>{tg_emoji('crown', '👑')} Admins List {tg_emoji('crown', '👑')}\n"
        f"{_LINE}\n\n"
    )
    reply_button: list[InlineKeyboardButton] = []

    for i, (admin_id, user) in enumerate(zip(paged, user_results)):

        if user and not isinstance(user, (Exception, BaseException)):
            reply_text += f"{tg_emoji('star', '🔹')} {i}). {user.mention} ➜ <code>{admin_id}</code>\n"

        else:
            reply_text += f"{tg_emoji('star', '🔹')} {i}). <code>{admin_id}</code>\n"

        reply_button.append(
            InlineKeyboardButton(
                f"Remove {i}",
                callback_data=f"rm:a:{admin_id}",
                style=bs.DANGER,
                icon_custom_emoji_id=get_emoji_id('trash')
            )
        )

    reply_text += (
        f"\n{_LINE}\n"
        f"{tg_emoji('stats', '📊')} Total Admins ➜</b> <code>{len(paged)}</code>"
    )

    return tr_small_caps(reply_text), split_list(reply_button, 4)


# ---------------------------------------------------------------------------
# Channels panel
# ---------------------------------------------------------------------------

async def get_channel_btn_txt(client, page: int = 1):
    channels = await shanks_db.get_all_fsb()
    paged: list = split_list(channels, pagination=page, chunk_size=10)

    chat_results, fsb_results = await asyncio.gather(
        asyncio.gather(
            *(igrone_error(client.get_chat)(ch) for ch in paged),
            return_exceptions=True,
        ),
        asyncio.gather(
            *(shanks_db.get_fsb(ch) for ch in paged),
            return_exceptions=True,
        ),
    )

    reply_text = (
        f"<b>{tg_emoji('channel', '📢')} Channels List {tg_emoji('channel', '📢')}\n"
        f"{_LINE}\n\n"
    )
    reply_button: list[list] = []

    for i, (channel, chat_info, fsb_data) in enumerate(
        zip(paged, chat_results, fsb_results)
    ):

        if chat_info and not isinstance(chat_info, Exception):
            reply_text += f"{tg_emoji('star', '🔹')} {i}). {chat_info.title} ➜ <code>{channel}</code>\n"

        else:
            reply_text += f"{tg_emoji('star', '🔹')} {i}). <code>{channel}</code>\n"

        if not fsb_data or isinstance(fsb_data, Exception):
            continue

        reply_button.append([
            InlineKeyboardButton(
                f"RM {i}",
                callback_data=f"rm:c:{channel}",
                style=bs.DANGER,
                icon_custom_emoji_id=get_emoji_id('trash')
            ),
            InlineKeyboardButton(
                f"Req: {'✅' if fsb_data.get('request_mode', False) else '❌'}",
                callback_data=f"rq:{channel}",
                style=bs.PRIMARY,
            ),
            InlineKeyboardButton(
                f"Time: {fsb_data.get('time_limit', 0)}",
                callback_data=f"tm:{channel}",
                style=bs.PRIMARY,
                icon_custom_emoji_id=get_emoji_id('time')
            ),
        ])

    reply_text += f"\n{_LINE}\n"
    reply_text += f"{tg_emoji('info', 'ℹ️')} RM = Remove  •  Req = Request Mode  •  Time = Link Time Limit\n"
    reply_text += f"{tg_emoji('stats', '📊')} Total Channels ➜</b> <code>{len(paged)}</code>"
    return reply_text, reply_button


# ---------------------------------------------------------------------------
# Channel time-limit editor
# ---------------------------------------------------------------------------

@Bot.on_callback_query(filters.regex(r"^tm:(.*)$") & is_admins)
async def update_time_limit(client, query: CallbackQuery):
    try:
        db_channel = int(str(query.data).split(":")[-1])
        channel_info = await shanks_db.get_fsb(db_channel)

        if not channel_info:
            return

        set_value = channel_info.get("time_limit", 0)
        await retry_on_flood(query.edit_message_caption)(TIME_SET_MSG.format(set_value))

        listen_value = await client.listen(
            user_id=query.from_user.id,
            timeout=80,
            filters=filters.text,
        )

        if listen_value.text == "/cancel":
            await asyncio.gather(
                update_panel(client, query, channel_mode=True),
                igrone_error(listen_value.delete)(),
            )
            return

        try:
            parsed = parse_duration_to_seconds(listen_value.text)
            set_value = int(parsed) if parsed else 0
        except Exception:
            parsed = None
            set_value = 0

        if parsed is None:
            await retry_on_flood(query.message.reply_text)(
                f"<b>{tg_emoji('cross', '❌')} Invalid duration!\n"
                f"{tg_emoji('info', 'ℹ️')} Send something like <code>1h</code> or <code>30m</code></b>"
            )
            await update_panel(client, query, channel_mode=True)
            return

        await asyncio.gather(
            shanks_db.update_fsb_time(db_channel, set_value),
            igrone_error(listen_value.delete)(),
        )

    except Exception as er:

        if not _is_timeout_error(er):
            await igrone_error(query.answer)(f"❌ Error: {er}")
            await retry_on_flood(client.send_message)(
                LOG_CHANNEL, f"⚠️ TIME Channel Error: `{er}`"
            )

    await update_panel(client, query, channel_mode=True)


# ---------------------------------------------------------------------------
# Channel request-mode toggle
# ---------------------------------------------------------------------------

@Bot.on_callback_query(filters.regex(r"^rq:(.*)$") & is_admins)
async def update_request_mode(client, query: CallbackQuery):
    try:
        db_channel = int(str(query.data).split(":")[-1])

        new_value = not (await shanks_db.get_fsb_rq(db_channel))

        await shanks_db.update_fsb_request(db_channel, new_value)

        await igrone_error(query.answer)()

        await update_panel(client, query, channel_mode=True)

    except ValueError:
        await igrone_error(query.answer)(
            f"❌ Failed to fetch : { query.data = } "
        )

    except Exception as er:
        await igrone_error(query.answer)(f"❌ Error: {er}")
        await retry_on_flood(client.send_message)(
            LOG_CHANNEL, f"⚠️ Req Channel Error: `{er}`"
        )


# ---------------------------------------------------------------------------
# Admins / channels panel dispatcher
# ---------------------------------------------------------------------------

@Bot.on_message(filters.command(["fsb", "admins"]) & filters.private)
@Bot.on_callback_query(filters.regex(r"^sw_(channels|admins)$") & is_admins)
async def get_admins(client, message):
    if await is_not_admin(message):
        return

    if isinstance(message, CallbackQuery):
        channel_mode = "sw_channels" in str(message.data)
    else:
        channel_mode = "fsb" in str(message.text)

    await update_panel(client, message, channel_mode)


async def update_panel(client, message, channel_mode: bool = False):
    if channel_mode:
        reply_text, inline_button = await get_channel_btn_txt(client)
    else:
        reply_text, inline_button = await get_admins_btn_txt(client)

    if channel_mode:
        uid = (
            message.from_user.id
            if hasattr(message, "from_user") else None
        )

        if (
            uid and
            uid in user_job_stuff and
            user_job_stuff[uid].get("mode") == "add_channels"
        ):
            del user_job_stuff[uid]

        inline_button.append([
            InlineKeyboardButton(
                tr_small_caps("Add Channel"),
                callback_data="add_channels",
                style=bs.SUCCESS,
                icon_custom_emoji_id=get_emoji_id('plus')
            )
        ])

    inline_button.append(_DOWN_BTNS)

    rand_photo = _rand_pic()
    markup = InlineKeyboardMarkup(inline_button)
    cbk = isinstance(message, CallbackQuery)

    if cbk and rand_photo:
        await retry_on_flood(message.edit_message_media)(
            InputMediaPhoto(rand_photo, reply_text),
            reply_markup=markup,
        )

    elif cbk:
        await retry_on_flood(message.edit_message_caption)(
            reply_text, reply_markup=markup
        )

    elif rand_photo:
        await retry_on_flood(message.reply_photo)(
            rand_photo,
            caption=reply_text,
            reply_markup=markup,
        )

    else:
        await retry_on_flood(message.reply_text)(
            reply_text,
            reply_markup=markup,
            disable_web_page_preview=True,
        )


# ---------------------------------------------------------------------------
# Remove admin / channel
# ---------------------------------------------------------------------------

@Bot.on_callback_query(filters.regex(r"^rm:(a|c):(.*)") & is_admins)
@Bot.on_message(filters.command(['rm_admin', 'rmadmin']) & filters.private & is_admins)
async def remove_admin(client, message):
    if await is_not_admin(message):
        return

    channel_mode = False
    user_id: int | None = None

    if isinstance(message, CallbackQuery):
        try:
            parts = str(message.data).split(":")
            channel_mode = parts[-2] == "c"
            user_id = int(parts[-1])
        except Exception:
            await igrone_error(message.answer)("❌ Got some error while removing")
            return

    elif message.reply_to_message:
        user_id = message.reply_to_message.from_user.id

    else:
        try:
            user_id = int(message.text.split()[-1])
        except (ValueError, IndexError):
            pass

    if not user_id:

        if isinstance(message, Message):
            await retry_on_flood(message.reply_text)(
                f"<b>{tg_emoji('info', 'ℹ️')} Give me a user id or reply to a user</b>"
            )
        else:
            await igrone_error(message.answer)("❌ Got some error while removing")
        return

    if channel_mode:
        await shanks_db.delete_fsb(user_id)
    else:
        await shanks_db.delete_admin(user_id)
        user = await igrone_error(client.get_users)(user_id)
        await send_message(user, mode_text="Removed As Admin", by_user=message.from_user)

    if isinstance(message, Message):
        await retry_on_flood(message.reply_text)(
            f"<b>{tg_emoji('check', '✅')} Removed ➜ <code>{user_id}</code></b>"
        )
    else:
        await asyncio.gather(
            igrone_error(message.answer)(),
            update_panel(client, message, channel_mode),
        )


# ---------------------------------------------------------------------------
# Shortners panel
# ---------------------------------------------------------------------------

@Bot.on_callback_query(filters.regex(r"^sw_shortners") & is_admins)
async def sw_shortners_(client, query: CallbackQuery):
    shortners = await shanks_db.get_shornters()

    if not isinstance(shortners, list):
        shortners = [shortners] if shortners else []

    if ":" in str(query.data):
        try:
            shortner_index = int(str(query.data).split(":")[-1])

            if 0 <= shortner_index < len(shortners):
                await shanks_db.delete_shornter(shortners[shortner_index])

                # Re-fetch after deletion so the list below is fresh
                shortners = await shanks_db.get_shornters()

                if not isinstance(shortners, list):
                    shortners = [shortners] if shortners else []

        except (ValueError, IndexError) as e:
            logger.error(f"Invalid shortner index: {e}")

    reply_text = (
        f"<b>{tg_emoji('link', '🔗')} Your Shortners {tg_emoji('link', '🔗')}\n"
        f"{_LINE}\n\n"
    )
    reply_button: list[InlineKeyboardButton] = []

    for i, shortner in enumerate(shortners):
        reply_text += f"{tg_emoji('star', '🔹')} {i}). <code>{shortner}</code>\n"
        reply_button.append(
            InlineKeyboardButton(
                f"Remove {i}",
                callback_data=f"sw_shortners:{i}",
                style=bs.DANGER,
                icon_custom_emoji_id=get_emoji_id('trash')
            )
        )

    reply_text += (
        f"\n{_LINE}\n"
        f"{tg_emoji('stats', '📊')} Total Shortners ➜</b> <code>{len(shortners)}</code>"
    )
    btn_rows = split_list(reply_button)
    btn_rows.append([
        InlineKeyboardButton(
            tr_small_caps("Add Shortner"),
            callback_data="add_shortners",
            style=bs.SUCCESS,
            icon_custom_emoji_id=get_emoji_id('plus')
        )
    ])
    btn_rows.append(_DOWN_BTNS)

    await retry_on_flood(query.edit_message_caption)(
        reply_text, reply_markup=InlineKeyboardMarkup(btn_rows)
    )


# ---------------------------------------------------------------------------
# Shortner mode selector
# ---------------------------------------------------------------------------

@Bot.on_callback_query(filters.regex(r"^xsm_(.*)$") & is_admins)
@Bot.on_callback_query(filters.regex(r"^sw_shortner_mode$") & is_admins)
async def sw_shortner_mode_(client, query: CallbackQuery):
    if str(query.data).startswith("xsm_"):
        try:
            shornter_mode = str(query.data).split("_", 1)[-1]
            await shanks_db.update_settings("shortner_mode", shornter_mode)
        except Exception as er:
            await igrone_error(query.answer)(f"❌ Error: {er}")
            logger.exception(er)

    shornter_mode = await shanks_db.get_settings("shortner_mode")
    modes = {
        "credit":   "Credit Mode",
        "time":     "Time Mode",
        "per_link": "Per Link Mode",
        "default":  "Default Mode",
    }

    current_label = modes.get(str(shornter_mode), "Default Mode")

    inline_button = [
        [
            InlineKeyboardButton(
                tr_small_caps(f"{'🟢' if k == shornter_mode else '⚪'} {label}"),
                callback_data=f"xsm_{k}",
                style=bs.PRIMARY if k == shornter_mode else bs.DANGER
            )
        ]
        for k, label in modes.items()
    ]
    inline_button.append(_DOWN_BTNS)

    await retry_on_flood(query.edit_message_caption)(
        SW_SHORNTER_TXT.format(current_label),
        reply_markup=InlineKeyboardMarkup(inline_button),
    )


# ---------------------------------------------------------------------------
# Generic setting viewer
# ---------------------------------------------------------------------------

@Bot.on_callback_query(filters.regex(r"^sw_(.*)") & is_admins)
async def show_settings_(client, query: CallbackQuery):
    try:
        db_name = str(query.data).split("_", 1)[-1]

        if ":" in db_name:
            db_name = db_name.split(":")[0]
    except Exception:
        db_name = ""

    if not db_name or db_name not in db_editor:
        await igrone_error(query.answer)("❌ Got some error while getting settings")
        return

    current_value = bool(await shanks_db.get_settings(db_name))
    inline_button = []

    if "value" in db_editor[db_name]:
        inline_button.append([
            InlineKeyboardButton(
                tr_small_caps(f"{'🟢' if current_value else '⚪'} True"),
                callback_data=f"xt_{db_name}:True",
                style=bs.PRIMARY if current_value else bs.DANGER
            ),
            InlineKeyboardButton(
                tr_small_caps(f"{'🟢' if not current_value else '⚪'} False"),
                callback_data=f"xt_{db_name}:False",
                style=bs.PRIMARY if not current_value else bs.DANGER
            ),
        ])
    else:
        inline_button.append([
            InlineKeyboardButton(
                tr_small_caps("Set / Change"),
                callback_data=f"st_{db_name}",
                style=bs.PRIMARY,
                icon_custom_emoji_id=get_emoji_id('text_edit')
            ),
            InlineKeyboardButton(
                tr_small_caps("Remove"),
                callback_data=f"rv_{db_name}",
                style=bs.DANGER,
                icon_custom_emoji_id=get_emoji_id('trash')
            ),
        ])

    inline_button.append([
        InlineKeyboardButton(
            tr_small_caps("« Back"),
            callback_data="main_settings",
            style=bs.SUCCESS,
            icon_custom_emoji_id=get_emoji_id('back')
        ),
        InlineKeyboardButton(
            tr_small_caps("✕ Close"),
            callback_data="close",
            style=bs.DANGER,
            icon_custom_emoji_id=get_emoji_id('cross')
        ),
    ])

    caption, _ = await get_settings_stuff()
    await retry_on_flood(query.edit_message_caption)(
        caption, reply_markup=InlineKeyboardMarkup(inline_button)
    )


# ---------------------------------------------------------------------------
# Generic setting toggle (True/False)
# ---------------------------------------------------------------------------

@Bot.on_callback_query(filters.regex(r"^xt_(.*)") & is_admins)
async def update_settings_(client, query: CallbackQuery):
    try:
        raw = str(query.data).split("_", 1)[-1]
        db_name, db_value_str = raw.split(":", 1)

        db_value = db_value_str.lower() == "true" or "true" in db_value_str.lower()

        await shanks_db.update_settings(db_name, db_value)
        await igrone_error(query.answer)("✅ Updated successfully")
        await show_settings_(client, query)
    except Exception:
        await igrone_error(query.answer)("❌ Got some error while updating settings")


# ---------------------------------------------------------------------------
# Generic setting value editor (text input)
# ---------------------------------------------------------------------------

@Bot.on_callback_query(filters.regex(r"^st_(.*)$") & is_admins)
async def _set_settings_(client, query: CallbackQuery):
    try:
        db_name: str = str(query.data).split("_", 1)[-1]
    except Exception:
        db_name = ""

    if not db_name or db_name not in db_editor:
        await igrone_error(query.answer)("❌ Got some error while getting settings")
        return

    current_value = await shanks_db.get_settings(db_name)
    cap_txt = db_editor[db_name].get("caption") or (
        f"<blockquote><b>{tg_emoji('text_edit', '✍️')} Send me a new value\n"
        f"{_LINE}\n"
        f"{tg_emoji('star', '🔹')} Current Value ➜ <code>{current_value}</code>\n"
        f"{tg_emoji('cross', '❌')} Send /cancel to go back</b></blockquote>"
    )

    await asyncio.gather(
        igrone_error(query.answer)(),
        retry_on_flood(query.edit_message_caption)(cap_txt),
    )

    try:
        listen_value = await client.listen(
            user_id=query.from_user.id,
            timeout=80,
            filters=filters.text,
        )

        if listen_value.text == "/cancel":
            await asyncio.gather(
                show_settings_(client, query),
                igrone_error(listen_value.delete)(),
            )
            return

        field_def = db_editor.get(db_name, {})
        is_string_field = field_def.get("type") == "str" or field_def.get("str", False)

        if is_string_field:
            await shanks_db.update_settings(db_name, listen_value.text)
        else:
            try:
                await shanks_db.update_settings(db_name, int(listen_value.text))
            except (ValueError, TypeError):
                await shanks_db.update_settings(db_name, 0)

        await igrone_error(listen_value.delete)()

    except Exception as err:

        if not _is_timeout_error(err):
            await igrone_error(query.message.reply_text)(
                f"<b>{tg_emoji('cross', '❌')} Error ➜</b> <code>{err}</code>"
            )

    await show_settings_(client, query)


# ---------------------------------------------------------------------------
# Generic setting remover
# ---------------------------------------------------------------------------

@Bot.on_callback_query(filters.regex(r"^rv_(.*)$") & is_admins)
async def _remove_settings_(client, query: CallbackQuery):
    try:
        db_name: str = str(query.data).split("_", 1)[-1]
    except Exception:
        db_name = ""

    if not db_name or db_name not in db_editor:
        await igrone_error(query.answer)("❌ Got some error while getting settings")
        return

    await shanks_db.delete_settings(db_name)
    await show_settings_(client, query)


# ---------------------------------------------------------------------------
# Add channel / shortner flow initiator
# ---------------------------------------------------------------------------
@Bot.on_callback_query(filters.regex(r"^add_(.*)$") & is_admins)
async def _add_channels_(client, query: CallbackQuery):
    db_name = str(query.data).split("_", 1)[-1]
    user_job_stuff.setdefault(query.from_user.id, {}).update({"mode": query.data})

    caption = ADD_CHANNEL_MSG if db_name == "channels" else ADD_SHORNTER_MSG
    await retry_on_flood(query.edit_message_caption)(
        caption,
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton(
                tr_small_caps("Cancel Process"),
                callback_data=f"sw_{db_name}",
                style=bs.DANGER,
                icon_custom_emoji_id=get_emoji_id('cross')
            )
        ]]),
    )
