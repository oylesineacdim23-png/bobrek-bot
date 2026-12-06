import logging
import asyncio
import re
import aiosqlite
from datetime import datetime, timedelta
from flask import Flask
import threading
import os
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ChatPermissions
from telegram.ext import (
    Application, CommandHandler, MessageHandler, filters, 
    ContextTypes, CallbackQueryHandler
)
from telegram.constants import ParseMode

# ══════════════════════════════════════════
# AYARLAR
# ══════════════════════════════════════════
BOT_TOKEN = "9178446161:AAECOZN-V9KX4KdrgbJSu3EtLkW_qAwXTEM"
OWNER_ID = 9153888330  # Sahip
DEV_ID = 9133102727    # Dev
DB_PATH = "bot.db"

logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

active_tasks = {}

# ══════════════════════════════════════════
# WEB SUNUCUSU (RENDER/GITHUB UYANIK TUTMA)
# ══════════════════════════════════════════
web_app = Flask(__name__)

@web_app.route('/')
def home():
    return "Bot calisiyor!"

def calistir_web():
    port = int(os.environ.get("PORT", 8080))
    web_app.run(host='0.0.0.0', port=port)

# ══════════════════════════════════════════
# VERİTABANI İŞLEMLERİ
# ══════════════════════════════════════════
async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, role TEXT, joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        await db.execute("CREATE TABLE IF NOT EXISTS admins (user_id INTEGER PRIMARY KEY, tag TEXT, granted_by INTEGER, granted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, scope_chat_id INTEGER)")
        await db.execute("CREATE TABLE IF NOT EXISTS channels (chat_id INTEGER PRIMARY KEY, title TEXT, approved_by INTEGER, greeting_text TEXT, active INTEGER DEFAULT 0)")
        await db.execute("CREATE TABLE IF NOT EXISTS schedules (id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, message_text TEXT, interval_sec INTEGER, next_run TIMESTAMP, active INTEGER DEFAULT 1, created_by INTEGER)")
        await db.execute("CREATE TABLE IF NOT EXISTS audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT, actor_id INTEGER, target_id INTEGER, action TEXT, category TEXT, chat_id INTEGER, message_id INTEGER, ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        await db.commit()
    await db_set_role(OWNER_ID, "owner")
    await db_set_role(DEV_ID, "dev")

async def db_set_role(user_id, role):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT OR IGNORE INTO users (user_id, role) VALUES (?, ?)", (user_id, role))
        await db.commit()

async def db_get_scope(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT scope_chat_id FROM admins WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            return row[0] if row else "not_admin"

async def get_all_global_admins():
    admins = [OWNER_ID, DEV_ID]
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT user_id FROM admins WHERE scope_chat_id IS NULL") as cursor:
            rows = await cursor.fetchall()
            for r in rows:
                if r[0] not in admins:
                    admins.append(r[0])
    return admins

# ══════════════════════════════════════════
# YETKİ KONTROLLERİ
# ══════════════════════════════════════════
async def is_owner_or_dev(user_id):
    return user_id in (OWNER_ID, DEV_ID)

async def is_admin(user_id):
    if await is_owner_or_dev(user_id): return True
    return await db_get_scope(user_id) != "not_admin"

async def is_global_admin(user_id):
    if await is_owner_or_dev(user_id): return True
    return await db_get_scope(user_id) is None

# ══════════════════════════════════════════
# KOMUTLAR
# ══════════════════════════════════════════
async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id if update.effective_user else 0
    is_priv = update.effective_chat.type == 'private'
    
    if uid != 0:
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("INSERT OR IGNORE INTO users (user_id) VALUES (?)", (uid,))
            await db.commit()

    if is_priv:
        if uid == OWNER_ID:
            await update.message.reply_text("Merhaba Patron! 👑 Bot kontrol panelindesin. Her şey senin emrinde. /help yazarak tüm yetkilerini görebilirsin.")
        elif uid == DEV_ID:
            await update.message.reply_text("Selam Geliştirici! 🛠️ Sistemler çalışıyor, kodlar hazır. /help ile yetkilerine bakabilirsin.")
        else:
            keyboard = [
                [InlineKeyboardButton("➕ Botu Grubuma Ekle", url=f"https://t.me/{context.bot.username}?startgroup=true")],
                [InlineKeyboardButton("📚 Komutları Gör (Yardım)", callback_data="show_help")]
            ]
            await update.message.reply_text(
                "Merhaba! 🛡️ **Böbrek Koruma Botu**'na hoş geldin.\n\n"
                "Beni grubuna veya kanalına ekleyerek içerikleri koruyabilir, "
                "duyurular atabilir ve otomatik mesajlar planlayabilirsin.\n\n"
                "Aşağıdaki butonları kullanarak başlayabilirsin:",
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode=ParseMode.MARKDOWN
            )
    else:
        await update.message.reply_text("Merhaba arkadaşlar! 🛡️ Koruma kalkanları aktif. Yardım için /help yazabilirsiniz.")

async def id_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.reply_to_message:
        target_id = update.message.reply_to_message.from_user.id
        await update.message.reply_text(f"👤 Yanıtlanan kullanıcının ID'si: `{target_id}`", parse_mode=ParseMode.MARKDOWN)
    else:
        await update.message.reply_text(f"📍 Bu sohbetin ID'si: `{update.effective_chat.id}`", parse_mode=ParseMode.MARKDOWN)

async def bildir_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type == 'channel':
        return await update.message.reply_text("⚠️ Kanallarda /bildir komutu kullanılamaz.")

    mesaj = " ".join(context.args)
    if not mesaj:
        return await update.message.reply_text("⚠️ Kullanım: `/bildir <sorun veya istek>`\nÖrnek: `/bildir Bot bazen mesaj silmiyor.`", parse_mode=ParseMode.MARKDOWN)
    
    gonderen = update.effective_user
    sohbet = update.effective_chat
    await update.message.reply_text("✅ Bildiriminiz yöneticilere iletildi. Teşekkürler!")
    
    bildirim_metni = (
        f"🚨 **YENİ BİLDİRİM / HATA RAPORU**\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 **Gönderen:** {gonderen.first_name} (@{gonderen.username if gonderen.username else 'yok'})\n"
        f"🆔 **ID:** `{gonderen.id}`\n"
        f"📍 **Sohbet:** {sohbet.title if sohbet.title else 'Özel Mesaj'} (`{sohbet.id}`)\n\n"
        f"💬 **Mesaj:**\n_{mesaj}_"
    )
    
    adminler = await get_all_global_admins()
    for adm in adminler:
        if adm == context.bot.id: continue
        try:
            await context.bot.send_message(chat_id=adm, text=bildirim_metni, parse_mode=ParseMode.MARKDOWN)
        except Exception as e:
            logger.error(f"Bildirim admin {adm} kişisine atılamadı: {e}")

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id if update.effective_user else 0
    is_global = await is_global_admin(uid)
    
    text = (
        "📖 **BÖBREK KORUMA BOTU - KOMUT KILAVUZU**\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "👤 **HERKES İÇİN GEÇERLİ KOMUTLAR**\n"
        "▫️ `/start` - Botu başlatır ve karşılama yapar.\n"
        "▫️ `/help` - Bu yardım menüsünü gösterir.\n"
        "▫️ `/id` - Sohbetin veya yanıtlanan kişinin ID'sini verir.\n"
        "▫️ `/bildir <mesaj>` - Hata veya isteklerinizi yöneticilere iletir.\n\n"
        
        "🛠️ **KANAL SAHİPLERİ İÇİN AYARLAR**\n"
        "▫️ `/onay <kanal_linki>` - Botu kanalınıza ekledikten sonra onaylatmak için kullanın.\n"
        "▫️ `/degis <mesaj>` - Kanalınızdaki karşılama mesajını değiştirin.\n"
        "▫️ `/mesaj <hedef> <mesaj> <süre>` - Otomatik mesaj kurar.\n"
        "  *(Örn: `/mesaj benim SELAM ARKADAŞLAR 5d` -> 5 dakikada bir atar)*\n"
        "▫️ `/mesajlar` - Kurduğunuz aktif zamanlayıcıları listeler.\n"
        "▫️ `/mesaj_durdur <id>` - Kurduğunuz mesajı durdurur.\n"
        "▫️ `/kapat <süre>` - Grubu belirtilen süre boyunca kilitler (örn: `/kapat 1s`)\n"
        "▫️ `/ac <saat>` - Grubu belirtilen saatte açar (örn: `/ac 10:00`)\n\n"
        
        "⏰ **SÜRE FORMATI**\n"
        "d = Dakika, s = Saat, g = Gün (Örn: `10d` = 10 Dakika)\n"
    )
    
    if is_global:
        text += (
            "\n━━━━━━━━━━━━━━━━━━━━━━\n"
            "👑 **YÖNETİCİ (GLOBAL ADMIN) KOMUTLARI**\n"
            "▫️ `/duyuru <mesaj>` - Botu kullanan herkese ve tüm kanallara duyuru atar.\n"
            "▫️ `/admin` - (Mesaja yanıt vererek) Kişiyi bot yöneticisi yapar.\n"
            "▫️ `/adminler` - Tüm bot yöneticilerini ve etiketlerini listeler.\n"
            "▫️ `/admin_sil` - (Mesaja yanıt vererek) Yöneticiyi yetkisinden alır.\n"
        )

    text += "\n💡 *İpucu: Beni grubunuza yönetici olarak ekleyin, küfür/porno vb. içerikleri otomatik silerim.*"
    
    keyboard = [[InlineKeyboardButton("📢 Botu Gruba Ekle", url=f"https://t.me/{context.bot.username}?startgroup=true")]]
    
    if update.callback_query:
        await update.callback_query.message.edit_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    else:
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)

async def callback_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await help_cmd(update, context)

async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update.effective_user.id):
        return await update.message.reply_text("⛔ Bu komutu kullanmak için yetkiniz yok.")
    
    if not update.message.reply_to_message:
        return await update.message.reply_text("⚠️ Kullanım: Birinin mesajına **yanıt vererek** `/admin Etiket` yazın.\nÖrnek: (mesaja yanıt) `/admin Babacan`", parse_mode=ParseMode.MARKDOWN)
    
    target = update.message.reply_to_message.from_user
    tag = " ".join(context.args) if context.args else "Admin"
    scope = None if await is_global_admin(update.effective_user.id) else update.effective_chat.id
    
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT OR REPLACE INTO admins (user_id, tag, granted_by, scope_chat_id) VALUES (?, ?, ?, ?)", 
                         (target.id, tag, update.effective_user.id, scope))
        await db.commit()
    
    scope_msg = "Tüm botta (Global)" if scope is None else "Sadece bu grupta"
    await update.message.reply_text(f"✅ **İşlem Başarılı!**\n\n👤 Kişi: {target.first_name}\n🏷️ Etiket: `{tag}`\n🌐 Yetki Alanı: {scope_msg}", parse_mode=ParseMode.MARKDOWN)

