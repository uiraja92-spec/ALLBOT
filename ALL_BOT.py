import asyncio
import datetime
import html
import json

import aiohttp
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup, CopyTextButton,
    ReplyKeyboardMarkup, KeyboardButton,
)
from telegram.ext import (
    ApplicationBuilder, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, filters,
)

# ================= SETTINGS (ekhane apnar notun token/key boshan) =================
BOT_TOKEN = "9189683205:AAFtDQ8xh15p7MR7sjGvSTmg46j_RuKbcU0"
API_KEY = "9770bc4b9a94d7d2c29ae327bc923944cde142be8efc8cafe12517b772d2f158"
OTP_GROUP_URL = "https://t.me/+EvSllvEE9iYwYzY1"   # apnar OTP group er link
ADMIN_ID =  7070699863                               # apnar Telegram user id (@userinfobot theke)
OTP_GROUP_ID = -5423929430                            # group id, jemon -1001234567890 (0 mane off)

BASE = "https://v1mknetwork.com/api/v3/public"
HEADERS = {"mknetwork-key": API_KEY, "Content-Type": "application/json"}

# name = message e ja dekhabe, range = panel er range (X optional)
COUNTRIES = [
    {"name": "🇮🇹 Italy | Meta 📘",        "range": "393XXX"},
    {"name": "🇩🇪 Germany | Instagram 📸", "range": "49155XXX"},
    # {"name": "🇸🇱 Sierra Leone | Any 🌐", "range": "23276345XXX"},
]

POLL_INTERVAL = 4          # koto second por por OTP check
MAX_WAIT = 15 * 60         # number 15 minute valid
GET_NUMBER_TEXT = "📱 GET NUMBER"
STATS_FILE = "stats.json"
# ===================================================================================


# ---------------- STATS ----------------
def load_stats():
    try:
        with open(STATS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def bump(field, user_id, n=1):
    """field: numbers | otp | success"""
    s = load_stats()
    day = datetime.date.today().isoformat()
    d = s.setdefault(day, {"numbers": 0, "otp": 0, "success": 0, "users": {}})
    d.setdefault("success", 0)
    d[field] += n
    u = d["users"].setdefault(str(user_id), {"numbers": 0, "otp": 0, "success": 0})
    u.setdefault("success", 0)
    u[field] += n
    try:
        with open(STATS_FILE, "w", encoding="utf-8") as f:
            json.dump(s, f)
    except Exception:
        pass


def pct(a, b):
    return f"{(a / b * 100):.0f}%" if b else "0%"


# ---------------- API ----------------
async def api(session, method, path, body=None):
    try:
        async with session.request(
            method, BASE + path, headers=HEADERS, json=body,
            timeout=aiohttp.ClientTimeout(total=20),
        ) as r:
            try:
                data = await r.json()
            except Exception:
                data = {}
            return r.status, data
    except Exception as e:
        return 0, {"message": str(e)}


# ---------------- Keyboards ----------------
def country_keyboard():
    rows = [[InlineKeyboardButton(c["name"], callback_data=f"c:{i}")]
            for i, c in enumerate(COUNTRIES)]
    return InlineKeyboardMarkup(rows)


def number_keyboard(number):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(f"📱 {number}", copy_text=CopyTextButton(text=number))],
        [
            InlineKeyboardButton("🔄 Change Number", callback_data="chg"),
            InlineKeyboardButton("🌍 Change Country", callback_data="cc"),
        ],
        [
            InlineKeyboardButton("🔍 OTP Check", callback_data="chk"),
            InlineKeyboardButton("💬 Otp Group", url=OTP_GROUP_URL),
        ],
    ])



# ---------------- Safe helpers ----------------
async def safe_answer(q, text=None, show_alert=False):
    """Query purono hoye gele bot crash korbe na."""
    try:
        await q.answer(text, show_alert=show_alert)
    except Exception:
        if text and q.message:
            try:
                await q.message.reply_text(text)
            except Exception:
                pass


async def on_error(update, context: ContextTypes.DEFAULT_TYPE):
    print("ERROR:", repr(context.error))


# ---------------- Handlers ----------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = ReplyKeyboardMarkup([[KeyboardButton(GET_NUMBER_TEXT)]], resize_keyboard=True)
    await update.message.reply_text(
        "👋 Welcome!\n'📱 GET NUMBER' chapun.\n📊 Stats dekhte /stats likhun.",
        reply_markup=kb,
    )


async def get_number_btn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🌍 Country select korun:", reply_markup=country_keyboard())


