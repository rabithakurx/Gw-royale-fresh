cat << 'EOF' > ~/gw_royale_fresh/bot.py
import os
import json
import asyncio
import logging
import threading
from flask import Flask
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
    ContextTypes,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ.get("BOT_TOKEN", "90959713998:AAHkvumxERHTjbbQGCLLjxN0vvzUPvQycA")
DATA_FILE = "chat_stats.json"

# Flask dummy server for Render Web Service health check
flask_app = Flask(__name__)

@flask_app.route("/")
def home():
    return "Privacy Hub Royale & Dice Bot is Live!"

def run_flask():
    port = int(os.environ.get("PORT", 10000))
    flask_app.run(host="0.0.0.0", port=port)

def load_stats():
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"chats": {}, "users": {}}

def save_stats(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

stats = load_stats()

# setup_sessions[(chat_id, admin_id)] = {"step": ..., "data": {...}}
setup_sessions = {}
# active_games[chat_id] = tournament & dice state
active_games = {}

def get_user_chat_count(chat_id: int, user_id: int) -> int:
    return stats["chats"].get(str(chat_id), {}).get(str(user_id), 0)

def get_group_total_chats(chat_id: int) -> int:
    group_map = stats["chats"].get(str(chat_id), {})
    return sum(group_map.values())

def parse_number_prize(prize_str: str):
    cleaned = prize_str.replace(",", "").replace("₹", "").replace("$", "").strip()
    try:
        val = float(cleaned)
        if val > 0:
            return val
    except ValueError:
        pass
    return None

def distribute_prizes(prize_str: str, winners_count: int):
    num_prize = parse_number_prize(prize_str)
    if num_prize is not None:
        if winners_count == 1:
            shares = [1.0]
        elif winners_count == 2:
            shares = [0.65, 0.35]
        elif winners_count == 3:
            shares = [0.50, 0.30, 0.20]
        else:
            shares = [1.0 / winners_count] * winners_count

        result = []
        for idx, share in enumerate(shares, 1):
            amt = num_prize * share
            fmt_amt = f"{int(amt):,}" if amt.is_integer() else f"{amt:,.2f}"
            result.append(f"#{idx}: **{fmt_amt}** ({int(round(share * 100))}%)")
        return "\n".join(result), True
    else:
        lines = [f"#{idx}: **{prize_str}**" for idx in range(1, winners_count + 1)]
        return "\n".join(lines), False

async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🌸 **Privacy Hub Royale Bot** 🌸\n\n"
        "• `/rank` — Apna khud ka chat count aur rank dekhein\n"
        "• `/chatrank` — Group leaderboard aur total chats dekhein\n"
        "• `/royale` — Naya Royale & Dice tournament setup karein (Admin)\n"
        "• `/startdice` — Lobby close karke Dice game shuru karein (Admin)\n"
        "• `/cancelroyale` — Chal raha setup/tournament cancel karein (Admin)",
        parse_mode="Markdown",
    )

async def rank_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    if not chat or not user:
        return

    if chat.type == "private":
        await update.message.reply_text("Yeh command group ke andar use karein.")
        return

    cid = str(chat.id)
    uid = str(user.id)
    group_map = stats["chats"].get(cid, {})
    user_count = group_map.get(uid, 0)

    sorted_users = sorted(group_map.items(), key=lambda x: x[1], reverse=True)
    rank_pos = next((i + 1 for i, (k, _) in enumerate(sorted_users) if k == uid), len(sorted_users) + 1)
    total_group_chats = sum(group_map.values())

    await update.message.reply_text(
        f"👤 **Aapka Chat Rank**\n"
        f"• User: {user.mention_markdown()}\n"
        f"• Rank: **#{rank_pos}**\n"
        f"• Aapke Chats: **{user_count:,}**\n"
        f"• Group Total Chats: **{total_group_chats:,}**",
        parse_mode="Markdown",
    )