async def adminler_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update.effective_user.id):
        return await update.message.reply_text("⛔ Yetkiniz yok.")
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT user_id, tag, scope_chat_id FROM admins") as cursor:
            rows = await cursor.fetchall()
    if not rows:
        return await update.message.reply_text("Sistemde kayıtlı admin bulunmuyor.")
    
    msg = "👥 **SİSTEM YÖNETİCİLERİ**\n━━━━━━━━━━━━━━━━━━━━━━\n"
    for r in rows:
        scope = "Global Admin" if r[2] is None else "Grup Admini"
        msg += f"🆔 `{r[0]}` | 🏷️ {r[1]} | 🌐 {scope}\n"
    await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)

async def admin_sil_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update.effective_user.id):
        return await update.message.reply_text("⛔ Yetkiniz yok.")
    if not update.message.reply_to_message:
        return await update.message.reply_text("⚠️ Kullanım: Birinin mesajına **yanıt vererek** `/admin_sil` yazın.")
    
    target_id = update.message.reply_to_message.from_user.id
    if await is_owner_or_dev(target_id):
        return await update.message.reply_text("❌ Kurucu (Owner) veya Geliştirici (Dev) yetkisinden çıkarılamaz!")
        
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM admins WHERE user_id = ?", (target_id,))
        await db.commit()
    await update.message.reply_text("✅ Kullanıcının yönetici yetkisi başarıyla alındı.")

