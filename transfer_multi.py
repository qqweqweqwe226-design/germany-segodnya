# -*- coding: utf-8 -*-
"""
Перенос активных участников между ТВОИМИ чатами по списку пар.

Настройки: data/transfer_pairs.json (меняется из бот-панели, раздел «🔁 Перенос людей»):
  {"accounts": {"MAIN": {"daily_max": 20}},
   "pairs": [{"id": "hamburg", "account": "MAIN", "source": "ЧАТ | У нас в Гамбурге",
              "target": "Гамбург сегодня", "enabled": true}]}

Аккаунты: секрет TG_SESSION (аккаунт MAIN) или TG_SESSION_<ИМЯ> (остальные).
Общие для всех: TG_API_ID, TG_API_HASH.

Правила безопасности (встроены, не настраиваются):
  * пара работает, только если аккаунт — админ И в источнике, И в цели;
  * у каждого аккаунта свой дневной лимит (не больше 20), он делится на все его пары;
  * паузы 2–7 минут, работа только 9:00–22:00 по Берлину;
  * FloodWait — ждём; PEER_FLOOD — пауза аккаунта 3 дня и лимит вдвое; после 3 раз — стоп.

Прогресс (ID людей) — только в кэше Actions (data/transfer/), в репозиторий не попадает.
Сводка без личных данных — data/transfer_status.json (коммитится, её показывает панель).
"""
import asyncio
import json
import os
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from telethon import TelegramClient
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

