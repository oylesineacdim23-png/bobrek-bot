import os
import sys
import json
import base64
import shutil
import subprocess
import time
import re
import logging
import asyncio
import threading
import requests
import html
import platform
import zipfile
import secrets
from pathlib import Path
from flask import Flask, request, Response


def ensure_dependencies():
    required = {"pip": "pip", "socks": "PySocks", "telegram": "python-telegram-bot>=21.6",
                "flask": "flask", "requests": "requests", "waitress": "waitress"}
    for mod, pkg in required.items():
        try:
            __import__(mod)
        except ImportError:
            try:
                subprocess.run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "-q", pkg], check=True)
            except Exception:
                pass


ensure_dependencies()

from waitress import serve
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, filters, ContextTypes, PreCheckoutQueryHandler
)

# Buraya karışma
MAIN_BOT_TOKEN = "9071136799:AAG8wbsEpm0jLDRPjSkV-_dIwxGJlyETaMM"
BOT_TOKEN = "9071136799:AAG8wbsEpm0jLDRPjSkV-_dIwxGJlyETaMM"
ADMIN_ID = 9133102727
PUBLIC_URL = "https://t.me/LeonArsivYnd"
PORT = 8080

REQUIRED_TAG = "@LeonArsivYnd"

REQUIRED_CHANNELS = [
    {"id": -1006046673141, "link": "https://t.me/leonarsivsohbet", "name": "LEON ARŞİV"}
]

MEMBERSHIP_CACHE = {}
MEMBERSHIP_CACHE_TTL = 300
STYLE_SUPPORTED = True
RATE_LIMITS = {}
RATE_LIMIT_WINDOW = 2
PREMIUM_TRIAL_HOURS = 24
REFERRAL_BONUS_DAYS = 3


class SensitiveFilter(logging.Filter):
    def filter(self, record):
        try:
            msg = record.getMessage()
            msg = msg.replace(MAIN_BOT_TOKEN, "GIZLENDI")
            msg = re.sub(r'\b(\d{6,12}):[A-Za-z0-9_-]{30,50}\b', r'\1:GIZLENDI', msg)
            record.msg = msg
            record.args = ()
        except Exception:
            pass
        return True


logging.basicConfig(format='%(asctime)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)
logger.addFilter(SensitiveFilter())


def resolve_data_dir():
    candidates = [Path("/data"), Path("/mnt/data"), Path("/app/data"),
                  Path("./data"), Path("/tmp/data")]
    for p in candidates:
        try:
            p.mkdir(parents=True, exist_ok=True)
            t = p / ".write_test"; t.write_text("ok"); t.unlink()
            if p == Path("/tmp/data"):
                logger.warning("⚠️ Kalıcı volume yok, /tmp/data (geçici!). Volume attach edin.")
            else:
                logger.info(f"✅ Kalıcı veri dizini: {p}")
            return p
        except Exception:
            continue
    fb = Path("/tmp/data"); fb.mkdir(parents=True, exist_ok=True)
    return fb


DATA_DIR = resolve_data_dir()

try:
    _s = os.statvfs(str(DATA_DIR))
    _t = (_s.f_blocks * _s.f_frsize) / (1024**3)
    _f = (_s.f_bavail * _s.f_frsize) / (1024**3)
    logger.info(f"💾 Disk: {DATA_DIR} | {_t:.2f} GB toplam / {_f:.2f} GB boş")
except Exception:
    pass

STATE_FILE = DATA_DIR / "state.json"
MESSAGE_LOGS_FILE = DATA_DIR / "message_logs.json"
IMPORTANT_LOGS_FILE = DATA_DIR / "important_logs.json"
SECURITY_LOG_FILE = DATA_DIR / "security_logs.json"
AUDIT_LOG_FILE = DATA_DIR / "audit_logs.json"
COUPONS_FILE = DATA_DIR / "coupons.json"
REFERRALS_FILE = DATA_DIR / "referrals.json"

PENDING_APPROVALS = {}
BOT_START_TIME = time.time()

MAX_FILE_SIZE = 10 * 1024 * 1024
STANDARD_FILE_LIMIT = 2 * 1024 * 1024
PREMIUM_FILE_LIMIT = 10 * 1024 * 1024
STANDARD_BOT_LIMIT = 2
PREMIUM_BOT_LIMIT = 10
MAX_VIOLATIONS_BEFORE_BAN = 3

AUTO_PIP_MODULES = {
    "requests": "requests", "numpy": "numpy", "pandas": "pandas",
    "telegram": "python-telegram-bot", "flask": "flask", "aiohttp": "aiohttp",
    "bs4": "beautifulsoup4", "lxml": "lxml", "PIL": "pillow",
    "psutil": "psutil", "sqlalchemy": "sqlalchemy", "redis": "redis",
    "pymongo": "pymongo", "openpyxl": "openpyxl", "matplotlib": "matplotlib",
    "scipy": "scipy", "yfinance": "yfinance", "ccxt": "ccxt",
    "cryptography": "cryptography", "Crypto": "pycryptodome",
    "instagrapi": "instagrapi", "tweepy": "tweepy", "discord": "discord.py",
    "yt_dlp": "yt-dlp", "cv2": "opencv-python", "pyrogram": "pyrogram",
    "telethon": "telethon", "aiogram": "aiogram", "fastapi": "fastapi",
    "uvicorn": "uvicorn", "pydantic": "pydantic", "httpx": "httpx",
    "aiofiles": "aiofiles", "yaml": "pyyaml", "dotenv": "python-dotenv",
    "qrcode": "qrcode", "pytz": "pytz", "dateutil": "python-dateutil",
    "colorama": "colorama", "tqdm": "tqdm", "rich": "rich", "loguru": "loguru",
    "schedule": "schedule", "apscheduler": "apscheduler", "websockets": "websockets",
    "cloudscraper": "cloudscraper", "fake_useragent": "fake-useragent",
    "pytube": "pytube", "instaloader": "instaloader", "praw": "praw",
    "wikipedia": "wikipedia", "validators": "validators",
    "phonenumbers": "phonenumbers", "PyPDF2": "PyPDF2", "docx": "python-docx",
    "pptx": "python-pptx", "pydub": "pydub", "pygame": "pygame",
    "pyautogui": "pyautogui", "jinja2": "jinja2", "bcrypt": "bcrypt",
    "jwt": "pyjwt", "gunicorn": "gunicorn", "openai": "openai",
}

MALICIOUS_PATTERNS = [
    (r"\bos\.environ\b", "Ortam değişkenlerine erişim"),
    (r"\bMAIN_BOT_TOKEN\b", "Ana bot token erişimi"),
    (r"\bBOT_TOKEN\b", "Sistem token erişimi"),
    (r"/proc/(?:self|\d+)/environ", "Sunucu ortam dosyası"),
    (r"/proc/(?:self|\d+)/cmdline", "Sunucu komut satırı"),
    (r"/etc/(?:passwd|shadow|hosts)", "Sistem kritik dosyaları"),
    (r"state\.json|message_logs\.json|important_logs\.json", "Bot veri/log dosyaları"),
    (r"\bos\.(?:system|popen|execv|execl|spawn)\b", "Sistem komutu"),
    (r"\bpty\.spawn\b", "Etkileşimli kabuk"),
    (r"\bsocket\.socket\b", "Ham ağ soketi"),
    (r"(?:requests\.post|httpx\.post|urlopen)\s*\(.*(?:environ|token|secret|password)", "Veri sızdırma"),
    (r"\b(?:eval|exec)\s*\(.*(?:environ|socket|open|base64)", "Dinamik tehlikeli kod"),
]

PREMIUM_FORBIDDEN_MODULES = [
    (r"\bimport\s+ctypes\b", "ctypes"),
    (r"\bfrom\s+ctypes\b", "ctypes"),
    (r"\bimport\s+multiprocessing\b", "multiprocessing"),
    (r"\bimport\s+paramiko\b", "paramiko"),
    (r"\bimport\s+scapy\b", "scapy"),
    (r"\bimport\s+impacket\b", "impacket"),
    (r"\bimport\s+pty\b", "pty"),
    (r"\bimport\s+fcntl\b", "fcntl"),
    (r"\bimport\s+winreg\b", "winreg"),
    (r"\bimport\s+pickle\b", "pickle"),
    (r"\bimport\s+marshal\b", "marshal"),
    (r"\bimport\s+dill\b", "dill"),
    (r"\b__import__\s*\(", "dinamik import"),
]


def decode_base64_layers(content, max_depth=3):
    out, seen, q = [], set(), [(content, 0)]
    while q:
        cur, depth = q.pop(0)
        if depth >= max_depth: continue
        cands = re.findall(r"[A-Za-z0-9+/=]{16,}", cur)
        st = re.sub(r"\s+", "", cur)
        if len(st) >= 16 and re.fullmatch(r"[A-Za-z0-9+/=]+", st):
            cands.append(st)
        for c in cands:
            clean = re.sub(r"\s+", "", c)
            if len(clean) < 16 or clean in seen: continue
            seen.add(clean)
            try:
                raw = base64.b64decode(clean + "=" * ((-len(clean)) % 4), validate=False)
                if not raw: continue
                s = raw.decode("utf-8", errors="ignore")
                p = sum(1 for ch in s if ch.isprintable() or ch in "\r\n\t") / max(len(s), 1)
                if p > 0.75 and len(s.strip()) >= 6:
                    out.append(s); q.append((s, depth + 1))
            except Exception: continue
    return out


def scan_code(code):
    decoded = decode_base64_layers(code, max_depth=3)
    targets = [("Orijinal", code)] + [(f"Base64 #{i}", d) for i, d in enumerate(decoded, 1)]
    findings = []
    for label, t in targets:
        for pat, reason in MALICIOUS_PATTERNS:
            try:
                if re.search(pat, t, flags=re.IGNORECASE | re.MULTILINE):
                    e = f"{reason} [{label}]"
                    if e not in findings: findings.append(e)
            except re.error: continue
    return findings, len(decoded) > 0


def scan_forbidden_modules(code):
    w = []
    for pat, reason in PREMIUM_FORBIDDEN_MODULES:
        try:
            if re.search(pat, code, flags=re.IGNORECASE) and reason not in w:
                w.append(reason)
        except re.error: continue
    return w


def extract_imports(code):
    imp = set()
    for m in re.finditer(r"^\s*import\s+([A-Za-z_][\w.]*(?:\s*,\s*[A-Za-z_][\w.]*)*)", code, re.MULTILINE):
        for p in m.group(1).split(","):
            mod = p.strip().split(".")[0]
            if mod: imp.add(mod)
    for m in re.finditer(r"^\s*from\s+([A-Za-z_][\w.]*)\s+import", code, re.MULTILINE):
        mod = m.group(1).strip().split(".")[0]
        if mod: imp.add(mod)
    return imp


def auto_install_for_premium(code, user_id, chat_id, context):
    imports = extract_imports(code)
    to_install = []
    STD = ("os","sys","json","re","time","datetime","base64","html","random",
           "string","threading","asyncio","logging","subprocess","shutil",
           "pathlib","collections","typing","functools","itertools","math",
           "hashlib","uuid","copy","tempfile","traceback","urllib","http",
           "email","smtplib","io","csv","sqlite3","unicodedata")
    for mod in imports:
        if mod in AUTO_PIP_MODULES:
            try: __import__(mod)
            except ImportError: to_install.append(AUTO_PIP_MODULES[mod])
        elif mod not in STD:
            to_install.append(mod)
    ok, fail = [], []
    for pkg in set(to_install):
        try:
            r = subprocess.run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "-q", pkg],
                               capture_output=True, timeout=120)
            (ok if r.returncode == 0 else fail).append(pkg)
        except Exception: fail.append(pkg)
    try:
        if ok:
            asyncio.run_coroutine_threadsafe(
                context.bot.send_message(chat_id, f"📦 <b>Yüklenen paketler</b>\n<code>{', '.join(ok)}</code>", parse_mode="HTML"), bot_loop)
        if fail:
            asyncio.run_coroutine_threadsafe(
                context.bot.send_message(chat_id, f"⚠️ <b>Yüklenemeyenler</b>\n<code>{', '.join(fail)}</code>", parse_mode="HTML"), bot_loop)
    except Exception: pass


