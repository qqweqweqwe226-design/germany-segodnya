# -*- coding: utf-8 -*-
"""
Перенос активных участников между ТВОИМИ чатами по списку пар.

Настройки: data/transfer_pairs.json (меняется из бот-панели, раздел «🔁 Перенос людей»):
  {"paused": false,
   "accounts": {"MAIN": {"daily_max": 20}},
   "pairs": [{"id": "hamburg", "account": "MAIN", "source": "-100…", "source_title": "У нас в Гамбурге",
              "target": "-100…", "target_title": "Гамбург сегодня", "enabled": true}]}
  source/target: ID чата (так пишет панель), @username, ссылка или название.

Аккаунты: секрет TG_SESSION (аккаунт MAIN) или TG_SESSION_<ИМЯ> (остальные). Общие: TG_API_ID, TG_API_HASH.
Новый аккаунт подхватывается сам, достаточно добавить секрет.

Какие чаты можно использовать:
  * свои: хотя бы один из подключённых аккаунтов там админ или владелец;
  * аккаунт, который переносит, сам админом быть НЕ обязан: ему нужно состоять в источнике
    и иметь право «Добавлять участников» в цели (в группе это может быть разрешено всем участникам);
  * чужие чаты, где ни один твой аккаунт не админ, не берутся.
Темп (встроен): у аккаунта не больше 20 человек в день, лимит делится на все его пары; паузы 2–7 минут;
работа 9:00–22:00 по Берлину; FloodWait — ждём; PEER_FLOOD — пауза 3 дня и лимит вдвое; после 3 раз —
стоп (снимается кнопкой «Сбросить стоп» в панели).

Режимы: TRANSFER_MODE=run (по умолчанию) или check (только проверить пары и обновить список чатов).
Панель управляет вживую: перед каждым добавлением скрипт читает свежий data/transfer_pairs.json
из репозитория, поэтому «Остановить» и пауза пары срабатывают в течение нескольких минут.

Прогресс (ID людей) — только в кэше Actions (data/transfer/), в репозиторий не попадает.
Сводка без личных данных — data/transfer_status.json (коммитится, её показывает панель).
"""
import asyncio
import html
import json
import os
import random
import subprocess
import time
import urllib.request
from contextlib import AsyncExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from telethon import TelegramClient, utils
from telethon.errors import (
    ChatAdminRequiredError, FloodWaitError, PeerFloodError, UserAlreadyParticipantError,
    UserBannedInChannelError, UserChannelsTooMuchError, UserKickedError,
    UserNotMutualContactError, UserPrivacyRestrictedError,
)
from telethon.sessions import StringSession
from telethon.tl.functions.channels import InviteToChannelRequest
from telethon.tl.functions.messages import AddChatUserRequest
from telethon.tl.types import Channel, Chat, User

TZ = ZoneInfo("Europe/Berlin")
DATA = Path("data")
CONFIG = DATA / "transfer_pairs.json"
STATUS = DATA / "transfer_status.json"
STATE_DIR = DATA / "transfer"

HARD_MAX = 20            # потолок на аккаунт в день, выше панель не даст
DAILY_START = 8
DAILY_STEP = 2
DAILY_MIN = 5
DAYS_BACK = 30
MAX_MESSAGES = 5000
ACTIVE_FROM, ACTIVE_TO = 9, 22
DELAY_MIN, DELAY_MAX = 120, 420
MAX_WINDOW_H = float(os.getenv("MAX_WINDOW_H", "5"))
PEER_FLOOD_PAUSE_DAYS = 3
MAX_PEER_FLOODS = 3
MAX_CHATS = 80           # сколько своих чатов показывать в панели
LIVE_EVERY = 120         # как часто (сек) перечитывать настройки из репозитория
PUSH_EVERY = 30 * 60     # как часто коммитить сводку во время работы

MODE = (os.getenv("TRANSFER_MODE") or "run").strip().lower()
GIT_PUSH = os.getenv("TRANSFER_GIT") == "1"

