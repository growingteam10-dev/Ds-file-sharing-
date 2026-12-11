import asyncio
import re
import uuid
from datetime import datetime, timedelta
from html import escape as htmlescape
from os import environ
from time import time as current_time, monotonic

from pyrogram import filters
from pyrogram.enums import ButtonStyle as BS
from pyrogram.types import (
    CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    InputMediaPhoto, Message,
)

from helper.helper_func import (
    Bot, igrone_error, random_pic, shanks_db, retry_on_flood,
    is_subscribed, ensure_user, split_list, tr_small_caps,
    parse_duration_to_seconds, format_duration, is_admins, send_message,
    is_not_admin
)
from helper.premium_emojis import tg_emoji, get_emoji_id
from config import PREMUIM_LOGS, OWNER_LINK, PAYMENT_PROOF, PAYMENT_PROOF_LINK, OWNER_ID

from FORMATS import PREMIUM_ERROR_TXT, PREMIUM_TXT, CUSTOM_PLAN_TXT
from logger import get_logger

logger = get_logger(__name__)

_T = tr_small_caps
_LINE = "━━━━━━━━━━━━━━━━━━━━"

# ---------------------------------------------------------------------------
# Plan / payment metadata
# ---------------------------------------------------------------------------

premuin_plan = {
    "1d":   "₹1 ɪɴʀ / $0.15",
    "3d":   "₹30 ɪɴʀ / $0.40",
    "1w":   "₹50 ɪɴʀ / $0.60 ᴜꜱᴅ",
    "1mon": "₹150 ɪɴʀ / $1.70 ᴜꜱᴅ",
    "3mon": "₹390 ɪɴʀ / $4.50 ᴜꜱᴅ",
    "6mon": "₹750 ɪɴʀ / $8.50 ᴜꜱᴅ",
    "9mon": "₹900 ɪɴʀ / $10.00 ᴜꜱᴅ",
    "1y":   "₹1200 ɪɴʀ / $13.50 ᴜꜱᴅ",
}
_DAY = 86400
_PLAN_SECONDS = {
    "1d": _DAY, "3d": 3 * _DAY, "1w": 7 * _DAY,
    "1mon": 30 * _DAY, "3mon": 90 * _DAY, "6mon": 180 * _DAY, "9mon": 270 * _DAY,
    "1y": 365 * _DAY,
}
_PLAN_ALIAS = {"1mo": "1mon", "3mo": "3mon", "6mo": "6mon", "9mo": "9mon"}

owner_cond = str(OWNER_LINK).startswith(("http", "t.me", "telegram"))
_per_button_cond = str(PAYMENT_PROOF_LINK).startswith(("http", "t.me", "telegram"))
_proof_enabled = bool(PAYMENT_PROOF) and str(PAYMENT_PROOF) != "0"


# ---------------------------------------------------------------------------
# Shared buttons
# ---------------------------------------------------------------------------

_CLOSE_BTN = InlineKeyboardButton(
    _T("Close"),
    callback_data="close",
    style=BS.DANGER,
    icon_custom_emoji_id=get_emoji_id('cross')
)

_pre_button = InlineKeyboardButton(
    _T("Payment Proofs"),
    url=PAYMENT_PROOF_LINK,
    style=BS.SUCCESS,
    icon_custom_emoji_id=get_emoji_id('check')
) if _per_button_cond else None


def _owner_btn(label: str = "Owner") -> InlineKeyboardButton:
    return InlineKeyboardButton(
        _T(label),
        url=OWNER_LINK,
        style=BS.SUCCESS,
        icon_custom_emoji_id=get_emoji_id('crown')
    )


def _plan_btn(plan: tuple[str, str, str]) -> InlineKeyboardButton:
    label, data, icon = plan
    return InlineKeyboardButton(
        _T(label),
        callback_data=f"bypr:{data}",
        style=BS.PRIMARY,
        icon_custom_emoji_id=get_emoji_id(icon)
    )


auto_inline_button = InlineKeyboardMarkup([
    [
        _plan_btn(("3 Days", "3d", "gift")),
        _plan_btn(("1 Week", "1w", "sparkles")),
    ],
    [
        _plan_btn(("1 Month", "1mon", "star")),
        _plan_btn(("3 Months", "3mon", "fire")),
    ],
    [
        _plan_btn(("6 Months", "6mon", "diamond")),
        _plan_btn(("9 Months", "9mon", "vip")),
    ],
    [_plan_btn(("1 Year", "1y", "crown"))],
    [_CLOSE_BTN],
])


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
PENDING_TTL = 1800  # seconds a QR/payment session stays valid
# user_id -> (plan, payment_method, tr, msg_id, expires_at)
pending_payment: dict[int, tuple] = {}

_bg_tasks: set = set()


def _spawn(coro) -> None:
    task = asyncio.create_task(coro)
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)


def _set_pending(uid: int, plan: str, method: str, tr, msg_id: int) -> None:

    if len(pending_payment) > 2000:
        now = monotonic()

        for k in [k for k, v in pending_payment.items() if v[4] <= now]:
            pending_payment.pop(k, None)

    pending_payment[uid] = (plan, method, tr, msg_id, monotonic() + PENDING_TTL)


