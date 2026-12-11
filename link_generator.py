import asyncio
import re

from pyrogram import filters
from pyrogram.enums import ButtonStyle
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot import Bot, logger
from helper.helper_func import (
    simple_encode as encode, get_message_id, get_messages,# is_admins,
    retry_on_flood, tr_small_caps, split_list, is_not_admin
)

_ERROR_NOT_CHANNEL_ = tr_small_caps(
    "<b><blockquote>❌ Error\n\n"
    "this Forwarded Post is not from my DB Channel or this Link is taken from DB Channel</blockquote></b>"
)

_REPLY_BATCH_ERROR_ = (
    tr_small_caps("❌ Format Error: \n\nCorrect Format:- \n")
    + tr_small_caps("Starting Message :- ") + "https://t.me/c/1995978690/142738\n"
    + tr_small_caps("Ending Message :- ") + "https://t.me/c/1995978690/142738\n"
    + tr_small_caps("Format :- Starting Message - Ending Message\n")
    + "1. <pre>https://t.me/c/1995978690/142738\nhttps://t.me/c/1995978690/142767</pre>\n"
    + "2. <pre>https://t.me/c/1995978690/142738 - https://t.me/c/1995978690/142767</pre>"
    + tr_small_caps("\n\nChoose Any Format... ")
)

_CLOSE_BTN = lambda: InlineKeyboardButton(
    tr_small_caps("۞ Close ۞"), callback_data="close", style=ButtonStyle.DANGER
)
_ORDINAL = ("First", "Last")


# ───────────────────────── shared helpers ─────────────────────────

def _text_of(msg: Message) -> str:
    return msg.text or msg.caption or ""


def _split_range(text: str) -> list[str]:
    """'a - b' or 'a\\nb' -> ['a', 'b'] (stripped, no empties)."""
    return [p.strip() for p in re.split(r"[-\n]", text or "") if p.strip()]


async def _build_links(client, *msg_ids: int) -> tuple[str, str]:
    cid = abs(client.db_channel.id)
    body = "-".join(str(i * cid) for i in msg_ids)
    d, s = await asyncio.gather(encode(f"do-{body}"), encode(f"s-{body}"))
    base = f"https://t.me/{client.username}?start="
    return base + d, base + s


async def _send_links(message: Message, link: str, s_link: str) -> None:
    markup = InlineKeyboardMarkup([[
        InlineKeyboardButton(tr_small_caps("⌬ Normal Link ⌬"), url=link, style=ButtonStyle.PRIMARY),
        InlineKeyboardButton(tr_small_caps("⌬ Shornter Link ⌬"), url=s_link, style=ButtonStyle.PRIMARY),
    ]])
    await retry_on_flood(message.reply_text)(
        f"<b>Here is your link</b>\n\nNormal Link: {link}\n\nShornter Link: {s_link}",
        reply_markup=markup,
    )


async def batch_listen(client, message: Message, many: bool = True) -> list | None:
    results = []
    for i in range(2 if many else 1):
        prompt = (
            tr_small_caps(
                f"<b>Forward the {_ORDINAL[i]} Message from DB Channel (with Quotes)..\n\n"
                "or Send the DB Channel Post Link\n\n"
            )
            + "/cancel : " + tr_small_caps("To Cancel The Process</b>")
        )
        while True:
            try:
                reply = await client.ask(
                    text=prompt,
                    user_id=message.from_user.id,
                    filters=(filters.forwarded | filters.text),
                    timeout=60,
                    delete_msg=True,
                )
                if reply.text == "/cancel":
                    await retry_on_flood(message.reply_text)(
                        tr_small_caps("<blockquote><b>The Process Got Cancel</b></blockquote>")
                    )
                    return None

                msg_id = await get_message_id(client, reply)
                if msg_id:
                    results.append(msg_id)
                    break
                await reply.reply_text(_ERROR_NOT_CHANNEL_)

            except TimeoutError:
                await message.reply_text(
                    tr_small_caps("<b><blockquote>❌ Error\n\nTime Out, Try Again</blockquote></b>")
                )
                return None
            except Exception as er:
                logger.exception(f"Got Issue at batch_listen:- {er}")
                await message.reply_text(
                    tr_small_caps(f"<b><blockquote>❌ Error:- <code>{er}</code></blockquote></b>")
                )
                return None
    return results


async def _resolve_range(client, message: Message) -> tuple[int, int] | None:
    """Returns (first_id, last_id) from a replied text or interactive listen."""
    if message.reply_to_message:
        parts = _split_range(_text_of(message.reply_to_message))
        if len(parts) < 2:
            await retry_on_flood(message.reply_text)(_REPLY_BATCH_ERROR_)
            return None
        a, b = await asyncio.gather(
            get_message_id(client, parts[0]), get_message_id(client, parts[-1])
        )
        if not a or not b:
            await retry_on_flood(message.reply_text)(_REPLY_BATCH_ERROR_)
            return None
    else:
        ids = await batch_listen(client, message, True)
        if not ids or len(ids) < 2:
            return None
        a, b = ids[0], ids[-1]          # FIX: was ids[-1], ids[-1]

    return (a, b) if a <= b else (b, a)


# ───────────────────────── commands ─────────────────────────