async def chatrank_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not chat or chat.type == "private":
        await update.message.reply_text("Yeh command group ke andar use karein.")
        return

    cid = str(chat.id)
    group_map = stats["chats"].get(cid, {})
    total_chats = sum(group_map.values())
    sorted_users = sorted(group_map.items(), key=lambda x: x[1], reverse=True)[:10]

    if not sorted_users:
        await update.message.reply_text("Abhi is group mein koi chat data record nahi hua hai.")
        return

    medals = ["🥇", "🥈", "🥉"]
    lines = []
    for idx, (uid, count) in enumerate(sorted_users):
        prefix = medals[idx] if idx < 3 else f"**{idx + 1}.**"
        name = stats["users"].get(uid, f"User {uid}")
        lines.append(f"{prefix} {name} — **{count:,}** chats")

    await update.message.reply_text(
        f"📊 **Group Chat Leaderboard**\n"
        f"💬 Total Group Chats: **{total_chats:,}**\n\n"
        + "\n".join(lines),
        parse_mode="Markdown",
    )

async def royale_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    if not chat or not user or chat.type == "private":
        await update.message.reply_text("Royale tournament sirf group mein start ho sakta hai.")
        return

    member = await chat.get_member(user.id)
    if member.status not in ["administrator", "creator"]:
        await update.message.reply_text("Sirf group admins hi `/royale` start kar sakte hain.")
        return

    if chat.id in active_games:
        await update.message.reply_text("Is group mein pehle se ek tournament/game chal raha hai! Pehle `/cancelroyale` karein.")
        return

    setup_sessions[(chat.id, user.id)] = {"step": "name", "data": {}}
    await update.message.reply_text(
        "🏆 **New Royale Setup — Step 1/5**\n"
        "Tournament ka **naam** kya rakhna hai? (Reply mein naam likhein)",
        parse_mode="Markdown",
    )

async def cancel_royale_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    if not chat or not user:
        return

    member = await chat.get_member(user.id)
    if member.status not in ["administrator", "creator"]:
        return

    key = (chat.id, user.id)
    if key in setup_sessions:
        del setup_sessions[key]

    game = active_games.pop(chat.id, None)
    if game and game.get("timer_task"):
        game["timer_task"].cancel()

    await update.message.reply_text("❌ Royale setup / tournament cancel kar diya gaya hai.")