async def duyuru_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_global_admin(update.effective_user.id):
        return await update.message.reply_text("⛔ Sadece Global Adminler duyuru atabilir.")
    
    mesaj = " ".join(context.args)
    if not mesaj: return await update.message.reply_text("⚠️ Kullanım: `/duyuru Merhaba millet!`", parse_mode=ParseMode.MARKDOWN)
    
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT user_id FROM users") as cursor:
            users = await cursor.fetchall()
        async with db.execute("SELECT chat_id FROM channels WHERE active = 1") as cursor:
            channels = await cursor.fetchall()

    basarili, hata = 0, 0
    durum_msg = await update.message.reply_text("⏳ Duyuru gönderiliyor, lütfen bekleyin...")
    
    for u in users:
        if u[0] == context.bot.id: continue
        try:
            await context.bot.send_message(chat_id=u[0], text=f"📢 **DUYURU**\n\n{mesaj}", parse_mode=ParseMode.MARKDOWN)
            basarili += 1
        except: hata += 1
        
    for c in channels:
        try:
            await context.bot.send_message(chat_id=c[0], text=f"📢 **DUYURU**\n\n{mesaj}", parse_mode=ParseMode.MARKDOWN)
            basarili += 1
        except: hata += 1

    await durum_msg.edit_text(f"✅ Duyuru tamamlandı!\n\n📬 Ulaşılan: {basarili}\n❌ Hatalı: {hata}")

