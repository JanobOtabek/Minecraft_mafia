"""
Mafia in Minecraft — Telegram Bot
python-telegram-bot v20+
"""

import asyncio
import logging
from datetime import datetime

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup, BotCommand
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    ContextTypes, MessageHandler, filters
)
from telegram.error import BadRequest, Forbidden

import database as db
from config import (
    BOT_TOKEN, JOIN_TIME, NIGHT_TIME, VOTE_TIME,
    LAST_WORDS_TIME, MIN_PLAYERS, ROLES, TEAM_EVIL, TEAM_GOOD
)
from game.logic  import assign_roles, check_win, player_name, get_role_label, build_player_list
from game.night  import reset_night, get_night, set_night, resolve_night
from game.voting import reset_votes, cast_vote, get_votes, tally_votes

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
log = logging.getLogger(__name__)

# Faol o'yinlar uchun vazifalar (asyncio.Task)
game_tasks: dict[int, asyncio.Task] = {}

# ─── YORDAMCHI FUNKSIYALAR ────────────────────────────────────────────────────

async def safe_send(bot, chat_id: int, text: str, **kwargs):
    try:
        return await bot.send_message(chat_id=chat_id, text=text, **kwargs)
    except (BadRequest, Forbidden) as e:
        log.warning(f"safe_send error [{chat_id}]: {e}")
        return None

async def safe_edit(message, text: str, **kwargs):
    try:
        return await message.edit_text(text, **kwargs)
    except BadRequest:
        pass

async def delete_msg(bot, chat_id: int, message_id: int):
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
    except BadRequest:
        pass

def build_join_keyboard(chat_id: int):
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("➕ Qo'shilish", url=f"https://t.me/{{bot_username}}?start=join_{chat_id}")
    ]])

def player_keyboard(players: list[dict], action: str, chat_id: int) -> InlineKeyboardMarkup:
    """Tirik oyinchilar ro'yxatidan inline tugma yasaydi."""
    buttons = []
    for p in players:
        name = player_name(p)
        buttons.append([InlineKeyboardButton(name, callback_data=f"{action}:{chat_id}:{p['user_id']}")])
    return InlineKeyboardMarkup(buttons)

async def announce(bot, chat_id: int, text: str, **kwargs):
    return await safe_send(bot, chat_id, text, **kwargs)

async def dm(bot, user_id: int, text: str, **kwargs):
    try:
        return await bot.send_message(chat_id=user_id, text=text, **kwargs)
    except Forbidden:
        log.warning(f"DM yubora olmadim: {user_id} — bot bloklangan yoki chat yo'q")
        return None

# ─── /start ───────────────────────────────────────────────────────────────────

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    args = ctx.args
    if args and args[0].startswith("join_"):
        # Foydalanuvchi "Qo'shilish" tugmasi orqali keldi
        try:
            chat_id = int(args[0].split("_")[1])
        except (IndexError, ValueError):
            await update.message.reply_text("Noto'g'ri havola.")
            return
        await _join_game(update, ctx, chat_id)
        return

    if update.effective_chat.type == "private":
        await update.message.reply_text(
            "🎮 Salom! Men <b>Mafia in Minecraft</b> botiman!\n\n"
            "Guruhga qo'shing va <b>/newgame</b> buyrug'ini yuboring.",
            parse_mode="HTML"
        )

# ─── /newgame ─────────────────────────────────────────────────────────────────

async def cmd_newgame(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user

    if chat.type not in ("group", "supergroup"):
        await update.message.reply_text("Bu buyruq faqat guruhda ishlaydi!")
        return

    existing = db.get_game(chat.id)
    if existing and existing["status"] != "finished":
        await update.message.reply_text("Allaqachon faol o'yin bor! /stopgame bilan toxtatib yangi boshlang.")
        return

    # Bot admin ekanligini tekshir
    bot_member = await ctx.bot.get_chat_member(chat.id, ctx.bot.id)
    if bot_member.status not in ("administrator", "creator"):
        await update.message.reply_text(
            "⚠️ Iltimos, botni guruh admini qiling!\n"
            "O'yin davomida xabarlarni o'chirish uchun bu zarur."
        )
        return

    db.create_game(chat.id, user.id)

    # Botning username'ini olish
    bot_info = await ctx.bot.get_me()
    bot_username = bot_info.username

    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            "➕ O'yinga qo'shilish",
            url=f"https://t.me/{bot_username}?start=join_{chat.id}"
        )
    ]])

    msg = await update.message.reply_text(
        f"🎮 <b>Mafia in Minecraft</b> o'yini boshlandi!\n\n"
        f"Qo'shilish uchun pastdagi tugmani bosing va botga /start yuboring.\n"
        f"⏱ {JOIN_TIME} soniya vaqt bor.\n\n"
        f"<b>O'yinchilar:</b>\n_(hali hech kim yo'q)_",
        parse_mode="HTML",
        reply_markup=keyboard
    )

    # join_msg_id ni database ga saqlaymiz
    db.update_game(chat.id, join_msg_id=msg.message_id)

    # Join countdown boshlanadi
    task = asyncio.create_task(_join_countdown(ctx.bot, chat.id))
    game_tasks[chat.id] = task

