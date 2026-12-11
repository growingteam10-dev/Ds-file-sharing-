"""
Modified by @shanks_pro
» Text Formatting
» You can change the other values of the variables to customize the bot
» By @Wizard_Bots

Tokens usable inside any text below:
» {TG}                  -> random premium emoji
» {TG:name}             -> premium emoji from UI_BTN_ICONS (e.g. {TG:star})
» {TG:name|💎}          -> same, with a custom fallback emoji
» {TG('name', '💎')}    -> function-style (empty name = random emoji)
» {LINE}                -> divider line
"""

import re
from os import environ

from helper.premium_emojis import tg_emoji, UI_BTN_ICONS

# ───────────────────────────── Format helpers ──────────────────────────────

_LINE = "━━━━━━━━━━━━━━━━━━━━"

_TG_RE = re.compile(
    r"\{TG"
    r"(?:"
    r"\(\s*['\"](?P<a_name>\w*)['\"]\s*(?:,\s*['\"](?P<a_fb>[^'\"]*)['\"]\s*)?\)"
    r"|:(?P<b_name>\w+)(?:\|(?P<b_fb>[^}]*))?"
    r")?"
    r"\}"
)


def _tg_sub(match: re.Match[str]) -> str:
    name = match.group("a_name") or match.group("b_name") or None
    fallback = match.group("a_fb") or match.group("b_fb") or "✦"

    # unknown names fall back to the plain emoji instead of a broken emoji-id
    if name and name not in UI_BTN_ICONS and not name.isdigit():
        return fallback

    return tg_emoji(name, fallback)


def _change_format(text: str) -> str:
    return _TG_RE.sub(_tg_sub, text).replace("{LINE}", _LINE)


def _env(key: str, default: str) -> str:
    return _change_format(environ.get(key, default))


_TIME_FMT = (
    "<blockquote><b><u>Time Format</u>\n"
    "›› 1y ➜ 1 year\n"
    "›› 1mo ➜ 1 month\n"
    "›› 1w ➜ 1 week\n"
    "›› 1d ➜ 1 day\n"
    "›› 1h ➜ 1 hour\n"
    "›› 1m ➜ 1 minute\n"
    "›› 1s ➜ 1 second</b></blockquote>"
)

# ──────────────────────────── Premium & Payment ────────────────────────────

PREMIUM_TXT = _env("PREMIUM_TXT", """
<b>{TG:vip|💎} 𝗣𝗥𝗘𝗠𝗜𝗨𝗠 𝗣𝗟𝗔𝗡𝗦 {TG:vip|💎}</b>
{LINE}

<blockquote><b>{TG:time|⏳} ᴅᴜʀᴀᴛɪᴏɴ ➜ ᴘʀɪᴄᴇ</b></blockquote>
<blockquote><b>{TG:star|🔹} 3 ᴅᴀʏꜱ ➜ ₹30 ɪɴʀ / $0.40 ᴜꜱᴅ
{TG:star|🔹} 1 ᴡᴇᴇᴋ ➜ ₹50 ɪɴʀ / $0.60 ᴜꜱᴅ
{TG:star|🔹} 1 ᴍᴏɴᴛʜ ➜ ₹150 ɪɴʀ / $1.70 ᴜꜱᴅ
{TG:star|🔹} 3 ᴍᴏɴᴛʜꜱ ➜ ₹390 ɪɴʀ / $4.50 ᴜꜱᴅ
{TG:star|🔹} 6 ᴍᴏɴᴛʜꜱ ➜ ₹750 ɪɴʀ / $8.50 ᴜꜱᴅ
{TG:star|🔹} 9 ᴍᴏɴᴛʜꜱ ➜ ₹900 ɪɴʀ / $10.00 ᴜꜱᴅ
{TG:star|🔹} 1 ʏᴇᴀʀ ➜ ₹1200 ɪɴʀ / $13.50 ᴜꜱᴅ</b></blockquote>

<blockquote><b>{TG:wallet|💳} ᴘᴀʏᴍᴇɴᴛ ᴍᴇᴛʜᴏᴅꜱ</b></blockquote>
<blockquote><b>ᴘᴀʏᴛᴍ • ɢᴘᴀʏ • ᴘʜᴏɴᴇ ᴘᴀʏ • ᴜᴘɪ • ǫʀ</b></blockquote>
{LINE}

<b>{TG:send|👇} ꜱᴇʟᴇᴄᴛ ᴀ ᴘʟᴀɴ ʙᴇʟᴏᴡ
{TG:check|✅} ᴘʀᴇᴍɪᴜᴍ ɪꜱ ᴀᴅᴅᴇᴅ ᴀᴜᴛᴏᴍᴀᴛɪᴄᴀʟʟʏ ᴏɴᴄᴇ ᴘᴀɪᴅ</b>
""")