def _get_pending(uid: int):
    v = pending_payment.get(uid)

    if v and v[4] > monotonic():
        return v

    pending_payment.pop(uid, None)
    return None


class _Safe(dict):
    def __missing__(self, key):
        return ""


def _fmt(template: str, **kw) -> str:
    """str.format that doesn't explode when a template wants a key we don't have."""
    return template.format_map(_Safe(kw))


def txn_id() -> str:
    t = datetime.now().strftime("%Y%m%d%H%M%S")
    u = uuid.uuid4().hex[:6].upper()
    return f"TSX{t}{u}"


def _plan_seconds(plan: str) -> int:
    secs = _PLAN_SECONDS.get(plan)

    if secs:
        return secs

    try:
        parsed = parse_duration_to_seconds(str(plan))
        return int(parsed) if parsed else _DAY
    except Exception:
        return _DAY


def _format_user(user) -> dict:
    return {
        "mention":    user.mention,
        "user_id":    user.id,
        "first_name": user.first_name,
        "last_name":  user.last_name or "",
        "username":   f"@{user.username}" if user.username else "None",
    }


_UID_RE = re.compile(r"User ID:\s*(\d+)")


def parse_user_id(caption: str) -> int | None:

    if not caption:
        return None

    match = _UID_RE.search(caption)
    return int(match.group(1)) if match else None


def _extra_row(*leading) -> list:
    """Owner / payment-proof buttons as ONE flat row (empty list if none apply)."""
    row = list(leading)

    if _pre_button is not None:
        row.append(_pre_button)

    return row


def _yn(value) -> str:
    return "✅ Yes" if value else "❌ No"


async def _edit(query: CallbackQuery, text: str, markup) -> None:
    """Edit caption if the message is a photo, else the text (was: always caption -> crashed on text msgs)."""

    if query.message and query.message.photo:
        await retry_on_flood(query.edit_message_caption)(text, reply_markup=markup)
    else:
        await retry_on_flood(query.edit_message_text)(text, reply_markup=markup)


def _split_pages(lines: list, limit: int = 3800) -> list:
    pages, cur, size = [], [], 0

    for ln in lines:

        if cur and size + len(ln) + 1 > limit:
            pages.append("\n".join(cur))
            cur, size = [], 0

        cur.append(ln)
        size += len(ln) + 1

    if cur:
        pages.append("\n".join(cur))

    return pages


# ---------------------------------------------------------------------------
# Payment-method cache (DB hit at most once per TTL; admin edits invalidate it)
# ---------------------------------------------------------------------------
_PAY_TTL = 60
_pay_cache: tuple = (0.0, {})


async def get_pay_raw(force: bool = False) -> dict:
    global _pay_cache
    ts, data = _pay_cache

    if not force and ts and (monotonic() - ts) < _PAY_TTL:
        return data

    data = await shanks_db.get_pay() or {}
    _pay_cache = (monotonic(), data)
    return data


def invalidate_pay() -> None:
    global _pay_cache
    _pay_cache = (0.0, {})


def _default_pay() -> dict:
    return {
        "GPay": environ.get('GPay', "https://ik.imagekit.io/jbxs2z512/image.png"),
        "Binance": "https://ik.imagekit.io/jbxs2z512/binance.png?updatedAt=1768640633369",
    }


async def get_pay_methods() -> dict:
    return await get_pay_raw() or _default_pay()


# ---------------------------------------------------------------------------
# Admin: add / remove premium
# ---------------------------------------------------------------------------

@Bot.on_message(filters.command(['add_premuim', 'addpremium']))
async def add_premuim(client, message: Message):

    if await is_not_admin(message):
        return

    user_id: int | None = None
    input_time: str | None = None
    parts = (message.text or "").split()

    if message.reply_to_message and message.reply_to_message.from_user:
        user_id = message.reply_to_message.from_user.id
        input_time = parts[-1] if len(parts) > 1 else None
    else:
        try:
            user_id = int(parts[-2])
            input_time = parts[-1]
        except (ValueError, IndexError):
            pass

    time_parse: int | None = None

    if input_time:
        try:
            parsed = parse_duration_to_seconds(str(input_time))
            time_parse = int(parsed) if parsed else None
        except Exception:
            pass

    if user_id is None or time_parse is None:
        await retry_on_flood(message.reply_text)(PREMIUM_ERROR_TXT)
        return

    now_dt = datetime.now()
    fmt = "%Y-%m-%d %H:%M:%S"
    user, _ = await asyncio.gather(
        igrone_error(client.get_users)(user_id),
        shanks_db.update_premuim(
            user_id,
            current_time() + time_parse,
            now_dt.strftime(fmt),                                        # so /info shows dates
            (now_dt + timedelta(seconds=time_parse)).strftime(fmt),      # for admin-added premium too
        ),
    )

    results = await asyncio.gather(
        send_message(
            user,
            mode_text=f"Added Premium for {input_time}",
            by_user=message.from_user
        ),
        retry_on_flood(client.send_message)(
            user_id,
            f"<b>{tg_emoji('vip', '💎')} {_T('Premium Activated')}\n"
            f"{_LINE}\n"
            f"{tg_emoji('check', '✅')} {_T('You have been credited with')} <code>{input_time}</code> {_T('of premium.')}\n"
            f"{tg_emoji('gift', '🎁')} {_T('Thanks for buying!')}</b>",
        ),
        return_exceptions=True,
    )
    note = (
        f"\n<b>{tg_emoji('info', '⚠️')} {_T('Could not message the user.')}</b>"
        if isinstance(results[1], BaseException) else ""
    )
    await retry_on_flood(message.reply_text)(
        f"<b>{tg_emoji('check', '✅')} {_T('Premium Credited')}\n"
        f"{_LINE}\n"
        f"{tg_emoji('star', '🔹')} {_T('User')} ➜ <code>{user_id}</code>\n"
        f"{tg_emoji('time', '⏳')} {_T('Duration')} ➜ <code>{input_time}</code></b>" + note
    )