async def _join_game(update: Update, ctx: ContextTypes.DEFAULT_TYPE, chat_id: int):
    """Foydalanuvchi o'yinga qo'shilishga harakat qiladi (private chatdan)."""
    user  = update.effective_user
    game  = db.get_game(chat_id)

    if not game or game["status"] != "waiting":
        await update.message.reply_text("Bu o'yin endi qo'shilishga ochiq emas.")
        return

    added = db.add_player(chat_id, user.id, user.username, user.first_name)
    if not added:
        await update.message.reply_text("Siz allaqachon bu o'yindasiz!")
        return

    try:
        chat = await ctx.bot.get_chat(chat_id)
        chat_title = chat.title or "guruh"
    except Exception:
        chat_title = "guruh"

    await update.message.reply_text(
        f"✅ O'yinga muvaffaqiyatli qo'shildingiz!\n🎮 Guruh: <b>{chat_title}</b>",
        parse_mode="HTML"
    )

    # Guruh xabarini yangilash
    await _update_join_msg(ctx.bot, chat_id)

async def _update_join_msg(bot, chat_id: int):
    players = db.get_players(chat_id)
    names   = "\n".join(f"• {player_name(p)}" for p in players) or "_(hali hech kim yo'q)_"

    bot_info     = await bot.get_me()
    bot_username = bot_info.username

    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            "➕ O'yinga qo'shilish",
            url=f"https://t.me/{bot_username}?start=join_{chat_id}"
        )
    ]])

    # msg_id ni database dan olamiz
    game   = db.get_game(chat_id)
    msg_id = game.get("join_msg_id") if game else None

    if msg_id:
        try:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=msg_id,
                text=(
                    f"🎮 <b>Mafia in Minecraft</b>\n\n"
                    f"<b>O'yinchilar ({len(players)}):</b>\n{names}"
                ),
                parse_mode="HTML",
                reply_markup=keyboard
            )
        except BadRequest:
            pass

async def _join_countdown(bot, chat_id: int):
    await asyncio.sleep(JOIN_TIME)
    try:
        game = db.get_game(chat_id)
        if not game or game["status"] != "waiting":
            log.info(f"[{chat_id}] Countdown tugadi lekin o'yin status: {game}")
            return

        players = db.get_players(chat_id)
        log.info(f"[{chat_id}] Countdown tugadi. Oyinchilar: {len(players)}")

        if len(players) < MIN_PLAYERS:
            await safe_send(
                bot, chat_id,
                f"❌ O'yinchi yetarli emas! Kamida {MIN_PLAYERS} kishi kerak.\nO'yin bekor qilindi."
            )
            db.delete_game(chat_id)
            return

        db.update_game(chat_id, status="playing")
        await _start_game(bot, chat_id)
    except Exception as e:
        log.error(f"[{chat_id}] _join_countdown xatosi: {e}", exc_info=True)
        await safe_send(bot, chat_id, f"❌ Xato yuz berdi: {e}")

# ─── O'YIN BOSHLANISHI ────────────────────────────────────────────────────────

async def _start_game(bot, chat_id: int):
    try:
        assign_roles(chat_id)
        players = db.get_players(chat_id)
        log.info(f"[{chat_id}] O'yin boshlandi! {len(players)} oyinchi, rollar: {[p['role'] for p in players]}")

        await announce(bot, chat_id,
            "⚒️ <b>Rollar tarqatildi!</b>\n"
            "Hamma o'z rolini shaxsiy xabarnomada ko'radi.\n\n"
            "O'yin boshlanmoqda...",
            parse_mode="HTML"
        )

        for p in players:
            role = p["role"]
            label = get_role_label(role)
            msg = _role_intro_message(p, players, role, label)
            await dm(bot, p["user_id"], msg, parse_mode="HTML")

        await asyncio.sleep(5)

        db.update_game(chat_id, phase="night", day_number=1)
        task = asyncio.create_task(_night_phase(bot, chat_id))
        game_tasks[chat_id] = task
    except Exception as e:
        log.error(f"[{chat_id}] _start_game xatosi: {e}", exc_info=True)
        await safe_send(bot, chat_id, f"❌ O'yin boshlashda xato: {e}")