@Bot.on_message(filters.private & filters.command("batch"))
async def batch(client, message: Message):
    if await is_not_admin(message):
        return

    rng = await _resolve_range(client, message)
    if not rng:
        return
    link, s_link = await _build_links(client, *rng)
    await _send_links(message, link, s_link)


# genlink + generatelink were identical logic -> merged into one handler
@Bot.on_message(filters.private  & filters.command(["genlink", "generatelink"]))
async def link_generator_(client, message: Message):
    if await is_not_admin(message):
        return

    if message.reply_to_message:
        src = _text_of(message.reply_to_message)
    elif len(message.command) > 1:
        src = message.text.split(None, 1)[1]
    else:
        ids = await batch_listen(client, message, False)
        if not ids:
            return
        src = ids[0]

    msg_id = src if isinstance(src, int) else await get_message_id(client, src)
    if not isinstance(msg_id, int) or not msg_id:
        await retry_on_flood(message.reply_text)(_ERROR_NOT_CHANNEL_)  # FIX: was called with no args
        return

    link, s_link = await _build_links(client, msg_id)
    await _send_links(message, link, s_link)


# ───────────────────────── flink / elink logic ─────────────────────────

_RES_RE = re.compile(r"(?<![0-9a-z])(\d{3,4})p(?![0-9a-z])", re.I)   # works with . _ - [ ] ( )
_HDRIP_RE = re.compile(r"hdrip", re.I)


def _resolution(text: str) -> str:
    text = str(text)
    m = _RES_RE.search(text)
    if m:
        return m.group(1) + "p"


    return "hdrip" if _HDRIP_RE.search(text) else "unknown"


def _rank(res: str) -> int:
    if res == "hdrip":
        return 10 ** 5
    if res == "unknown":
        return 10 ** 6
    return int(res[:-1])


def group_resolution_items(items: list[tuple]) -> list[tuple[str, list]]:
    """
    items: [(Message, text)] in message-id order.
    Consecutive files with the same resolution form one group.
    Returns [(resolution, [Message, ...])] sorted low -> high resolution.
    """
    groups, cur = [], None
    for item in items:
        if not (isinstance(item, tuple) and len(item) == 2 and isinstance(item[1], str)):
            continue
        msg, text = item
        res = _resolution(text)
        if cur is None or cur[0] != res:
            cur = (res, [])
            groups.append(cur)
        cur[1].append(msg)

    groups.sort(key=lambda g: _rank(g[0]))      # stable sort
    return groups


async def create_encode_link(groups: list[tuple[str, list]]) -> dict | None:
    if not groups:
        return None

    cid = abs(Bot.db_channel.id)
    base = f"https://t.me/{Bot.username}?start="

    async def make(msgs):
        body = f"s-{msgs[0].id * cid}"
        if len(msgs) > 1:
            body += f"-{msgs[-1].id * cid}"
        return base + await encode(body)

    links = await asyncio.gather(*(make(m) for _, m in groups))
    kmap: dict[str, list[str]] = {}
    for (res, _), link in zip(groups, links):
        kmap.setdefault(res, []).append(link)
    return kmap


def get_btn(kmap: dict | None) -> tuple[str, InlineKeyboardMarkup]:
    if not kmap:
        return tr_small_caps("<b>Fail to Parse it </b>"), InlineKeyboardMarkup([[_CLOSE_BTN()]])

    btns, lines, summary = [], [], []
    for res, links in kmap.items():
        summary.append(f"{res} - {len(links)}")
        btns.extend([
            InlineKeyboardButton(res, url=ln, style=ButtonStyle.PRIMARY)
            for n, ln in enumerate(links, 1)
        ])

        lines.extend([f"#p {res} - {ln}" for ln in links])

    rows = split_list(btns, chunk_size=3)
    lines = [
        " && ".join(ln)
        for ln in split_list(lines, chunk_size=3)
    ]

    head = "<blockquote>" + tr_small_caps(" | ".join(summary)) + "</blockquote>"
    text = head + "\n" + tr_small_caps("Below IS Formated Link: ") + "\n\n<code>" + "\n".join(lines) + "</code>"
    if len(text) > 4000:                         # Telegram 4096 limit
        text = head + "\n" + tr_small_caps("Too many links, use the buttons below.")

    rows = rows[:33]
    rows.append([_CLOSE_BTN()])
    return text, InlineKeyboardMarkup(rows)


def get_file_name(msg: Message) -> str:
    m = msg.video or msg.document or msg.audio
    return getattr(m, "file_name", None) or getattr(m, "caption", None) or ""


async def auto_selection(start_id: int, end_id: int) -> tuple:
    try:
        messages = await get_messages(Bot, list(range(start_id, end_id + 1)))
        if not messages:
            return None, None
        items = [(m,  m.caption or get_file_name(m) or m.text) for m in messages]
        return get_btn(await create_encode_link(group_resolution_items(items)))
    except Exception as er:
        logger.exception(er)
        return None, None


@Bot.on_message(filters.command("flink"))
async def flink_message(client, message: Message):
    if await is_not_admin(message):
        return

    if not message.reply_to_message:
        await retry_on_flood(message.reply_text)(_REPLY_BATCH_ERROR_)
        return

    rng = await _resolve_range(client, message)
    if not rng:
        return

    text, markup = await auto_selection(*rng)
    if not text:
        text, markup = get_btn(None)
    await retry_on_flood(message.reply_text)(text, reply_markup=markup)