@Bot.on_message(filters.command(['rm_premium']))
async def remove_premuims(client, message: Message):

    if await is_not_admin(message):
        return

    user_id = None

    if message.reply_to_message and message.reply_to_message.from_user:
        user_id = message.reply_to_message.from_user.id
    else:
        try:
            user_id = int(message.text.split()[-1])
        except (ValueError, IndexError, AttributeError):
            pass

    if not user_id:
        return await retry_on_flood(message.reply_text)(PREMIUM_ERROR_TXT)

    user, _ = await asyncio.gather(
        igrone_error(client.get_users)(user_id),
        shanks_db.rm_premuim(user_id),
    )

    results = await asyncio.gather(
        send_message(
            user,
            mode_text="Removed Premium",
            by_user=message.from_user
        ),
        retry_on_flood(client.send_message)(
            user_id,
            f"<b>{tg_emoji('cross', '❌')} {_T('Premium Removed')}\n"
            f"{_LINE}\n"
            f"{_T('Your premium subscription has been removed.')}\n"
            f"{tg_emoji('gift', '🙏')} {_T('Thank you for choosing our premium service.')}</b>",
        ),
        return_exceptions=True,
    )
    note = (
        f"\n<b>{tg_emoji('info', '⚠️')} {_T('Could not message the user.')}</b>"
        if isinstance(results[1], BaseException) else ""
    )
    await retry_on_flood(message.reply_text)(
        f"<b>{tg_emoji('check', '✅')} {_T('Premium Removed')}\n"
        f"{_LINE}\n"
        f"{tg_emoji('star', '🔹')} {_T('User')} ➜ <code>{user_id}</code></b>" + note
    )


async def _fetch_users(client, ids: list) -> dict:
    """get_users in batches of 100 (1 API call instead of N); falls back per-user if a batch has a bad id."""
    async def one_chunk(chunk):
        try:
            users = await retry_on_flood(client.get_users)(chunk)
            users = users if isinstance(users, list) else [users]
            return {u.id: u for u in users}
        except Exception:
            res = await asyncio.gather(*(igrone_error(client.get_users)(uid) for uid in chunk))
            return {uid: u for uid, u in zip(chunk, res) if u}

    chunks = [ids[i:i + 100] for i in range(0, len(ids), 100)]
    out: dict = {}

    for part in await asyncio.gather(*(one_chunk(c) for c in chunks)):
        out.update(part)

    return out


@Bot.on_message(filters.command('premium_users') & filters.private)
async def get_premuims(client, message: Message):

    if await is_not_admin(message):
        return

    sts = await retry_on_flood(message.reply_text)(
        f"<b>{tg_emoji('search', '🔍')} {_T('Fetching premium users list...')}</b>"
    )
    premium_users = list(await shanks_db.get_premuims() or [])
    users = await _fetch_users(client, premium_users) if premium_users else {}

    lines = [
        f"<b>{tg_emoji('vip', '💎')} {_T('Premium Users')} {tg_emoji('vip', '💎')}</b>",
        _LINE,
    ]

    for i, uid in enumerate(premium_users, start=1):
        u = users.get(uid)
        lines.append(
            f"{tg_emoji('star', '🔹')} {i}). {u.mention} ➜ <code>{uid}</code>" if u
            else f"{tg_emoji('star', '🔹')} {i}). <code>{uid}</code>"
        )

    lines.append(f"\n{_LINE}")
    lines.append(
        f"<b>{tg_emoji('stats', '📊')} {_T('Total Premium Users')} ➜</b> <code>{len(premium_users)}</code>"
    )

    pages = _split_pages(lines)
    await retry_on_flood(sts.edit_text)(pages[0])

    for page in pages[1:]:
        await retry_on_flood(message.reply_text)(page)


# ---------------------------------------------------------------------------
# /info
# ---------------------------------------------------------------------------
def _remaining(expire_raw) -> str:
    try:
        expire = float(expire_raw or 0)
    except (TypeError, ValueError):
        return "None"

    left = expire - current_time()

    if expire <= 0 or left <= 0:
        return "Expired / None"

    return str(format_duration(int(left))) or "None"