def _role_intro_message(player: dict, all_players: list[dict], role: str, label: str) -> str:
    name = player_name(player)
    base = f"🎮 O'yin boshlandi!\n\n👤 Siz: <b>{label}</b>\n\n"

    if role == "herobrine":
        e3 = next((p for p in all_players if p["role"] == "entity303"), None)
        partner = f"\n👾 Sherigingiz: <b>{player_name(e3)}</b> (Entity303)\nUni o'ldirmang!" if e3 else ""
        base += f"🔥 Siz Herobrinasiz! Kechasi bir kishini o'ldira olasiz.{partner}"

    elif role == "entity303":
        hb = next((p for p in all_players if p["role"] == "herobrine"), None)
        partner = f"\n🔥 Sherigingiz: <b>{player_name(hb)}</b> (Herobrine)\nUni o'ldirmang!" if hb else ""
        base += f"👾 Siz Entity303siz! Herobrinening yordamchisisiz.{partner}"

    elif role == "notch":
        steve = next((p for p in all_players if p["role"] == "steve"), None)
        partner = f"\n🛡️ Yordamchingiz: <b>{player_name(steve)}</b> (Steve)\nUni o'ldirmang!" if steve else ""
        base += f"⚒️ Siz Notchsiz! Kechasi bitta odamni tekshirib yoki o'ldirib olasiz.{partner}"

    elif role == "steve":
        notch = next((p for p in all_players if p["role"] == "notch"), None)
        partner = f"\n⚒️ Sherigingiz: <b>{player_name(notch)}</b> (Notch)\nUni o'ldirmang!" if notch else ""
        base += f"🛡️ Siz Stevesiz! Notchning yordamchisisiz.{partner}"

    elif role == "alex":
        base += "💊 Siz Alexsiz! Kechasi bir kishini davolaysiz. Agar to'g'ri tanlasangiz, Herobrine qurbonini qutqarasiz."

    elif role == "jenny":
        base += "💕 Siz Jennysiz! Kechasi bitta odamnikiga borasiz. Agar u yerga qotil ham kelsa — ikkovingiz o'lasizlar!"

    elif role == "villager":
        base += "🌾 Siz oddiy Villager (qishloq aholisi)sizlar. Kunduz Herobrineini toping va ovoz bering!"

    return base

# ─── TUN FAZASI ───────────────────────────────────────────────────────────────

async def _night_phase(bot, chat_id: int):
    game = db.get_game(chat_id)
    if not game:
        return

    day_num = game["day_number"]
    reset_night(chat_id)

    await announce(bot, chat_id,
        f"🌙 <b>TUN {day_num} TUSHDI</b>\n\n"
        "Herobrine ovga chiqdi... Notch hujumga otlandi...\n"
        "Qishloq uxlamoqda. 😴",
        parse_mode="HTML"
    )

    players_alive = db.get_players(chat_id, alive_only=True)

    # Herobrine
    hb = db.get_player_by_role(chat_id, "herobrine")
    if hb:
        targets = [p for p in players_alive if p["user_id"] != hb["user_id"]]
        kb = player_keyboard(targets, "hb_kill", chat_id)
        await dm(bot, hb["user_id"],
            "🌙 Kecha tushdi.\n🔥 <b>Herobrine</b>, kim o'ldirasan?",
            parse_mode="HTML", reply_markup=kb
        )

    # Entity303
    e3 = db.get_player_by_role(chat_id, "entity303")
    hb_player = hb
    if e3:
        if hb_player:
            ns = get_night(chat_id)
            # Steve kabi: Herobrine qaroriga rozi bo'lishi kerak
            await dm(bot, e3["user_id"],
                "🌙 Kecha tushdi.\n"
                "👾 <b>Entity303</b>, Herobrine nishon tanlashi bilan siz ham tasdiqlaysiz.\n"
                "Hozircha kuting...",
                parse_mode="HTML"
            )
        else:
            # Herobrine o'lgan, Entity303 o'zi harakat qiladi
            targets = [p for p in players_alive if p["user_id"] != e3["user_id"]]
            kb = player_keyboard(targets, "e3_kill", chat_id)
            await dm(bot, e3["user_id"],
                "🌙 Kecha tushdi.\n"
                "👾 <b>Entity303</b>, Herobrine yo'q. Kim o'ldirasan?",
                parse_mode="HTML", reply_markup=kb
            )

    # Notch
    notch = db.get_player_by_role(chat_id, "notch")
    if notch:
        targets = [p for p in players_alive if p["user_id"] != notch["user_id"]]
        kb = player_keyboard(targets, "notch_target", chat_id)
        await dm(bot, notch["user_id"],
            "🌙 Kecha tushdi.\n"
            "⚒️ <b>Notch</b>, kim haqida harakat qilasan?\n"
            "(Tanlangandan so'ng: <i>tekshirish</i> yoki <i>o'ldirish</i>)",
            parse_mode="HTML", reply_markup=kb
        )

    # Alex
    alex = db.get_player_by_role(chat_id, "alex")
    if alex:
        targets = players_alive  # o'zini ham davolashi mumkin
        kb = player_keyboard(targets, "alex_heal", chat_id)
        await dm(bot, alex["user_id"],
            "🌙 Kecha tushdi.\n"
            "💊 <b>Alex</b>, kim davolaysan?\n"
            "(O'zingni ham tanlasang bo'ladi)",
            parse_mode="HTML", reply_markup=kb
        )

    # Jenny
    jenny = db.get_player_by_role(chat_id, "jenny")
    if jenny:
        targets = [p for p in players_alive if p["user_id"] != jenny["user_id"]]
        kb = player_keyboard(targets, "jenny_visit", chat_id)
        await dm(bot, jenny["user_id"],
            "🌙 Kecha tushdi.\n"
            "💕 <b>Jenny</b>, kimnikiga borasan?\n"
            "⚠️ Ehtiyot bo'l — qotil ham kelishi mumkin!",
            parse_mode="HTML", reply_markup=kb
        )

    # Tun vaqtini kutish
    await asyncio.sleep(NIGHT_TIME)

    await _resolve_night(bot, chat_id)