DEFAULT_CONFIG = {
    "paused": False,
    "accounts": {"MAIN": {"daily_max": HARD_MAX}},
    "pairs": [{"id": "hamburg", "account": "MAIN", "source": "У нас в Гамбурге",
               "target": "Гамбург сегодня", "enabled": True}],
}


def now():
    return datetime.now(TZ)


def log(acc, text):
    print(f"{now():%Y-%m-%d %H:%M:%S}  [{acc}] {text}", flush=True)


def rj(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


def wj(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def label(u: User) -> str:
    name = " ".join(filter(None, [u.first_name, u.last_name])) or "—"
    return f"@{u.username}" if u.username else f"{name} (id {u.id})"


def secret_name(acc):
    return "TG_SESSION" if acc == "MAIN" else f"TG_SESSION_{acc}"


def session_for(acc):
    return (os.getenv(secret_name(acc)) or "").strip() or None


def norm_config(cfg):
    cfg = dict(cfg or {})
    cfg.setdefault("paused", False)
    cfg.setdefault("accounts", {})
    cfg.setdefault("pairs", [])
    return cfg


def known_accounts(cfg):
    """Аккаунты из настроек + все, для которых есть секрет TG_SESSION / TG_SESSION_<ИМЯ>."""
    accs = list(cfg["accounts"])
    if os.getenv("TG_SESSION") and "MAIN" not in accs:
        accs.insert(0, "MAIN")
    for k in sorted(os.environ):
        if k.startswith("TG_SESSION_") and os.environ[k].strip():
            name = k[len("TG_SESSION_"):]
            if name and name not in accs:
                accs.append(name)
    for p in cfg["pairs"]:
        if p.get("account") and p["account"] not in accs:
            accs.append(p["account"])
    return accs


# ---------------- связь с панелью ----------------
def remote_config():
    """Свежие настройки прямо из репозитория (панель могла нажать «Остановить» после старта)."""
    tok, repo = os.getenv("GITHUB_TOKEN"), os.getenv("GITHUB_REPOSITORY")
    if not (tok and repo):
        return None
    ref = os.getenv("GITHUB_REF_NAME", "main")
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/contents/data/transfer_pairs.json?ref={ref}",
        headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github.raw+json",
                 "User-Agent": "transfer", "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return norm_config(json.loads(r.read()))
    except Exception as e:
        print("  ! не прочитал настройки из репозитория:", e, flush=True)
        return None


class Live:
    def __init__(self, cfg):
        self.cfg, self.at = cfg, time.monotonic()

    async def get(self):
        if time.monotonic() - self.at >= LIVE_EVERY:
            self.at = time.monotonic()
            c = await asyncio.to_thread(remote_config)
            if c:
                self.cfg = c
        return self.cfg

    def pair_on(self, pid):
        p = next((p for p in self.cfg["pairs"] if p.get("id") == pid), None)
        return bool(p and p.get("enabled", True))


def owner_id():
    oid = os.getenv("OWNER_ID") or rj(DATA / "promo_state.json", {}).get("owner_id")
    try:
        return int(oid) if oid else None
    except ValueError:
        return None


def notify(text):
    tok, oid = os.getenv("TELEGRAM_BOT_TOKEN"), owner_id()
    if not tok or not oid:
        return
    body = json.dumps({"chat_id": oid, "text": text[:4000], "parse_mode": "HTML",
                       "link_preview_options": {"is_disabled": True},
                       "reply_markup": {"inline_keyboard": [[{"text": "🔁 Открыть перенос", "callback_data": "t:home"}]]}})
    req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/sendMessage", data=body.encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=20).read()
    except Exception as e:
        print("  ! уведомление не ушло:", e, flush=True)


_last_push = [0.0]


def push_status(force=False):
    """Коммит сводки, чтобы панель видела ход работы (не чаще раза в 30 минут, в конце — всегда)."""
    if not GIT_PUSH or (not force and time.monotonic() - _last_push[0] < PUSH_EVERY):
        return
    _last_push[0] = time.monotonic()

    def git(*a):
        return subprocess.run(["git", *a], capture_output=True, text=True)

    git("add", str(STATUS))
    if git("diff", "--cached", "--quiet").returncode == 0:
        return
    git("commit", "-q", "-m", f"Перенос: сводка {now():%d.%m %H:%M}")
    for _ in range(3):
        if git("pull", "--rebase", "--autostash", "-q").returncode == 0 and git("push", "-q").returncode == 0:
            return
        time.sleep(5)
    print("  ! сводку не удалось отправить в репозиторий", flush=True)


# ---------------- чаты ----------------
def is_admin_entity(e):
    return bool(getattr(e, "creator", False) or getattr(e, "admin_rights", None))


def can_invite(e):
    if getattr(e, "creator", False):
        return True
    ar = getattr(e, "admin_rights", None)
    if ar is not None:
        return bool(getattr(ar, "invite_users", False))
    if isinstance(e, Channel) and getattr(e, "broadcast", False):
        return False                       # в канал добавляют только админы
    dbr = getattr(e, "default_banned_rights", None)
    return not (dbr and getattr(dbr, "invite_users", False))


def kind_of(e):
    return "channel" if isinstance(e, Channel) and getattr(e, "broadcast", False) else "group"


async def scan(client):
    """Все группы и каналы аккаунта: {id: {title, kind, adm, inv, entity}}."""
    chats = {}
    async for d in client.iter_dialogs():
        e = d.entity
        if not isinstance(e, (Channel, Chat)):
            continue
        if getattr(e, "left", False) or getattr(e, "deactivated", False) or getattr(e, "migrated_to", None):
            continue
        chats[d.id] = {"title": d.name or str(d.id), "kind": kind_of(e),
                       "adm": is_admin_entity(e), "inv": can_invite(e), "entity": e}
    return chats


async def find_chat(client, chats, ref):
    """ID чата среди чатов аккаунта по ID / @username / ссылке / названию."""
    ref = str(ref or "").strip()
    if not ref:
        raise ValueError("не указан чат")
    if ref.lstrip("-").isdigit():
        if int(ref) in chats:
            return int(ref)
        raise ValueError(f"аккаунт не состоит в чате {ref}")
    if ref.startswith(("@", "http", "t.me")):
        try:
            cid = utils.get_peer_id(await client.get_entity(ref))
        except Exception as e:
            raise ValueError(f"«{ref}» не открывается: {e}")
        if cid in chats:
            return cid
        raise ValueError(f"аккаунт не состоит в «{ref}»")
    want = ref.casefold()
    exact = [i for i, c in chats.items() if c["title"].casefold().strip() == want]
    found = exact or [i for i, c in chats.items() if want in c["title"].casefold()]
    if len(found) == 1:
        return found[0]
    if not found:
        raise ValueError(f"«{ref}» нет среди чатов аккаунта")
    raise ValueError(f"под «{ref}» подходит несколько чатов, выбери кнопкой в панели")


def pair_problem(acc, src, dst, chats, mine):
    s, d = chats[src], chats[dst]
    if src == dst:
        return "источник и цель — один и тот же чат"
    for cid, c in ((src, s), (dst, d)):
        if cid not in mine:
            return f"«{c['title']}» — не твой чат: ни один подключённый аккаунт там не админ"
    if s["kind"] == "channel":
        return f"«{s['title']}» — канал, в нём не видно, кто пишет. Источником может быть только группа"
    if not d["inv"]:
        return (f"у аккаунта {acc} нет права добавлять людей в «{d['title']}». "
                "Выдай ему «Добавлять участников» (или сделай админом)")
    return None


async def collect_active(client, source):
    since = datetime.now(timezone.utc) - timedelta(days=DAYS_BACK)
    users = {}
    async for msg in client.iter_messages(source, limit=MAX_MESSAGES):
        if msg.date < since:
            break
        s = await msg.get_sender()
        if isinstance(s, User) and not s.bot and not s.deleted and not s.is_self:
            users[s.id] = s
    return users


async def add_user(client, target, user):
    if isinstance(target, Channel):
        res = await client(InviteToChannelRequest(target, [user]))
        if getattr(res, "missing_invitees", None):
            raise UserPrivacyRestrictedError(request=None)
    elif isinstance(target, Chat):
        await client(AddChatUserRequest(target.id, user, fwd_limit=50))
    else:
        raise ValueError("цель — не группа и не канал")


# ---------------- состояние ----------------
def migrate_old():
    """Перенос прогресса старого tg_transfer.py (Гамбург) в новый формат."""
    old = STATE_DIR / "progress.json"
    if not old.exists() or (STATE_DIR / "pair_hamburg.json").exists():
        return
    o = rj(old, {})
    wj(STATE_DIR / "pair_hamburg.json", {"done": o.get("done", []), "failed": o.get("failed", {})})
    wj(STATE_DIR / "acc_MAIN.json", {k: o.get(k) for k in
                                     ("daily_limit", "day", "added_today", "errors_today", "pause_until", "peer_floods")
                                     if k in o})


def roll_day(a, cap):
    today = now().date().isoformat()
    a.setdefault("daily_limit", min(DAILY_START, cap))
    if a.get("day") != today:
        if a.get("day") and not a.get("errors_today") and a.get("added_today", 0) >= a["daily_limit"]:
            a["daily_limit"] += DAILY_STEP
        a.update(day=today, added_today=0, errors_today=0)
    a["daily_limit"] = max(DAILY_MIN, min(a["daily_limit"], cap, HARD_MAX))


def apply_reset(a, acc_cfg):
    """Кнопка «Сбросить стоп» в панели: снимает паузу/стоп после PEER_FLOOD, лимит с минимума."""
    r = acc_cfg.get("reset_at")
    if r and r != a.get("reset_seen"):
        a.update(peer_floods=0, pause_until=None, daily_limit=DAILY_MIN, reset_seen=r)
        return True
    return False


# ---------------- работа аккаунта ----------------
async def run_account(acc, client, chats, plan, cfg, status, live, summary):
    st_acc = status["accounts"].setdefault(acc, {})
    apath = STATE_DIR / f"acc_{acc}.json"
    a = rj(apath, {})
    acc_cfg = cfg["accounts"].get(acc, {})
    cap = int(acc_cfg.get("daily_max", HARD_MAX))
    if apply_reset(a, acc_cfg):
        log(acc, "стоп сброшен из панели")
    roll_day(a, cap)

    def publish(state):
        st_acc.update(status=state, daily_limit=a["daily_limit"], added_today=a["added_today"],
                      day=a["day"], pause_until=a.get("pause_until"), peer_floods=a.get("peer_floods", 0))
        wj(apath, a)
        wj(STATUS, status)

    if a.get("peer_floods", 0) >= MAX_PEER_FLOODS:
        return publish("остановлен: много PEER_FLOOD")
    if a.get("pause_until") and now() < datetime.fromisoformat(a["pause_until"]):
        return publish("пауза после PEER_FLOOD")
    a["pause_until"] = None

    work = []
    for p, src, dst in plan:
        ps = status["pairs"].setdefault(p["id"], {})
        pfile = STATE_DIR / f"pair_{p['id']}.json"
        pstate = rj(pfile, {"done": [], "failed": {}})
        if pstate.get("day") != a["day"]:
            pstate.update(day=a["day"], today=0)
        try:
            already = {u.id async for u in client.iter_participants(chats[dst]["entity"])}
        except Exception as e:
            log(acc, f"{p['id']}: список участников цели не читается ({type(e).__name__}), проверю при добавлении")
            already = set()
        try:
            active = await collect_active(client, chats[src]["entity"])
        except Exception as e:
            ps.update(status=f"не читается история «{chats[src]['title']}»: {type(e).__name__}"[:200], ok=False)
            continue
        done = set(pstate["done"])
        queue = [u for uid, u in active.items()
                 if uid not in already and uid not in done and str(uid) not in pstate["failed"]]
        random.shuffle(queue)
        ps.update(status="работает", ok=True, active=len(active), queue=len(queue), done=len(done),
                  failed=len(pstate["failed"]), today=pstate.get("today", 0))
        log(acc, f"{p['id']}: активных {len(active)}, в очереди {len(queue)}")
        if queue:
            work.append([p, chats[dst]["entity"], queue, pstate, pfile, ps])
        else:
            ps["status"] = "ждёт: новых людей нет"

    left = a["daily_limit"] - a["added_today"]
    if not work or left <= 0:
        for w in work:
            w[5]["status"] = "ждёт: лимит аккаунта на сегодня выполнен"
        return publish("лимит на сегодня выполнен" if left <= 0 else "ждёт: очередь пуста")

    def finish_pairs(text):
        for w in work:
            if w[5].get("status") == "работает":
                w[5]["status"] = text

    # чередуем пары, чтобы лимит делился между ними
    order = []
    while any(w[2] for w in work) and len(order) < left:
        for w in work:
            if w[2] and len(order) < left:
                order.append((w, w[2].pop(0)))
    end = now().replace(hour=ACTIVE_TO, minute=0, second=0, microsecond=0)
    window = max(600, min((end - now()).total_seconds(), MAX_WINDOW_H * 3600))
    spread = window / max(1, len(order))
    publish("работает")
    push_status(force=True)

    for (p, dst, _, pstate, pfile, ps), user in order:
        if now().hour >= ACTIVE_TO:
            break
        lc = await live.get()
        if lc.get("paused"):
            log(acc, "остановлено из панели")
            finish_pairs("остановлен из панели")
            return publish("остановлен из панели")
        if not live.pair_on(p["id"]):
            ps.update(status="на паузе", ok=None)
            continue
        try:
            await add_user(client, dst, user)
            a["added_today"] += 1
            pstate["done"].append(user.id)
            pstate["today"] = pstate.get("today", 0) + 1
            summary[p["id"]] = summary.get(p["id"], 0) + 1
            ps.update(done=len(pstate["done"]), today=pstate["today"], queue=max(0, ps.get("queue", 1) - 1),
                      last=now().isoformat(timespec="minutes"))
            log(acc, f"{p['id']}: [+] {label(user)} ({a['added_today']}/{a['daily_limit']})")
        except FloodWaitError as e:
            a["errors_today"] = a.get("errors_today", 0) + 1
            log(acc, f"FloodWait {e.seconds} с")
            if e.seconds > 3600:
                publish("FloodWait, продолжит завтра")
                break
            await asyncio.sleep(e.seconds + random.randint(60, 300))
            continue
        except PeerFloodError:
            a["peer_floods"] = a.get("peer_floods", 0) + 1
            a["errors_today"] = a.get("errors_today", 0) + 1
            a["daily_limit"] = max(DAILY_MIN, a["daily_limit"] // 2)
            a["pause_until"] = (now() + timedelta(days=PEER_FLOOD_PAUSE_DAYS,
                                                  hours=random.randint(0, 12))).isoformat()
            log(acc, f"PEER_FLOOD #{a['peer_floods']} — пауза до {a['pause_until'][:16]}")
            wj(pfile, pstate)
            stop = a["peer_floods"] >= MAX_PEER_FLOODS
            finish_pairs("аккаунт на паузе после PEER_FLOOD")
            notify(f"⚠️ Перенос: Telegram ограничил аккаунт <b>{html.escape(acc)}</b> (PEER_FLOOD #{a['peer_floods']}).\n"
                   + ("Аккаунт остановлен совсем. Подожди неделю, потом «Сбросить стоп» в панели."
                      if stop else f"Пауза до {a['pause_until'][8:10]}.{a['pause_until'][5:7]}, лимит снижен до {a['daily_limit']}."))
            return publish("остановлен: много PEER_FLOOD" if stop else "пауза после PEER_FLOOD")
        except ChatAdminRequiredError:
            ps.update(status="нет права добавлять в цель", ok=False)
            log(acc, f"{p['id']}: нет права добавлять в цель")
        except UserAlreadyParticipantError:
            pstate["done"].append(user.id)
        except (UserPrivacyRestrictedError, UserNotMutualContactError):
            pstate["failed"][str(user.id)] = "приватность"
            ps["failed"] = len(pstate["failed"])
        except (UserChannelsTooMuchError, UserKickedError, UserBannedInChannelError) as e:
            pstate["failed"][str(user.id)] = type(e).__name__
            ps["failed"] = len(pstate["failed"])
        except Exception as e:
            a["errors_today"] = a.get("errors_today", 0) + 1
            log(acc, f"[!] {type(e).__name__}: {e}")
        wj(pfile, pstate)
        publish("работает")
        push_status()
        await asyncio.sleep(random.uniform(DELAY_MIN, DELAY_MAX) + random.uniform(0.5, 1.5) * spread)
    finish_pairs("на сегодня готово, продолжит завтра")
    publish("день завершён")


# ---------------- запуск ----------------
async def connect(stack, acc, api_id, api_hash):
    client = TelegramClient(StringSession(session_for(acc)), api_id, api_hash)
    await client.connect()
    stack.push_async_callback(client.disconnect)
    if not await client.is_user_authorized():
        raise RuntimeError("сессия недействительна — войди заново (zapusk_login.bat) и обнови секрет")
    return client


async def main():
    # секреты TG_* приходят из workflow одной JSON-строкой (toJSON(secrets)): так новые аккаунты
    # работают без правки workflow — достаточно добавить секрет TG_SESSION_<ИМЯ>
    try:
        for k, v in json.loads(os.environ.pop("SECRETS_JSON", "{}") or "{}").items():
            if k.startswith("TG_") and v:
                os.environ.setdefault(k, v)
    except Exception:
        pass
    api_id, api_hash = os.getenv("TG_API_ID"), os.getenv("TG_API_HASH")
    if not (api_id and api_hash):
        raise SystemExit("Нет секретов TG_API_ID / TG_API_HASH")
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    migrate_old()
    cfg = norm_config(rj(CONFIG, None) or DEFAULT_CONFIG)
    status = rj(STATUS, {})
    status.setdefault("accounts", {})
    status.setdefault("pairs", {})
    accs = known_accounts(cfg)
    status["accounts"] = {k: v for k, v in status["accounts"].items() if k in accs}
    status["pairs"] = {k: v for k, v in status["pairs"].items() if k in {p["id"] for p in cfg["pairs"]}}
    hours_ok = ACTIVE_FROM <= now().hour < ACTIVE_TO
    mode = MODE if MODE == "check" or hours_ok else "check"
    status.update(mode=mode, updated=now().isoformat(timespec="minutes"))

    if cfg.get("paused") and MODE != "check":
        status["state"] = "остановлен из панели"
        wj(STATUS, status)
        push_status(force=True)
        print("Перенос остановлен из панели — пропуск")
        return

    summary = {}
    async with AsyncExitStack() as stack:
        clients, scans = {}, {}
        for acc in accs:
            st_acc = status["accounts"].setdefault(acc, {})
            if not session_for(acc):
                st_acc.update(status=f"нет секрета {secret_name(acc)}", connected=False)
                continue
            try:
                client = await connect(stack, acc, int(api_id), api_hash)
                me = await client.get_me()
                st_acc.update(name=(me.first_name or "") + (f" @{me.username}" if me.username else ""),
                              connected=True, status=st_acc.get("status") or "подключён")
                scans[acc], clients[acc] = await scan(client), client
                log(acc, f"чатов: {len(scans[acc])}")
            except Exception as e:
                st_acc.update(status=f"не подключился: {e}"[:200], connected=False)
                log(acc, st_acc["status"])

        # свои чаты = где хотя бы один подключённый аккаунт админ или владелец
        own = {}
        for acc, chats in scans.items():
            for cid, c in chats.items():
                o = own.setdefault(cid, {"id": cid, "title": c["title"], "kind": c["kind"], "in": [], "adm": [], "inv": []})
                o["in"].append(acc)
                if c["adm"]:
                    o["adm"].append(acc)
                if c["inv"]:
                    o["inv"].append(acc)
        mine = {cid: o for cid, o in own.items() if o["adm"]}
        if scans:
            status["chats"] = sorted(mine.values(), key=lambda o: (o["kind"], o["title"].casefold()))[:MAX_CHATS]

        plans, problems = {}, []
        for p in cfg["pairs"]:
            ps = status["pairs"].setdefault(p["id"], {})
            ps.update(source=p.get("source_title") or p["source"], target=p.get("target_title") or p["target"],
                      account=p["account"])
            if not p.get("enabled", True):
                ps.update(status="на паузе", ok=None)
                continue
            acc = p["account"]
            if acc not in scans:
                ps.update(status=f"аккаунт {acc} не подключён: {status['accounts'].get(acc, {}).get('status', '')}"[:200], ok=False)
                problems.append(p["id"])
                continue
            chats = scans[acc]
            try:
                src = await find_chat(clients[acc], chats, p["source"])
                dst = await find_chat(clients[acc], chats, p["target"])
            except ValueError as e:
                ps.update(status=str(e)[:200], ok=False)
                problems.append(p["id"])
                continue
            ps.update(source=chats[src]["title"], target=chats[dst]["title"])
            problem = pair_problem(acc, src, dst, chats, mine)
            if problem:
                ps.update(status=problem[:200], ok=False)
                problems.append(p["id"])
                continue
            ps.update(status="готова к работе", ok=True)
            plans.setdefault(acc, []).append((p, src, dst))
        wj(STATUS, status)

        if mode == "run":
            live = Live(cfg)

            async def safe(acc, plan):
                try:
                    await run_account(acc, clients[acc], scans[acc], plan, cfg, status, live, summary)
                except Exception as e:
                    status["accounts"].setdefault(acc, {})["status"] = f"ошибка: {type(e).__name__}: {e}"[:200]
                    log(acc, status["accounts"][acc]["status"])

            await asyncio.gather(*(safe(acc, plan) for acc, plan in plans.items()))

    status["updated"] = now().isoformat(timespec="minutes")
    wj(STATUS, status)
    push_status(force=True)

    # одно сообщение владельцу за запуск
    lines = []
    if summary:
        lines.append(f"🔁 <b>Перенос:</b> добавлено {sum(summary.values())}")
        lines += [f"• {html.escape(status['pairs'][pid].get('source', pid))} → "
                  f"{html.escape(status['pairs'][pid].get('target', ''))}: +{n}" for pid, n in summary.items()]
    # о проблемах пишем при проверке или если список проблем изменился (без ежедневных повторов)
    sig = sorted(f"{pid}:{status['pairs'][pid].get('status', '')}" for pid in problems)
    if sig == status.get("problems_sent") and MODE != "check":
        problems = []
    status["problems_sent"] = sig
    wj(STATUS, status)
    if problems:
        lines.append("⚠️ <b>Пары с проблемой:</b>")
        lines += [f"• {html.escape(status['pairs'][pid].get('source', pid))} → {html.escape(status['pairs'][pid].get('target', ''))}: "
                  f"{html.escape(status['pairs'][pid].get('status', ''))}" for pid in problems]
    if MODE == "check":
        lines.insert(0, f"🔍 Проверка переноса готова: своих чатов {len(status.get('chats', []))}, "
                        f"пар в порядке {sum(1 for v in status['pairs'].values() if v.get('ok'))} из {len(cfg['pairs'])}.")
    if lines:
        notify("\n".join(lines))


if __name__ == "__main__":
    asyncio.run(main())