DEFAULT_CONFIG = {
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
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def label(u: User) -> str:
    name = " ".join(filter(None, [u.first_name, u.last_name])) or "—"
    return f"@{u.username}" if u.username else f"{name} (id {u.id})"


def session_for(acc):
    return os.getenv("TG_SESSION") if acc == "MAIN" else os.getenv(f"TG_SESSION_{acc}")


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


async def resolve(client, ref):
    ref = str(ref).strip()
    if ref.lstrip("-").isdigit():
        return await client.get_entity(int(ref))
    if ref.startswith(("@", "http", "t.me")):
        return await client.get_entity(ref)
    want = ref.casefold()
    exact, partial = [], []
    async for d in client.iter_dialogs():
        t = (d.name or "").casefold().strip()
        (exact if t == want else partial if want in t else []).append(d)
    found = exact or partial
    if len(found) != 1:
        raise ValueError(f"«{ref}»: " + ("не найден среди чатов аккаунта" if not found else
                                          "подходит несколько чатов — укажи ID: " +
                                          ", ".join(f"{d.name} ({d.id})" for d in found[:5])))
    return found[0].entity


async def is_admin(client, entity):
    try:
        p = await client.get_permissions(entity, "me")
        return bool(p.is_admin or p.is_creator)
    except Exception:
        return False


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


def roll_day(a, cap):
    today = now().date().isoformat()
    a.setdefault("daily_limit", min(DAILY_START, cap))
    if a.get("day") != today:
        if a.get("day") and not a.get("errors_today") and a.get("added_today", 0) >= a["daily_limit"]:
            a["daily_limit"] += DAILY_STEP
        a.update(day=today, added_today=0, errors_today=0)
    a["daily_limit"] = max(DAILY_MIN, min(a["daily_limit"], cap, HARD_MAX))


async def run_account(acc, pairs, cfg, status, api_id, api_hash):
    st_acc = status["accounts"].setdefault(acc, {})
    sess = session_for(acc)
    if not sess:
        st_acc.update(status="нет секрета " + ("TG_SESSION" if acc == "MAIN" else f"TG_SESSION_{acc}"))
        for p in pairs:
            status["pairs"].setdefault(p["id"], {})["status"] = "аккаунт не подключён"
        return
    apath = STATE_DIR / f"acc_{acc}.json"
    a = rj(apath, {})
    cap = int(cfg["accounts"].get(acc, {}).get("daily_max", HARD_MAX))
    roll_day(a, cap)

    def publish(state):
        st_acc.update(status=state, daily_limit=a["daily_limit"], added_today=a["added_today"],
                      pause_until=a.get("pause_until"), peer_floods=a.get("peer_floods", 0))
        wj(apath, a)

    if a.get("peer_floods", 0) >= MAX_PEER_FLOODS:
        return publish("остановлен: много PEER_FLOOD")
    if a.get("pause_until") and now() < datetime.fromisoformat(a["pause_until"]):
        return publish("пауза после PEER_FLOOD")
    a["pause_until"] = None

    async with TelegramClient(StringSession(sess), api_id, api_hash) as client:
        me = await client.get_me()
        st_acc["name"] = (me.first_name or "") + (f" @{me.username}" if me.username else "")
        work = []
        for p in pairs:
            ps = status["pairs"].setdefault(p["id"], {})
            try:
                src, dst = await resolve(client, p["source"]), await resolve(client, p["target"])
            except Exception as e:
                ps["status"] = f"ошибка: {e}"[:200]
                log(acc, ps["status"])
                continue
            if not (await is_admin(client, src) and await is_admin(client, dst)):
                ps["status"] = "пропущена: аккаунт не админ в источнике или цели"
                log(acc, f"{p['id']}: {ps['status']}")
                continue
            pfile = STATE_DIR / f"pair_{p['id']}.json"
            pstate = rj(pfile, {"done": [], "failed": {}})
            already = {u.id async for u in client.iter_participants(dst)}
            active = await collect_active(client, src)
            done = set(pstate["done"])
            queue = [u for uid, u in active.items()
                     if uid not in already and uid not in done and str(uid) not in pstate["failed"]]
            random.shuffle(queue)
            ps.update(status="работает", active=len(active), queue=len(queue),
                      done=len(done), failed=len(pstate["failed"]))
            log(acc, f"{p['id']}: активных {len(active)}, в очереди {len(queue)}")
            if queue:
                work.append((p, dst, queue, pstate, pfile, ps))

        left = a["daily_limit"] - a["added_today"]
        if not work or left <= 0:
            return publish("лимит на сегодня выполнен" if left <= 0 else "ждёт: очередь пуста")

        # чередуем пары, чтобы лимит делился между ними
        order = []
        while any(w[2] for w in work) and len(order) < left:
            for w in work:
                if w[2] and len(order) < left:
                    order.append((w, w[2].pop(0)))
        end = now().replace(hour=ACTIVE_TO, minute=0, second=0, microsecond=0)
        window = max(600, min((end - now()).total_seconds(), MAX_WINDOW_H * 3600))
        spread = window / max(1, len(order))

        for (p, dst, _, pstate, pfile, ps), user in order:
            if now().hour >= ACTIVE_TO:
                break
            try:
                await add_user(client, dst, user)
                a["added_today"] += 1
                pstate["done"].append(user.id)
                ps["done"] = len(pstate["done"])
                ps["queue"] = max(0, ps.get("queue", 1) - 1)
                ps["last"] = now().isoformat(timespec="minutes")
                log(acc, f"{p['id']}: [+] {label(user)} ({a['added_today']}/{a['daily_limit']})")
            except FloodWaitError as e:
                a["errors_today"] = a.get("errors_today", 0) + 1
                log(acc, f"FloodWait {e.seconds} с — жду")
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
                return publish("пауза после PEER_FLOOD")
            except ChatAdminRequiredError:
                ps["status"] = "нет права добавлять в цель"
                log(acc, f"{p['id']}: {ps['status']}")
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
            wj(STATUS, status)
            await asyncio.sleep(random.uniform(DELAY_MIN, DELAY_MAX) + random.uniform(0.5, 1.5) * spread)
        publish("день завершён")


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
    cfg = rj(CONFIG, None) or DEFAULT_CONFIG
    if not CONFIG.exists():
        wj(CONFIG, cfg)
    status = rj(STATUS, {})
    status.setdefault("accounts", {})
    status.setdefault("pairs", {})
    status["updated"] = now().isoformat(timespec="minutes")
    # убрать из сводки удалённые пары
    ids = {p["id"] for p in cfg["pairs"]}
    status["pairs"] = {k: v for k, v in status["pairs"].items() if k in ids}

    if not (ACTIVE_FROM <= now().hour < ACTIVE_TO):
        print("Вне рабочих часов (9–22 по Берлину) — пропуск")
        wj(STATUS, status)
        return

    by_acc = {}
    for p in cfg["pairs"]:
        ps = status["pairs"].setdefault(p["id"], {})
        ps.update(source=p["source"], target=p["target"], account=p["account"])
        if p.get("enabled", True):
            by_acc.setdefault(p["account"], []).append(p)
        else:
            ps["status"] = "на паузе"

    async def safe(acc, pairs):
        try:
            await run_account(acc, pairs, cfg, status, int(api_id), api_hash)
        except Exception as e:
            status["accounts"].setdefault(acc, {})["status"] = f"ошибка: {type(e).__name__}: {e}"[:200]
            log(acc, status["accounts"][acc]["status"])

    await asyncio.gather(*(safe(acc, pairs) for acc, pairs in by_acc.items()))
    status["updated"] = now().isoformat(timespec="minutes")
    wj(STATUS, status)


if __name__ == "__main__":
    asyncio.run(main())