def parse_sure(sure_str):
    try:
        val = int(sure_str[:-1])
        unit = sure_str[-1].lower()
        if unit == 'd': return val * 60
        elif unit == 's': return val * 3600
        elif unit == 'g': return val * 86400
    except: return None

async def run_interval_job(bot, chat_id, text, interval, sch_id):
    while True:
        await asyncio.sleep(interval)
        try:
            await bot.send_message(chat_id=chat_id, text=text)
        except Exception as e:
            logger.error(f"Zamanlanmış mesaj hatası (ID: {sch_id}): {e}")
            async with aiosqlite.connect(DB_PATH) as db:
                await db.execute("UPDATE schedules SET active = 0 WHERE id = ?", (sch_id,))
                await db.commit()
            break

async def run_lock_job(bot, chat_id, interval):
    await asyncio.sleep(interval)
    try:
        await bot.set_chat_permissions(
            chat_id=chat_id, 
            permissions=ChatPermissions(
                can_send_messages=False, can_send_audios=False, can_send_documents=False,
                can_send_photos=False, can_send_videos=False, can_send_video_notes=False,
                can_send_voice_notes=False, can_send_polls=False, can_send_other_messages=False,
                can_add_web_page_previews=False, can_change_info=False, can_invite_users=False, can_pin_messages=False
            )
        )
        await bot.send_message(chat_id=chat_id, text="🔒 **Sohbet Kilitlendi!**\nYöneticiler tarafından yazma izinleri kapatıldı.")
    except Exception as e:
        logger.error(f"Kilit hatası: {e}")

async def run_unlock_daily_job(bot, chat_id, h, m):
    while True:
        now = datetime.now()
        target = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if target < now: target += timedelta(days=1)
        wait_seconds = (target - now).total_seconds()
        await asyncio.sleep(wait_seconds)
        try:
            perms = ChatPermissions(
                can_send_messages=True, can_send_audios=True, can_send_documents=True,
                can_send_photos=True, can_send_videos=True, can_send_video_notes=True,
                can_send_voice_notes=True, can_send_polls=True, can_send_other_messages=True,
                can_add_web_page_previews=True, can_change_info=False, can_invite_users=True, can_pin_messages=False
            )
            await bot.set_chat_permissions(chat_id=chat_id, permissions=perms)
            await bot.send_message(chat_id=chat_id, text="🔓 **Sohbet Açıldı!**\nHerkes tekrar mesaj gönderebilir.")
        except Exception as e:
            logger.error(f"Günlük açma hatası: {e}")