async def _resolve_night(bot, chat_id: int):
    game = db.get_game(chat_id)
    if not game or game["status"] != "playing":
        return

    players_alive = db.get_players(chat_id, alive_only=True)
    result = resolve_night(chat_id, players_alive)

    await announce(bot, chat_id,
        "🌅 <b>TUN TUGADI</b>\n\nQishloq uyg'onmoqda...",
        parse_mode="HTML"
    )
    await asyncio.sleep(2)

    died_info = []

    for uid in result["killed"]:
        p = db.get_player(chat_id, uid)
        if not p:
            continue
        # Oxirgi so'z so'rash
        await dm(bot, uid,
            "💀 Siz bu kecha o'ldirilmoqdasiz!\n"
            f"⏱ {LAST_WORDS_TIME} soniya ichida oxirgi so'zingizni yuboring...\n"
            "(/exit buyrug'i ham ishlaydi)"
        )
        died_info.append(p)

    # Oxirgi so'z vaqti
    if died_info:
        await asyncio.sleep(LAST_WORDS_TIME)

    # O'ldirilganlarni o'ldirish va guruhga e'lon qilish
    for p in died_info:
        last = p.get("last_words")
        pname = player_name(p)
        db.kill_player(chat_id, p["user_id"])

        if last:
            await announce(bot, chat_id,
                f"😱 Kechasi qurbon bo'lgan <b>{pname}</b>ning kimdir qichqirig'ini eshitdi:\n"
                f"«{last}»",
                parse_mode="HTML"
            )
        else:
            await announce(bot, chat_id,
                f"💀 <b>{pname}</b> bu kecha halok bo'ldi!",
                parse_mode="HTML"
            )

        await asyncio.sleep(1)

    # Alex qutqarganlari
    for uid in result["saved"]:
        p = db.get_player(chat_id, uid)
        if p:
            await announce(bot, chat_id,
                f"💊 <b>{player_name(p)}</b> hujumdan omon qoldi — Alex davolab qo'ydi!",
                parse_mode="HTML"
            )

    # Jenny holati
    if result["jenny_died"]:
        jenny = db.get_player_by_role(chat_id, "jenny")
        if jenny:
            db.kill_player(chat_id, jenny["user_id"])
            await announce(bot, chat_id,
                f"💕 <b>Jenny</b> tashrif buyurgan uyga qotil kelgan edi — Jenny ham halok bo'ldi!",
                parse_mode="HTML"
            )

    # Agar hech kim o'lmasa
    if not died_info and not result["jenny_died"]:
        await announce(bot, chat_id,
            "🌅 Bugun kecha hech kim halok bo'lmadi! Qishloq tinch.",
            parse_mode="HTML"
        )

    # G'alaba tekshirish
    winner = check_win(chat_id)
    if winner:
        await _end_game(bot, chat_id, winner)
        return

    # Kunduz fazasiga o'tish
    db.update_game(chat_id, phase="day")
    await asyncio.sleep(3)
    task = asyncio.create_task(_day_phase(bot, chat_id))
    game_tasks[chat_id] = task

# ─── KUNDUZ FAZASI (MUHOKAMA + OVOZ) ─────────────────────────────────────────