@Bot.on_message(filters.command('info') & filters.private)
@is_subscribed
async def info(client, message: Message):
    me = message.from_user.id
    uid = me

    split = str(message.text).split(maxsplit=1)

    if len(split) > 1:
        try:
            target = int(split[-1])
        except ValueError:
            target = me

        if target != me and await is_admins(client, message):
            uid = target

    premium_stats, verify_stats, admins_list, ban_status, credits = await asyncio.gather(
        shanks_db.get_premuim(uid),
        shanks_db.get_verfiy(uid),
        shanks_db.get_admins(),
        shanks_db.get_ban_status(uid),
        shanks_db.get_credits(uid),
    )

    premium_stats = premium_stats if isinstance(premium_stats, dict) else {}
    verify_stats = verify_stats if isinstance(verify_stats, dict) else {}

    now = current_time()

    def _active(stats: dict) -> bool:
        try:
            return float(stats.get("expire", 0) or 0) > now
        except (TypeError, ValueError):
            return False

    is_premium, is_verify = _active(premium_stats), _active(verify_stats)
    is_admin = uid == OWNER_ID or uid in (admins_list or ())
    dc_id = message.from_user.dc_id if uid == me else "N/A"

    user_txt = _T(
        f"<b>{tg_emoji('crown', '👑')} User Info {tg_emoji('crown', '👑')}</b>\n"
        f"{_LINE}\n\n"
        "<blockquote><b>"
        f"{tg_emoji('star', '🔹')} User ID ➜ <code>{uid}</code>\n"
        f"{tg_emoji('star', '🔹')} DC ID ➜ <code>{dc_id}</code>\n"
        f"{tg_emoji('star', '🔹')} Admin ➜ {_yn(is_admin)}\n"
        f"{tg_emoji('star', '🔹')} Banned ➜ {_yn(bool(ban_status))}"
        "</b></blockquote>\n"
        "<blockquote><b>"
        f"{tg_emoji('vip', '💎')} Premium ➜ {_yn(is_premium)}\n"
        f"{tg_emoji('time', '⏳')} Expires In ➜ {_remaining(premium_stats.get('expire', 0))}\n"
        f"{tg_emoji('history', '📜')} Expiry Date ➜ {premium_stats.get('expire_date', 'N/A')}"
        "</b></blockquote>\n"
        "<blockquote><b>"
        f"{tg_emoji('check', '✅')} Verified ➜ {_yn(is_verify)}\n"
        f"{tg_emoji('time', '⏳')} Verify Expires In ➜ {_remaining(verify_stats.get('expire', 0))}\n"
        f"{tg_emoji('wallet', '🪙')} Credits ➜ {credits}"
        "</b></blockquote>"
    )

    close_row = [_CLOSE_BTN]

    if _pre_button is not None:
        close_row.insert(0, _pre_button)

    await retry_on_flood(message.reply_text)(
        user_txt,
        reply_markup=InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    _T("Buy Premium"),
                    callback_data="buy_premuim",
                    style=BS.PRIMARY,
                    icon_custom_emoji_id=get_emoji_id('vip')
                )
            ],
            close_row,
        ]),
    )


# ---------------------------------------------------------------------------
# /premium  +  buy_premuim callback
# ---------------------------------------------------------------------------

@Bot.on_message(filters.command('premium') & filters.private)
@is_subscribed
async def premium(client, message: Message):
    rand = random_pic()
    send = (
        retry_on_flood(message.reply_photo)(
            photo=rand,
            caption=PREMIUM_TXT,
            reply_markup=auto_inline_button
        )
        if rand else
        retry_on_flood(message.reply_text)(PREMIUM_TXT, reply_markup=auto_inline_button)
    )
    await asyncio.gather(ensure_user(message.from_user.id), send)


@Bot.on_callback_query(filters.regex(r'^buy_premuim$'))
async def buy_premuim(client, query: CallbackQuery):
    rand = random_pic()
    is_photo = bool(query.message and query.message.photo)

    if is_photo and rand:
        edit = retry_on_flood(query.edit_message_media)(
            InputMediaPhoto(rand, PREMIUM_TXT), reply_markup=auto_inline_button,
        )
    elif is_photo:
        edit = retry_on_flood(query.edit_message_caption)(PREMIUM_TXT, reply_markup=auto_inline_button)
    else:
        edit = retry_on_flood(query.edit_message_text)(PREMIUM_TXT, reply_markup=auto_inline_button)

    await asyncio.gather(
        ensure_user(query.from_user.id),
        edit,
        igrone_error(query.answer)()
    )


# ---------------------------------------------------------------------------
# Plan selector  ->  payment method picker
# ---------------------------------------------------------------------------
async def get_payment_reply_markup(ddate: str) -> InlineKeyboardMarkup | None:
    pay_dict = await get_pay_methods()

    pay_button = split_list([
        InlineKeyboardButton(
            _T(name),
            callback_data=f"pay:{ddate}:{name}",
            style=BS.PRIMARY,
            icon_custom_emoji_id=get_emoji_id('wallet')
        )
        for name in pay_dict
    ])

    if not pay_button:
        return None

    extra = _extra_row(*([_owner_btn()] if owner_cond else []))

    if extra:
        pay_button.append(extra)

    pay_button.append([
        InlineKeyboardButton(
            _T("Back"),
            callback_data="buy_premuim",
            style=BS.SUCCESS,
            icon_custom_emoji_id=get_emoji_id('back')
        ),
        _CLOSE_BTN,
    ])
    return InlineKeyboardMarkup(pay_button)