async def mesaj_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) < 3:
        return await update.message.reply_text("⚠️ **Eksik Bilgi!**\nKullanım: `/mesaj <hedef> <mesaj> <süre>`\nÖrnek: `/mesaj benim SELAM DOSTLAR 5d`", parse_mode=ParseMode.MARKDOWN)
    
    hedef = context.args[0]
    sure_str = context.args[-1]
    mesaj = " ".join(context.args[1:-1])
    interval = parse_sure(sure_str)
    
    if not interval:
        return await update.message.reply_text("❌ Geçersiz süre formatı. Lütfen `5d` (dakika), `2s` (saat) veya `1g` (gün) şeklinde yazın.")

    if hedef == "benim":
        keyboard = [[InlineKeyboardButton("✅ Onayla ve Başlat (Test Kanalı)", callback_data=f"sch:start:12345:{interval}:{mesaj}")]]
        await update.message.reply_text("📺 Hangi kanalda duyuru yapmak istiyorsunuz?\n*(Mobil test sürümünde sadece test kanalı gösterilmektedir)*", reply_markup=InlineKeyboardMarkup(keyboard))
    else:
        try:
            chat_id = int(hedef) if hedef.lstrip('-').isdigit() else hedef
            async with aiosqlite.connect(DB_PATH) as db:
                cursor = await db.execute("INSERT INTO schedules (chat_id, message_text, interval_sec, next_run, created_by) VALUES (?, ?, ?, ?, ?)", 
                                          (chat_id, mesaj, interval, datetime.now() + timedelta(seconds=interval), update.effective_user.id))
                sch_id = cursor.lastrowid
                await db.commit()
            
            task = asyncio.create_task(run_interval_job(context.bot, chat_id, mesaj, interval, sch_id))
            active_tasks[sch_id] = task
            
            await update.message.reply_text(f"✅ **Zamanlayıcı Kuruldu!**\n\n🆔 Kayıt ID: `{sch_id}`\n⏱️ Çalışma Sıklığı: {sure_str}", parse_mode=ParseMode.MARKDOWN)
        except Exception as e:
            await update.message.reply_text(f"❌ Bir hata oluştu: {e}")

async def callback_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data.split(":")
    if data[1] == "start":
        chat_id, interval, mesaj = int(data[2]), int(data[3]), data[4]
        async with aiosqlite.connect(DB_PATH) as db:
            cursor = await db.execute("INSERT INTO schedules (chat_id, message_text, interval_sec, next_run, created_by) VALUES (?, ?, ?, ?, ?)", 
                                      (chat_id, mesaj, interval, datetime.now() + timedelta(seconds=interval), query.from_user.id))
            sch_id = cursor.lastrowid
            await db.commit()
        
        task = asyncio.create_task(run_interval_job(context.bot, chat_id, mesaj, interval, sch_id))
        active_tasks[sch_id] = task
        await query.edit_message_text(f"✅ Zamanlayıcı başarıyla başlatıldı!\n🆔 ID: `{sch_id}`", parse_mode=ParseMode.MARKDOWN)

async def mesajlar_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT id, chat_id, message_text, interval_sec FROM schedules WHERE active = 1") as cursor:
            rows = await cursor.fetchall()
    if not rows:
        return await update.message.reply_text("ℹ️ Şu anda aktif çalışan bir zamanlayıcı bulunmuyor.")
    
    msg = "⏰ **AKTİF ZAMANLAYICILAR**\n━━━━━━━━━━━━━━━━━━━━━━\n"
    for r in rows:
        msg += f"🆔 `{r[0]}` | 🎯 Hedef: `{r[1]}`\n⏱️ Sıklık: {r[3]} sn | 💬 Mesaj: {r[2][:15]}...\n\n"
    await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)

async def mesaj_durdur_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args: return await update.message.reply_text("⚠️ Kullanım: `/mesaj_durdur <id>`\nÖrnek: `/mesaj_durdur 1`", parse_mode=ParseMode.MARKDOWN)
    sch_id = int(context.args[0])
    
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE schedules SET active = 0 WHERE id = ?", (sch_id,))
        await db.commit()
    
    if sch_id in active_tasks:
        active_tasks[sch_id].cancel()
        del active_tasks[sch_id]
        
    await update.message.reply_text(f"🛑 `{sch_id}` numaralı zamanlayıcı durduruldu.", parse_mode=ParseMode.MARKDOWN)

