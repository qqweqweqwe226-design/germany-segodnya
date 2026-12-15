"""
Постоянный перенос активных участников из одной Telegram-группы в другую.

Работает непрерывно (например, месяц на Raspberry Pi / сервере):
- каждый день добавляет небольшую порцию людей, растягивая её на весь день;
- начинает с малого дневного лимита и плавно его повышает, если нет ошибок;
- при FloodWait спит нужное время, при PEER_FLOOD уходит в паузу на несколько
  дней и снижает лимит;
- раз в цикл заново собирает активных из группы-источника (новые люди тоже попадут);
- весь прогресс в progress.json — после перезапуска продолжает с того же места.

Установка:  pip install telethon
API_ID / API_HASH: https://my.telegram.org -> API development tools.
Аккаунт должен быть админом в целевой группе (право "Добавлять участников").
"""

import asyncio
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from telethon import TelegramClient
from telethon.errors import (
    ChatAdminRequiredError,
    FloodWaitError,
    PeerFloodError,
    UserAlreadyParticipantError,
    UserBannedInChannelError,
    UserChannelsTooMuchError,
    UserKickedError,
    UserNotMutualContactError,
    UserPrivacyRestrictedError,
)
from telethon.tl.functions.channels import InviteToChannelRequest
from telethon.tl.functions.messages import AddChatUserRequest
from telethon.tl.types import Channel, Chat, User

# ===================== НАСТРОЙКИ =====================
import os
from telethon.sessions import StringSession
# В GitHub Actions: секреты TG_API_ID, TG_API_HASH, TG_SESSION (StringSession).
if os.getenv("TG_API_ID"):
    os.environ.setdefault("API_ID", os.environ["TG_API_ID"])
if os.getenv("TG_API_HASH"):
    os.environ.setdefault("API_HASH", os.environ["TG_API_HASH"])
ONCE = os.getenv("TRANSFER_ONCE") == "1"          # один прогон за запуск (для Actions)
MAX_WINDOW_H = float(os.getenv("MAX_WINDOW_H", "16"))  # на сколько часов растягивать порцию
# API_ID / API_HASH берутся из переменных окружения; если их нет —
# скрипт один раз спросит их в консоли и сохранит в api.json рядом с собой.
_API_FILE = Path("api.json")
if os.getenv("API_ID") and os.getenv("API_HASH"):
    API_ID, API_HASH = int(os.environ["API_ID"]), os.environ["API_HASH"]
elif _API_FILE.exists():
    _a = json.loads(_API_FILE.read_text())
    API_ID, API_HASH = int(_a["api_id"]), _a["api_hash"]
else:
    API_ID = int(input("API_ID: ").strip())
    API_HASH = input("API_HASH: ").strip()
    _API_FILE.write_text(json.dumps({"api_id": API_ID, "api_hash": API_HASH}))
SESSION = StringSession(os.environ["TG_SESSION"]) if os.getenv("TG_SESSION") else "transfer_session"

# Можно указать название чата (ищется среди твоих диалогов), ссылку, @username или ID
SOURCE = os.getenv("TRANSFER_SOURCE") or "У нас в Гамбурге"     # группа, откуда брать тех, кто пишет
TARGET = os.getenv("TRANSFER_TARGET") or "Гамбург сегодня"      # канал/группа, куда добавлять

DAYS_BACK = 30            # кто писал за последние N дней
MAX_MESSAGES = 5000

# Дневной лимит: старт осторожный, потом растёт, если всё спокойно
DAILY_START = 8
DAILY_MAX = 20
DAILY_STEP = 2            # +2 в день после "чистого" дня
DAILY_MIN = 5

# Активные часы (как у живого человека) — вне их скрипт спит
TZ = ZoneInfo("Europe/Berlin")
ACTIVE_FROM = 9
ACTIVE_TO = 22

# Паузы между добавлениями (сек) — дополнительно растягиваются на день
DELAY_MIN = 120
DELAY_MAX = 420

PEER_FLOOD_PAUSE_DAYS = 3   # пауза после PEER_FLOOD
MAX_PEER_FLOODS = 3         # после стольких PEER_FLOOD — полная остановка

PROGRESS_FILE = Path(os.getenv("TRANSFER_DIR", ".")) / "progress.json"
FAILED_FILE = Path(os.getenv("TRANSFER_DIR", ".")) / "not_added.txt"
LOG_FILE = Path(os.getenv("TRANSFER_DIR", ".")) / "transfer.log"
# =====================================================