async def _day_phase(bot, chat_id: int):
    game = db.get_game(chat_id)
    if not game:
        return

    day_num = game["day_number"]
    reset_votes(chat_id)

    players_alive = db.get_players(chat_id, alive_only=True)
    names = "\n".join(f"• {player_name(p)}" for p in players_alive)

    await announce(bot, chat_id,
        f"☀️ <b>KUNDUZ {day_num}</b>\n\n"
        "Muhokama vaqti! Kim Herobrine ekanini aniqlang.\n\n"
        f"<b>Tirik oyinchilar:</b>\n{names}\n\n"
        f"⏱ {VOTE_TIME} soniyadan so'ng ovoz berish boshlanadi.",
        parse_mode="HTML"
    )

    # Muhokama vaqtini kutish
    await asyncio.sleep(VOTE_TIME)

    # Ovoz berish
    await _voting_phase(bot, chat_id)

async def _voting_phase(bot, chat_id: int):
    game = db.get_game(chat_id)
    if not game or game["status"] != "playing":
        return

    players_alive = db.get_players(chat_id, alive_only=True)
    db.update_game(chat_id, phase="voting")

    # Har bir tirik o'yinchiga ovoz berish tugmasi yuborish
    for p in players_alive:
        targets = [x for x in players_alive if x["user_id"] != p["user_id"]]
        kb = player_keyboard(targets, "vote", chat_id)
        await dm(bot, p["user_id"],
            f"🗳️ <b>Ovoz berish vaqti!</b>\n"
            f"Kim Herobrine deb o'ylaysiz?\n"
            f"⏱ {VOTE_TIME} soniya",
            parse_mode="HTML", reply_markup=kb
        )

    await announce(bot, chat_id,
        f"🗳️ <b>OVOZ BERISH BOSHLANDI!</b>\n"
        f"Botning shaxsiy chatiga o'ting va ovoz bering.\n"
        f"⏱ {VOTE_TIME} soniya",
        parse_mode="HTML"
    )

    await asyncio.sleep(VOTE_TIME)

    await _resolve_voting(bot, chat_id)

async def _resolve_voting(bot, chat_id: int):
    game = db.get_game(chat_id)
    if not game or game["status"] != "playing":
        return

    target_id, ok = tally_votes(chat_id)
    v = get_votes(chat_id)

    # Ovozlarni guruhga ko'rsatish
    players_alive = db.get_players(chat_id, alive_only=True)
    pid_map = {p["user_id"]: p for p in players_alive}

    vote_lines = []
    for voter_id, tgt_id in v.items():
        voter = pid_map.get(voter_id)
        tgt   = pid_map.get(tgt_id)
        if voter and tgt:
            vote_lines.append(f"• <b>{player_name(voter)}</b> → {player_name(tgt)}")

    votes_text = "\n".join(vote_lines) if vote_lines else "Hech kim ovoz bermadi."

    await announce(bot, chat_id,
        f"📊 <b>Ovoz natijalari:</b>\n{votes_text}",
        parse_mode="HTML"
    )
    await asyncio.sleep(2)

    if not target_id:
        await announce(bot, chat_id,
            "⚡️ Ovoz berish <b>janjalga aylandi</b>! Hech kim osilmadi.\n🌙 Tun boshlanmoqda...",
            parse_mode="HTML"
        )
    else:
        hanged = db.get_player(chat_id, target_id)
        if hanged:
            hname = player_name(hanged)
            hrole = get_role_label(hanged["role"])
            db.kill_player(chat_id, target_id)
            await announce(bot, chat_id,
                f"⚖️ <b>{hname}</b> osildi!\n"
                f"👁 Uning roli: <b>{hrole}</b>",
                parse_mode="HTML"
            )

            # G'alaba tekshirish
            winner = check_win(chat_id)
            if winner:
                await _end_game(bot, chat_id, winner)
                return

    # Keyingi tunga o'tish
    current = db.get_game(chat_id)
    next_day = (current["day_number"] or 1) + 1
    db.update_game(chat_id, phase="night", day_number=next_day)
    await asyncio.sleep(3)
    task = asyncio.create_task(_night_phase(bot, chat_id))
    game_tasks[chat_id] = task

# ─── O'YIN TUGASHI ────────────────────────────────────────────────────────────