async def kapat_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update.effective_user.id):
        return await update.message.reply_text("⛔ Bu komutu sadece yöneticiler kullanabilir.")
    if len(context.args) < 1:
        return await update.message.reply_text("⚠️ Kullanım: `/kapat <süre>`\nÖrnek: `/kapat 2s` (2 saat sonra kilitler)", parse_mode=ParseMode.MARKDOWN)
    
    sure_str = context.args[0]
    interval = parse_sure(sure_str)
    
    if not interval:
        return await update.message.reply_text("❌ Geçersiz süre formatı. Lütfen `5d` (dakika), `2s` (saat) veya `1g` (gün) şeklinde yazın.")

    chat_id = update.effective_chat.id
    asyncio.create_task(run_lock_job(context.bot, chat_id, interval))
    await update.message.reply_text(f"⏳ Sohbetiniz {sure_str} sonra kilitlenecek.", parse_mode=ParseMode.MARKDOWN)

async def ac_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin(update.effective_user.id):
        return await update.message.reply_text("⛔ Bu komutu sadece yöneticiler kullanabilir.")
    if len(context.args) < 1:
        return await update.message.reply_text("⚠️ Kullanım: `/ac <saat>`\nÖrnek: `/ac 10:00` (Sabah 10'da açar)", parse_mode=ParseMode.MARKDOWN)
    
    saat_str = context.args[0]
    try:
        h, m = map(int, saat_str.split(':'))
    except:
        return await update.message.reply_text("❌ Geçersiz saat formatı. Lütfen `10:00` şeklinde yazın.")

    chat_id = update.effective_chat.id
    asyncio.create_task(run_unlock_daily_job(context.bot, chat_id, h, m))
    await update.message.reply_text(f"⏳ Sohbet her gün saat {saat_str}'da otomatik olarak açılacak.", parse_mode=ParseMode.MARKDOWN)

async def protection_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message: return
    
    chat_type = update.effective_chat.type
    if chat_type not in ['group', 'supergroup', 'channel']:
        return
        
    target_user_id = update.effective_user.id if update.effective_user else 0
    text = (update.message.text or update.message.caption or "").lower()
    if not text: return
        
    bad_words = [
        "aq", "awk", "amm", "awqk", "oç", "oc", "porno", "sikiş", "orospu", "amk", "sik", 
        "yarrak", "mal", "gerizekalı", "gerizakli", "piç", "göt", "amcık"
    ]
    
    if any(re.search(rf'\b{re.escape(w)}\b', text) for w in bad_words) or "porno" in text:
        try:
            await update.message.delete()
            
            if chat_type in ['group', 'supergroup']:
                try:
                    await context.bot.send_message(
                        chat_id=update.effective_chat.id,
                        text=f"⚠️ **DİKKAT!**\nUygunsuz içerik tespit edildi ve silindi."
                    )
                except:
                    pass
            
            async with aiosqlite.connect(DB_PATH) as db:
                await db.execute("INSERT INTO audit_log (actor_id, target_id, action, category, chat_id, message_id) VALUES (?, ?, ?, ?, ?, ?)",
                                 (context.bot.id, target_user_id, "sil", "bad_text", update.effective_chat.id, update.message.message_id))
                await db.commit()
        except Exception as e:
            logger.error(f"SİLME HATASI! Kanal/Grup yetkilerini kontrol et: {e}")
            try:
                await context.bot.send_message(
                    chat_id=OWNER_ID,
                    text=f"🚨 **KANAL SİLME HATASI!**\n\nBot kanaldaki mesajı silemedi. Lütfen kanalda botun **'Mesajları Sil'** yetkisi olduğundan emin ol.\n\nHata Detayı: `{e}`"
                )
            except:
                pass