@Bot.on_callback_query(filters.regex(r'^bypr:'))
async def buy_premuim_(client, query: CallbackQuery):
    data = str(query.data).split(":", 1)[-1]
    data = _PLAN_ALIAS.get(data, data)

    if data not in premuin_plan:
        await igrone_error(query.answer)(f"❌ Unknown plan: {data}")
        return

    payment_options, _ = await asyncio.gather(
        get_payment_reply_markup(data),
        ensure_user(query.from_user.id),
    )

    if not payment_options:
        await igrone_error(query.answer)(_T("❌ There are no payment methods in DB!"))
        return

    text = _fmt(
        CUSTOM_PLAN_TXT,
        **_format_user(query.from_user),
        plan=premuin_plan[data],
        plan_name=data,
    )
    await asyncio.gather(
        _edit(query, text, payment_options),
        igrone_error(query.answer)()
    )


# ---------------------------------------------------------------------------
# Payment method  ->  QR / payment details
# ---------------------------------------------------------------------------

@Bot.on_callback_query(filters.regex(r'^pay:'))
async def buy_premuim__(client, query: CallbackQuery):
    parts = str(query.data).split(":", 2)

    if len(parts) < 3:
        await retry_on_flood(query.answer)("❌ Not available, use another payment method")
        return

    plan, payment_method = parts[1], parts[2]

    if plan not in premuin_plan:
        await retry_on_flood(query.answer)("❌ Unknown plan")
        return

    image_qr = (await get_pay_methods()).get(payment_method)

    if not image_qr:
        image_qr = await shanks_db.get_pay_url(payment_method)

    if not image_qr:
        await igrone_error(query.answer)(_T("❌ Failed to find QR!"))
        return

    button = []
    row = _extra_row(*([_owner_btn()] if owner_cond else []))

    if row:
        button.append(row)

    button.append([
        InlineKeyboardButton(
            _T("Cancel"),
            callback_data="cynr",
            style=BS.DANGER,
            icon_custom_emoji_id=get_emoji_id('cross')
        )
    ])

    msg, _ = await asyncio.gather(
        retry_on_flood(query.message.reply_photo)(
            photo=image_qr,
            caption=_fmt(
                CUSTOM_PLAN_TXT,
                **_format_user(query.from_user),
                plan=premuin_plan[plan],
                plan_name=plan,
                payment_method=payment_method,
            ),
            reply_markup=InlineKeyboardMarkup(button),
        ),
        igrone_error(query.answer)(),
    )
    _set_pending(
        query.from_user.id,
        plan,
        payment_method,
        None,
        msg.id
    )


@Bot.on_callback_query(filters.regex(r'^cynr$'))
async def cancel_payment(client, query: CallbackQuery):
    pending_payment.pop(query.from_user.id, None)
    await asyncio.gather(
        igrone_error(query.message.delete)(),
        igrone_error(query.answer)(),
    )


# ---------------------------------------------------------------------------
# Payment message templates
# ---------------------------------------------------------------------------

USER_PAYMENT_TXT = (
    f"<b>{tg_emoji('wallet', '💳')} New Payment Received\n"
    f"{_LINE}\n\n"
    "<blockquote>"
    f"{tg_emoji('star', '🔹')} Transaction ➜ <code>{{tr}}</code>\n"
    f"{tg_emoji('vip', '💎')} Plan ➜ <code>{{plan_name}}</code>\n"
    f"{tg_emoji('wallet', '💳')} Method ➜ <code>{{payment_method}}</code>\n"
    f"{tg_emoji('crown', '👑')} From ➜ {{mention}}"
    "</blockquote>\n"
    "<blockquote>"
    f"{tg_emoji('star', '🔹')} User ID ➜ <code>{{user_id}}</code>\n"
    f"{tg_emoji('star', '🔹')} First Name ➜ {{first_name}}\n"
    f"{tg_emoji('star', '🔹')} Last Name ➜ {{last_name}}\n"
    f"{tg_emoji('star', '🔹')} Username ➜ {{username}}"
    "</blockquote>\n"
    f"{_LINE}\n"
    f"{tg_emoji('info', 'ℹ️')} Please verify the payment and activate the plan.\n"
    "👇 Use the buttons below to verify.</b>"
)

P_M_TXT = _T(
    f"<b>{tg_emoji('wallet', '💳')} PAYMENT RECEIPT REQUIRED\n"
    f"{_LINE}\n\n"
    "To activate your Premium Plan, we need your payment "
    "receipt for verification.\n\n"
    "<blockquote>"
    f"{tg_emoji('send', '📩')} What you need to send\n"
    "➜ A clear screenshot of your payment receipt or transaction details.\n"
    "➜ Make sure the paid amount and transaction information are visible.\n"
    "➜ Send your receipt to the Owner Bot using the button below."
    "</blockquote>\n"
    "<blockquote>"
    f"{tg_emoji('info', '⚠️')} Important Notes\n"
    "• Payments are verified manually. Automatic verification is not available.\n"
    "• Please do not send fake, edited, or duplicate payment receipts.\n"
    "• Verification may take some time if the owner is unavailable.\n"
    "• Your Premium Plan will be activated according to the amount "
    "successfully paid after verification."
    "</blockquote>\n"
    f"{_LINE}\n"
    "🙏 Thank you for your patience and support! ❤️</b>"
)