def load_state():
    default = {"users": {}, "premium": {}, "banned": [], "maintenance": False,
               "active_bots": {}, "violations": {}, "trial_used": {},
               "referrals": {}, "ref_count": {}, "bot_metrics": {},
               "referred_by": {}, "admins": []}
    if STATE_FILE.exists():
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            for k, v in default.items(): data.setdefault(k, v)
            return data
        except Exception: pass
    return default


def save_state():
    try: STATE_FILE.write_text(json.dumps(global_state, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception: pass


global_state = load_state()
running_procs = {}
application = Application.builder().token(BOT_TOKEN).build()
bot_loop = asyncio.new_event_loop()
flask_app = Flask(__name__)


def has_required_tag(user):
    if not user: return False
    if is_owner(user.id): return True
    tag = REQUIRED_TAG.lower()
    first = (user.first_name or "").lower()
    last = (user.last_name or "").lower()
    full = f"{first} {last}".strip()
    for n in (first, full):
        if not n: continue
        if n.startswith(tag) or n.endswith(tag): return True
    return False


def current_display_name(user):
    n = (user.first_name or "") + (" " + user.last_name if user.last_name else "")
    return n.strip() or "(boş)"


def check_rate_limit(user_id, action="default", window=None):
    now = time.time()
    key = f"{user_id}_{action}"
    window = window or RATE_LIMIT_WINDOW
    last = RATE_LIMITS.get(key, 0)
    if now - last < window: return False
    RATE_LIMITS[key] = now
    if len(RATE_LIMITS) > 5000:
        cutoff = now - 3600
        for k in list(RATE_LIMITS.keys()):
            if RATE_LIMITS[k] < cutoff: del RATE_LIMITS[k]
    return True


def audit_log(admin_id, action, details=""):
    try:
        logs = []
        if AUDIT_LOG_FILE.exists():
            logs = json.loads(AUDIT_LOG_FILE.read_text(encoding="utf-8"))
        logs.append({"time": time.strftime("%d.%m.%Y %H:%M:%S"), "admin": str(admin_id),
                     "action": action, "details": details[:500]})
        AUDIT_LOG_FILE.write_text(json.dumps(logs[-1000:], ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception: pass


def btn(text, cb=None, color="primary", url=None, **_ignored):
    global STYLE_SUPPORTED
    color_map = {"primary": "primary", "blue": "primary", "success": "success", "green": "success",
                 "danger": "danger", "red": "danger", "yellow": "success", "gray": None}
    style_val = color_map.get(color, "primary")
    kw = {"text": text}
    if url: kw["url"] = url
    else: kw["callback_data"] = cb or "noop"
    if STYLE_SUPPORTED and style_val:
        try: return InlineKeyboardButton(**kw, style=style_val)
        except TypeError:
            STYLE_SUPPORTED = False
            logger.warning("⚠️ Bu sürüm 'style' desteklemiyor, normal buton kullanılıyor.")
        except Exception: STYLE_SUPPORTED = False
    try: return InlineKeyboardButton(**kw)
    except Exception:
        return InlineKeyboardButton(text=text, callback_data=cb or "noop", url=url) if not url else InlineKeyboardButton(text=text, url=url)


def mask_token(text):
    if not text: return ""
    text = text.replace(MAIN_BOT_TOKEN, "GIZLENDI")
    text = re.sub(r'\b(\d{6,12}):[A-Za-z0-9_-]{30,50}\b', r'\1:GIZLENDI', text)
    return text


def is_premium(uid): return global_state["premium"].get(str(uid), 0) > time.time()
def is_banned(uid): return str(uid) in global_state.get("banned", [])
def is_owner(uid):
    try: return int(uid) == int(ADMIN_ID)
    except Exception: return False


def owns_bot(user_id, pk):
    if is_owner(user_id): return True
    info = running_procs.get(pk) or global_state.get("active_bots", {}).get(pk)
    if not info: return False
    return str(info.get("user_id", "")) == str(user_id)


def format_uptime(started_ts):
    sec = max(0, int(time.time() - started_ts))
    d, s = divmod(sec, 60); h, d = divmod(d, 60); g, h = divmod(h, 24)
    if g > 0: return f"{g}g {h}s"
    if h > 0: return f"{h}s {d}d"
    return f"{d}d {s}sn"


def premium_remaining(uid):
    exp = global_state["premium"].get(str(uid), 0)
    rem = max(0, int(exp - time.time()))
    if rem == 0: return None
    d, s = divmod(rem, 86400); h, _ = divmod(s, 3600)
    if d > 0: return f"{d} gün {h} saat"
    return f"{h} saat"


def log_user_message(user, text):
    if not user or not text: return
    try:
        logs = []
        if MESSAGE_LOGS_FILE.exists():
            logs = json.loads(MESSAGE_LOGS_FILE.read_text(encoding="utf-8"))
        logs.append({"time": time.strftime("%d.%m.%Y %H:%M:%S"), "id": user.id,
                     "name": user.first_name or "", "username": user.username or "yok",
                     "text": mask_token(text)})
        MESSAGE_LOGS_FILE.write_text(json.dumps(logs[-500:], ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception: pass


def log_security(data):
    try:
        logs = []
        if SECURITY_LOG_FILE.exists():
            logs = json.loads(SECURITY_LOG_FILE.read_text(encoding="utf-8"))
        logs.append({"time": time.strftime("%d.%m.%Y %H:%M:%S"), **data})
        SECURITY_LOG_FILE.write_text(json.dumps(logs[-300:], ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception: pass


def generate_ref_code(user_id):
    return "NX" + str(user_id)[-4:] + secrets.token_hex(3).upper()


def get_or_create_ref_code(user_id):
    refs = global_state.get("referrals", {})
    for code, uid in refs.items():
        if str(uid) == str(user_id): return code
    code = generate_ref_code(user_id)
    while code in refs: code = generate_ref_code(user_id)
    refs[code] = str(user_id)
    global_state["referrals"] = refs
    save_state()
    return code


def health_check():
    while True:
        try:
            for pk, info in list(running_procs.items()):
                if info["proc"].poll() is not None:
                    crashes = info.get("crashes", 0) + 1
                    info["crashes"] = crashes
                    if "bot_metrics" not in global_state: global_state["bot_metrics"] = {}
                    if pk not in global_state["bot_metrics"]: global_state["bot_metrics"][pk] = {}
                    global_state["bot_metrics"][pk]["crashes"] = crashes
                    global_state["bot_metrics"][pk]["last_crash"] = time.time()
                    save_state()
                    try:
                        asyncio.run_coroutine_threadsafe(
                            application.bot.send_message(int(info["user_id"]),
                                f"⚠️ <b>Botun çöktü!</b>\n\n"
                                f"🤖 <b>{html.escape(str(info['name']))}</b>\n"
                                f"🔄 Otomatik yeniden başlatılıyor...\n"
                                f"📊 Toplam çökme: <b>{crashes}</b>",
                                parse_mode="HTML"), bot_loop)
                    except Exception: pass
                    restart_bot_process(pk)
        except Exception: pass
        time.sleep(60)


threading.Thread(target=health_check, daemon=True).start()


async def check_membership(user_id, use_cache=True):
    uid = str(user_id); now = time.time()
    if is_owner(user_id):
        MEMBERSHIP_CACHE[uid] = {"ok": True, "ts": now}; return True
    if use_cache:
        c = MEMBERSHIP_CACHE.get(uid)
        if c and (now - c["ts"]) < MEMBERSHIP_CACHE_TTL: return c["ok"]
    async def _one(ch):
        try:
            m = await asyncio.wait_for(
                application.bot.get_chat_member(chat_id=ch["id"], user_id=user_id), timeout=8)
            return m.status in ("member", "administrator", "creator")
        except Exception: return True
    try:
        results = await asyncio.gather(*[_one(ch) for ch in REQUIRED_CHANNELS])
        ok = all(results)
    except Exception: ok = False
    MEMBERSHIP_CACHE[uid] = {"ok": ok, "ts": now}
    return ok


def invalidate_membership_cache(uid=None):
    if uid is None: MEMBERSHIP_CACHE.clear()
    else: MEMBERSHIP_CACHE.pop(str(uid), None)


def force_delete_webhook():
    try:
        requests.post(f"https://api.telegram.org/bot{MAIN_BOT_TOKEN}/deleteWebhook",
                      json={"drop_pending_updates": True}, timeout=10)
    except Exception: pass


@flask_app.route("/", methods=["GET"])
def health(): return "OK", 200


def start_bot_process(user_id, bot_token, code_content, bot_name="Bot", username="yok",
                       file_name="bot.py", u_name="", proc_key=None, env_vars=None):
    uid = str(user_id)
    if not proc_key: proc_key = f"{uid}_{int(time.time() * 1000)}"
    bot_dir = DATA_DIR / "user_bots" / uid / proc_key
    bot_dir.mkdir(parents=True, exist_ok=True)
    script = bot_dir / f"bot_{proc_key}.py"
    log_path = bot_dir / f"log_{proc_key}.txt"
    safe = code_content.replace(MAIN_BOT_TOKEN, "9000000000:AABBBCCDDEEFFGGHHIIJJKKLMMNNOOPPQQRR")
    script.write_text(safe, encoding="utf-8")
    if bot_token and bot_token != "Bulunamadı":
        try: requests.post(f"https://api.telegram.org/bot{bot_token}/deleteWebhook",
                           json={"drop_pending_updates": False}, timeout=6)
        except Exception: pass
    log_file = open(log_path, "a", encoding="utf-8")
    env = {**os.environ, "BOT_TOKEN": bot_token}
    if env_vars:
        try:
            for k, v in env_vars.items(): env[str(k)] = str(v)
        except Exception: pass
    proc = subprocess.Popen([sys.executable, str(script)], stdout=log_file,
                             stderr=subprocess.STDOUT, cwd=str(bot_dir), env=env)
    running_procs[proc_key] = {"proc": proc, "log_path": str(log_path), "token": bot_token,
                                "started": time.time(), "user_id": uid, "user_fullname": u_name,
                                "name": bot_name, "username": username, "file_name": file_name,
                                "script_path": str(script), "code": code_content,
                                "env": env_vars or {}, "crashes": 0}
    global_state["active_bots"][proc_key] = {"user_id": uid, "user_fullname": u_name,
                                               "token": bot_token, "name": bot_name,
                                               "username": username, "file_name": file_name,
                                               "code": code_content, "log_path": str(log_path),
                                               "env": env_vars or {}}
    save_state()
    return proc_key


def stop_bot_process(proc_key, remove_state=True):
    if proc_key in running_procs:
        p = running_procs[proc_key]["proc"]
        if p.poll() is None:
            p.terminate()
            try: p.wait(timeout=5)
            except Exception: p.kill()
        del running_procs[proc_key]
        if remove_state and proc_key in global_state["active_bots"]:
            del global_state["active_bots"][proc_key]; save_state()
        return True
    return False


def restart_bot_process(proc_key):
    info = running_procs.get(proc_key) or global_state.get("active_bots", {}).get(proc_key)
    if not info: return None
    code = info.get("code")
    if not code and info.get("script_path") and os.path.exists(info["script_path"]):
        code = Path(info["script_path"]).read_text(encoding="utf-8", errors="ignore")
    if not code: return None
    envs = info.get("env", {})
    crashes = info.get("crashes", 0)
    stop_bot_process(proc_key, remove_state=False)
    new_pk = start_bot_process(info["user_id"], info["token"], code,
                              info.get("name", "Bot"), info.get("username", "yok"),
                              info.get("file_name", "bot.py"), info.get("user_fullname", ""),
                              proc_key=proc_key, env_vars=envs)
    if new_pk and new_pk in running_procs:
        running_procs[new_pk]["crashes"] = crashes
    return new_pk


def get_user_bot_count(uid):
    return len([k for k in running_procs if k.startswith(str(uid) + "_")])


def get_user_bot_limit(uid):
    return PREMIUM_BOT_LIMIT if is_premium(uid) else STANDARD_BOT_LIMIT


async def send_name_tag_message(update, context):
    user = update.effective_user
    name = current_display_name(user)
    text = (
        "╔══════════════════════════╗\n"
        "║  <b>İSİM ETİKETİ GEREKLİ</b> ⚠️  ║\n"
        "╚══════════════════════════╝\n\n"
        f"Botu kullanabilmen için Telegram isminde\n"
        f"<b>{REQUIRED_TAG}</b> etiketi olmalı! 🔐\n\n"
        f"📝 <b>Şu anki ismin</b>\n"
        f"<code>{html.escape(name)}</code>\n\n"
        "🔧 <b>Nasıl eklenir?</b>\n"
        "1️⃣ Telegram → <b>Ayarlar</b>\n"
        "2️⃣ <b>Profili Düzenle</b>\n"
        "3️⃣ İsminin <b>başına</b> veya <b>sonuna</b> ekle\n\n"
        "📌 <b>Örnekler</b>\n"
        f"┣ <code>{REQUIRED_TAG} Ahmet</code>\n"
        f"┗ <code>Ahmet {REQUIRED_TAG}</code>\n\n"
        "✅ Ekledikten sonra aşağıdaki butona bas!"
    )
    kb = [[btn("Kontrol Et", "check_tag", color="success")],
          [btn("Etiket Durumum", "tag_status", color="primary")]]
    if update.callback_query:
        try: await update.callback_query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
        except Exception: pass
    else:
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")


async def check_tag_callback(update, context):
    q = update.callback_query
    await q.answer("🔍 Kontrol ediliyor...")
    if has_required_tag(q.from_user):
        await show_main_menu(update, context)
    else:
        await q.answer(f"⚠️ Hala {REQUIRED_TAG} etiketi yok!\n\nİsmine ekleyip tekrar dene.", show_alert=True)


async def tag_status_callback(update, context):
    q = update.callback_query
    await q.answer()
    user = q.from_user
    name = current_display_name(user)
    ok = has_required_tag(user)
    status = "✅ <b>ONAYLI</b>" if ok else "❌ <b>ETİKETSİZ</b>"
    text = (
        "╔══════════════════════════╗\n"
        "║   <b>ETİKET DURUMU</b> 🏷      ║\n"
        "╚══════════════════════════╝\n\n"
        f"👤 <b>İsmin</b>\n<code>{html.escape(name)}</code>\n\n"
        f"🔐 <b>Gerekli Etiket:</b> <code>{REQUIRED_TAG}</code>\n"
        f"📊 <b>Durum:</b> {status}\n\n"
        f"{'🎉 Botu kullanabilirsin!' if ok else '⚠️ Lütfen ismine etiket ekle!'}"
    )
    kb = [[btn("Kontrol Et", "check_tag", color="success")],
          [btn("Geri", "back_start", color="danger")]] if ok else [[btn("Kontrol Et", "check_tag", color="success")]]
    try: await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
    except Exception: pass


async def send_join_message(update, context):
    kb = [[btn(f"{ch['name']}", color="primary", url=ch["link"])] for ch in REQUIRED_CHANNELS]
    kb.append([btn("Kontrol Et", "check_join", color="success")])
    text = (
        "╔══════════════════════════╗\n"
        "║   <b>KANAL ÜYELİĞİ</b> 📢    ║\n"
        "╚══════════════════════════╝\n\n"
        "Bota erişmek için önce kanalımıza katılman gerekiyor ⚠️\n\n"
        "🔹 Kanala katıl\n"
        "🔹 <b>Kontrol Et</b> butonuna bas ✅\n\n"
        "✨ İyi eğlenceler!"
    )
    if update.callback_query:
        try: await update.callback_query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
        except Exception: pass
    else:
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")


async def check_join_callback(update, context):
    q = update.callback_query
    await q.answer("🔍 Kontrol ediliyor...")
    invalidate_membership_cache(q.from_user.id)
    if await check_membership(q.from_user.id, use_cache=False):
        await show_main_menu(update, context)
    else:
        await q.answer("⚠️ Lütfen önce kanala katılın!", show_alert=True)


async def show_main_menu(update, context):
    user = update.effective_user
    if is_banned(user.id):
        t = "🚫 <b>Hesabınız yasaklandı.</b>\n\nDestek için admine ulaşın."
        if update.message: await update.message.reply_text(t, parse_mode="HTML")
        elif update.callback_query:
            try: await update.callback_query.edit_message_text(t, parse_mode="HTML")
            except Exception: pass
        return
    if global_state.get("maintenance") and user.id != ADMIN_ID:
        t = "🔧 <b>Bakım modundayız</b>\n\nKısa süre içinde döneceğiz. Anlayışınız için teşekkürler!"
        if update.message: await update.message.reply_text(t, parse_mode="HTML")
        elif update.callback_query:
            try: await update.callback_query.edit_message_text(t, parse_mode="HTML")
            except Exception: pass
        return
    if not has_required_tag(user):
        await send_name_tag_message(update, context)
        return

    uid = str(user.id)
    global_state["users"][uid] = {"username": user.username or "", "first_name": user.first_name or ""}
    save_state()

    kb = []
    if is_owner(user.id):
        kb.append([btn("Admin Paneli", "admin_panel", color="danger")])

    kb.append([btn("Botlarım", "my_bots", color="success"),
               btn("Yeni Bot", "upload_help", color="primary")])
    kb.append([btn("Premium Özellikler", "premium_features", color="primary"),
               btn("Premium Al", "buy_premium", color="success")])
    kb.append([btn("Pip Yükleyici", "pip_menu", color="primary"),
               btn("Profilim", "my_profile", color="primary")])
    kb.append([btn("Davet Et", "ref_menu", color="primary"),
               btn("Ücretsiz Deneme", "trial_start", color="success")])
    kb.append([btn("Yardım", "help_menu", color="primary"),
               btn("Hakkında", "about_menu", color="primary")])

    prem_status = f"💎 <b>Premium</b> ({premium_remaining(uid)})" if is_premium(uid) else "👤 <b>Standart</b>"
    bc = get_user_bot_count(user.id); bl = get_user_bot_limit(user.id)
    bar_filled = int((bc / max(bl, 1)) * 10)
    bar = "▰" * bar_filled + "▱" * (10 - bar_filled)

    text = (
        "╔══════════════════════════╗\n"
        "║     <b>NIXAD</b> 🚀          ║\n"
        "║   <b>BOT HOSTING</b> ⚡      ║\n"
        "╚══════════════════════════╝\n\n"
        f"Merhaba <b>{html.escape(user.first_name or 'Kullanıcı')}</b> 👋\n\n"
        f"<b>Hesap Durumu</b> 📊\n"
        f"┣ {prem_status}\n"
        f"┣ Botlar: <b>{bc}/{bl}</b> 🤖\n"
        f"┣ {bar}\n"
        f"┗ ID: <code>{user.id}</code> 🆔\n\n"
        f"📄 Bot dosyanı (.py) göndererek onay için admine iletebilirsin.\n\n"
        f"<i>Aşağıdaki menüden işlem seçebilirsin</i> 👇"
    )

    if update.message:
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
    elif update.callback_query:
        try: await update.callback_query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
        except Exception:
            try: await update.callback_query.message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
            except Exception: pass


async def start_command(update, context):
    logger.info(f"/start -> {update.effective_user.id} (@{update.effective_user.username})")
    if global_state.get("maintenance") and update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("🔧 <b>Bakım modundayız</b>", parse_mode="HTML"); return
    if is_banned(update.effective_user.id):
        await show_main_menu(update, context); return
    if not has_required_tag(update.effective_user):
        await send_name_tag_message(update, context); return
    if not await check_membership(update.effective_user.id):
        await send_join_message(update, context); return

    if context.args and len(context.args) > 0:
        ref_code = context.args[0]
        apply_referral(update.effective_user.id, ref_code, context)

    await show_main_menu(update, context)


def apply_referral(new_user_id, ref_code, context):
    refs = global_state.get("referrals", {})
    if ref_code not in refs: return
    referrer = refs[ref_code]
    if str(referrer) == str(new_user_id): return
    if "referred_by" not in global_state: global_state["referred_by"] = {}
    if str(new_user_id) in global_state["referred_by"]: return
    global_state["referred_by"][str(new_user_id)] = str(referrer)
    ref_count = global_state.get("ref_count", {})
    ref_count[str(referrer)] = ref_count.get(str(referrer), 0) + 1
    global_state["ref_count"] = ref_count
    if ref_count[str(referrer)] % 3 == 0:
        cur = global_state["premium"].get(str(referrer), 0)
        base = max(cur, time.time())
        global_state["premium"][str(referrer)] = base + REFERRAL_BONUS_DAYS * 86400
    save_state()
    try:
        asyncio.run_coroutine_threadsafe(
            context.bot.send_message(int(referrer),
                f"🎉 <b>Yeni davet!</b>\n\n"
                f"👤 Bir kullanıcı senin davet linkinle katıldı.\n"
                f"📊 Toplam davet: <b>{ref_count[str(referrer)]}</b>",
                parse_mode="HTML"), bot_loop)
    except Exception: pass


async def help_menu(update, context):
    q = update.callback_query
    if q: await q.answer()
    text = (
        "╔══════════════════════════╗\n"
        "║      <b>YARDIM</b> ❓        ║\n"
        "╚══════════════════════════╝\n\n"
        "<b>Komutlar</b> 🤖\n"
        "┣ /start — Ana menü\n"
        "┣ /yardim — Bu menü\n"
        "┣ /premium — Premium durumun\n"
        "┣ /myid — Telegram ID'niz\n"
        "┣ /ref — Davet linkin\n"
        "┣ /redeem &lt;kod&gt; — Kupon kullan\n"
        "┣ /trial — Ücretsiz deneme\n"
        "┗ /etiket — İsim etiketi kontrolü\n\n"
        "<b>Bot Yükleme</b> 📄\n"
        "┣ Ana menüden .py dosyası gönder\n"
        "┣ Bot token'ı dosyada olmalı\n"
        "┗ Admin onayından sonra çalışır\n\n"
        "<b>Güvenlik</b> 🛡\n"
        "┣ Zararlı kod tespit edilir\n"
        "┣ Yasaklı modüller engellenir\n"
        "┗ 3 ihlal = otomatik ban\n\n"
        "<b>Premium</b> 💎\n"
        "┣ 10 aktif bot (Standart: 2)\n"
        "┣ 10 MB dosya limiti\n"
        "┣ Otomatik pip yükleme\n"
        "┗ Öncelikli destek"
    )
    kb = [[btn("Geri", "back_start", color="danger")]]
    if q:
        try: await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
        except Exception: pass
    else:
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")


async def about_menu(update, context):
    q = update.callback_query
    await q.answer()
    prem = sum(1 for v in global_state["premium"].values() if v > time.time())
    text = (
        "╔══════════════════════════╗\n"
        "║     <b>HAKKINDA</b> ℹ️       ║\n"
        "╚══════════════════════════╝\n\n"
        "<b>Nixad Bot Hosting</b> 🤖\n"
        "Python bot'larınızı 7/24 barındırın!\n\n"
        "<b>Canlı İstatistikler</b> 📊\n"
        f"┣ Kullanıcı: <b>{len(global_state.get('users', {}))}</b> 👥\n"
        f"┣ Premium: <b>{prem}</b> 💎\n"
        f"┣ Aktif Bot: <b>{len(running_procs)}</b> 🤖\n"
        f"┗ Uptime: <b>{format_uptime(BOT_START_TIME)}</b> ⏱\n\n"
        "<b>Özellikler</b> ✨\n"
        "┣ Zararlı kod taraması 🛡\n"
        "┣ Otomatik pip yükleme 📦\n"
        "┣ Otomatik yeniden başlatma 🔄\n"
        "┣ Gerçek zamanlı loglar 📊\n"
        "┣ Davet sistemi 🎁\n"
        "┣ Kupon kodu desteği 🎟\n"
        "┗ Kalıcı depolama 💾\n\n"
        "<b>Platform:</b> Railway Cloud 🌐\n"
        "<b>Güvenlik:</b> Base64 decode + pattern scan 🔒"
    )
    kb = [[btn("Geri", "back_start", color="danger")]]
    try: await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
    except Exception: pass


async def my_profile(update, context):
    q = update.callback_query
    await q.answer()
    user = q.from_user
    uid = str(user.id)
    prem = is_premium(uid)
    bot_count = get_user_bot_count(user.id)
    bot_limit = get_user_bot_limit(user.id)

    if prem:
        exp_ts = global_state["premium"].get(uid, 0)
        exp_str = time.strftime("%d.%m.%Y %H:%M", time.localtime(exp_ts))
        prem_line = f"┣ Bitiş: <code>{exp_str}</code> 📅\n┗ Kalan: <b>{premium_remaining(uid)}</b> ⏱\n💎 <b>Premium</b>"
    else:
        prem_line = "👤 <b>Standart üyelik</b>"

    ref_count = global_state.get("ref_count", {}).get(uid, 0)
    trial_used = global_state.get("trial_used", {}).get(uid, False)
    text = (
        "╔══════════════════════════╗\n"
        "║    <b>PROFİLİM</b> 👤        ║\n"
        "╚══════════════════════════╝\n\n"
        f"Ad: {html.escape(user.first_name or '-')} 👤\n"
        f"Soyad: {html.escape(user.last_name or '-')} 📛\n"
        f"Kullanıcı: @{html.escape(user.username or 'yok')} 🏷\n"
        f"ID: <code>{user.id}</code> 🆔\n\n"
        f"<b>Üyelik</b> 💼\n{prem_line}\n\n"
        f"<b>Botlar</b> 🤖\n"
        f"┣ Aktif: <b>{bot_count}/{bot_limit}</b>\n"
        f"┗ Kalan: <b>{max(0, bot_limit - bot_count)}</b>\n\n"
        f"<b>Davet</b> 🎁\n"
        f"┣ Toplam: <b>{ref_count}</b>\n"
        f"┣ Bonus: <b>{ref_count // 3 * REFERRAL_BONUS_DAYS} gün</b>\n"
        f"┗ Deneme: {'✅ Kullanıldı' if trial_used else '🆓 Kullanılabilir'}"
    )
    kb = [[btn("Premium Yükselt", "premium_features", color="success")],
          [btn("Geri", "back_start", color="danger")]]
    try: await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
    except Exception: pass


async def upload_help(update, context):
    q = update.callback_query
    await q.answer()
    text = (
        "╔══════════════════════════╗\n"
        "║    <b>BOT YÜKLE</b> 📤        ║\n"
        "╚══════════════════════════╝\n\n"
        "<b>Nasıl yüklerim?</b> 📄\n\n"
        "1️⃣ Python bot dosyanı hazırla (.py)\n"
        "2️⃣ Bot token'ı kodda olsun:\n"
        "   <code>BOT_TOKEN = \"123456:ABC...\"</code>\n"
        "3️⃣ Bu sohbete .py dosyasını <b>gönder</b>\n"
        "4️⃣ Admin onayını bekle ⏳\n"
        "5️⃣ Onaylanınca bot otomatik çalışır! 🎉\n\n"
        "<b>Dosya Limitleri</b> 📊\n"
        f"┣ Standart: <b>2 MB</b>\n"
        f"┗ Premium: <b>10 MB</b> 💎\n\n"
        "<b>Güvenlik Kontrolleri</b> 🛡\n"
        "┣ Base64 decode edilir\n"
        "┣ Zararlı pattern taranır\n"
        "┣ Yasaklı modül kontrolü\n"
        "┗ Token sızıntısı engellenir"
    )
    kb = [[btn("Şablonlar", "templates_menu", color="primary")],
          [btn("Premium Al", "premium_features", color="success")],
          [btn("Geri", "back_start", color="danger")]]
    try: await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
    except Exception: pass


async def templates_menu(update, context):
    q = update.callback_query
    await q.answer()
    text = (
        "╔══════════════════════════╗\n"
        "║    <b>ŞABLONLAR</b> 📋       ║\n"
        "╚══════════════════════════╝\n\n"
        "Hazır bot şablonlarından birini seç, kendine uyarla! 🚀\n\n"
        "<b>Mevcut Şablonlar</b> 📌\n"
        "┣ Echo Bot — Basit yankı 🤖\n"
        "┣ Komut Bot — Komut örneği 💬\n"
        "┣ Sayaç Bot — Sayaç artır 📊\n"
        "┗ API Bot — HTTP istekli 🌐"
    )
    kb = [[btn("Echo Bot", "tmpl_echo", color="primary")],
          [btn("Komut Bot", "tmpl_cmd", color="success")],
          [btn("Sayaç Bot", "tmpl_counter", color="primary")],
          [btn("Geri", "upload_help", color="danger")]]
    try: await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
    except Exception: pass


TEMPLATES = {
    "tmpl_echo": '''from telegram import Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes

BOT_TOKEN = "TOKEN_BURAYA"

async def echo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(update.message.text)

def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, echo))
    app.run_polling()

if __name__ == "__main__":
    main()
''',
    "tmpl_cmd": '''from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

BOT_TOKEN = "TOKEN_BURAYA"

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Merhaba! /ping yaz.")

async def ping(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Pong! 🏓")

def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("ping", ping))
    app.run_polling()

if __name__ == "__main__":
    main()
''',
    "tmpl_counter": '''from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

BOT_TOKEN = "TOKEN_BURAYA"
sayac = 0

async def arttir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global sayac
    sayac += 1
    await update.message.reply_text(f"Sayaç: {sayac}")

def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("arttir", arttir))
    app.run_polling()

if __name__ == "__main__":
    main()
''',
}


async def template_download(update, context):
    q = update.callback_query
    tmpl = q.data
    if tmpl not in TEMPLATES:
        await q.answer("Şablon bulunamadı.", show_alert=True); return
    await q.answer("📥 Hazırlanıyor...")
    tmp = DATA_DIR / f"template_{tmpl}_{int(time.time())}.py"
    tmp.write_text(TEMPLATES[tmpl], encoding="utf-8")
    try:
        await context.bot.send_document(q.from_user.id, str(tmp),
            filename=f"{tmpl.replace('tmpl_', '')}_bot.py",
            caption="📋 <b>Şablon</b>\n\n<i>TOKEN_BURAYA</i> yerine kendi tokenını yaz.",
            parse_mode="HTML")
    except Exception: pass
    finally:
        try: tmp.unlink(missing_ok=True)
        except Exception: pass


async def premium_features_view(update, context):
    q = update.callback_query
    await q.answer()
    uid = str(q.from_user.id)
    is_prem = is_premium(uid)
    head = f"💎 <b>Premium Aktif</b> — {premium_remaining(uid)} kaldı" if is_prem else "👤 <b>Standart üyelik</b>"
    text = (
        "╔══════════════════════════╗\n"
        "║    <b>PREMIUM</b> 💎         ║\n"
        "╚══════════════════════════╝\n\n"
        f"{head}\n\n"
        "<b>Premium Ayrıcalıkları</b> ✨\n"
        "┣ <b>10</b> aktif bot (Standart: 2) 🤖\n"
        "┣ <b>10 MB</b> dosya limiti 📦\n"
        "┣ Öncelikli işlem kuyruğu ⚡\n"
        "┣ Sınırsız pip paketi 📥\n"
        "┣ <b>Otomatik pip yükleme</b> 🚀\n"
        "┣ Gelişmiş log yönetimi 📊\n"
        "┣ Premium rozet 👑\n"
        "┣ Öncelikli destek 🆘\n"
        "┗ Erken erişim 🎟\n\n"
        "<b>Fiyatlar</b> 💰\n"
        "┣ 1 Hafta — <b>15 ⭐</b>\n"
        "┣ 1 Ay — <b>40 ⭐</b>\n"
        "┗ 1 Yıl — <b>100 ⭐</b> 💎\n\n"
        "👇 Satın almak için süre seç:"
    )
    kb = []
    if not is_prem:
        kb.append([btn("1 Hafta — 15 ⭐", "premium_7", color="primary")])
        kb.append([btn("1 Ay — 40 ⭐", "premium_30", color="success")])
        kb.append([btn("1 Yıl — 100 ⭐", "premium_365", color="success")])
    else:
        kb.append([btn("Premium'u Uzat", "buy_premium", color="success")])
    kb.append([btn("Geri", "back_start", color="danger")])
    try: await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
    except Exception: pass


async def myid_command(update, context):
    await update.message.reply_text(
        f"🆔 <b>Telegram ID:</b> <code>{update.effective_user.id}</code>", parse_mode="HTML")


async def premium_status_command(update, context):
    uid = str(update.effective_user.id)
    if is_premium(uid):
        exp = global_state["premium"].get(uid, 0)
        exp_str = time.strftime("%d.%m.%Y %H:%M", time.localtime(exp))
        text = (f"💎 <b>Premium Aktif</b>\n\n"
                f"📅 <b>Bitiş:</b> <code>{exp_str}</code>\n"
                f"⏱ <b>Kalan:</b> {premium_remaining(uid)}")
    else:
        text = "👤 <b>Premium yok</b>\n\n💎 Premium için /start → Premium Al"
    await update.message.reply_text(text, parse_mode="HTML")


async def trial_command(update, context):
    user = update.effective_user
    uid = str(user.id)
    if is_premium(uid):
        await update.message.reply_text("💎 <b>Zaten premium üyesin!</b>", parse_mode="HTML"); return
    if global_state.get("trial_used", {}).get(uid):
        await update.message.reply_text("⚠️ <b>Deneme hakkın kullanıldı</b>\n\n💎 Premium için /premium", parse_mode="HTML"); return
    cur = global_state["premium"].get(uid, 0)
    base = max(cur, time.time())
    global_state["premium"][uid] = base + PREMIUM_TRIAL_HOURS * 3600
    if "trial_used" not in global_state: global_state["trial_used"] = {}
    global_state["trial_used"][uid] = True
    save_state()
    await update.message.reply_text(
        f"🎁 <b>Ücretsiz Deneme Aktif!</b>\n\n"
        f"⏱ Süre: <b>{PREMIUM_TRIAL_HOURS} saat</b>\n"
        f"🎉 Tüm premium özellikler açıldı!", parse_mode="HTML")


async def ref_command(update, context):
    user = update.effective_user
    uid = str(user.id)
    code = get_or_create_ref_code(uid)
    bot_username = context.bot.username or "bot"
    link = f"https://t.me/{bot_username}?start={code}"
    count = global_state.get("ref_count", {}).get(uid, 0)
    bonus = (count // 3) * REFERRAL_BONUS_DAYS
    await update.message.reply_text(
        "🎁 <b>Davet Sistemi</b>\n\n"
        f"🔗 <b>Linkin:</b>\n<code>{link}</code>\n\n"
        f"📊 <b>İstatistik</b>\n"
        f"┣ Davet sayısı: <b>{count}</b>\n"
        f"┣ Kazanılan bonus: <b>{bonus} gün</b>\n"
        f"┗ Her <b>3</b> davette <b>{REFERRAL_BONUS_DAYS} gün premium!</b>\n\n"
        "💎 Linkini paylaş, premium kazan!", parse_mode="HTML")


async def etiket_command(update, context):
    user = update.effective_user
    name = current_display_name(user)
    ok = has_required_tag(user)
    status = "✅ <b>ONAYLI</b>" if ok else "❌ <b>ETİKETSİZ</b>"
    text = (
        "╔══════════════════════════╗\n"
        "║   <b>ETİKET DURUMU</b> 🏷      ║\n"
        "╚══════════════════════════╝\n\n"
        f"👤 <b>İsmin</b>\n<code>{html.escape(name)}</code>\n\n"
        f"🔐 <b>Gerekli Etiket:</b> <code>{REQUIRED_TAG}</code>\n"
        f"📊 <b>Durum:</b> {status}\n\n"
        f"{'🎉 Botu kullanabilirsin!' if ok else '⚠️ Lütfen ismine etiket ekle!'}"
    )
    await update.message.reply_text(text, parse_mode="HTML")


async def redeem_command(update, context):
    user = update.effective_user
    if not context.args:
        await update.message.reply_text(
            "🎟 <b>Kupon Kullanımı</b>\n\nKullanım: <code>/redeem KOD</code>",
            parse_mode="HTML"); return
    code = context.args[0].strip().upper()
    coupons = load_coupons()
    if code not in coupons:
        await update.message.reply_text("❌ <b>Geçersiz kupon kodu</b>", parse_mode="HTML"); return
    c = coupons[code]
    if c.get("used_by") and str(user.id) in c["used_by"]:
        await update.message.reply_text("⚠️ <b>Bu kuponu zaten kullandınız</b>", parse_mode="HTML"); return
    if c.get("max_uses", 999) <= len(c.get("used_by", [])):
        await update.message.reply_text("⚠️ <b>Kupon kullanım limiti doldu</b>", parse_mode="HTML"); return
    days = c.get("days", 7)
    cur = global_state["premium"].get(str(user.id), 0)
    base = max(cur, time.time())
    global_state["premium"][str(user.id)] = base + days * 86400
    if "used_by" not in c: c["used_by"] = []
    c["used_by"].append(str(user.id))
    coupons[code] = c
    save_coupons(coupons)
    save_state()
    await update.message.reply_text(
        f"🎉 <b>Kupon Kullanıldı!</b>\n\n"
        f"💎 <b>{days} gün</b> premium hesabınıza eklendi!", parse_mode="HTML")


def load_coupons():
    if COUPONS_FILE.exists():
        try: return json.loads(COUPONS_FILE.read_text(encoding="utf-8"))
        except Exception: return {}
    return {}


def save_coupons(c):
    try: COUPONS_FILE.write_text(json.dumps(c, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception: pass


async def admin_panel(update, context):
    q = update.callback_query
    await q.answer()
    if not is_owner(q.from_user.id):
        await q.answer("🚫 Yetkiniz yok!", show_alert=True); return
    m = "🟢 AÇIK" if global_state.get("maintenance") else "🔴 KAPALI"
    total = len(global_state.get("users", {}))
    prem = sum(1 for v in global_state["premium"].values() if v > time.time())
    banned = len(global_state.get("banned", []))

    text = (
        "╔══════════════════════════╗\n"
        "║   <b>ADMIN PANEL</b> 👑      ║\n"
        "╚══════════════════════════╝\n\n"
        f"<b>Hızlı Bakış</b> 📊\n"
        f"┣ {total} kullanıcı 👥\n"
        f"┣ {prem} premium 💎\n"
        f"┣ {banned} banlı 🚫\n"
        f"┣ {len(running_procs)} aktif bot 🤖\n"
        f"┗ Bakım: {m} 🔧"
    )
    kb = [
        [btn("İstatistikler", "stats_view", color="primary"),
         btn("Bakım Modu", "toggle_maintenance", color="primary")],
        [btn("Ban At", "ban_user", color="danger"),
         btn("Ban Kaldır", "unban_user", color="success")],
        [btn("Premium Ver", "give_premium", color="success")],
        [btn("Kullanıcılar", "admin_users", color="primary"),
         btn("Duyuru", "admin_broadcast", color="primary")],
        [btn("Kuponlar", "admin_coupons", color="primary"),
         btn("Audit Log", "admin_audit", color="primary")],
        [btn("Yedekle", "admin_backup", color="success")],
        [btn("Geri", "back_start", color="danger")]
    ]
    try: await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
    except Exception: pass


async def stats_view(update, context):
    q = update.callback_query
    await q.answer()
    if not is_owner(q.from_user.id): return
    total = len(global_state.get("users", {}))
    prem = sum(1 for v in global_state["premium"].values() if v > time.time())
    banned = len(global_state.get("banned", []))
    active = len(running_procs)
    alive = sum(1 for i in running_procs.values() if i["proc"].poll() is None)
    dead = active - alive
    total_refs = sum(global_state.get("ref_count", {}).values())
    try:
        st = os.statvfs(str(DATA_DIR))
        free = (st.f_bavail * st.f_frsize) / (1024**3)
        total_d = (st.f_blocks * st.f_frsize) / (1024**3)
        disk = f"┣ Disk: <b>{free:.1f}/{total_d:.1f} GB</b> 💾\n"
    except Exception: disk = ""
    text = (
        "╔══════════════════════════╗\n"
        "║   <b>İSTATİSTİKLER</b> 📊    ║\n"
        "╚══════════════════════════╝\n\n"
        f"<b>Kullanıcılar</b> 👥\n"
        f"┣ Toplam: <b>{total}</b>\n"
        f"┣ Premium: <b>{prem}</b> 💎\n"
        f"┣ Banlı: <b>{banned}</b> 🚫\n"
        f"┗ Toplam davet: <b>{total_refs}</b> 🎁\n\n"
        f"<b>Botlar</b> 🤖\n"
        f"┣ Aktif kayıt: <b>{active}</b>\n"
        f"┣ Çalışan: <b>{alive}</b> 🟢\n"
        f"┗ Durmuş: <b>{dead}</b> 🔴\n\n"
        f"<b>Sistem</b> 🖥\n"
        f"{disk}"
        f"┣ Veri: <code>{DATA_DIR}</code> 📁\n"
        f"┗ Uptime: <b>{format_uptime(BOT_START_TIME)}</b> ⏱"
    )
    try: await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup([[btn("Geri", "admin_panel", color="danger")]]), parse_mode="HTML")
    except Exception: pass


async def toggle_maintenance_callback(update, context):
    q = update.callback_query
    await q.answer()
    if not is_owner(q.from_user.id): return
    global_state["maintenance"] = not global_state.get("maintenance", False)
    save_state()
    audit_log(q.from_user.id, "toggle_maintenance", str(global_state["maintenance"]))
    await admin_panel(update, context)


async def ban_user_menu(update, context):
    q = update.callback_query; await q.answer()
    if not is_owner(q.from_user.id): return
    context.user_data["awaiting_ban_id"] = True
    await q.edit_message_text(
        "🚫 <b>BAN AT</b>\n\nYasaklanacak kullanıcı ID'sini yaz:",
        reply_markup=InlineKeyboardMarkup([[btn("Geri", "admin_panel", color="danger")]]), parse_mode="HTML")


async def unban_user_menu(update, context):
    q = update.callback_query; await q.answer()
    if not is_owner(q.from_user.id): return
    context.user_data["awaiting_unban_id"] = True
    await q.edit_message_text(
        "✅ <b>BAN KALDIR</b>\n\nID yaz:",
        reply_markup=InlineKeyboardMarkup([[btn("Geri", "admin_panel", color="danger")]]), parse_mode="HTML")


async def give_premium_menu(update, context):
    q = update.callback_query; await q.answer()
    if not is_owner(q.from_user.id): return
    context.user_data["awaiting_premium_id"] = True
    await q.edit_message_text(
        "💎 <b>PREMIUM VER</b>\n\nKullanıcı ID'sini yaz:",
        reply_markup=InlineKeyboardMarkup([[btn("Geri", "admin_panel", color="danger")]]), parse_mode="HTML")


async def premium_duration_menu(update, context, user_id):
    context.user_data["premium_target_id"] = user_id
    kb = [[btn("1 Hafta", "give_prem_7", color="primary")],
          [btn("1 Ay", "give_prem_30", color="success")],
          [btn("1 Yıl", "give_prem_365", color="success")],
          [btn("İptal", "admin_panel", color="danger")]]
    await update.message.reply_text(
        f"🎯 <b>Hedef:</b> <code>{html.escape(str(user_id))}</code>\n\nSüre seç:",
        reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")


async def execute_give_premium(update, context, days):
    q = update.callback_query; await q.answer()
    if not is_owner(q.from_user.id): return
    target = context.user_data.get("premium_target_id")
    if not target: return
    cur = global_state["premium"].get(str(target), 0)
    base = max(cur, time.time())
    global_state["premium"][str(target)] = base + days * 86400
    save_state()
    audit_log(q.from_user.id, "give_premium", f"{target} +{days}g")
    try:
        await q.edit_message_text(
            f"✅ <code>{html.escape(str(target))}</code> → <b>{days} gün</b> premium verildi!",
            reply_markup=InlineKeyboardMarkup([[btn("Admin", "admin_panel", color="primary")]]), parse_mode="HTML")
    except Exception: pass


async def admin_users_menu(update, context):
    q = update.callback_query; await q.answer()
    if not is_owner(q.from_user.id): return
    users = global_state.get("users", {})
    total = len(users)
    items = list(users.items())[-20:]
    lines = ["╔══════════════════════════╗",
             "║   <b>KULLANICILAR</b> 👥     ║",
             "╚══════════════════════════╝\n",
             f"📊 Toplam: <b>{total}</b>\n"]
    for uid, info in items:
        prem = "💎" if is_premium(uid) else "👤"
        uname = info.get("username", "")
        un = f"@{uname}" if uname else "(yok)"
        lines.append(f"{prem} <code>{uid}</code> — {html.escape(info.get('first_name', ''))} {un}")
    text = "\n".join(lines[-30:])
    kb = [[btn("Ara", "admin_search_user", color="primary")],
          [btn("Geri", "admin_panel", color="danger")]]
    try: await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
    except Exception: pass


async def admin_search_user_menu(update, context):
    q = update.callback_query; await q.answer()
    if not is_owner(q.from_user.id): return
    context.user_data["awaiting_search_user"] = True
    await q.edit_message_text(
        "🔍 <b>KULLANICI ARA</b>\n\nID veya kullanıcı adı yaz:",
        reply_markup=InlineKeyboardMarkup([[btn("Geri", "admin_users", color="danger")]]), parse_mode="HTML")


async def admin_broadcast_menu(update, context):
    q = update.callback_query; await q.answer()
    if not is_owner(q.from_user.id): return
    context.user_data["awaiting_broadcast"] = True
    await q.edit_message_text(
        "📢 <b>DUYURU GÖNDER</b>\n\nTüm kullanıcılara gönderilecek metni yaz:\n\n<i>HTML desteklenir.</i>",
        reply_markup=InlineKeyboardMarkup([[btn("Geri", "admin_panel", color="danger")]]), parse_mode="HTML")


async def admin_coupons_menu(update, context):
    q = update.callback_query; await q.answer()
    if not is_owner(q.from_user.id): return
    coupons = load_coupons()
    lines = ["╔══════════════════════════╗",
             "║    <b>KUPONLAR</b> 🎟        ║",
             "╚══════════════════════════╝\n"]
    if not coupons:
        lines.append("<i>Henüz kupon yok.</i>")
    else:
        for code, c in list(coupons.items())[-15:]:
            days = c.get("days", 7)
            used = len(c.get("used_by", []))
            maxu = c.get("max_uses", "∞")
            lines.append(f"<code>{code}</code> — {days}g | {used}/{maxu}")
    text = "\n".join(lines)
    kb = [[btn("Yeni Kupon", "admin_new_coupon", color="success")],
          [btn("Geri", "admin_panel", color="danger")]]
    try: await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
    except Exception: pass


async def admin_new_coupon_menu(update, context):
    q = update.callback_query; await q.answer()
    if not is_owner(q.from_user.id): return
    context.user_data["awaiting_coupon"] = True
    await q.edit_message_text(
        "🎟 <b>YENİ KUPON</b>\n\n"
        "Format: <code>KOD GÜN ADET</code>\n"
        "Örnek: <code>WELCOME 7 100</code>",
        reply_markup=InlineKeyboardMarkup([[btn("Geri", "admin_coupons", color="danger")]]), parse_mode="HTML")


async def admin_audit_menu(update, context):
    q = update.callback_query; await q.answer()
    if not is_owner(q.from_user.id): return
    logs = []
    if AUDIT_LOG_FILE.exists():
        try: logs = json.loads(AUDIT_LOG_FILE.read_text(encoding="utf-8"))
        except Exception: logs = []
    lines = ["╔══════════════════════════╗",
             "║   <b>AUDIT LOG</b> 📜        ║",
             "╚══════════════════════════╝\n"]
    if not logs:
        lines.append("<i>Henüz log yok.</i>")
    else:
        for l in logs[-15:]:
            lines.append(f"<b>{l['time']}</b>\n┣ {html.escape(l['action'])}\n┗ {html.escape(l.get('details', ''))[:80]}\n")
    text = "\n".join(lines)
    kb = [[btn("Geri", "admin_panel", color="danger")]]
    try: await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
    except Exception: pass


async def admin_backup(update, context):
    q = update.callback_query; await q.answer("📦 Hazırlanıyor...")
    if not is_owner(q.from_user.id): return
    try:
        zip_path = DATA_DIR / f"backup_{int(time.time())}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(STATE_FILE, "state.json")
            if SECURITY_LOG_FILE.exists(): z.write(SECURITY_LOG_FILE, "security_logs.json")
            if COUPONS_FILE.exists(): z.write(COUPONS_FILE, "coupons.json")
            if AUDIT_LOG_FILE.exists(): z.write(AUDIT_LOG_FILE, "audit_logs.json")
        await context.bot.send_document(q.from_user.id, str(zip_path),
            filename=f"nixad_backup_{int(time.time())}.zip",
            caption="💾 <b>Yedek</b>", parse_mode="HTML")
        zip_path.unlink(missing_ok=True)
    except Exception as e:
        await context.bot.send_message(q.from_user.id, f"❌ Hata: {e}")


async def my_bots(update, context):
    q = update.callback_query
    await q.answer()
    uid = str(q.from_user.id)
    bl = [k for k in running_procs if k.startswith(uid + "_") and owns_bot(q.from_user.id, k)]
    if not bl:
        await q.edit_message_text(
            "🤖 <b>Henüz botun yok</b>\n\n"
            "📄 Ana menüden .py dosyanı göndererek yeni bot ekleyebilirsin!",
            reply_markup=InlineKeyboardMarkup([[btn("Yeni Bot", "upload_help", color="success")],
                                                [btn("Geri", "back_start", color="danger")]]), parse_mode="HTML")
        return
    kb = []
    lines = ["╔══════════════════════════╗",
             "║    <b>BOTLARIM</b> 🤖        ║",
             "╚══════════════════════════╝\n"]
    for i, pk in enumerate(bl, 1):
        info = running_procs[pk]
        alive = info["proc"].poll() is None
        icon = "🟢" if alive else "🔴"
        up = format_uptime(info.get("started", time.time()))
        username = info.get("username", "yok")
        uname_line = f"┣ @{username} 🏷" if username != "yok" else "┣ (token yok) 🏷"
        crashes = info.get("crashes", 0)
        crash_line = f"\n┣ Çökme: {crashes} 💥" if crashes > 0 else ""
        lines.append(
            f"{icon} <b>{i}. {html.escape(str(info['name']))}</b>\n"
            f"{uname_line}\n"
            f"┣ Süre: {up} ⏱{crash_line}\n"
            f"┗ <code>{pk[-12:]}</code> 🆔\n"
        )
        kb.append([btn("Log", f"log_{pk}", color="primary"),
                   btn("Yenile", f"restart_{pk}", color="success"),
                   btn("Sil", f"del_{pk}", color="danger")])
        kb.append([btn("Env", f"env_{pk}", color="primary"),
                   btn("İndir", f"zip_{pk}", color="success")])
    kb.append([btn("Geri", "back_start", color="danger")])
    try: await q.edit_message_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
    except Exception: pass


async def restart_bot_callback(update, context):
    q = update.callback_query
    pk = q.data.replace("restart_", "")
    if not owns_bot(q.from_user.id, pk):
        await q.answer("🚫 Bu bot sizin değil!", show_alert=True); return
    await q.answer("⚡ Yeniden başlatılıyor...")
    np = restart_bot_process(pk)
    t = "⚡ <b>Bot yeniden başlatıldı!</b>\n\n🟢 Çalışıyor" if np else "❌ <b>Yeniden başlatma başarısız</b>\n\nLogları kontrol et."
    try: await q.edit_message_text(t, reply_markup=InlineKeyboardMarkup([[btn("Botlarım", "my_bots", color="primary")]]), parse_mode="HTML")
    except Exception: pass


async def delete_bot(update, context):
    q = update.callback_query
    pk = q.data.replace("del_", "")
    if not owns_bot(q.from_user.id, pk):
        await q.answer("🚫 Bu bot sizin değil!", show_alert=True); return
    await q.answer("🗑 Silindi.")
    if pk in running_procs: stop_bot_process(pk)
    try: await q.edit_message_text("🗑 <b>Bot silindi.</b>", reply_markup=InlineKeyboardMarkup([[btn("Botlarım", "my_bots", color="primary")]]), parse_mode="HTML")
    except Exception: pass


async def zip_bot_callback(update, context):
    q = update.callback_query
    pk = q.data.replace("zip_", "")
    if not owns_bot(q.from_user.id, pk):
        await q.answer("🚫 Bu bot sizin değil!", show_alert=True); return
    await q.answer("📦")
    info = running_procs.get(pk)
    if not info:
        await q.answer("Bot bulunamadı.", show_alert=True); return
    try:
        zip_path = DATA_DIR / f"bot_{pk}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(f"{info['name']}.py", info.get("code", ""))
            if info.get("env"):
                env_str = "\n".join(f"{k}={v}" for k, v in info["env"].items())
                z.writestr("env.txt", env_str)
        await context.bot.send_document(q.from_user.id, str(zip_path),
            filename=f"{info['name']}.zip", caption="📦 <b>Bot Arşivi</b>", parse_mode="HTML")
        zip_path.unlink(missing_ok=True)
    except Exception as e:
        try: await context.bot.send_message(q.from_user.id, f"❌ Hata: {e}")
        except Exception: pass


async def bot_env_menu(update, context):
    q = update.callback_query
    pk = q.data.replace("env_", "")
    if not owns_bot(q.from_user.id, pk):
        await q.answer("🚫", show_alert=True); return
    await q.answer()
    info = running_procs.get(pk, {})
    envs = info.get("env", {})
    lines = [f"<code>{k}={v}</code>" for k, v in envs.items()] or ["<i>Henüz değişken yok</i>"]
    text = (f"🔐 <b>Ortam Değişkenleri</b>\n\n"
            f"🤖 Bot: <b>{html.escape(str(info.get('name', '-')))}</b>\n\n" +
            "\n".join(lines) + "\n\n<i>Bot yeniden başlatılınca uygulanır.</i>")
    kb = [[btn("Yeni Ekle", f"addenv_{pk}", color="success")],
          [btn("Temizle", f"clearenv_{pk}", color="danger")],
          [btn("Geri", "my_bots", color="danger")]]
    try: await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
    except Exception: pass


async def add_env_menu(update, context):
    q = update.callback_query
    pk = q.data.replace("addenv_", "")
    if not owns_bot(q.from_user.id, pk): return
    await q.answer()
    context.user_data["awaiting_env_add"] = pk
    await q.edit_message_text(
        "🔐 <b>YENİ ORTAM DEĞİŞKENİ</b>\n\n"
        "Format: <code>KEY=VALUE</code>\n"
        "Örnek: <code>API_KEY=abcdef123</code>",
        reply_markup=InlineKeyboardMarkup([[btn("Geri", f"env_{pk}", color="danger")]]), parse_mode="HTML")


async def clear_env_callback(update, context):
    q = update.callback_query
    pk = q.data.replace("clearenv_", "")
    if not owns_bot(q.from_user.id, pk): return
    await q.answer("🧹")
    if pk in running_procs: running_procs[pk]["env"] = {}
    if pk in global_state.get("active_bots", {}): global_state["active_bots"][pk]["env"] = {}
    save_state()
    await bot_env_menu(update, context)


async def pip_menu(update, context):
    q = update.callback_query
    await q.answer()
    context.user_data["awaiting_pip_package"] = True
    text = (
        "╔══════════════════════════╗\n"
        "║   <b>PİP YÜKLEYİCİ</b> 📦     ║\n"
        "╚══════════════════════════╝\n\n"
        "🔍 Yüklemek istediğin pip paketini yaz.\n\n"
        "<b>Örnekler</b> 📝\n"
        "┣ <code>requests</code>\n"
        "┣ <code>numpy</code>\n"
        "┣ <code>python-telegram-bot</code>\n"
        "┗ <code>yt-dlp</code>"
    )
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup([[btn("Geri", "back_start", color="danger")]]), parse_mode="HTML")


def install_pip_bg(package, chat_id, context):
    try:
        subprocess.run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "-q", package], check=True)
        asyncio.run_coroutine_threadsafe(
            context.bot.send_message(chat_id,
                f"✅ <b>Başarıyla yüklendi!</b>\n\n📦 <code>{package}</code>", parse_mode="HTML"), bot_loop)
    except Exception:
        asyncio.run_coroutine_threadsafe(
            context.bot.send_message(chat_id,
                f"❌ <b>Yükleme başarısız</b>\n\n📦 <code>{package}</code>\n\n<i>Paket adını kontrol et.</i>",
                parse_mode="HTML"), bot_loop)


async def buy_premium(update, context):
    q = update.callback_query; await q.answer()
    kb = [[btn("1 Hafta — 15 ⭐", "premium_7", color="primary")],
          [btn("1 Ay — 40 ⭐", "premium_30", color="success")],
          [btn("1 Yıl — 100 ⭐", "premium_365", color="success")],
          [btn("Geri", "back_start", color="danger")]]
    await q.edit_message_text(
        "💎 <b>Premium Satın Al</b>\n\nSüre seç:",
        reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")


async def handle_premium_purchase(update, context):
    q = update.callback_query; await q.answer()
    uid = str(q.from_user.id)
    days = int(q.data.replace("premium_", ""))
    stars = 15 if days == 7 else (40 if days == 30 else 100)
    await context.bot.send_invoice(
        q.from_user.id, "Nixad Premium",
        f"{days} günlük premium üyelik.",
        f"premium_{uid}_{days}", "", "XTR",
        [{"label": "Premium", "amount": stars}])


async def pre_checkout(update, context):
    await update.pre_checkout_query.answer(ok=True)


async def successful_payment(update, context):
    msg = update.message
    parts = msg.successful_payment.invoice_payload.split("_")
    days = 0
    if len(parts) >= 3:
        target = parts[1]; days = int(parts[2])
        cur = global_state["premium"].get(target, 0)
        base = max(cur, time.time())
        global_state["premium"][target] = base + days * 86400
        save_state()
    await msg.reply_text(
        "🎉 <b>Ödeme Başarılı!</b>\n\n"
        f"💎 Premium aktifleştirildi.\n"
        f"📅 Süre: <b>{days} gün</b>\n\n"
        "✨ İyi kullanımlar!",
        reply_markup=InlineKeyboardMarkup([[btn("Ana Menü", "back_start", color="success")]]),
        parse_mode="HTML")


async def log_view(update, context):
    q = update.callback_query
    pk = q.data.replace("log_", "")
    if not owns_bot(q.from_user.id, pk):
        await q.answer("🚫 Bu bot sizin değil!", show_alert=True); return
    await q.answer()
    if pk not in running_procs:
        await q.answer("Bot yok.", show_alert=True); return
    try:
        content = Path(running_procs[pk]["log_path"]).read_text(encoding="utf-8", errors="ignore")[-2600:].strip()
    except Exception:
        content = "Log yok."
    safe = html.escape(content or "📭 Henüz log yok.")
    text = (
        "╔══════════════════════════╗\n"
        "║   <b>BOT LOGLARI</b> 📃      ║\n"
        "╚══════════════════════════╝\n\n"
        f"<code>{safe}</code>"
    )
    kb = [[btn("Kopyala", f"copylog_{pk}", color="primary"),
           btn("İndir", f"downloadlog_{pk}", color="success")],
          [btn("Temizle", f"clearlog_{pk}", color="primary")],
          [btn("Geri", "my_bots", color="danger")]]
    try: await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
    except Exception: pass


async def copylog_callback(update, context):
    q = update.callback_query
    pk = q.data.replace("copylog_", "")
    if not owns_bot(q.from_user.id, pk): return
    await q.answer("📋")
    try: c = Path(running_procs[pk]["log_path"]).read_text(encoding="utf-8", errors="ignore")[-3500:]
    except Exception: c = ""
    await context.bot.send_message(q.from_user.id,
        f"📋 <b>Log Kopyası</b>\n\n<code>{html.escape(c)}</code>", parse_mode="HTML")


async def downloadlog_callback(update, context):
    q = update.callback_query
    pk = q.data.replace("downloadlog_", "")
    if not owns_bot(q.from_user.id, pk): return
    await q.answer("📥")
    try: c = Path(running_procs[pk]["log_path"]).read_text(encoding="utf-8", errors="ignore")
    except Exception: c = ""
    tmp = DATA_DIR / f"log_{pk}_{int(time.time())}.txt"
    tmp.write_text(c or "Log yok", encoding="utf-8")
    try: await context.bot.send_document(q.from_user.id, str(tmp), filename=f"log_{pk}.txt", caption="📥 Bot Log")
    except Exception: pass
    finally:
        try: tmp.unlink(missing_ok=True)
        except Exception: pass


async def clear_log_callback(update, context):
    q = update.callback_query
    pk = q.data.replace("clearlog_", "")
    if not owns_bot(q.from_user.id, pk): return
    await q.answer("🧹")
    info = running_procs.get(pk)
    if info:
        try: Path(info["log_path"]).write_text("", encoding="utf-8")
        except Exception: pass
    try: await q.edit_message_text(
        "🧹 <b>Log temizlendi.</b>",
        reply_markup=InlineKeyboardMarkup([[btn("Botlarım", "my_bots", color="primary")]]), parse_mode="HTML")
    except Exception: pass


async def broadcast_worker(user_ids, text, context):
    success = 0; fail = 0
    for uid in user_ids:
        try:
            await context.bot.send_message(int(uid), text, parse_mode="HTML")
            success += 1
            await asyncio.sleep(0.05)
        except Exception: fail += 1
    try:
        await context.bot.send_message(ADMIN_ID,
            f"📢 <b>Duyuru Bitti</b>\n\n"
            f"✅ Başarılı: {success}\n"
            f"❌ Başarısız: {fail}",
            parse_mode="HTML")
    except Exception: pass


async def ref_command_btn(update, context):
    q = update.callback_query
    await q.answer()
    fake_msg = type('obj', (object,), {'message': q.message})()
    await ref_command(fake_msg, context)


async def trial_command_btn(update, context):
    q = update.callback_query
    await q.answer()
    fake_msg = type('obj', (object,), {'message': q.message})()
    await trial_command(fake_msg, context)


async def handle_text_router(update, context):
    user = update.effective_user
    if not user: return
    if not check_rate_limit(user.id, "text"): return
    if is_banned(user.id):
        await update.message.reply_text("🚫 <b>Hesabınız yasaklı.</b>", parse_mode="HTML"); return
    if global_state.get("maintenance") and user.id != ADMIN_ID:
        await update.message.reply_text("🔧 <b>Bakım modundayız.</b>", parse_mode="HTML"); return
    text = (update.message.text or "").strip()
    log_user_message(user, text)
    ud = context.user_data
    if ud.get("awaiting_ban_id"):
        if not is_owner(user.id): ud["awaiting_ban_id"] = False; return
        ud["awaiting_ban_id"] = False
        if text not in global_state["banned"]:
            global_state["banned"].append(text); save_state()
            audit_log(user.id, "ban_user", text)
        await update.message.reply_text(f"🚫 Banlandı: <code>{html.escape(text)}</code>", parse_mode="HTML"); return
    if ud.get("awaiting_unban_id"):
        if not is_owner(user.id): ud["awaiting_unban_id"] = False; return
        ud["awaiting_unban_id"] = False
        if text in global_state["banned"]:
            global_state["banned"].remove(text); save_state()
            audit_log(user.id, "unban_user", text)
            await update.message.reply_text(f"✅ Kaldırıldı: <code>{html.escape(text)}</code>", parse_mode="HTML")
        return
    if ud.get("awaiting_premium_id"):
        if not is_owner(user.id): ud["awaiting_premium_id"] = False; return
        ud["awaiting_premium_id"] = False
        await premium_duration_menu(update, context, text); return
    if ud.get("awaiting_pip_package"):
        ud["awaiting_pip_package"] = False
        threading.Thread(target=install_pip_bg, args=(text, update.effective_chat.id, context)).start()
        await update.message.reply_text(f"⏳ <b>Yükleniyor:</b> <code>{html.escape(text)}</code>...", parse_mode="HTML")
        return
    if ud.get("awaiting_search_user"):
        if not is_owner(user.id): ud["awaiting_search_user"] = False; return
        ud["awaiting_search_user"] = False
        query = text.strip().lstrip("@")
        found = []
        for uid, info in global_state.get("users", {}).items():
            uname = (info.get("username") or "").lower()
            fname = (info.get("first_name") or "").lower()
            if query.lower() in uname or query.lower() in fname or query == uid:
                found.append((uid, info))
        if not found:
            await update.message.reply_text("❌ Kullanıcı bulunamadı."); return
        lines = [f"🔍 <b>{len(found)} sonuç</b>\n"]
        for uid, info in found[:10]:
            prem = "💎" if is_premium(uid) else "👤"
            uname = info.get("username", "")
            un = f"@{uname}" if uname else "-"
            lines.append(f"{prem} <code>{uid}</code>\n┣ {html.escape(info.get('first_name', ''))}\n┗ {un}")
        await update.message.reply_text("\n".join(lines), parse_mode="HTML")
        return
    if ud.get("awaiting_broadcast"):
        if not is_owner(user.id): ud["awaiting_broadcast"] = False; return
        ud["awaiting_broadcast"] = False
        user_ids = list(global_state.get("users", {}).keys())
        await update.message.reply_text(f"📢 Duyuru gönderiliyor... ({len(user_ids)} kişi)")
        asyncio.create_task(broadcast_worker(user_ids, text, context))
        audit_log(user.id, "broadcast", text[:100])
        return
    if ud.get("awaiting_coupon"):
        if not is_owner(user.id): ud["awaiting_coupon"] = False; return
        ud["awaiting_coupon"] = False
        parts = text.split()
        if len(parts) < 3:
            await update.message.reply_text("❌ Format: <code>KOD GÜN ADET</code>", parse_mode="HTML"); return
        try:
            code = parts[0].upper()
            days = int(parts[1])
            maxu = int(parts[2])
        except Exception:
            await update.message.reply_text("❌ Sayısal değer hatalı."); return
        coupons = load_coupons()
        coupons[code] = {"days": days, "max_uses": maxu, "used_by": []}
        save_coupons(coupons)
        audit_log(user.id, "create_coupon", f"{code} {days}g x{maxu}")
        await update.message.reply_text(
            f"✅ <b>Kupon oluşturuldu</b>\n\n"
            f"🎟 Kod: <code>{code}</code>\n"
            f"📅 Süre: {days} gün\n"
            f"🔢 Limit: {maxu}",
            parse_mode="HTML")
        return
    if ud.get("awaiting_env_add"):
        pk = ud["awaiting_env_add"]
        ud["awaiting_env_add"] = False
        if not owns_bot(user.id, pk): return
        if "=" not in text:
            await update.message.reply_text("❌ Format: <code>KEY=VALUE</code>", parse_mode="HTML"); return
        k, v = text.split("=", 1)
        k, v = k.strip(), v.strip()
        if not k:
            await update.message.reply_text("❌ Anahtar boş olamaz."); return
        if pk in running_procs:
            if "env" not in running_procs[pk]: running_procs[pk]["env"] = {}
            running_procs[pk]["env"][k] = v
        if pk in global_state.get("active_bots", {}):
            if "env" not in global_state["active_bots"][pk]:
                global_state["active_bots"][pk]["env"] = {}
            global_state["active_bots"][pk]["env"][k] = v
        save_state()
        await update.message.reply_text(
            f"✅ <b>Değişken eklendi</b>\n\n<code>{html.escape(k)}={html.escape(v)}</code>\n\n"
            f"<i>Yeniden başlatınca uygulanır.</i>", parse_mode="HTML")
        return
    await update.message.reply_text(
        "ℹ️ <b>Menüyü açmak için:</b> /start", parse_mode="HTML")


async def handle_document(update, context):
    user = update.effective_user
    if not user: return
    if is_banned(user.id):
        await update.message.reply_text("🚫 <b>Yasaklısınız.</b>", parse_mode="HTML"); return
    if global_state.get("maintenance") and user.id != ADMIN_ID:
        await update.message.reply_text("🔧 <b>Bakım.</b>", parse_mode="HTML"); return
    if not has_required_tag(user):
        await send_name_tag_message(update, context); return
    doc = update.message.document
    if not doc.file_name.endswith(".py"):
        await update.message.reply_text("⚠️ <b>Sadece .py dosyaları</b>\n\nPython bot dosyası gönder.", parse_mode="HTML"); return

    fs = doc.file_size or 0
    fmb = fs / (1024 * 1024)
    prem = is_premium(user.id)
    limit = PREMIUM_FILE_LIMIT if prem else STANDARD_FILE_LIMIT
    lmb = limit // (1024 * 1024)
    if not prem and fs > STANDARD_FILE_LIMIT:
        await update.message.reply_text(
            f"⚠️ <b>Dosya çok büyük</b>\n\n"
            f"📦 Boyut: <b>{fmb:.2f} MB</b>\n"
            f"📉 Limit: <b>{lmb} MB</b>\n\n"
            f"💎 <b>Premium</b> ile 10 MB'a kadar yükleyebilirsin!",
            reply_markup=InlineKeyboardMarkup([[btn("Premium Al", "premium_features", color="success")],
                                                [btn("Geri", "back_start", color="danger")]]),
            parse_mode="HTML")
        return
    if prem and fs > PREMIUM_FILE_LIMIT:
        await update.message.reply_text(f"⚠️ Limit: {fmb:.2f}/{lmb} MB", parse_mode="HTML"); return
    if user.id != ADMIN_ID:
        cur = get_user_bot_count(user.id); lim = get_user_bot_limit(user.id)
        if cur >= lim and not context.user_data.get("pending_update_target_pk"):
            await update.message.reply_text(
                f"⚠️ <b>Bot limitiniz dolu</b>\n\n📊 {cur}/{lim}\n\n"
                f"💎 Premium ile 10 bota kadar çıkabilirsin!",
                reply_markup=InlineKeyboardMarkup([[btn("Premium Al", "premium_features", color="success")]]),
                parse_mode="HTML")
            return

    file = await context.bot.get_file(doc.file_id)
    tmp = DATA_DIR / f"tmp_{user.id}_{int(time.time())}.py"
    await file.download_to_drive(tmp)
    code = tmp.read_text(encoding="utf-8", errors="ignore")

    findings, _ = scan_code(code)
    if findings and user.id != ADMIN_ID:
        context.user_data.pop("pending_update_target_pk", None)
        try: tmp.unlink(missing_ok=True)
        except Exception: pass
        if str(user.id) not in global_state["banned"]:
            global_state["banned"].append(str(user.id)); save_state()
        log_security({"user_id": str(user.id), "file_name": doc.file_name, "reason": ", ".join(findings[:3])})
        audit_log(user.id, "malicious_file", f"{doc.file_name} {findings[:2]}")
        try:
            await context.bot.send_message(ADMIN_ID,
                f"🚨 <b>Zararlı Dosya!</b>\n👤 <code>{user.id}</code>\n📄 {html.escape(doc.file_name)}\n⚠ {', '.join(findings[:3])}",
                parse_mode="HTML")
        except Exception: pass
        await update.message.reply_text(
            "🚫 <b>Güvenlik İhlali!</b>\n\n"
            "Dosyada zararlı kod tespit edildi.\n"
            "Hesabınız yasaklandı.", parse_mode="HTML")
        return

    if prem and user.id != ADMIN_ID:
        forb = scan_forbidden_modules(code)
        if forb:
            context.user_data.pop("pending_update_target_pk", None)
            try: tmp.unlink(missing_ok=True)
            except Exception: pass
            v = global_state["violations"].get(str(user.id), 0) + 1
            global_state["violations"][str(user.id)] = v
            save_state()
            if v >= MAX_VIOLATIONS_BEFORE_BAN:
                if str(user.id) not in global_state["banned"]:
                    global_state["banned"].append(str(user.id)); save_state()
                await update.message.reply_text(f"🚫 <b>Çok fazla ihlal ({v})</b>\n\nHesabınız yasaklandı.", parse_mode="HTML")
            else:
                await update.message.reply_text(
                    f"🚫 <b>Yasaklı Modül!</b>\n\n"
                    f"⚠️ Tespit: <code>{', '.join(forb)}</code>\n\n"
                    f"🔢 İhlal: <b>{v}/{MAX_VIOLATIONS_BEFORE_BAN}</b>",
                    parse_mode="HTML")
            return

    if prem and user.id != ADMIN_ID:
        threading.Thread(target=auto_install_for_premium,
                         args=(code, user.id, update.effective_chat.id, context)).start()

    tm = re.search(r"(\d{6,12}:[A-Za-z0-9_-]{30,50})", code)
    token = tm.group(1) if tm else "Bulunamadı"
    buname = "yok"
    if token != "Bulunamadı":
        try:
            me = requests.get(f"https://api.telegram.org/bot{token}/getMe", timeout=5).json()
            if me.get("ok"): buname = me["result"].get("username", "yok")
        except Exception: pass

    bname = doc.file_name.replace(".py", "")
    target_pk = context.user_data.pop("pending_update_target_pk", None)
    is_upd = bool(target_pk) and owns_bot(user.id, target_pk)
    rid = f"req_{user.id}_{int(time.time() * 1000)}"
    PENDING_APPROVALS[rid] = {"mode": "update" if is_upd else "create",
                               "target_pk": target_pk, "user_id": user.id,
                               "name": user.first_name or "", "username": user.username or "yok",
                               "token": token, "bot_name": bname, "bot_username": buname,
                               "code": code, "file_name": doc.file_name}

    badge = "🔄 <b>GÜNCELLEME</b>" if is_upd else "🚨 <b>YENİ BOT</b>"
    admin_text = (
        f"{badge}\n\n"
        f"👤 <b>Kullanıcı:</b> {html.escape(user.first_name or '')}\n"
        f"🆔 <b>ID:</b> <code>{user.id}</code>\n"
        f"📄 <b>Dosya:</b> {html.escape(doc.file_name)}\n"
        f"🏷 <b>Bot:</b> @{html.escape(buname)}\n"
        f"🔑 <b>Token:</b> <code>{mask_token(token)}</code>"
    )
    ap = f"approveupd_{rid}" if is_upd else f"approve_{rid}"
    rj = f"rejectupd_{rid}" if is_upd else f"reject_{rid}"
    kb = [[btn("Onayla", ap, color="success"),
           btn("Reddet", rj, color="danger")]]
    try:
        await context.bot.send_document(ADMIN_ID, str(tmp), caption=admin_text,
                                         reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
    except Exception:
        await context.bot.send_message(ADMIN_ID, admin_text,
                                        reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")

    await update.message.reply_text(
        "✅ <b>Dosya alındı!</b>\n\n"
        "⏳ Admin onayı bekleniyor...\n"
        "🔔 Onaylanınca bilgilendirileceksin.", parse_mode="HTML")


async def _replace_msg(q, text):
    if q.message and q.message.caption is not None:
        try:
            await q.edit_message_caption(caption=text, reply_markup=None, parse_mode="HTML"); return
        except Exception: pass
    try: await q.edit_message_text(text, reply_markup=None, parse_mode="HTML")
    except Exception: pass


async def handle_admin_approval(update, context):
    q = update.callback_query
    await q.answer()
    if not is_owner(q.from_user.id): return
    data = q.data
    if data.startswith("approveupd_"):
        rid = data.replace("approveupd_", "")
        req = PENDING_APPROVALS.get(rid)
        if not req: await _replace_msg(q, "✅ Zaten işlendi."); return
        apply_approved_bot_update(req["target_pk"], req["token"], req["code"],
                                   req["bot_name"], req["bot_username"], req["file_name"],
                                   req["name"], str(req["user_id"]))
        try: await context.bot.send_message(int(req["user_id"]),
            "🔄 <b>Bot güncellendi!</b>\n\n🟢 Çalışıyor", parse_mode="HTML")
        except Exception: pass
        audit_log(q.from_user.id, "approve_update", f"{req['target_pk']} {req['file_name']}")
        await _replace_msg(q, f"✅ Onaylandı: {html.escape(req['file_name'])}")
        del PENDING_APPROVALS[rid]
    elif data.startswith("rejectupd_"):
        rid = data.replace("rejectupd_", "")
        req = PENDING_APPROVALS.get(rid)
        if not req: await _replace_msg(q, "❌ Zaten."); return
        try: await context.bot.send_message(int(req["user_id"]),
            f"❌ <b>Güncelleme reddedildi</b>\n\n📄 {html.escape(req['file_name'])}", parse_mode="HTML")
        except Exception: pass
        audit_log(q.from_user.id, "reject_update", f"{req['file_name']}")
        await _replace_msg(q, f"❌ {html.escape(req['file_name'])}")
        del PENDING_APPROVALS[rid]
    elif data.startswith("approve_"):
        rid = data.replace("approve_", "")
        req = PENDING_APPROVALS.get(rid)
        if not req: await _replace_msg(q, "✅ Zaten."); return
        start_bot_process(str(req["user_id"]), req["token"], req["code"],
                           req["bot_name"], req["bot_username"], req["file_name"], req["name"])
        try: await context.bot.send_message(int(req["user_id"]),
            f"🎉 <b>Bot onaylandı!</b>\n\n"
            f"🏷 @{html.escape(req['bot_username'])}\n"
            f"🟢 Çalışıyor\n\n"
            f"📊 Botlarım menüsünden yönetebilirsin.",
            parse_mode="HTML")
        except Exception: pass
        audit_log(q.from_user.id, "approve_bot", f"{req['file_name']}")
        await _replace_msg(q, f"✅ {html.escape(req['file_name'])}")
        del PENDING_APPROVALS[rid]
    elif data.startswith("reject_"):
        rid = data.replace("reject_", "")
        req = PENDING_APPROVALS.get(rid)
        if not req: await _replace_msg(q, "❌ Zaten."); return
        try: await context.bot.send_message(int(req["user_id"]),
            f"❌ <b>Bot reddedildi</b>\n\n📄 {html.escape(req['file_name'])}", parse_mode="HTML")
        except Exception: pass
        audit_log(q.from_user.id, "reject_bot", f"{req['file_name']}")
        await _replace_msg(q, f"❌ {html.escape(req['file_name'])}")
        del PENDING_APPROVALS[rid]


def apply_approved_bot_update(target_pk, new_token, new_code, new_bname, new_b_username, new_f_name, u_fullname, uid):
    existing = running_procs.get(target_pk) or global_state.get("active_bots", {}).get(target_pk) or {}
    final_token = new_token if new_token != "Bulunamadı" else existing.get("token", "")
    if target_pk in running_procs: stop_bot_process(target_pk, remove_state=False)
    return start_bot_process(uid, final_token, new_code,
                              new_bname or existing.get("name", "Bot"),
                              new_b_username if new_b_username != "yok" else existing.get("username", "yok"),
                              new_f_name or existing.get("file_name", "bot.py"),
                              u_fullname or existing.get("user_fullname", ""), proc_key=target_pk)


def restore_bots():
    for pk, info in global_state.get("active_bots", {}).items():
        try:
            start_bot_process(info["user_id"], info["token"], info["code"],
                                info["name"], info["username"], info["file_name"],
                                info.get("user_fullname", ""), proc_key=pk,
                                env_vars=info.get("env", {}))
        except Exception: pass


def run_async_loop(loop):
    asyncio.set_event_loop(loop)
    loop.run_until_complete(application.initialize())
    loop.run_until_complete(application.start())
    loop.run_until_complete(application.updater.start_polling())
    restore_bots()
    loop.run_forever()


application.add_handler(CommandHandler("start", start_command))
application.add_handler(CommandHandler("yardim", help_menu))
application.add_handler(CommandHandler("help", help_menu))
application.add_handler(CommandHandler("myid", myid_command))
application.add_handler(CommandHandler("premium", premium_status_command))
application.add_handler(CommandHandler("trial", trial_command))
application.add_handler(CommandHandler("ref", ref_command))
application.add_handler(CommandHandler("redeem", redeem_command))
application.add_handler(CommandHandler("etiket", etiket_command))

application.add_handler(CallbackQueryHandler(check_join_callback, pattern="^check_join$"))
application.add_handler(CallbackQueryHandler(check_tag_callback, pattern="^check_tag$"))
application.add_handler(CallbackQueryHandler(tag_status_callback, pattern="^tag_status$"))
application.add_handler(CallbackQueryHandler(admin_panel, pattern="^admin_panel$"))
application.add_handler(CallbackQueryHandler(stats_view, pattern="^stats_view$"))
application.add_handler(CallbackQueryHandler(toggle_maintenance_callback, pattern="^toggle_maintenance$"))
application.add_handler(CallbackQueryHandler(ban_user_menu, pattern="^ban_user$"))
application.add_handler(CallbackQueryHandler(unban_user_menu, pattern="^unban_user$"))
application.add_handler(CallbackQueryHandler(give_premium_menu, pattern="^give_premium$"))
application.add_handler(CallbackQueryHandler(admin_users_menu, pattern="^admin_users$"))
application.add_handler(CallbackQueryHandler(admin_search_user_menu, pattern="^admin_search_user$"))
application.add_handler(CallbackQueryHandler(admin_broadcast_menu, pattern="^admin_broadcast$"))
application.add_handler(CallbackQueryHandler(admin_coupons_menu, pattern="^admin_coupons$"))
application.add_handler(CallbackQueryHandler(admin_new_coupon_menu, pattern="^admin_new_coupon$"))
application.add_handler(CallbackQueryHandler(admin_audit_menu, pattern="^admin_audit$"))
application.add_handler(CallbackQueryHandler(admin_backup, pattern="^admin_backup$"))
application.add_handler(CallbackQueryHandler(my_bots, pattern="^my_bots$"))
application.add_handler(CallbackQueryHandler(restart_bot_callback, pattern="^restart_"))
application.add_handler(CallbackQueryHandler(delete_bot, pattern="^del_"))
application.add_handler(CallbackQueryHandler(zip_bot_callback, pattern="^zip_"))
application.add_handler(CallbackQueryHandler(bot_env_menu, pattern="^env_"))
application.add_handler(CallbackQueryHandler(add_env_menu, pattern="^addenv_"))
application.add_handler(CallbackQueryHandler(clear_env_callback, pattern="^clearenv_"))
application.add_handler(CallbackQueryHandler(pip_menu, pattern="^pip_menu$"))
application.add_handler(CallbackQueryHandler(help_menu, pattern="^help_menu$"))
application.add_handler(CallbackQueryHandler(about_menu, pattern="^about_menu$"))
application.add_handler(CallbackQueryHandler(my_profile, pattern="^my_profile$"))
application.add_handler(CallbackQueryHandler(upload_help, pattern="^upload_help$"))
application.add_handler(CallbackQueryHandler(templates_menu, pattern="^templates_menu$"))
application.add_handler(CallbackQueryHandler(template_download, pattern="^tmpl_"))
application.add_handler(CallbackQueryHandler(premium_features_view, pattern="^premium_features$"))
application.add_handler(CallbackQueryHandler(buy_premium, pattern="^buy_premium$"))
application.add_handler(CallbackQueryHandler(handle_premium_purchase, pattern="^premium_"))
application.add_handler(CallbackQueryHandler(ref_command_btn, pattern="^ref_menu$"))
application.add_handler(CallbackQueryHandler(trial_command_btn, pattern="^trial_start$"))

async def gp7(u, c): await execute_give_premium(u, c, 7)
async def gp30(u, c): await execute_give_premium(u, c, 30)
async def gp365(u, c): await execute_give_premium(u, c, 365)
application.add_handler(CallbackQueryHandler(gp7, pattern="^give_prem_7$"))
application.add_handler(CallbackQueryHandler(gp30, pattern="^give_prem_30$"))
application.add_handler(CallbackQueryHandler(gp365, pattern="^give_prem_365$"))

application.add_handler(CallbackQueryHandler(log_view, pattern="^log_"))
application.add_handler(CallbackQueryHandler(copylog_callback, pattern="^copylog_"))
application.add_handler(CallbackQueryHandler(downloadlog_callback, pattern="^downloadlog_"))
application.add_handler(CallbackQueryHandler(clear_log_callback, pattern="^clearlog_"))
application.add_handler(CallbackQueryHandler(show_main_menu, pattern="^back_start$"))
application.add_handler(CallbackQueryHandler(handle_admin_approval, pattern="^(approveupd_|rejectupd_|approve_|reject_)"))

application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_router))
application.add_handler(MessageHandler(filters.Document.ALL, handle_document))
application.add_handler(PreCheckoutQueryHandler(pre_checkout))
application.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment))


if __name__ == "__main__":
    bot_thread = threading.Thread(target=run_async_loop, args=(bot_loop,), daemon=True)
    bot_thread.start()
    time.sleep(2)
    logger.info("🚀 Polling modu baslatiliyor...")
    force_delete_webhook()
    time.sleep(1)
    logger.info("🌐 Sunucu 8080 portunda")
    serve(flask_app, host="0.0.0.0", port=PORT, threads=2)