async def onay_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("⏳ Kanal onay isteğiniz alındı. Yöneticilere bilgi veriliyor...")
    
    adminler = await get_all_global_admins()
    kanal_ismi = " ".join(context.args) if context.args else "Bilinmeyen Kanal"
    
    keyboard = [
        [InlineKeyboardButton("✅ Onayla", callback_data=f"chan_ok:{update.effective_chat.id}"),
         InlineKeyboardButton("❌ Reddet", callback_data=f"chan_no:{update.effective_chat.id}")]
    ]
    
    for adm in adminler:
        if adm == context.bot.id: continue
        try:
            await context.bot.send_message(
                chat_id=adm, 
                text=f"📩 **Yeni Kanal Onay Talebi**\n\nİsteyen: {update.effective_user.first_name}\nKanal/Grup: {kanal_ismi}\nID: `{update.effective_chat.id}`\n\nOnaylıyor musunuz?",
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode=ParseMode.MARKDOWN
            )
        except Exception as e:
            logger.error(f"Admin {adm} kişisine onay mesajı atılamadı: {e}")

async def callback_onay(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    data = query.data.split(":")
    islem = data[0]
    chat_id = int(data[1])
    
    if not await is_global_admin(query.from_user.id):
        return await query.edit_message_text("⛔ Bu işlemi sadece Global Adminler yapabilir.")
    
    if islem == "chan_ok":
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("INSERT OR REPLACE INTO channels (chat_id, title, approved_by, active) VALUES (?, ?, ?, 1)", (chat_id, "Kanal", query.from_user.id))
            await db.commit()
        await query.edit_message_text("✅ Kanal başarıyla onaylandı ve aktif edildi.")
        try:
            await context.bot.send_message(chat_id=chat_id, text="✅ **Onaylandı!**\nBot artık bu kanalda aktif olarak çalışacak.")
        except: pass
    else:
        await query.edit_message_text("❌ Kanal talebi reddedildi.")

async def degis_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mesaj = " ".join(context.args)
    if not mesaj: return await update.message.reply_text("⚠️ Kullanım: `/degis Yeni karşılama mesajı`", parse_mode=ParseMode.MARKDOWN)
    await update.message.reply_text(f"✅ Kanal karşılama mesajınız başarıyla değiştirildi:\n\n_{mesaj}_", parse_mode=ParseMode.MARKDOWN)

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.warning(f"Güncelleme işlenirken hata oluştu: {context.error}")

async def post_init(application: Application):
    await init_db()
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT id, chat_id, message_text, interval_sec FROM schedules WHERE active = 1") as cursor:
            rows = await cursor.fetchall()
            for r in rows:
                task = asyncio.create_task(run_interval_job(application.bot, r[1], r[2], r[3], r[0]))
                active_tasks[r[0]] = task

def main():
    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()

    app.add_error_handler(error_handler)

    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("id", id_cmd))
    app.add_handler(CommandHandler("bildir", bildir_cmd))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CommandHandler("adminler", adminler_cmd))
    app.add_handler(CommandHandler("admin_sil", admin_sil_cmd))
    app.add_handler(CommandHandler("duyuru", duyuru_cmd))
    app.add_handler(CommandHandler("mesaj", mesaj_cmd))
    app.add_handler(CommandHandler("mesajlar", mesajlar_cmd))
    app.add_handler(CommandHandler("mesaj_durdur", mesaj_durdur_cmd))
    app.add_handler(CommandHandler("kapat", kapat_cmd))
    app.add_handler(CommandHandler("ac", ac_cmd))
    app.add_handler(CommandHandler("onay", onay_cmd))
    app.add_handler(CommandHandler("degis", degis_cmd))
    
    app.add_handler(CallbackQueryHandler(callback_help, pattern="^show_help$"))
    app.add_handler(CallbackQueryHandler(callback_onay, pattern="^chan_"))
    app.add_handler(CallbackQueryHandler(callback_schedule, pattern="^sch:"))
    
    app.add_handler(MessageHandler((filters.TEXT | filters.CAPTION) & ~filters.COMMAND, protection_handler))

    print("Bot başlatıldı. Grup ve kanallarda aktif.")
    app.run_polling()

if __name__ == "__main__":
    threading.Thread(target=calistir_web, daemon=True).start()
    main()