async def _end_game(bot, chat_id: int, winner: str):
    game = db.get_game(chat_id)
    if not game:
        return

    started_at = game.get("started_at", "")
    all_players = db.get_players(chat_id)

    # Vaqtni hisoblash
    try:
        start_dt  = datetime.strptime(started_at, "%Y-%m-%d %H:%M:%S")
        elapsed   = datetime.utcnow() - start_dt
        minutes   = int(elapsed.total_seconds() // 60)
        seconds   = int(elapsed.total_seconds() % 60)
        time_str  = f"{minutes} daqiqa {seconds} soniya"
    except Exception:
        time_str = "noma'lum"

    if winner == "good":
        title = "🏆 TINCH AHOLI YUTDI!"
        emoji = "🌟"
    else:
        title = "💀 QOTILLAR YUTDI!"
        emoji = "🔥"

    lines = [f"{emoji} <b>{title}</b>\n"]
    lines.append("<b>Barcha o'yinchilar va rollari:</b>")
    for p in all_players:
        status = "✅" if p["is_alive"] else "💀"
        lines.append(f"{status} {player_name(p)} — <b>{get_role_label(p['role'])}</b>")

    lines.append(f"\n⏱ O'yin davom etdi: <b>{time_str}</b>")

    await announce(bot, chat_id, "\n".join(lines), parse_mode="HTML")
    db.delete_game(chat_id)
    game_tasks.pop(chat_id, None)

# ─── CALLBACK HANDLER ─────────────────────────────────────────────────────────

async def callback_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data  = query.data
    user  = query.from_user

    parts = data.split(":")
    if len(parts) < 3:
        return

    action, chat_id_str, target_str = parts[0], parts[1], parts[2]
    try:
        chat_id   = int(chat_id_str)
        target_id = int(target_str)
    except ValueError:
        return

    game = db.get_game(chat_id)
    if not game or game["status"] != "playing":
        await query.edit_message_text("O'yin tugagan yoki topilmadi.")
        return

    actor = db.get_player(chat_id, user.id)
    if not actor or not actor["is_alive"]:
        await query.edit_message_text("Siz bu o'yinda emas yoki o'lgansiz.")
        return

    target = db.get_player(chat_id, target_id)
    if not target:
        await query.edit_message_text("Nishon topilmadi.")
        return

    tname = player_name(target)
    night = get_night(chat_id)

    # ── Herobrine o'ldirish ──
    if action == "hb_kill" and actor["role"] == "herobrine":
        set_night(chat_id, herobrine_kill=target_id)

        # Entity303 ga xabar berish
        e3 = db.get_player_by_role(chat_id, "entity303")
        if e3:
            players_alive = db.get_players(chat_id, alive_only=True)
            targets_e3 = [p for p in players_alive
                          if p["user_id"] not in (actor["user_id"], e3["user_id"])]
            kb = player_keyboard(targets_e3, "e3_agree", chat_id) if targets_e3 else None
            msg = (
                f"⚒️ Herobrine <b>{tname}</b>ni o'ldirmoqchi.\n"
                f"Siz rozi bo'lasizmi?"
            )
            # Entity303 tasdiqlash tugmasi
            agree_kb = InlineKeyboardMarkup([
                [InlineKeyboardButton(f"✅ Roziman ({tname})", callback_data=f"e3_agree:{chat_id}:{target_id}")],
                [InlineKeyboardButton("❌ Boshqani tanlang", callback_data=f"e3_refuse:{chat_id}:{target_id}")]
            ])
            await ctx.bot.send_message(e3["user_id"], msg, parse_mode="HTML", reply_markup=agree_kb)

        await query.edit_message_text(f"✅ Nishon tanlandi: <b>{tname}</b>", parse_mode="HTML")

    # ── Entity303 rozi ──
    elif action == "e3_agree" and actor["role"] == "entity303":
        set_night(chat_id, entity_kill=target_id)
        await query.edit_message_text(f"✅ Rozisiz. <b>{tname}</b> nishon.", parse_mode="HTML")

    # ── Entity303 rad etdi — o'zi tanlaydi ──
    elif action == "e3_refuse" and actor["role"] == "entity303":
        players_alive = db.get_players(chat_id, alive_only=True)
        hb = db.get_player_by_role(chat_id, "herobrine")
        excl = {actor["user_id"]}
        if hb:
            excl.add(hb["user_id"])
        targets = [p for p in players_alive if p["user_id"] not in excl]
        kb = player_keyboard(targets, "e3_kill", chat_id)
        await query.edit_message_text(
            "❌ Rad etdingiz. Endi o'zingiz tanlang:",
            parse_mode="HTML", reply_markup=kb
        )

    elif action == "e3_kill" and actor["role"] == "entity303":
        set_night(chat_id, entity_kill=target_id)
        await query.edit_message_text(f"✅ Nishon: <b>{tname}</b>", parse_mode="HTML")

    # ── Notch nishon tanlaydi ──
    elif action == "notch_target" and actor["role"] in ("notch", "steve"):
        # Steve Notch o'lganda harakat qiladi
        is_notch = actor["role"] == "notch"
        notch_player = db.get_player_by_role(chat_id, "notch")
        steve_player = db.get_player_by_role(chat_id, "steve")

        if not is_notch and notch_player and notch_player["is_alive"]:
            await query.edit_message_text("Notch tirik — siz hali harakat qila olmaysiz.")
            return

        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(f"🔍 Tekshirish", callback_data=f"notch_check:{chat_id}:{target_id}")],
            [InlineKeyboardButton(f"⚔️ O'ldirish",  callback_data=f"notch_kill:{chat_id}:{target_id}")]
        ])
        await query.edit_message_text(
            f"<b>{tname}</b> haqida nima qilasiz?",
            parse_mode="HTML", reply_markup=kb
        )

        # Agar Steve bor va Notch tirik bo'lsa, Steve ga xabar ber
        if is_notch and steve_player and steve_player["is_alive"]:
            agree_kb = InlineKeyboardMarkup([
                [InlineKeyboardButton(f"✅ Roziman", callback_data=f"steve_agree:{chat_id}:{target_id}")],
                [InlineKeyboardButton(f"❌ Inkor etaman", callback_data=f"steve_refuse:{chat_id}:{target_id}")]
            ])
            await ctx.bot.send_message(
                steve_player["user_id"],
                f"⚒️ Notch <b>{tname}</b>ni nishon qilmoqchi.\nSiz rozimisiz?",
                parse_mode="HTML", reply_markup=agree_kb
            )

    elif action == "notch_check":
        set_night(chat_id, notch_action={"type": "check", "target": target_id})
        await query.edit_message_text(f"🔍 Tekshirish: <b>{tname}</b>", parse_mode="HTML")

    elif action == "notch_kill":
        set_night(chat_id, notch_action={"type": "kill", "target": target_id})
        await query.edit_message_text(f"⚔️ O'ldirish: <b>{tname}</b>", parse_mode="HTML")

    # ── Steve ──
    elif action == "steve_agree" and actor["role"] == "steve":
        # Notch qaroriga rozi
        await query.edit_message_text(f"✅ Rozisiz. Notch nishonini qo'llaysiz.")

    elif action == "steve_refuse" and actor["role"] == "steve":
        # Steve boshqa nishon taklif qiladi
        players_alive = db.get_players(chat_id, alive_only=True)
        notch = db.get_player_by_role(chat_id, "notch")
        excl = {actor["user_id"]}
        if notch:
            excl.add(notch["user_id"])
        targets = [p for p in players_alive if p["user_id"] not in excl]
        kb = player_keyboard(targets, "steve_suggest", chat_id)
        await query.edit_message_text(
            "❌ Inkor etdingiz. Boshqa nishon tanlang:",
            parse_mode="HTML", reply_markup=kb
        )

    elif action == "steve_suggest" and actor["role"] == "steve":
        # Steve Notchga yangi nishon taklif qiladi (bu yerda Notch qarorini bekor qilib, Steve taklifi bilan almashtiriladi)
        set_night(chat_id, notch_action={"type": "kill", "target": target_id})
        notch = db.get_player_by_role(chat_id, "notch")
        if notch:
            await ctx.bot.send_message(
                notch["user_id"],
                f"🛡️ Steve yangi nishon taklif qildi: <b>{tname}</b>",
                parse_mode="HTML"
            )
        await query.edit_message_text(f"✅ Taklif yuborildi: <b>{tname}</b>", parse_mode="HTML")

    # ── Alex davolash ──
    elif action == "alex_heal" and actor["role"] == "alex":
        set_night(chat_id, alex_heal=target_id)
        await query.edit_message_text(f"💊 Davolaysiz: <b>{tname}</b>", parse_mode="HTML")

    # ── Jenny tashrif ──
    elif action == "jenny_visit" and actor["role"] == "jenny":
        set_night(chat_id, jenny_visit=target_id)
        await query.edit_message_text(f"💕 Borasiz: <b>{tname}</b>ning uyiga", parse_mode="HTML")

    # ── Ovoz berish ──
    elif action == "vote":
        if game["phase"] != "voting":
            await query.answer("Ovoz berish vaqti emas!", show_alert=True)
            return
        cast_vote(chat_id, user.id, target_id)
        try:
            chat = await ctx.bot.get_chat(chat_id)
        except Exception:
            chat = None
        voter_name = user.first_name or user.username or "Kimdir"
        await ctx.bot.send_message(
            chat_id,
            f"🗳️ <b>{voter_name}</b> ovoz berdi → <b>{tname}</b>",
            parse_mode="HTML"
        )
        await query.edit_message_text(f"✅ Ovoz berildi: <b>{tname}</b>", parse_mode="HTML")