UPI_TXT = (
    f"<b>{tg_emoji('wallet', '💳')} UPI Payment Details\n"
    f"{_LINE}\n\n"
    "<blockquote>"
    f"{tg_emoji('star', '🔹')} User ID ➜ <code>{{user_id}}</code>\n"
    f"{tg_emoji('star', '🔹')} Mention ➜ {{mention}}"
    "</blockquote>\n"
    "<blockquote>"
    f"{tg_emoji('vip', '💎')} Plan ➜ {{plan}}\n"
    f"{tg_emoji('star', '🔹')} Plan Name ➜ <code>{{plan_name}}</code>"
    "</blockquote>\n"
    f"{_LINE}\n"
    f"{tg_emoji('wallet', '💳')} UPI ➜ <code>{{tr}}</code></b>"
)

P_P_TXT = _T(
    f"<b>{tg_emoji('check', '✅')} PAYMENT PROOF\n"
    f"{_LINE}</b>\n"
    "<blockquote><b>"
    f"{tg_emoji('star', '🔹')} User ID ➜ {{user_id}}\n"
    f"{tg_emoji('wallet', '💳')} Amount ➜ {{amount}}\n"
    f"{tg_emoji('vip', '💎')} Premium Access ➜ {{pre_acc}}\n"
    f"{tg_emoji('history', '📜')} Joining Date ➜ {{join_date}}\n"
    f"{tg_emoji('time', '⏳')} Expiry Date ➜ {{exp_date}}"
    "</b></blockquote>"
)

_TIMEOUT_TXT = _T(
    f"<b>{tg_emoji('time', '⏳')} Payment Verification Pending\n"
    f"{_LINE}\n\n"
    "Your payment session has timed out. Don't worry! "
    "If you've already made the payment, please send your "
    "payment QR code or screenshot to the Owner Bot below.\n\n"
    "<blockquote>"
    f"{tg_emoji('info', '📌')} Please note\n"
    "• All payments are verified manually. There is no automatic verification.\n"
    "• Verification may take some time, as the owner may not always be available.\n"
    "• Your Premium Plan will be activated according to the amount you've paid "
    "once your payment is verified."
    "</blockquote>\n"
    f"{_LINE}\n"
    "🙏 Thank you for your patience and understanding!</b>"
)
_LBL_SEND_OWNER = _T("Send To Owner")
_VERIFY_LABELS = (_T("Payment Received"), _T("Not Received"))

# ---------------------------------------------------------------------------
# Screenshot handler
# ---------------------------------------------------------------------------

@Bot.on_message(filters.private & filters.photo)
async def payment_screenshot(client, message: Message):
    uid = message.from_user.id

    if (uid == client.usr_bot_me.id) or (message.chat.username == client.username):
        return

    entry = _get_pending(uid)

    if entry is None and await is_admins(client, message):
        return message.continue_propagation()

    rows = []
    row = _extra_row(*([_owner_btn(_LBL_SEND_OWNER)] if owner_cond else []))

    if row:
        rows.append(row)

    rows.append([_CLOSE_BTN])
    reply_markup = InlineKeyboardMarkup(rows)

    if entry is None:
        await retry_on_flood(message.reply_text)(text=_TIMEOUT_TXT, reply_markup=reply_markup)
        return

    plan, payment_method, tr, msg_id, _ = entry

    await retry_on_flood(message.copy)(
        PREMUIM_LOGS,
        caption=USER_PAYMENT_TXT.format(
            **_format_user(message.from_user),
            plan=premuin_plan[plan],
            plan_name=plan,
            payment_method=payment_method,
            tr=tr or "N/A",
        ),
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton(
                _VERIFY_LABELS[0],
                callback_data=f"pv:{plan}:{uid}",
                style=BS.SUCCESS,
                icon_custom_emoji_id=get_emoji_id('check')
            ),
            InlineKeyboardButton(
                _VERIFY_LABELS[1],
                callback_data=f"pc:{plan}:{uid}",
                style=BS.DANGER,
                icon_custom_emoji_id=get_emoji_id('cross')
            ),
        ]]),
    )

    pending_payment.pop(uid, None)

    # user reply + QR cleanup in parallel (were sequential)
    await asyncio.gather(
        retry_on_flood(message.reply_text)(P_M_TXT, reply_markup=reply_markup),
        igrone_error(client.delete_messages)(uid, msg_id),
    )


# ---------------------------------------------------------------------------
# Admin: verify / cancel payment
# ---------------------------------------------------------------------------

async def _send_proof(client, text: str) -> None:
    try:
        await retry_on_flood(client.send_message)(PAYMENT_PROOF, text)
    except Exception:
        pass