CUSTOM_PLAN_TXT = _env("CUSTOM_PLAN_TXT", """
<b>{TG:crown|👋} Hey {mention}!</b>
{LINE}

<blockquote><b>{TG:vip|💎} Plan ➜ <code>{plan_name}</code>
{TG:wallet|💳} Price ➜ <code>{plan}</code></b></blockquote>

<blockquote><b>{TG:send|📩} How to activate
›› Complete the payment
›› Send the payment screenshot to the bot
›› Wait for verification, the plan activates automatically</b></blockquote>

<blockquote><b>{TG:info|ℹ️} Want a different plan?
Contact the owner using the button below.</b></blockquote>
{LINE}
<b>{TG:wallet|🏦} Choose a payment method below.
For other options, please contact the owner.</b>
""")

PAYMENT_TXT = _env("PAYMENT_TXT", """
<b>{TG:crown|👋} Hey {mention}!</b>
{LINE}

<blockquote><b>{TG:vip|💎} Plan ➜ <code>{plan_name}</code> for <code>{plan}</code>
{TG:wallet|💳} Method ➜ {payment_method}</b></blockquote>

<blockquote><b>{TG:send|📸} Send the payment screenshot to the bot and wait a few minutes.
{TG:check|✅} Our admins will verify your payment and activate your plan.</b></blockquote>
""")

PREMIUM_ERROR_TXT = _change_format(
    """
<b>{TG:vip|💎} Premium Commands</b>
{LINE}

<blockquote><b>{TG:info|ℹ️} Reply to a user, or send the command with a user ID.</b></blockquote>

<blockquote><b>{TG:star|🔹} /addpremium [user_id] [time]
{TG:star|🔹} /remove_premium [user_id]
{TG:star|🔹} /premium_users ➜ premium users list</b></blockquote>

"""
    + _TIME_FMT
)

# ───────────────────────────── Time & Auto Delete ──────────────────────────

AUTO_SET_MSG = _change_format(
    environ.get(
        "AUTO_SET_MSG",
        """
<b>{TG:time|⏳} Send the time value</b>
{LINE}

"""
        + _TIME_FMT
        + """

<b>{TG:star|🔹} Example ➜ <code>1d</code>, <code>2h</code>, <code>30m</code>
{TG:cross|❌} Send /cancel to cancel this process.</b>""",
    )
)

TIME_SET_MSG = _change_format(
    """
<b>{TG:time|⏳} Send a new time limit</b>
{LINE}

<blockquote><b>{TG:info|ℹ️} Value must be a number of seconds.
{TG:cross|🚫} To disable the time limit, send 0.</b></blockquote>

<b>{TG:star|🔹} Current Value ➜</b> <code>{}</code>

"""
    + _TIME_FMT
    + """

<b>{TG:cross|❌} Send /cancel to cancel this process.</b>"""
)

AUTO_DELETE_MSG = _change_format(
    "<b>{TG:trash|🗑} This file will be deleted automatically in {time}.\n"
    "{TG:info|⚠️} Please save anything you need before then.</b>"
)