async def handle_setup_step(update: Update, context: ContextTypes.DEFAULT_TYPE, key):
    session = setup_sessions[key]
    step = session["step"]
    text = (update.message.text or "").strip()

    if not text:
        await update.message.reply_text("Kripya valid value likhein.")
        return

    if step == "name":
        session["data"]["name"] = text
        session["step"] = "min_chats"
        await update.message.reply_text(
            "💬 **Step 2/5 — Required Chats**\n"
            "Join karne ke liye minimum kitne chats zaroori hain? (Number likhein, jaise `0` ya `100`)",
            parse_mode="Markdown",
        )
    elif step == "min_chats":
        if not text.isdigit():
            await update.message.reply_text("Sirf number likhein (jaise `0`, `50`, `500`).", parse_mode="Markdown")
            return
        session["data"]["min_chats"] = int(text)
        session["step"] = "max_players"
        await update.message.reply_text(
            "👥 **Step 3/5 — Max Players**\n"
            "Kitne members maximum join kar sakte hain? (Number likhein, jaise `10` ya `16`)",
            parse_mode="Markdown",
        )
    elif step == "max_players":
        if not text.isdigit() or int(text) < 2:
            await update.message.reply_text("Kam se kam `2` ya usse zyada number likhein.", parse_mode="Markdown")
            return
        session["data"]["max_players"] = int(text)
        session["step"] = "prize"
        await update.message.reply_text(
            "🎁 **Step 4/5 — Prize Pool**\n"
            "Prize kya hoga? (Aap amount jaise `1000` likh sakte hain ya item/text jaise `Telegram Premium`)",
            parse_mode="Markdown",
        )
    elif step == "prize":
        session["data"]["prize"] = text
        session["step"] = "winners"
        await update.message.reply_text(
            "🏅 **Step 5/5 — Winners Count**\n"
            "Kitne winners honge? (Number likhein, jaise `1`, `2`, ya `3`)",
            parse_mode="Markdown",
        )
    elif step == "winners":
        if not text.isdigit() or int(text) < 1:
            await update.message.reply_text("Valid winner count likhein (kam se kam `1`).", parse_mode="Markdown")
            return
        winners_count = int(text)
        max_p = session["data"]["max_players"]
        if winners_count > max_p:
            await update.message.reply_text(f"Winners max players ({max_p}) se zyada nahi ho sakte. Dobara likhein:")
            return

        data = session["data"]
        data["winners_count"] = winners_count
        del setup_sessions[key]

        chat_id = update.effective_chat.id
        prize_breakdown, _ = distribute_prizes(data["prize"], winners_count)

        active_games[chat_id] = {
            "stage": "lobby",
            "name": data["name"],
            "min_chats": data["min_chats"],
            "max_players": max_p,
            "prize": data["prize"],
            "winners_count": winners_count,
            "prize_breakdown": prize_breakdown,
            "players": {},
            "turn_order": [],
            "turn_idx": 0,
            "timer_task": None,
        }

        keyboard = [[InlineKeyboardButton("🎲 Join Royale", callback_data=f"royale_join_{chat_id}")]]
        msg = (
            f"🏆 **{data['name']}** 🏆\n\n"
            f"• Required Chats: **{data['min_chats']:,}**\n"
            f"• Max Players: **{max_p}**\n"
            f"• Prize Pool: **{data['prize']}**\n"
            f"• Winners: **{winners_count}**\n\n"
            f"**Prize Distribution:**\n{prize_breakdown}\n\n"
            f"Joined (**0/{max_p}**): Koi nahi\n\n"
            f"_Admin lobby band karne ke liye `/startdice` likhein._"
        )
        await update.message.reply_text(msg, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

async def royale_join_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = query.from_user
    chat_id = int(query.data.split("_")[-1])

    game = active_games.get(chat_id)
    if not game or game["stage"] != "lobby":
        await query.answer("Lobby band ho chuki hai ya active nahi hai!", show_alert=True)
        return

    uid = str(user.id)
    if uid in game["players"]:
        await query.answer("Aap pehle hi join kar chuke hain!", show_alert=True)
        return

    if len(game["players"]) >= game["max_players"]:
        await query.answer("Slots full ho chuke hain!", show_alert=True)
        return

    user_chats = get_user_chat_count(chat_id, user.id)
    if game["min_chats"] > 0 and user_chats < game["min_chats"]:
        await query.answer(
            f"Join ke liye {game['min_chats']} chats chahiye! Aapke {user_chats} chats hain.",
            show_alert=True,
        )
        return

    game["players"][uid] = {"name": user.first_name, "rolls": [], "total": 0}
    await query.answer("Aap tournament mein join ho gaye!", show_alert=False)

    joined_list = ", ".join(p["name"] for p in game["players"].values())
    joined_count = len(game["players"])
    max_p = game["max_players"]

    keyboard = [[InlineKeyboardButton("🎲 Join Royale", callback_data=f"royale_join_{chat_id}")]]
    msg = (
        f"🏆 **{game['name']}** 🏆\n\n"
        f"• Required Chats: **{game['min_chats']:,}**\n"
        f"• Max Players: **{max_p}**\n"
        f"• Prize Pool: **{game['prize']}**\n"
        f"• Winners: **{game['winners_count']}**\n\n"
        f"**Prize Distribution:**\n{game['prize_breakdown']}\n\n"
        f"Joined (**{joined_count}/{max_p}**): {joined_list}\n\n"
        f"_Admin lobby band karne ke liye `/startdice` likhein._"
    )
    try:
        await query.edit_message_text(text=msg, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")
    except Exception:
        pass

async def start_dice_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    if not chat or not user:
        return

    member = await chat.get_member(user.id)
    if member.status not in ["administrator", "creator"]:
        await update.message.reply_text("Sirf admins `/startdice` chala sakte hain.")
        return

    game = active_games.get(chat.id)
    if not game or game["stage"] != "lobby":
        await update.message.reply_text("Abhi lobby stage mein koi tournament nahi hai.")
        return

    if len(game["players"]) < 1:
        await update.message.reply_text("Kam se kam 1 player join hona chahiye!")
        return

    game["stage"] = "dice"
    game["turn_order"] = list(game["players"].keys())
    game["turn_idx"] = 0

    await prompt_current_turn(context, chat.id)

async def prompt_current_turn(context: ContextTypes.DEFAULT_TYPE, chat_id: int):
    game = active_games.get(chat_id)
    if not game or game["stage"] != "dice":
        return

    if game["turn_idx"] >= len(game["turn_order"]):
        await finish_dice_game(context, chat_id)
        return

    curr_uid = game["turn_order"][game["turn_idx"]]
    curr_player = game["players"][curr_uid]

    keyboard = [[InlineKeyboardButton("🎲 Roll Dice", callback_data=f"roll_dice_{chat_id}_{curr_uid}")]]
    await context.bot.send_message(
        chat_id=chat_id,
        text=(
            f"🎯 **Turn:** [{curr_player['name']}](tg://user?id={curr_uid})\n"
            f"Button dabayein **ya** chat mein seedha 🎲 emoji bhejein!\n"
            f"⏳ Aapke paas **30 seconds** hain (warna bot auto throw karega)."
        ),
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="Markdown",
    )

    if game.get("timer_task"):
        game["timer_task"].cancel()
    game["timer_task"] = asyncio.create_task(auto_throw_after_timeout(context, chat_id, curr_uid))

async def auto_throw_after_timeout(context: ContextTypes.DEFAULT_TYPE, chat_id: int, expected_uid: str):
    try:
        await asyncio.sleep(30)
        game = active_games.get(chat_id)
        if not game or game["stage"] != "dice":
            return
        if game["turn_idx"] >= len(game["turn_order"]):
            return
        curr_uid = game["turn_order"][game["turn_idx"]]
        if curr_uid != expected_uid:
            return

        await context.bot.send_message(
            chat_id=chat_id,
            text=f"⏰ 30 seconds poore! Bot ab [{game['players'][curr_uid]['name']}](tg://user?id={curr_uid}) ki jagah dice throw kar raha hai...",
            parse_mode="Markdown",
        )
        await execute_dice_throw(context, chat_id, curr_uid, is_auto=True)
    except asyncio.CancelledError:
        pass

async def roll_dice_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    parts = query.data.split("_")
    chat_id = int(parts[2])
    target_uid = parts[3]

    if str(query.from_user.id) != target_uid:
        await query.answer("Abhi aapki turn nahi hai!", show_alert=True)
        return

    game = active_games.get(chat_id)
    if not game or game["stage"] != "dice":
        await query.answer("Game active nahi hai!", show_alert=True)
        return

    curr_uid = game["turn_order"][game["turn_idx"]]
    if curr_uid != target_uid:
        await query.answer("Abhi aapki turn nahi hai!", show_alert=True)
        return

    await query.answer()
    try:
        await query.edit_message_reply_markup(reply_markup=None)
    except Exception:
        pass

    await execute_dice_throw(context, chat_id, target_uid, is_auto=False)

async def execute_dice_throw(context: ContextTypes.DEFAULT_TYPE, chat_id: int, uid: str, is_auto: bool, sent_dice_value: int = None):
    game = active_games.get(chat_id)
    if not game or game["stage"] != "dice":
        return

    if game.get("timer_task"):
        game["timer_task"].cancel()
        game["timer_task"] = None

    if sent_dice_value is not None:
        val = sent_dice_value
    else:
        dice_msg = await context.bot.send_dice(chat_id=chat_id, emoji="🎲")
        val = dice_msg.dice.value
        await asyncio.sleep(2.5)

    player = game["players"][uid]
    player["rolls"].append(val)
    player["total"] += val

    tag = " (Auto)" if is_auto else ""
    await context.bot.send_message(
        chat_id=chat_id,
        text=f"🎲 **{player['name']}**{tag} ne **{val}** roll kiya! (Total Score: **{player['total']}**)",
        parse_mode="Markdown",
    )

    game["turn_idx"] += 1
    await prompt_current_turn(context, chat_id)

async def finish_dice_game(context: ContextTypes.DEFAULT_TYPE, chat_id: int):
    game = active_games.pop(chat_id, None)
    if not game:
        return

    ranked = sorted(
        game["players"].items(),
        key=lambda item: item[1]["total"],
        reverse=True,
    )

    winners_count = min(game["winners_count"], len(ranked))
    num_prize = parse_number_prize(game["prize"])

    if num_prize is not None:
        if winners_count == 1:
            shares = [1.0]
        elif winners_count == 2:
            shares = [0.65, 0.35]
        elif winners_count == 3:
            shares = [0.50, 0.30, 0.20]
        else:
            shares = [1.0 / winners_count] * winners_count
    else:
        shares = [None] * winners_count

    winner_lines = []
    for i in range(winners_count):
        uid, pdata = ranked[i]
        prize_note = ""
        if num_prize is not None and shares[i] is not None:
            amt = num_prize * shares[i]
            fmt_amt = f"{int(amt):,}" if amt.is_integer() else f"{amt:,.2f}"
            prize_note = f" — Prize: **{fmt_amt}** ({int(round(shares[i]*100))}%)"
        else:
            prize_note = f" — Prize: **{game['prize']}**"
        winner_lines.append(
            f"{i + 1}. [{pdata['name']}](tg://user?id={uid}) — Score: **{pdata['total']}**{prize_note}"
        )

    all_scores = "\n".join(
        f"• {pdata['name']}: **{pdata['total']}**" for _, pdata in ranked
    )

    final_msg = (
        f"🏁 **{game['name']} — Final Results** 🏁\n\n"
        f"🏆 **Winners:**\n" + "\n".join(winner_lines) + "\n\n"
        f"📋 **All Players Score:**\n{all_scores}"
    )
    await context.bot.send_message(chat_id=chat_id, text=final_msg, parse_mode="Markdown")

async def handle_dice_emoji(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    if not msg or not msg.dice or msg.dice.emoji != "🎲":
        return

    chat_id = msg.chat.id
    uid = str(msg.from_user.id)
    game = active_games.get(chat_id)

    if game and game["stage"] == "dice" and game["turn_idx"] < len(game["turn_order"]):
        curr_uid = game["turn_order"][game["turn_idx"]]
        if curr_uid == uid:
            await execute_dice_throw(context, chat_id, uid, is_auto=False, sent_dice_value=msg.dice.value)

async def track_message_and_setup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    chat = update.effective_chat
    user = update.effective_user
    if not msg or not chat or not user:
        return

    # Count group messages
    if chat.type in ["group", "supergroup"] and not user.is_bot:
        cid = str(chat.id)
        uid = str(user.id)
        stats["chats"].setdefault(cid, {})
        stats["chats"][cid][uid] = stats["chats"][cid].get(uid, 0) + 1
        stats["users"][uid] = user.first_name
        save_stats(stats)

    # Check if admin is in /royale setup flow
    key = (chat.id, user.id)
    if key in setup_sessions:
        await handle_setup_step(update, context, key)

async def run_bot():
    threading.Thread(target=run_flask, daemon=True).start()

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("rank", rank_cmd))
    app.add_handler(CommandHandler("chatrank", chatrank_cmd))
    app.add_handler(CommandHandler("royale", royale_cmd))
    app.add_handler(CommandHandler("startdice", start_dice_cmd))
    app.add_handler(CommandHandler("cancelroyale", cancel_royale_cmd))

    app.add_handler(CallbackQueryHandler(royale_join_cb, pattern=r"^royale_join_"))
    app.add_handler(CallbackQueryHandler(roll_dice_cb, pattern=r"^roll_dice_"))

    app.add_handler(MessageHandler(filters.Dice.ALL, handle_dice_emoji))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, track_message_and_setup))

    logger.info("Fresh Royale & Dice Bot started...")
    await app.initialize()
    await app.start()
    await app.updater.start_polling(drop_pending_updates=True)

    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        await app.updater.stop()
        await app.stop()
        await app.shutdown()

if __name__ == "__main__":
    asyncio.run(run_bot())
EOF