# `& is_admins`: these buttons grant premium, so only admins may press them.
@Bot.on_callback_query(filters.regex(r'^pv:'))
async def payment_verify(client, query: CallbackQuery):
    try:
        _, plan, user_id_str = str(query.data).split(":")
        user_id = int(user_id_str)
    except Exception:
        return await igrone_error(query.answer)(_T("❌ Could not parse plan/user"))

    seconds = _plan_seconds(plan)
    now_dt = datetime.now()
    fmt = "%Y-%m-%d %H:%M:%S"
    today_date = now_dt.strftime(fmt)
    expire_date = (now_dt + timedelta(seconds=seconds)).strftime(fmt)

    await shanks_db.update_premuim(
        user_id,
        current_time() + seconds,
        today_date,
        expire_date
    )

    amt = premuin_plan.get(plan, "Unknown")

    dm_res, _ = await asyncio.gather(
        retry_on_flood(client.send_message)(
            user_id,
            f"<b>{tg_emoji('vip', '💎')} {_T('Premium Activated')}\n"
            f"{_LINE}\n"
            f"{tg_emoji('check', '✅')} {_T('Your premium plan has been activated for')} <code>{plan}</code>!\n"
            f"{tg_emoji('time', '⏳')} {_T('Expires on')} ➜ <code>{expire_date}</code>\n\n"
            f"{tg_emoji('gift', '🎁')} {_T('Enjoy your premium access!')}</b>",
        ),
        retry_on_flood(query.edit_message_caption)(
            f"<b>{tg_emoji('check', '✅')} {_T('Payment Verified')}\n"
            f"{_LINE}\n"
            f"{tg_emoji('vip', '💎')} {_T('Plan')} ➜ <code>{plan}</code>\n"
            f"{tg_emoji('wallet', '💳')} {_T('Amount')} ➜ {amt}\n"
            f"{tg_emoji('star', '🔹')} {_T('User')} ➜ <code>{user_id}</code></b>"
        ),
        return_exceptions=True,
    )

    failed = isinstance(dm_res, BaseException)
    await igrone_error(query.answer)(
        "⚠️ Premium activated, but the user could not be messaged." if failed else "✅ Done",
        show_alert=failed,
    )

    if _proof_enabled:
        _spawn(_send_proof(client, P_P_TXT.format(
            user_id=f"{user_id_str[:2]}*****{user_id_str[-4:-2]}",
            amount=amt,
            pre_acc=plan,
            join_date=today_date,
            exp_date=expire_date,
        )))


@Bot.on_callback_query(filters.regex(r'^pc:') & is_admins)
async def payment_cancel(client, query: CallbackQuery):
    try:
        _, plan, user_id_str = str(query.data).split(":")
        user_id = int(user_id_str)
    except Exception:
        return await igrone_error(query.answer)(_T("❌ Could not parse plan/user"))

    button = [[
        InlineKeyboardButton(
            _T("Try Again"),
            callback_data="buy_premuim",
            style=BS.PRIMARY,
            icon_custom_emoji_id=get_emoji_id('reset')
        )
    ]]

    if owner_cond:
        button.append([_owner_btn("Contact Owner")])

    await asyncio.gather(
        retry_on_flood(client.send_message)(
            user_id,
            f"<b>{tg_emoji('cross', '❌')} {_T('Payment Not Confirmed')}\n"
            f"{_LINE}\n"
            f"{_T('Your payment for the')} <code>{plan}</code> {_T('plan was not confirmed.')}\n"
            f"{tg_emoji('info', 'ℹ️')} {_T('Please try again, we did not receive the required amount.')}</b>",
            reply_markup=InlineKeyboardMarkup(button),
        ),
        retry_on_flood(query.edit_message_caption)(
            f"<b>{tg_emoji('cross', '❌')} {_T('Payment Cancelled')}\n"
            f"{_LINE}\n"
            f"{tg_emoji('vip', '💎')} {_T('Plan')} ➜ <code>{plan}</code>\n"
            f"{tg_emoji('star', '🔹')} {_T('User')} ➜ <code>{user_id}</code></b>"
        ),
        igrone_error(query.answer)(),
        return_exceptions=True,
    )


# ---------------------------------------------------------------------------
# Admin: payment-method settings
# ---------------------------------------------------------------------------