def log(text: str) -> None:
    line = f"{datetime.now(TZ):%Y-%m-%d %H:%M:%S}  {text}"
    print(line, flush=True)
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def load_state() -> dict:
    if PROGRESS_FILE.exists():
        return json.loads(PROGRESS_FILE.read_text(encoding="utf-8"))
    return {
        "done": [], "failed": {},
        "daily_limit": DAILY_START,
        "day": "", "added_today": 0, "errors_today": 0,
        "pause_until": None, "peer_floods": 0,
    }


def save_state(s: dict) -> None:
    PROGRESS_FILE.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
    FAILED_FILE.write_text("\n".join(s["failed"].values()), encoding="utf-8")


def label(u: User) -> str:
    name = " ".join(filter(None, [u.first_name, u.last_name])) or "—"
    return f"@{u.username}" if u.username else f"{name} (id {u.id})"


def now() -> datetime:
    return datetime.now(TZ)


async def sleep_until(dt: datetime, reason: str) -> None:
    secs = max(0, (dt - now()).total_seconds())
    if secs > 0:
        log(f"Сон до {dt:%d.%m %H:%M} ({reason})")
        await asyncio.sleep(secs)


def next_active_start() -> datetime:
    n = now()
    start = n.replace(hour=ACTIVE_FROM, minute=random.randint(0, 40), second=0, microsecond=0)
    if n >= start:
        start += timedelta(days=1)
    return start


def roll_day(s: dict) -> None:
    """Новый день: подстроить лимит по итогам вчерашнего."""
    today = now().date().isoformat()
    if s["day"] == today:
        return
    if s["day"]:
        if s["errors_today"] == 0 and s["added_today"] >= s["daily_limit"]:
            s["daily_limit"] = min(DAILY_MAX, s["daily_limit"] + DAILY_STEP)
        log(f"Итог {s['day']}: добавлено {s['added_today']}, лимит на сегодня {s['daily_limit']}")
    s["day"], s["added_today"], s["errors_today"] = today, 0, 0


async def resolve(client, ref):
    """Найти чат по ссылке/@username/ID, а если не вышло — по названию в диалогах."""
    if isinstance(ref, int) or str(ref).startswith(("@", "http", "t.me")):
        return await client.get_entity(ref)
    want = str(ref).casefold().strip()
    exact, partial = [], []
    async for d in client.iter_dialogs():
        title = (d.name or "").casefold().strip()
        if title == want:
            exact.append(d)
        elif want in title:
            partial.append(d)
    found = exact or partial
    if not found:
        raise ValueError(f"Чат «{ref}» не найден среди диалогов аккаунта")
    if len(found) > 1:
        names = ", ".join(f"«{d.name}» (id {d.id})" for d in found)
        raise ValueError(f"Под «{ref}» подходит несколько чатов: {names}. Укажи ID.")
    log(f"Найден чат «{found[0].name}» (id {found[0].id})")
    return found[0].entity


async def collect_active(client, source) -> dict[int, User]:
    since = datetime.now(timezone.utc) - timedelta(days=DAYS_BACK)
    users: dict[int, User] = {}
    async for msg in client.iter_messages(source, limit=MAX_MESSAGES):
        if msg.date < since:
            break
        sender = await msg.get_sender()
        if isinstance(sender, User) and not sender.bot and not sender.deleted and not sender.is_self:
            users[sender.id] = sender
    return users


async def add_user(client, target, user: User) -> None:
    if isinstance(target, Channel):
        res = await client(InviteToChannelRequest(target, [user]))
        if getattr(res, "missing_invitees", None):
            raise UserPrivacyRestrictedError(request=None)
    elif isinstance(target, Chat):
        await client(AddChatUserRequest(target.id, user, fwd_limit=50))
    else:
        raise ValueError("TARGET — не группа")