# ─── /stopgame ────────────────────────────────────────────────────────────────

async def cmd_stopgame(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user

    if chat.type not in ("group", "supergroup"):
        return

    game = db.get_game(chat.id)
    if not game:
        await update.message.reply_text("Faol o'yin yo'q.")
        return

    # Admin yoki o'yin boshlovchisi tekshiruvi
    member = await ctx.bot.get_chat_member(chat.id, user.id)
    is_admin = member.status in ("administrator", "creator")
    is_host  = game["host_id"] == user.id

    if not (is_admin or is_host):
        await update.message.reply_text("Bu buyruq faqat adminlar yoki o'yin boshlovchisi uchun.")
        return

    task = game_tasks.pop(chat.id, None)
    if task:
        task.cancel()

    db.delete_game(chat.id)
    await update.message.reply_text("🛑 O'yin to'xtatildi.")

# ─── /exit ────────────────────────────────────────────────────────────────────

async def cmd_exit(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user

    if chat.type != "private":
        await update.message.reply_text("Bu buyruq faqat shaxsiy chatda ishlaydi.")
        return

    # Qaysi o'yinda ekanini topamiz
    conn = __import__("sqlite3").connect("mafia.db")
    conn.row_factory = __import__("sqlite3").Row
    rows = conn.execute(
        "SELECT chat_id FROM players WHERE user_id=? AND is_alive=1", (user.id,)
    ).fetchall()
    conn.close()

    if not rows:
        await update.message.reply_text("Siz hozir hech qaysi o'yinda emassiz.")
        return

    for row in rows:
        chat_id = row["chat_id"]
        game = db.get_game(chat_id)
        if not game or game["status"] != "playing":
            continue

        db.kill_player(chat_id, user.id)
        uname = f"@{user.username}" if user.username else user.first_name

        await ctx.bot.send_message(
            chat_id,
            f"😵 <b>{uname}</b> Minecraft dunyosining vahshiyliklariga chiday olmay, o'zini osib qo'ydi.",
            parse_mode="HTML"
        )
        await update.message.reply_text("Siz o'yindan chiqdingiz.")

        # G'alaba tekshirish
        winner = check_win(chat_id)
        if winner:
            await _end_game(ctx.bot, chat_id, winner)

# ─── XABARLARNI O'CHIRISH ────────────────────────────────────────────────────

async def delete_group_messages(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """O'yin davomida guruhga yozilgan xabarlarni o'chiradi."""
    chat = update.effective_chat
    user = update.effective_user
    msg  = update.message

    if not msg or chat.type not in ("group", "supergroup"):
        return

    game = db.get_game(chat.id)
    if not game or game["status"] != "playing":
        return

    # Bot xabarlarini va buyruqlarni o'chirmaydi
    if user and user.is_bot:
        return
    if msg.text and msg.text.startswith("/"):
        return

    try:
        await msg.delete()
    except BadRequest:
        pass

# ─── OXIRGI SO'Z ─────────────────────────────────────────────────────────────

async def capture_last_words(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Shaxsiy chatda o'lishi kutilayotgan o'yinchining oxirgi so'zini oladi."""
    chat = update.effective_chat
    user = update.effective_user
    msg  = update.message

    if chat.type != "private" or not msg or not msg.text:
        return

    # O'yin bor-yo'qligini tekshir
    conn = __import__("sqlite3").connect("mafia.db")
    conn.row_factory = __import__("sqlite3").Row
    rows = conn.execute(
        "SELECT chat_id FROM players WHERE user_id=? AND is_alive=1", (user.id,)
    ).fetchall()
    conn.close()

    for row in rows:
        p = db.get_player(row["chat_id"], user.id)
        if p and p["is_alive"]:
            # Oxirgi so'zni saqlash (faqat birinchi xabar)
            if not p.get("last_words"):
                db.update_player(row["chat_id"], user.id, last_words=msg.text[:300])
                await msg.reply_text("💬 Oxirgi so'zingiz qabul qilindi.")

# ─── MAIN ─────────────────────────────────────────────────────────────────────

def main():
    db.init_db()

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start",    cmd_start))
    app.add_handler(CommandHandler("newgame",  cmd_newgame))
    app.add_handler(CommandHandler("stopgame", cmd_stopgame))
    app.add_handler(CommandHandler("exit",     cmd_exit))

    app.add_handler(CallbackQueryHandler(callback_handler))

    # Guruhda yozilgan xabarlarni o'chirish
    app.add_handler(MessageHandler(
        filters.ChatType.GROUPS & ~filters.COMMAND,
        delete_group_messages
    ))

    # Shaxsiy chatda oxirgi so'z yozish
    app.add_handler(MessageHandler(
        filters.ChatType.PRIVATE & ~filters.COMMAND,
        capture_last_words
    ))

    log.info("Bot ishga tushdi!")
    app.run_polling()

if __name__ == "__main__":
    main()