async def change_country(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await safe_answer(q)
    await q.edit_message_text("🌍 Country select korun:", reply_markup=country_keyboard())


async def country_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await safe_answer(q)
    idx = int(q.data.split(":")[1])
    context.user_data["idx"] = idx
    await assign_number(q, context, idx)


async def change_number(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    idx = context.user_data.get("idx")
    if idx is None:
        await safe_answer(q, "Age country select korun", show_alert=True)
        return
    await safe_answer(q, "Notun number anchi...")
    await assign_number(q, context, idx)


async def assign_number(q, context, idx):
    c = COUNTRIES[idx]

    # purono OTP watcher bondho
    old = context.user_data.pop("task", None)
    if old and not old.done():
        old.cancel()

    async with aiohttp.ClientSession() as session:
        status, data = await api(session, "POST", "/getnum/number", {"range": c["range"]})

    if status != 200 or data.get("meta", {}).get("status") != "success":
        msg = data.get("message") or f"HTTP {status}"
        await q.edit_message_text(
            f"❌ Number pawa jayni: {html.escape(str(msg))}",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("🔄 Try Again", callback_data="chg"),
                InlineKeyboardButton("🌍 Change Country", callback_data="cc"),
            ]]),
        )
        return

    d = data["data"]
    request_id, number = d["request_id"], d["number"]
    context.user_data["active"] = {"request_id": request_id, "number": number}
    bump("numbers", q.from_user.id)

    text = (
        f"{html.escape(c['name'])}\n"
        f"<b>Number Assigned:</b>\n"
        f"<blockquote>⏳ Waiting for OTP...</blockquote>\n"
        f"⏱ <i>Number 15 minute porjonto thakbe</i>"
    )
    await q.edit_message_text(text, parse_mode="HTML", reply_markup=number_keyboard(number))

    task = context.application.create_task(
        watch_otp(context.application, q.message.chat_id, request_id,
                  number, q.from_user.id)
    )
    context.user_data["task"] = task