def get_pay_btn_txt(pay_dict: dict | None) -> tuple[str, list]:
    dw_button = [
        [
            InlineKeyboardButton(
                _T("Add Payment Method"),
                callback_data="PY_add_xpay",
                style=BS.SUCCESS,
                icon_custom_emoji_id=get_emoji_id('plus')
            )
        ],
        [
            InlineKeyboardButton(
                _T("Remove All Methods"),
                callback_data="RemoveALLPAY",
                style=BS.DANGER,
                icon_custom_emoji_id=get_emoji_id('trash')
            )
        ],
        [
            InlineKeyboardButton(
                _T("Back"),
                callback_data="main_settings",
                style=BS.SUCCESS,
                icon_custom_emoji_id=get_emoji_id('back')
            ),
            _CLOSE_BTN,
        ],
    ]
    dw_text = (
        f"<b>{tg_emoji('wallet', '💳')} {_T('Payment Methods')} {tg_emoji('wallet', '💳')}\n"
        f"{_LINE}</b>\n\n"
        f"<blockquote><b>{tg_emoji('info', 'ℹ️')} {_T('You have not set any payment method. Set one now!')}</b></blockquote>"
    )

    if not pay_dict:
        return dw_text, dw_button

    rtexts = [
        f"<b>{tg_emoji('wallet', '💳')} {_T('Your Payment Methods')} {tg_emoji('wallet', '💳')}\n",
        f"{_LINE}</b>\n"
    ]
    rbuttons = []

    try:
        for i, (name, uri) in enumerate(pay_dict.items()):
            uri = str(uri).strip()

            if not uri.startswith('http'):
                continue

            rtexts.append(
                f"{tg_emoji('star', '🔹')} <b>{i}).</b> <code>{htmlescape(str(name))}</code>\n"
                f"╰┈➤ <code>{htmlescape(uri)}</code>\n"
            )
            rbuttons.append(InlineKeyboardButton(
                _T(f"Remove {i}"),
                callback_data=f"removePay:{name}",
                style=BS.DANGER,
                icon_custom_emoji_id=get_emoji_id('trash')
            ))
    except Exception:
        logger.exception("Got Issue")

    if len(rtexts) == 1 and not rbuttons:
        return dw_text, dw_button

    rtexts.append(
        f"{_LINE}\n"
        f"<b>{tg_emoji('stats', '📊')} {_T('Total Methods')} ➜</b> <code>{len(rbuttons)}</code>"
    )

    rtbuttons = split_list(rbuttons, chunk_size=4)
    rtbuttons.extend(dw_button)
    return "\n".join(rtexts), rtbuttons


@Bot.on_callback_query(filters.regex(r"^PAY_MTN__UPDATE$") & is_admins)
async def pay_settings(_, cbk):
    pay_dict = await get_pay_raw(force=True)  # admin view is always fresh (and refreshes the cache)

    rtexts, rbuttons = get_pay_btn_txt(pay_dict)
    markup = InlineKeyboardMarkup(rbuttons)
    await igrone_error(cbk.answer)()

    rand = random_pic()

    if rand and cbk.message and cbk.message.photo:
        await retry_on_flood(cbk.edit_message_media)(InputMediaPhoto(rand, rtexts), reply_markup=markup)

    elif cbk.message and cbk.message.photo:
        await retry_on_flood(cbk.edit_message_caption)(rtexts, reply_markup=markup)

    else:
        await retry_on_flood(cbk.edit_message_text)(rtexts, reply_markup=markup)


@Bot.on_callback_query(filters.regex(r"^removePay:") & is_admins)
async def removePay_Query(_, cbk):
    split = str(cbk.data).split(":", 1)  # names may contain ":"

    if len(split) <= 1 or not split[1]:
        await igrone_error(cbk.answer)(_T(f"❌ Failed to parse the data {cbk.data = }"))
        return

    await shanks_db.remove_pay(split[1])
    invalidate_pay()
    await pay_settings(_, cbk)


@Bot.on_callback_query(filters.regex(r"^RemoveALLPAY$") & is_admins)
async def remove_all_Query(_, cbk):
    await shanks_db.remove_all_pay()
    invalidate_pay()
    await pay_settings(_, cbk)


_PAY_LINE_RE = re.compile(r"^(.+?)\s*-\s*(https?://\S+)$")

@Bot.on_callback_query(filters.regex(r"^PY_add_xpay$") & is_admins)
async def add_xpay_query(client, cbk):
    try:
        t_caption = (
            f"<b>{tg_emoji('plus', '➕')} {_T('Add Payment Method')}\n"
            f"{_LINE}</b>\n\n"
            f"<b>{tg_emoji('text_edit', '✍️')} {_T('Send me your payment method')}\n"
            f"{tg_emoji('star', '🔹')} {_T('Format')} ➜</b>\n"
            "<pre>Binance - https://ik.imagekit.io/jbxs2z512/binance.png?updatedAt=1768640633369</pre>\n\n"
            f"<b>{tg_emoji('info', 'ℹ️')} {_T('Send the text with the payment method name and QR URI')}\n"
            f"{tg_emoji('stats', '📊')} {_T('You can send multiple lines at once')}</b>"
        )

        listen = await client.ask(
            user_id=cbk.from_user.id,
            filters=filters.text,
            delete_msg=True,
            batch=True,
            text=t_caption,
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton(
                    _T("Stop"),
                    callback_data="stop",
                    style=BS.DANGER,
                    icon_custom_emoji_id=get_emoji_id('cross')
                )
            ]])
        )

        if not isinstance(listen, list):
            listen = [listen]

        pays = []

        for msg in listen:
            m = _PAY_LINE_RE.match(str(msg.text).strip())

            if m and len(m.group(1).strip().encode()) <= 40:
                pays.append([m.group(1).strip(), m.group(2)])

        logger.info(pays)

        if pays:
            await shanks_db.update_pay_batch(pays)
            invalidate_pay()
    except Exception:
        logger.exception("Got Issue ")

    await pay_settings(client, cbk)