AUTO_DEL_SUCCESS_MSG = _change_format(
    "<b>{TG:check|✅} Your file has been deleted successfully.\n"
    "{TG:gift|🙏} Thank you for using our service!</b>"
)

# ───────────────────────────────── Pictures ────────────────────────────────

on_pic = "https://telegra.ph/file/5593d624d11d92bceb48e.jpg"
off_pic = "https://telegra.ph/file/0d9e590f62b63b51d4bf9.jpg"
files_cmd_pic = "https://telegra.ph/file/d44f46054250a73053614.jpg"
autodel_cmd_pic = "https://telegra.ph/file/a64533814021b40057ccd.jpg"

# ─────────────────────────────── Channel Setup ─────────────────────────────

ADD_CHANNEL_MSG = _change_format("""
<b>{TG:channel|📢} Add Channels</b>
{LINE}

<blockquote><b>{TG:send|📩} Send me one of these
›› Channel username
›› Channel ID
›› A forwarded message from the channel</b></blockquote>

<b>{TG:star|🔹} You can send multiple at once, the bot adds all of them.
{TG:cross|❌} Stop listening using the button below.</b>""")

SUCESS_MSG = _change_format(
    """<blockquote><b>{TG:check|✅} Successfully added to database.</b></blockquote>"""
)
ERROR_MSG = _change_format(
    """<blockquote><b>{TG:cross|❌} Already added to database, or make the bot admin in the channel.</b></blockquote>"""
)

# ───────────────────────────────── Shortener ───────────────────────────────

ADD_SHORNTER_MSG = _change_format("""
<b>{TG:link|🔗} Add Shortner</b>
{LINE}

<b>{TG:info|ℹ️} Get your API key or URL from your shortner website's developer tools.</b>

<blockquote><b><u>Way 1 · Full Link</u>
{TG:star|🔹} Example ➜ <code>https://arolinks.com/api?api=323232&amp;url=yourdestinationlink.com</code>
{TG:star|🔹} Send like ➜ <code>https://arolinks.com/api?api=323232&amp;url={}</code></b></blockquote>

<blockquote><b><u>Way 2 · Domain + API Key</u>
{TG:star|🔹} Domain ➜ <code>arolinks.com</code>
{TG:star|🔹} API Key ➜ <code>323232</code>
{TG:star|🔹} Send like ➜ <code>arolinks.com 323232</code></b></blockquote>

<b>{TG:cross|❌} Stop listening using the button below.</b>""")

SHORNTER_MSG_FORMAT = _change_format("""
<b>{TG:stats|📊} ʜᴇʏ ʙʀᴏ/sɪs,
{LINE}

{TG:fire|🔥} ɢᴇᴛ ᴀʟʟ ꜰɪʟᴇꜱ ɪɴ ᴀ ꜱɪɴɢʟᴇ ʟɪɴᴋ {TG:fire|🔥}

{TG:link|🔗} ʏᴏᴜʀ ʟɪɴᴋ ɪꜱ ʀᴇᴀᴅʏ, ᴋɪɴᴅʟʏ ᴄʟɪᴄᴋ ᴏɴ ᴛʜᴇ ᴏᴘᴇɴ ʟɪɴᴋ ʙᴜᴛᴛᴏɴ.</b>""")

SHORNTER_TIME_FORMAT = _change_format("""
<b>{TG:stats|📊} ʜᴇʏ ʙʀᴏ/sɪs,
{LINE}

{TG:time|⏳} ᴛɪᴍᴇ ʟɪᴍɪᴛ ➜ {time_limit}

{TG:link|🔗} ʏᴏᴜʀ ʟɪɴᴋ ɪꜱ ʀᴇᴀᴅʏ, ᴋɪɴᴅʟʏ ᴄʟɪᴄᴋ ᴏɴ ᴛʜᴇ ᴏᴘᴇɴ ʟɪɴᴋ ʙᴜᴛᴛᴏɴ.</b>""")