async def otp_check(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    active = context.user_data.get("active")
    if not active:
        await safe_answer(q, "Kono active number nai", show_alert=True)
        return
    async with aiohttp.ClientSession() as session:
        status, data = await api(session, "POST", "/check/status",
                                 {"request_ids": [active["request_id"]]})
    results = data.get("data", {}).get("results", []) if status == 200 else []
    if not results:
        await safe_answer(q, "Check korte problem hoyeche, pore try korun", show_alert=True)
        return
    r = results[0]
    st = r.get("status")
    if r.get("otp_code"):
        await safe_answer(q, f"Latest OTP: {r['otp_code']}\nTotal SMS: {r.get('otp_count', 1)}",
                       show_alert=True)
    elif st == "expired":
        await safe_answer(q, "Number expire hoye geche. Change Number chapun.", show_alert=True)
    else:
        await safe_answer(q, "Ekhono OTP ashe nai, wait korun...", show_alert=True)


async def show_full_sms(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    key = q.data.split(":")[1]
    sms = context.application.bot_data.get("sms", {}).get(key)
    if not sms:
        await safe_answer(q, "SMS ta ar pawa jachhe na", show_alert=True)
        return
    if len(sms) <= 200:
        await safe_answer(q, sms, show_alert=True)
    else:
        await safe_answer(q)
        await q.message.reply_text(f"📄 Full SMS:\n{sms}")


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = str(update.effective_user.id)
    s = load_stats()
    today = datetime.date.today().isoformat()
    empty = {"numbers": 0, "otp": 0, "success": 0, "users": {}}
    t = s.get(today, empty)

    def user_sum(field, only_today=False):
        days = [t] if only_today else s.values()
        return sum(d.get("users", {}).get(uid, {}).get(field, 0) for d in days)

    my_tn, my_to, my_ts = user_sum("numbers", True), user_sum("otp", True), user_sum("success", True)
    my_n, my_o, my_s = user_sum("numbers"), user_sum("otp"), user_sum("success")

    text = (
        "📊 <b>Apnar Stats</b>\n"
        f"📅 Ajke: 📱 {my_tn} number | 🔑 {my_to} OTP | ✅ {pct(my_ts, my_tn)} success\n"
        f"📈 Total: 📱 {my_n} number | 🔑 {my_o} OTP | ✅ {pct(my_s, my_n)} success\n"
    )

    if update.effective_user.id == ADMIN_ID:
        all_n = sum(d.get("numbers", 0) for d in s.values())
        all_o = sum(d.get("otp", 0) for d in s.values())
        all_s = sum(d.get("success", 0) for d in s.values())
        text += (
            "\n👑 <b>Bot Total</b>\n"
            f"📅 Ajke: 📱 {t['numbers']} number | 🔑 {t['otp']} OTP | "
            f"✅ {pct(t.get('success', 0), t['numbers'])} | 👥 {len(t['users'])} user\n"
            f"📈 Total: 📱 {all_n} number | 🔑 {all_o} OTP | ✅ {pct(all_s, all_n)}\n"
        )

    await update.message.reply_text(text, parse_mode="HTML")


# ---------------- OTP watcher ----------------
async def watch_otp(app, chat_id, request_id, number, user_id):
    bot = app.bot
    seen = set()
    waited = 0
    try:
        async with aiohttp.ClientSession() as session:
            while waited < MAX_WAIT:
                await asyncio.sleep(POLL_INTERVAL)
                waited += POLL_INTERVAL

                status, data = await api(session, "POST", "/check/status",
                                         {"request_ids": [request_id]})
                if status == 429:
                    await asyncio.sleep(10)
                    continue
                if status != 200:
                    continue

                results = data.get("data", {}).get("results", [])
                if not results:
                    continue
                r = results[0]
                st = r.get("status")

                if st == "not_found":
                    await bot.send_message(chat_id, "❌ Request paoa jayni.")
                    return

                msgs = r.get("messages") or []
                if not msgs and r.get("otp_code"):
                    msgs = [{"sms_id": f"{r.get('otp_code')}|{r.get('full_sms')}",
                             "otp_code": r.get("otp_code"),
                             "full_sms": r.get("full_sms")}]

                for m in msgs:
                    sid = m.get("sms_id")
                    if sid in seen:
                        continue
                    seen.add(sid)
                    bump("otp", user_id)
                    if len(seen) == 1:          # ei number e prothom OTP
                        bump("success", user_id)
                    await send_otp(app, chat_id, number, m, len(seen))

                if st == "expired":
                    if not seen:
                        await bot.send_message(
                            chat_id, f"⌛ {number} expire hoye geche, OTP ashe nai.")
                    return

        if not seen:
            await bot.send_message(chat_id, f"⌛ {number} er time shesh, OTP ashe nai.")
    except asyncio.CancelledError:
        pass


async def send_otp(app, chat_id, number, m, n=1):
    otp = str(m.get("otp_code") or "").strip()
    full = str(m.get("full_sms") or "")

    store = app.bot_data.setdefault("sms", {})
    counter = app.bot_data.get("sms_n", 0) + 1
    app.bot_data["sms_n"] = counter
    key = str(counter)
    store[key] = full
    if len(store) > 2000:                       # purono gulo muche felo
        store.pop(next(iter(store)))

    rows = []
    if otp and len(otp) <= 256:
        rows.append([InlineKeyboardButton(f"🔑 {otp}", copy_text=CopyTextButton(text=otp))])
    rows.append([InlineKeyboardButton("📄 Full SMS", callback_data=f"sms:{key}")])

    text = (
        f"🔔 <b>OTP Received!</b> <i>(#{n})</i>\n"
        f"📞 <code>{html.escape(number)}</code>\n"
        f"🔑 OTP: <code>{html.escape(otp or 'N/A')}</code>"
    )
    await app.bot.send_message(chat_id, text, parse_mode="HTML",
                               reply_markup=InlineKeyboardMarkup(rows))

    # OTP group e pathano (number mask kora)
    if OTP_GROUP_ID:
        masked = number[:-6] + "XXX" + number[-3:]
        group_text = (
            f"🔔 <b>New OTP</b>\n"
            f"📞 <code>{html.escape(masked)}</code>\n"
            f"🔑 OTP: <code>{html.escape(otp or 'N/A')}</code>"
        )
        try:
            await app.bot.send_message(OTP_GROUP_ID, group_text, parse_mode="HTML")
        except Exception as e:
            print("Group send error:", e)


# ---------------- Main ----------------
def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(MessageHandler(filters.Text([GET_NUMBER_TEXT]), get_number_btn))
    app.add_handler(CallbackQueryHandler(country_selected, pattern=r"^c:\d+$"))
    app.add_handler(CallbackQueryHandler(change_number, pattern=r"^chg$"))
    app.add_handler(CallbackQueryHandler(change_country, pattern=r"^cc$"))
    app.add_handler(CallbackQueryHandler(otp_check, pattern=r"^chk$"))
    app.add_handler(CallbackQueryHandler(show_full_sms, pattern=r"^sms:\d+$"))
    app.add_error_handler(on_error)
    print("Bot running...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()