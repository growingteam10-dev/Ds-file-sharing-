from bot import Bot
from config import OWNER_LINK
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from pyrogram import filters
from pyrogram.enums import ButtonStyle as bs
from helper.helper_func import (
   retry_on_flood, igrone_error, tr_small_caps
)
from helper.premium_emojis import get_emoji_id
from pyrogram.errors import ButtonUrlInvalid

from FORMATS import HELP_TEXT, ABOUT_TXT, CHANNELS_TXT


@Bot.on_callback_query(filters.regex("^close$"))
async def close_handler(client, query: CallbackQuery):
    if query.message and query.message.reply_to_message:
        user = getattr(query.message.reply_to_message, "from_user", None)

        if user and user.id != query.from_user.id:
            await retry_on_flood(query.answer)(tr_small_caps("❌ This is not for you"))
            return

        try:
            await retry_on_flood(query.message.reply_to_message.delete)()
        except Exception:
            pass

    await igrone_error(query.answer)()

    try:
        await retry_on_flood(query.message.delete)()
    except Exception:
        pass


KMAP = {
    1: (tr_small_caps("Channels"), "zchannelzzzz"),
    2: (tr_small_caps("Help"), "help"),
    3: (tr_small_caps("About Me"), "about"),
}

_KMAP_ICONS = {
    1: "channel",
    2: "help",
    3: "info",
}


def _normalize_url(link: str | None) -> str | None:
    if not link or not isinstance(link, str):
        return None

    link = link.strip()

    if link.startswith(("http://", "https://", "tg://")):
        return link

    if link.startswith(("t.me/", "telegram.me/")):
        return "https://" + link

    return None


def make_about_buttons(exc: int = 0, owner_link: str | None = None) -> InlineKeyboardMarkup:
    row = [
        InlineKeyboardButton(
            text,
            callback_data=data,
            style=bs.PRIMARY,
            icon_custom_emoji_id=get_emoji_id(_KMAP_ICONS[key])
        )
        for key, (text, data) in KMAP.items()
        if key != exc
    ]

    rows = []

    url = _normalize_url(owner_link)

    if url:
        rows.append([
            InlineKeyboardButton(
                tr_small_caps("Owner"),
                url=url,
                style=bs.SUCCESS,
                icon_custom_emoji_id=get_emoji_id('crown')
            )
        ])

    if row:
        rows.append(row)

    rows.append([
        InlineKeyboardButton(
            tr_small_caps("Close"),
            callback_data="close",
            style=bs.DANGER,
            icon_custom_emoji_id=get_emoji_id('cross')
        )
    ])

    return InlineKeyboardMarkup(rows)


@Bot.on_callback_query(filters.regex("^about$"))
async def cb_handler(client, query: CallbackQuery):
    user = query.from_user

    text = tr_small_caps(ABOUT_TXT).format(
        first=user.first_name,
        last=user.last_name,
        username=f"@{user.username}" if user.username else None,
        mention=user.mention,
        id=user.id,
        botname=client.me.mention,
    )

    try:
        await retry_on_flood(query.message.edit_text)(
            text,
            reply_markup=make_about_buttons(3, OWNER_LINK),
        )
    except ButtonUrlInvalid:
        await retry_on_flood(query.message.edit_text)(
            text,
            reply_markup=make_about_buttons(3),
        )


@Bot.on_callback_query(filters.regex("^help$"))
async def cb_handler_(_, query: CallbackQuery):
    text = tr_small_caps(HELP_TEXT).format(
        first=query.from_user.first_name,
        last=query.from_user.last_name,
        username=None if not query.from_user.username else '@' + query.from_user.username,
        mention=query.from_user.mention,
        id=query.from_user.id,
    )

    try:
        await retry_on_flood(query.message.edit_text)(
            text,
            reply_markup=make_about_buttons(2, OWNER_LINK)
        )
    except ButtonUrlInvalid:
        await retry_on_flood(query.message.edit_text)(
            text,
            reply_markup=make_about_buttons(2),
        )


@Bot.on_callback_query(filters.regex("^zchannelzzzz$"))
async def cb_handler__(_, query: CallbackQuery):
    try:
        await retry_on_flood(query.message.edit_text)(
            CHANNELS_TXT,
            reply_markup=make_about_buttons(1, OWNER_LINK)
        )
    except ButtonUrlInvalid:
        await retry_on_flood(query.message.edit_text)(
            CHANNELS_TXT,
            reply_markup=make_about_buttons(1),
        )