SHORNTER_CREDIT_FORMAT = _change_format("""
<b>{TG:wallet|🪙} No Credits Left</b>
{LINE}

<blockquote><i>You've used all your available credits.</i></blockquote>

<b>{TG:gift|🎁} Complete the short link below to earn {credit} credits.</b>""")

SW_SHORNTER_TXT = _change_format("""
<b>{TG:link|🔗} Shortner Mode</b>
{LINE}

<b>{TG:star|🔹} Current Mode ➜ {}</b>

<blockquote><b>{TG:wallet|🪙} Credit ➜ users receive credits after bypassing the shortner. Set the credit value.
{TG:time|⏳} Time Limit ➜ access lasts until the time expires. Set the time value.
{TG:link|🔗} Per Link ➜ users must bypass the shortner for every link.
{TG:check|✅} Default ➜ no need to bypass the shortner.</b></blockquote>

<b>{TG:send|👇} Use the buttons below to change the mode.</b>""")

BYPASS_TXT = _change_format("""
<b>{TG:notif|🚨} Bypass Detected {TG:notif|🚨}</b>
{LINE}

<blockquote><b>Please try again and kindly avoid bypassing our link.
Your support helps us maintain and improve our community.</b></blockquote>

<b>{TG:gift|🙏} We hope you will continue to support our service.</b>""")

# ───────────────────────────── Credits & Caption ───────────────────────────

FCREDITS_SET_MSG = _change_format("""
<b>{TG:gift|🎁} Free Credits</b>
{LINE}

<b>Send the free credits to give users when they first join.</b>

<blockquote><b>{TG:cross|🚫} To disable free credits, send 0.</b></blockquote>

<b>{TG:cross|❌} Send /cancel to cancel this process.</b>""")

SCREDITS_SET_MSG = _change_format("""
<b>{TG:wallet|🪙} Shortner Credits</b>
{LINE}

<b>Send the credits to give users when they bypass the shortner.</b>

<blockquote><b>{TG:info|ℹ️} Needs Credit shortner mode.</b></blockquote>

<b>{TG:cross|❌} Send /cancel to cancel this process.</b>""")

STIME_SET_MSG = _change_format("""
<b>{TG:time|⏳} Shortner Time Limit</b>
{LINE}

<b>Send the time to give users when they bypass the shortner.</b>

<blockquote><b>{TG:info|ℹ️} Needs Time Limit shortner mode.</b></blockquote>

<b>{TG:cross|❌} Send /cancel to cancel this process.</b>""")

MS_SET_MSG = _change_format("""
<b>{TG:link|🔁} Multi Shortner</b>
{LINE}

<b>Send the multi shortner value.</b>

<blockquote><b>{TG:info|ℹ️} Must be a number. It decides how many times a user bypasses the shortner to get the final link.
{TG:star|🔹} Set 2 ➜ the user bypasses 2 times.
{TG:star|🔹} Set 1 ➜ the user bypasses 1 time.</b></blockquote>

<b>{TG:cross|❌} Send /cancel to cancel this process.</b>""")

CCAPTION_SET_MSG = _change_format("""
<b>{TG:text_edit|✍️} Custom Caption</b>
{LINE}

<b>Send the custom caption to add to files.</b>

<blockquote><b>{TG:info|ℹ️} To disable the custom caption, remove it from settings.
{TG:star|🔹} Example ➜ <code>By @Milfs_Hub</code></b></blockquote>

<b>{TG:cross|❌} Send /cancel to cancel this process.</b>""")

R_C_TXT = _change_format("""
<b>{TG:reset|🔄} Rotating Credits</b>
{LINE}

<b>Send the credits to give users every day when they reach 0 credits.</b>

<b>{TG:cross|❌} Send /cancel to cancel this process.</b>""")

# ───────────────────────────── Bot Messages ────────────────────────────────