async def run_day(client, source, target, s: dict) -> str:
    """Один рабочий день. Возвращает 'ok' | 'peer_flood' | 'fatal'."""
    done = set(s["done"])
    already = {u.id async for u in client.iter_participants(target)}
    active = await collect_active(client, source)
    queue = [u for uid, u in active.items()
             if uid not in already and uid not in done and str(uid) not in s["failed"]]
    random.shuffle(queue)

    left = s["daily_limit"] - s["added_today"]
    log(f"Активных: {len(active)}, в очереди: {len(queue)}, сегодня осталось: {left}")
    if not queue or left <= 0:
        return "ok"

    # растягиваем порцию на оставшиеся активные часы
    end = now().replace(hour=ACTIVE_TO, minute=0, second=0, microsecond=0)
    window = max(600, min((end - now()).total_seconds(), MAX_WINDOW_H * 3600))
    spread = window / max(1, min(left, len(queue)))

    for user in queue:
        if s["added_today"] >= s["daily_limit"] or now().hour >= ACTIVE_TO:
            break
        try:
            await add_user(client, target, user)
            s["added_today"] += 1
            done.add(user.id)
            log(f"[+] {label(user)}  ({s['added_today']}/{s['daily_limit']}, всего {len(done)})")
        except FloodWaitError as e:
            s["errors_today"] += 1
            log(f"FloodWait {e.seconds} сек — жду")
            await asyncio.sleep(e.seconds + random.randint(60, 300))
            continue
        except PeerFloodError:
            s["done"] = list(done)
            return "peer_flood"
        except ChatAdminRequiredError:
            log("Нет прав админа в целевой группе — остановка.")
            return "fatal"
        except UserAlreadyParticipantError:
            done.add(user.id)
        except (UserPrivacyRestrictedError, UserNotMutualContactError):
            s["failed"][str(user.id)] = f"{label(user)} — приватность"
            log(f"[-] {label(user)}: приватность")
        except (UserChannelsTooMuchError, UserKickedError, UserBannedInChannelError) as e:
            s["failed"][str(user.id)] = f"{label(user)} — {type(e).__name__}"
            log(f"[-] {label(user)}: {type(e).__name__}")
        except Exception as e:
            s["errors_today"] += 1
            log(f"[!] {label(user)}: {type(e).__name__}: {e}")

        s["done"] = list(done)
        save_state(s)
        pause = random.uniform(DELAY_MIN, DELAY_MAX) + random.uniform(0.5, 1.5) * spread
        await asyncio.sleep(pause)

    s["done"] = list(done)
    return "ok"


async def main():
    s = load_state()
    async with TelegramClient(SESSION, API_ID, API_HASH) as client:
        source = await resolve(client, SOURCE)
        target = await resolve(client, TARGET)
        log("Старт")

        if ONCE:
            if s.get("pause_until") and now() < datetime.fromisoformat(s["pause_until"]):
                log(f"Пауза после PEER_FLOOD до {s['pause_until']} — пропускаю запуск")
                return
            s["pause_until"] = None
            if s.get("peer_floods", 0) >= MAX_PEER_FLOODS:
                log("Остановлено навсегда после повторных PEER_FLOOD")
                return
            roll_day(s)
            if s["added_today"] >= s["daily_limit"]:
                log("Дневной лимит уже выполнен")
                save_state(s)
                return
            result = await run_day(client, source, target, s)
            if result == "peer_flood":
                s["peer_floods"] += 1
                s["errors_today"] += 1
                s["daily_limit"] = max(DAILY_MIN, s["daily_limit"] // 2)
                until = now() + timedelta(days=PEER_FLOOD_PAUSE_DAYS, hours=random.randint(0, 12))
                s["pause_until"] = until.isoformat()
                log(f"PEER_FLOOD #{s['peer_floods']}: пауза до {until:%d.%m %H:%M}, лимит {s['daily_limit']}")
            save_state(s)
            return

        while True:
            if s.get("pause_until"):
                until = datetime.fromisoformat(s["pause_until"])
                if now() < until:
                    await sleep_until(until, "пауза после PEER_FLOOD")
                s["pause_until"] = None
                save_state(s)

            if not (ACTIVE_FROM <= now().hour < ACTIVE_TO):
                await sleep_until(next_active_start(), "ночь")

            roll_day(s)
            if s["added_today"] >= s["daily_limit"]:
                await sleep_until(next_active_start(), "дневной лимит выполнен")
                continue

            result = await run_day(client, source, target, s)

            if result == "fatal":
                save_state(s)
                return
            if result == "peer_flood":
                s["peer_floods"] += 1
                s["errors_today"] += 1
                s["daily_limit"] = max(DAILY_MIN, s["daily_limit"] // 2)
                if s["peer_floods"] >= MAX_PEER_FLOODS:
                    log("PEER_FLOOD повторился слишком часто — полная остановка, чтобы не потерять аккаунт.")
                    save_state(s)
                    return
                until = now() + timedelta(days=PEER_FLOOD_PAUSE_DAYS, hours=random.randint(0, 12))
                s["pause_until"] = until.isoformat()
                log(f"PEER_FLOOD #{s['peer_floods']}: лимит снижен до {s['daily_limit']}")
            save_state(s)

            # очередь пуста или день закончился — проверим снова через пару часов / завтра
            if now().hour < ACTIVE_TO - 2 and s["added_today"] < s["daily_limit"]:
                await asyncio.sleep(random.randint(2, 3) * 3600)
            else:
                await sleep_until(next_active_start(), "конец дня")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log("Остановлено вручную")