START_MSG = _env("START_MSG", """<blockquote><b>{TG:sparkles|✨} ʜᴇʏ!! {mention} ~</b></blockquote>

<blockquote><b>ᴛʜᴇʀᴇ’ꜱ ᴀ Qᴜɪᴇᴛ ᴅᴀɴɢᴇʀ ɪɴ ᴛʜᴇ ᴡᴀʏ ʏᴏᴜ ꜱᴛᴀʏ ᴏɴ ᴍʏ ᴍɪɴᴅ. \
ɪ ᴅᴏɴ’ᴛ ɴᴇᴇᴅ ʏᴏᴜʀ ᴛᴏᴜᴄʜ ᴛᴏ ꜰᴇᴇʟ ᴛʜᴇ ᴘᴜʟʟ — \
ʏᴏᴜʀ ᴘʀᴇꜱᴇɴᴄᴇ ᴀʟᴏɴᴇ ɪꜱ ᴇɴᴏᴜɢʜ ᴛᴏ ᴜɴʀᴀᴠᴇʟ ᴍᴇ, ꜱʟᴏᴡʟʏ, ᴡɪʟʟɪɴɢʟʏ...</b></blockquote>

<b>{TG:send|👇} ᴜꜱᴇ ᴛʜᴇ ʙᴜᴛᴛᴏɴꜱ ʙᴇʟᴏᴡ ᴛᴏ ɢᴇᴛ ꜱᴛᴀʀᴛᴇᴅ</b>""")

FORCE_MSG = _env("FORCE_MSG", (
    "<blockquote><b>{TG:crown|👋} ʜᴇʏ {mention} ×</b></blockquote>\n\n"
    "<blockquote><b>{TG:lock|🔒} ʏᴏᴜʀ ꜰɪʟᴇ ɪꜱ ʀᴇᴀᴅʏ ‼️\n"
    "ʟᴏᴏᴋꜱ ʟɪᴋᴇ ʏᴏᴜ ʜᴀᴠᴇɴ'ᴛ ꜱᴜʙꜱᴄʀɪʙᴇᴅ ᴛᴏ ᴏᴜʀ ᴄʜᴀɴɴᴇʟꜱ ʏᴇᴛ.</b></blockquote>\n\n"
    "<b>{TG:send|👇} ꜱᴜʙꜱᴄʀɪʙᴇ ɴᴏᴡ ᴛᴏ ɢᴇᴛ ʏᴏᴜʀ ꜰɪʟᴇꜱ</b>"
))

WAIT_MSG = _change_format("<b>{TG:time|⏳} Processing...</b>")

BAN_TXT = _change_format(
    "<blockquote><b>{TG:cross|🚫} Sᴏʀʀʏ, ʏᴏᴜ ᴀʀᴇ ʙᴀɴɴᴇᴅ</b></blockquote>"
)

REPLY_ERROR = _change_format("""
<b>{TG:notif|📢} Broadcast</b>
{LINE}

<b>Reply to a message with /broadcast or /b to send it to all users.</b>

<blockquote><b><u>Broadcast Types</u>
{TG:star|🔹} Normal ➜ send normally
{TG:star|🔹} Pin (p) ➜ pin the message
{TG:star|🔹} Silent (s) ➜ send without notification
{TG:star|🔹} Forward (f) ➜ forward the message
{TG:star|🔹} Pin Forward (pf) ➜ forward and pin
{TG:star|🔹} Auto Delete (a) ➜ delete after the given time</b></blockquote>

<blockquote><b>{TG:time|⏳} Time works with every type, just add it at the end.
{TG:star|🔹} Format ➜ a [time] (e.g. a 1d, a 2h, a 30m, a 1h30m)</b></blockquote>""")

HELP_TEXT = _env("HELP_TEXT", """<b>{TG:help|❓} Hᴇʟʟᴏ {mention} ~</b>
{LINE}

<blockquote expandable><b>➪ I ᴀᴍ ᴀ ᴘʀɪᴠᴀᴛᴇ ꜰɪʟᴇ ꜱʜᴀʀɪɴɢ ʙᴏᴛ, \
ᴍᴇᴀɴᴛ ᴛᴏ ᴘʀᴏᴠɪᴅᴇ ꜰɪʟᴇꜱ ᴀɴᴅ ɴᴇᴄᴇꜱꜱᴀʀʏ ꜱᴛᴜꜰꜰ ᴛʜʀᴏᴜɢʜ ꜱᴘᴇᴄɪᴀʟ ʟɪɴᴋꜱ ꜰᴏʀ ꜱᴘᴇᴄɪꜰɪᴄ ᴄʜᴀɴɴᴇʟꜱ.

➪ Iɴ ᴏʀᴅᴇʀ ᴛᴏ ɢᴇᴛ ᴛʜᴇ ꜰɪʟᴇꜱ ʏᴏᴜ ʜᴀᴠᴇ ᴛᴏ ᴊᴏɪɴ ᴀʟʟ ᴛʜᴇ ᴍᴇɴᴛɪᴏɴᴇᴅ ᴄʜᴀɴɴᴇʟꜱ. \
Yᴏᴜ ᴄᴀɴ ɴᴏᴛ ᴀᴄᴄᴇꜱꜱ ᴛʜᴇ ꜰɪʟᴇꜱ ᴜɴʟᴇꜱꜱ ʏᴏᴜ ᴊᴏɪɴᴇᴅ ᴀʟʟ ᴄʜᴀɴɴᴇʟꜱ.

➪ Sᴏ ᴊᴏɪɴ ᴛʜᴇ ᴍᴇɴᴛɪᴏɴᴇᴅ ᴄʜᴀɴɴᴇʟꜱ ᴛᴏ ɢᴇᴛ ꜰɪʟᴇꜱ ᴏʀ ɪɴɪᴛɪᴀᴛᴇ ᴍᴇꜱꜱᴀɢᴇꜱ.</b></blockquote>

<b><i>{TG:info|💬} Sᴛɪʟʟ ʜᴀᴠᴇ ᴅᴏᴜʙᴛꜱ? ᴄᴏɴᴛᴀᴄᴛ ᴛʜᴇ ᴘᴇʀꜱᴏɴꜱ/ɢʀᴏᴜᴘꜱ ʙᴇʟᴏᴡ ᴀꜱ ᴘᴇʀ ʏᴏᴜʀ ɴᴇᴇᴅ!</i></b>""")

ABOUT_TXT = _env("ABOUT_TXT", """<b>{TG:bot|🤖} ᴍʏ ɴᴀᴍᴇ ➜ {botname}</b>
{LINE}

<blockquote expandable><b>{TG:channel|📢} ᴜᴘᴅᴀᴛᴇꜱ ➜ <a href='https://t.me/Wizard_Bots'>Cʟɪᴄᴋ ʜᴇʀᴇ</a>
{TG:star|🐍} ʟᴀɴɢᴜᴀɢᴇ ➜ <a href='https://docs.python.org/3/'>Pʏᴛʜᴏɴ 3</a>
{TG:star|📚} ʟɪʙʀᴀʀʏ ➜ <a href='https://docs.pyrogram.org/'>Pʏʀᴏɢʀᴀᴍ ᴠ2</a>
{TG:star|🗄} ᴅᴀᴛᴀʙᴀꜱᴇ ➜ <a href='https://www.mongodb.com/docs/'>Mᴏɴɢᴏ ᴅʙ</a>
{TG:crown|👑} ᴅᴇᴠᴇʟᴏᴘᴇʀ ➜ @shanks_pro</b></blockquote>""")

CHANNELS_TXT = _env("CHANNELS_TXT", """<b>{TG:channel|📢} ᴏᴜʀ ᴄʜᴀɴɴᴇʟꜱ</b>
{LINE}

<blockquote expandable><b>{TG:star|🔹} ᴀɴɪᴍᴇ ➜ <a href='https://t.me/anime_airing'>ᴀɴɪᴍᴇ ᴀɪʀɪɴɢ</a>
{TG:star|🔹} ᴡᴇʙꜱᴇʀɪᴇꜱ ➜ <a href='https://t.me/Element_Series'>ᴇʟᴇᴍᴇɴᴛ ꜱᴇʀɪᴇꜱ</a>
{TG:star|🔹} ᴀᴅᴜʟᴛ ➜ <a href='https://t.me/Astro_Corns'>ᴄᴏʀɴʜᴜʙ</a>
{TG:crown|👑} ᴏᴡɴᴇʀ ➜ <a href='https://t.me/owner_x_bot'>ᴏᴡɴᴇʀ</a>
{TG:bot|🤖} ᴅᴇᴠᴇʟᴏᴘᴇʀ ➜ @Shanks_Pro</b></blockquote>""")

# ───────────────────────────── Button Labels ───────────────────────────────

on_txt = "Eɴᴀʙʟᴇᴅ ✅"
off_txt = "Dɪsᴀʙʟᴇᴅ ❌"

# ───────────────────────────── Settings Editor ─────────────────────────────
# » "value"   -> shows an On/Off button
# » "caption" -> shown when the user clicks the Set button
# » "str"     -> the bot takes a string input from the user

db_editor = {
    "rotaing_credits": {
        "text": "Rotating Credits:- Rotating Credits are given to users when they bypass shortner...",
        "caption": R_C_TXT,
    },
    "auto_delete": {
        "text": "Auto Delete Mode",
        "value": True,
    },
    "auto_delete_time": {
        "text": "Auto Delete Time",
        "caption": AUTO_SET_MSG,
        "str": True,
    },
    "custom_caption": {
        "text": "Custom Caption",
        "caption": CCAPTION_SET_MSG,
        "str": True,
    },
    "protect_content": {
        "text": "Protect Content",
        "value": True,
    },
    "disable_channel_button": {
        "text": "Channel Button",
        "value": True,
    },
    "free_credits": {
        "text": "Free Credits:- Free Credits are given to users when they first join.",
        "caption": FCREDITS_SET_MSG,
    },
    "shortner_credit": {
        "text": "Shortner Credit:- Shortner Credit are given to users when they bypass shortner.",
        "caption": SCREDITS_SET_MSG,
    },
    "sh_time_limit": {
        "text": "Shortner Time Limit",
        "caption": AUTO_SET_MSG,
        "str": True,
    },
    "multi_shornter": {
        "text": (
            "Multi Shortner:- The value of this decides "
            "how many times a user needs to bypass the shortner to get the final link"
        ),
        "caption": MS_SET_MSG,
    },
    "shortner_mode": {
        "text": "Shortner Mode",  # This is separate for shortner mode
    },
}

# ──────────────────────────────── Start Pics ───────────────────────────────

PICS: list[str]

if pic := environ.get("PICS"):
    PICS = str(pic).split()
else:
    PICS = [
        "https://ik.imagekit.io/jbxs2z512/4f35cd4c66c44f62ca119fc6d022d71e.jpg?updatedAt=1767163978949",
        "https://ik.imagekit.io/jbxs2z512/040ea26dd736b1980f5046c994da35d6.jpg?updatedAt=1759288375754",
        "https://ik.imagekit.io/jbxs2z512/0248823b46df5e7f74b7101c305de13d.jpg?updatedAt=1757318960094",
        "https://ik.imagekit.io/jbxs2z512/image.png?updatedAt=1768724129548",
        "https://ik.imagekit.io/jbxs2z512/shaliophcopadbcnodsabocsasciudsac11.png?updatedAt=1785222560490",
        "https://ik.imagekit.io/jbxs2z512/shichanmmmoshxolabolxba.png?updatedAt=1785222266640",
        "https://ik.imagekit.io/jbxs2z512/bhxxaahahhahahahahahha11.png?updatedAt=1773984960374",
    ]
