# -*- coding: utf-8 -*-
"""Telegram-панель владельца сети: всё управление в личке с ботом.
  /menu      — главное меню (кнопки)
  /stats     — подписчики каналов и чатов, прирост за день и неделю, откуда пришли люди
  /posts     — последние посты; кнопка «Снять» удаляет пост из канала и с сайта
  /doctor    — самопроверка: workflow, права бота, Gemini, Instagram/Facebook
  /pause, /resume — остановить или включить всю публикацию
  /report    — отчёт за день прямо сейчас
  /perenos   — перенос людей между своими чатами (раздел в transfer_panel.py)
Кнопки «Опубликовать»/«Пропустить» под роликами Reels и «Выложил в TikTok» тоже обрабатываются здесь.

Как работает: workflow «Приветствие в чатах» (каждые 5 мин) читает события бота (promo.cmd_welcome) и передаёт сюда
сообщения владельца и нажатия кнопок. После этого `python panel.py tick` шлёт алерты о сбоях, отчёт в 21:00,
недельный отчёт в понедельник в 09:00 и раз в день сохраняет число подписчиков в data/stats.json.
Владелец = создатель канала Германии (data/promo_state.json) или OWNER_ID; ещё люди: PANEL_USERS="id1,id2".
Состояние: data/panel_state.json (кэш Actions), история подписчиков: data/stats.json (коммитится)."""
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import bot as B
import config as C

E = html.escape
NOW = B.NOW


def berlin(t=None):
    """Время по Берлину с учётом летнего времени (последнее воскресенье марта/октября, 01:00 UTC)."""
    t = t or NOW
    y = t.year
    start = dt.datetime(y, 3, 31, 1, tzinfo=dt.timezone.utc)
    start -= dt.timedelta(days=(start.weekday() + 1) % 7)
    end = dt.datetime(y, 10, 31, 1, tzinfo=dt.timezone.utc)
    end -= dt.timedelta(days=(end.weekday() + 1) % 7)
    return t + dt.timedelta(hours=2 if start <= t < end else 1)


BT = berlin()
DAY = BT.strftime("%Y-%m-%d")
WORKFLOWS = [("news.yml", "Новости"), ("promo.yml", "Продвижение"), ("reels.yml", "Ролики Reels"), ("welcome.yml", "Панель и приветствия"),
             ("transfer.yml", "Перенос людей")]
PAUSABLE = ["news.yml", "promo.yml", "reels.yml"]
SOURCES = {"site": "сайт", "ig": "Instagram", "fb": "Facebook", "tt": "TikTok", "bio": "ссылка в профиле"}
STATE_PATH = os.path.join(B.DATA, "panel_state.json")


def log(*a):
    print(*a, flush=True)


def city(key):
    return C.CITY[key][1] if key in C.CITY else key


# ---------------- состояние ----------------
# Два файла: panel_ui.json (кэш Actions, меняется в workflow «Приветствие») и panel_tick.json (коммитится из «Продвижения»).
TICK_KEYS = {"alerts", "seen_fail", "fails_today", "weekly", "hello", "links_ok"}
UI_PATH = os.path.join(B.DATA, "panel_ui.json")
TICK_PATH = os.path.join(B.DATA, "panel_tick.json")


def _read(path):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return {}


def load_state():
    return {**_read(UI_PATH), **_read(TICK_PATH)}


def save_state(st, part):
    os.makedirs(B.DATA, exist_ok=True)
    keys = TICK_KEYS if part == "tick" else None
    out = {k: v for k, v in st.items() if (k in TICK_KEYS) == (part == "tick")}
    json.dump(out, open(TICK_PATH if part == "tick" else UI_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1 if part == "tick" else None)


def owners():
    ids = {int(x) for x in re.findall(r"\d+", os.environ.get("PANEL_USERS", ""))}
    oid = os.environ.get("OWNER_ID") or B.load("promo_state.json", {}).get("owner_id")
    if oid:
        ids.add(int(oid))
    return ids


def owner():
    oid = os.environ.get("OWNER_ID") or B.load("promo_state.json", {}).get("owner_id")
    return int(oid) if oid else None


# ---------------- Telegram ----------------
def kb(rows):
    return {"inline_keyboard": [[b for b in row if b] for row in rows if any(row)]}


def btn(text, data):
    return {"text": text, "callback_data": data[:64]}


def say(chat, text, markup=None, edit=None):
    p = {"chat_id": chat, "text": text[:4000], "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}}
    if markup:
        p["reply_markup"] = markup
    if edit:
        try:
            return B.tg("editMessageText", dict(p, message_id=edit)).get("result", {}).get("message_id")
        except Exception:
            pass  # старое сообщение нельзя изменить — пришлём новое
    return B.tg("sendMessage", p).get("result", {}).get("message_id")


def alert(st, key, text, every_min=30):
    """Алерт владельцу; один и тот же — не чаще раза в every_min минут."""
    oid = owner()
    if not oid:
        return
    last = st.setdefault("alerts", {}).get(key)
    if last and (NOW - dt.datetime.fromisoformat(last)).total_seconds() < every_min * 60:
        return
    try:
        say(oid, "🚨 " + text)
        st["alerts"][key] = NOW.isoformat(timespec="seconds")
    except Exception as e:
        log("  ! алерт", e)


# ---------------- GitHub ----------------
def gh(method, path, body=None):
    tok, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not tok or not repo:
        raise RuntimeError("нет GITHUB_TOKEN")
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json",
                                          "User-Agent": "segodnya-panel", "X-GitHub-Api-Version": "2022-11-28"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


def wf_state(file):
    try:
        w = gh("GET", f"actions/workflows/{file}")
        runs = gh("GET", f"actions/workflows/{file}/runs?per_page=3").get("workflow_runs", [])
        return w.get("state"), runs
    except Exception as e:
        return f"ошибка: {e}", []


def dispatch(file, inputs=None):
    gh("POST", f"actions/workflows/{file}/dispatches",
       {"ref": os.environ.get("GITHUB_REF_NAME", "main"), "inputs": inputs or {}})


# ---------------- подписчики ----------------
def member_count(chat):
    try:
        return B.tg("getChatMemberCount", {"chat_id": chat}).get("result")
    except Exception:
        return None


def snapshot():
    info = B.channels()
    groups = B.load("promo_links.json", {}).get("groups", {})
    ch, chat = {}, {}
    for key, *_ in C.CITIES:
        ch[key] = member_count(info[key]["chat_id"])
        if groups.get(key):
            chat[key] = member_count(groups[key])
    snap = {"ch": ch, "chat": chat}
    ig = meta_counts()
    if ig:
        snap["meta"] = ig
    return snap


def meta_counts():
    tok = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    base = os.environ.get("IG_GRAPH", "https://graph.facebook.com/v23.0").rstrip("/")
    out = {}
    try:
        if tok and os.environ.get("IG_USER_ID"):
            r = json.loads(B.http(f"{base}/{os.environ['IG_USER_ID'].strip()}?fields=username,followers_count,media_count&access_token={tok}"))
            out["ig"] = r.get("followers_count")
        if os.environ.get("FB_PAGE_ID") and (os.environ.get("FB_PAGE_TOKEN") or tok):
            t = os.environ.get("FB_PAGE_TOKEN", "").strip() or tok
            r = json.loads(B.http(f"{base}/{os.environ['FB_PAGE_ID'].strip()}?fields=followers_count,fan_count&access_token={t}"))
            out["fb"] = r.get("followers_count") or r.get("fan_count")
    except Exception as e:
        log("  ! Meta", e)
    return out


def total(d):
    return sum(v for v in (d or {}).values() if isinstance(v, int))


def stats_text(st, now_snap=None):
    hist = B.load("stats.json", {})
    days = sorted(hist)
    now_snap = now_snap or snapshot()

    def ago(n):
        target = (BT - dt.timedelta(days=n)).strftime("%Y-%m-%d")
        prev = [d for d in days if d <= target]
        return hist[prev[-1]] if prev else None

    d1, d7 = ago(1), ago(7)

    def delta(cur, old):
        if old is None or cur is None:
            return ""
        x = cur - old
        return f" ({'+' if x >= 0 else ''}{x})"

    rows = []
    for key, *_ in C.CITIES:
        c = now_snap["ch"].get(key)
        if c is None:
            continue
        rows.append((c, f"{city(key)}: <b>{c}</b>{delta(c, (d1 or {}).get('ch', {}).get(key))}"
                        f"{(' · чат ' + str(now_snap['chat'][key])) if now_snap['chat'].get(key) is not None else ''}"))
    rows.sort(key=lambda r: -r[0])
    tc, tg_ = total(now_snap["ch"]), total(now_snap["chat"])
    def part(cur, old_snap, key, label):
        old_total = total((old_snap or {}).get(key)) if old_snap else None
        return f", {delta(cur, old_total).strip(' ()')} {label}" if old_total is not None else ""

    txt = (f"📊 <b>Сеть сейчас</b>\nКаналы: <b>{tc}</b>{part(tc, d1, 'ch', 'за день')}{part(tc, d7, 'ch', 'за неделю')}\n"
           f"Чаты: <b>{tg_}</b>{part(tg_, d1, 'chat', 'за день')}\n")
    meta = now_snap.get("meta") or {}
    if meta:
        txt += " · ".join(f"{'Instagram' if k == 'ig' else 'Facebook'}: <b>{v}</b>" for k, v in meta.items() if v is not None) + "\n"
    txt += "\n" + "\n".join(r[1] for r in rows)
    j = B.load("joins.json", {})
    week = [(BT - dt.timedelta(days=i)).strftime("%Y-%m-%d") for i in range(7)]
    by_src = {}
    for d in week:
        for src, n in j.get(d, {}).items():
            by_src[src] = by_src.get(src, 0) + n
    if by_src:
        txt += "\n\n🔗 <b>Откуда пришли за неделю</b> (по меченым ссылкам)\n" + "\n".join(
            f"{SOURCES.get(s, s)}: {n}" for s, n in sorted(by_src.items(), key=lambda x: -x[1]))
    if not days:
        txt += "\n\n<i>Прирост появится завтра: история подписчиков копится с сегодняшнего дня.</i>"
    return txt


# ---------------- последние посты и снятие ----------------
def recent_posts(n=8):
    arts = [a for a in B.load("articles.json", []) if a.get("posted") is True and not a.get("section")]
    removed = set(B.load("removed.json", []))
    arts = [a for a in arts if a["id"] not in removed]
    arts.sort(key=lambda a: a["date"], reverse=True)
    return arts[:n]


def posts_text():
    arts = recent_posts()
    if not arts:
        return "Постов пока нет.", None
    lines, buttons = [], []
    for i, a in enumerate(arts, 1):
        t = berlin(dt.datetime.fromisoformat(a["date"])).strftime("%d.%m %H:%M")
        fc = " ✂" if a.get("fc_removed") else ""
        lines.append(f"{i}. {city(a['city'])}, {t}{fc}\n{E(a['tr'][C.MAIN_LANG]['title'])}")
        buttons.append(btn(f"🗑 {i}", f"p:del:{a['id']}"))
    txt = ("📰 <b>Последние посты</b>\n\n" + "\n\n".join(lines) +
           "\n\n✂ = факт-чек убрал фразы с числами, которых нет в источнике.\nНажмите 🗑 с номером, чтобы снять пост из канала и с сайта.")
    return txt, kb([buttons[:4], buttons[4:8], [btn("⬅️ Меню", "p:menu")]])


def remove_post(aid):
    arts = B.load("articles.json", [])
    a = next((x for x in arts if x["id"] == aid), None)
    if not a:
        return "Пост не найден (уже удалён или слишком старый)."
    removed = B.load("removed.json", [])
    if aid not in removed:
        removed.append(aid)
        B.save("removed.json", removed[-2000:])
    msg = "Снято с сайта (обновится при следующей сборке новостей)."
    if a.get("msg_id"):
        try:
            B.tg("deleteMessage", {"chat_id": B.channels()[a["city"]]["chat_id"], "message_id": a["msg_id"]})
            msg = "Удалено из канала. " + msg
        except Exception as e:
            msg = f"Из канала удалить не вышло ({E(str(e))[:120]}), удалите вручную. " + msg
    else:
        msg = "Это старый пост без номера сообщения: из канала удалите вручную. " + msg
    return f"🗑 «{E(a['tr'][C.MAIN_LANG]['title'])}»\n{msg}"


# ---------------- самопроверка ----------------
def ago_text(iso):
    t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    m = int((NOW - t).total_seconds() // 60)
    return f"{m} мин назад" if m < 120 else f"{m // 60} ч назад"


def doctor_text():
    lines = ["🩺 <b>Самопроверка</b>\n"]
    for f, name in WORKFLOWS:
        state, runs = wf_state(f)
        if state and state.startswith("ошибка"):
            lines.append(f"⚠️ {name}: {E(state)[:100]}")
            continue
        if state != "active":
            lines.append(f"⏸ {name}: выключен")
            continue
        done = [r for r in runs if r.get("status") == "completed"]
        if not done:
            lines.append(f"⏳ {name}: ещё не запускался")
            continue
        r = done[0]
        ok = r.get("conclusion") == "success"
        lines.append(f"{'✅' if ok else '❌'} {name}: {ago_text(r['created_at'])}, {'успешно' if ok else r.get('conclusion')}")
    b = B.load("budget.json", {})
    if b.get("day") == B.TODAY:
        lines.append(f"🤖 Gemini сегодня: {b.get('calls', 0)} запросов")
    fc = B.load("factcheck.json", {}).get(B.TODAY)
    if fc:
        lines.append(f"✂ Факт-чек сегодня: убрано фраз {fc.get('removed', 0)}, новостей отклонено {fc.get('dropped', 0)}")
    arts = B.load("articles.json", [])
    if arts:
        lines.append(f"📰 Последняя новость: {ago_text(max(a['date'] for a in arts[:50]))}")
    info = B.channels()
    me = B.tg("getMe", {}).get("result", {})
    bad = []
    for key, *_ in C.CITIES:
        try:
            m = B.tg("getChatMember", {"chat_id": info[key]["chat_id"], "user_id": me["id"]}).get("result", {})
            if m.get("status") != "administrator" or not m.get("can_post_messages", True):
                bad.append(city(key))
        except Exception:
            bad.append(city(key))
    lines.append("✅ Бот админ во всех каналах" if not bad else "❌ Бот не может постить: " + ", ".join(bad))
    if os.environ.get("IG_USER_ID"):
        meta = meta_counts()
        lines.append(f"{'✅' if meta.get('ig') is not None else '❌'} Instagram: "
                     f"{'подписчиков ' + str(meta['ig']) if meta.get('ig') is not None else 'токен не работает'}")
        if os.environ.get("FB_PAGE_ID"):
            lines.append(f"{'✅' if meta.get('fb') is not None else '❌'} Facebook: "
                         f"{'подписчиков ' + str(meta['fb']) if meta.get('fb') is not None else 'токен не работает'}")
    else:
        lines.append("⚪ Instagram и Facebook ещё не подключены")
    return "\n".join(lines)


# ---------------- пауза ----------------
def pause(st):
    was = []
    for f in PAUSABLE:
        state, _ = wf_state(f)
        if state == "active":
            gh("PUT", f"actions/workflows/{f}/disable")
            was.append(f)
    st["paused"] = sorted(set(st.get("paused", [])) | set(was))
    return "⏸ Публикация остановлена: " + (", ".join(n for f, n in WORKFLOWS if f in was) or "уже всё было выключено") + \
           ".\nПанель и приветствия в чатах работают. Включить обратно: /resume"


def resume(st):
    back = st.pop("paused", None) or ["news.yml", "promo.yml"]
    for f in back:
        gh("PUT", f"actions/workflows/{f}/enable")
    return "▶️ Включено: " + ", ".join(n for f, n in WORKFLOWS if f in back)


# ---------------- меню и обработчики ----------------
def menu(st):
    paused = bool(st.get("paused"))
    q = len([r for r in st.get("reels", {}).values() if r.get("status") == "wait"])
    txt = ("🎛 <b>Панель сети «… сегодня»</b>\n\nКнопки срабатывают в течение 5 минут (бот живёт в GitHub Actions).\n"
           "Каждый вечер в 21:00 придёт отчёт, по понедельникам в 09:00 итоги недели, а при сбое сразу алерт.")
    return txt, kb([
        [btn("📊 Статистика", "p:stats"), btn("📰 Посты", "p:posts")],
        [btn("🩺 Проверка", "p:doc"), btn(f"🎬 Ролики{f' ({q})' if q else ''}", "p:reels")],
        [btn("🔗 Ссылки для профилей", "p:links"), btn("▶️ Включить всё", "p:resume") if paused else btn("⏸ Пауза всего", "p:pause")],
        [btn("🔁 Перенос людей", "t:home")],
    ])


HELP = ("Команды: /menu /stats /posts /doctor /report /pause /resume /perenos\n"
        "Под роликами: «Опубликовать» отправит их в Instagram и Facebook, «Выложил в TikTok» отметит ручную публикацию.")


def reels_text(st):
    rs = sorted(st.get("reels", {}).items(), key=lambda x: x[1].get("at", ""), reverse=True)[:6]
    if not rs:
        return "🎬 Роликов пока не было. Они приходят сюда пн/ср/пт в 17:00, когда включён workflow «Reels»."
    names = {"wait": "ждёт решения", "pub": "публикуется", "done": "опубликован", "skip": "пропущен"}
    return "🎬 <b>Ролики</b>\n\n" + "\n".join(
        f"• {berlin(dt.datetime.fromisoformat(r['at'])).strftime('%d.%m %H:%M')}: {names.get(r.get('status'), r.get('status'))}"
        f"{' · TikTok ✅' if r.get('tiktok') else ''}" for _, r in rs)


def handle_message(m, st):
    uid = (m.get("from") or {}).get("id")
    if uid not in owners() or m.get("chat", {}).get("type") != "private":
        return False
    text = (m.get("text") or "").strip()
    cmd = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""
    chat = m["chat"]["id"]
    try:
        if not text.startswith("/") and str(st.get("await", "")).startswith("tr_"):  # шаг мастера переноса
            import transfer_panel as TP
            if TP.on_text(text, chat, st):
                return True
        if cmd:
            st.pop("await", None)
        if cmd in ("/perenos", "/transfer"):
            import transfer_panel as TP
            t, k = TP.home(st)
            say(chat, t, k)
        elif cmd in ("/start", "/menu", "/panel", ""):
            if not text.startswith("/") and st.get("await_link"):  # ссылка на ролик в TikTok
                rid = st.pop("await_link")
                st.setdefault("reels", {}).setdefault(rid, {})["tiktok"] = text[:200]
                say(chat, "✅ Записал ссылку на TikTok. Через час загляните в комментарии: ответ в первый час поднимает охват.")
                return True
            t, k = menu(st)
            say(chat, t, k)
        elif cmd == "/stats":
            say(chat, stats_text(st), kb([[btn("⬅️ Меню", "p:menu")]]))
        elif cmd == "/posts":
            t, k = posts_text()
            say(chat, t, k)
        elif cmd == "/doctor":
            say(chat, doctor_text())
        elif cmd == "/report":
            say(chat, daily_report(st))
        elif cmd == "/pause":
            say(chat, "Остановить публикацию во всех каналах?", kb([[btn("Да, пауза", "p:pause!"), btn("Отмена", "p:menu")]]))
        elif cmd == "/resume":
            say(chat, resume(st))
        else:
            say(chat, HELP)
    except Exception as e:
        log("  ! панель", e)
        say(chat, f"⚠️ Не получилось: {E(str(e))[:300]}")
    return True


def handle_callback(cq, st):
    uid = (cq.get("from") or {}).get("id")
    data = cq.get("data") or ""
    msg = cq.get("message") or {}
    chat = msg.get("chat", {}).get("id")
    try:
        B.tg("answerCallbackQuery", {"callback_query_id": cq["id"]})
    except Exception:
        pass  # кнопку нажали давно: ответ уже не нужен
    if uid not in owners() or not chat:
        return False
    mid = msg.get("message_id")
    try:
        if data == "p:menu":
            t, k = menu(st)
            say(chat, t, k, edit=mid)
        elif data == "p:stats":
            say(chat, stats_text(st), kb([[btn("⬅️ Меню", "p:menu")]]), edit=mid)
        elif data == "p:posts":
            t, k = posts_text()
            say(chat, t, k, edit=mid)
        elif data == "p:doc":
            say(chat, doctor_text(), kb([[btn("⬅️ Меню", "p:menu")]]), edit=mid)
        elif data == "p:links":
            say(chat, "🔗 Для какой соцсети нужны ссылки на каналы? Каждая ссылка помечена: в статистике будет видно, "
                      "сколько подписчиков пришло оттуда.", kb([[btn("Instagram", "p:links:ig"), btn("TikTok", "p:links:tt")],
                                                                 [btn("Facebook", "p:links:fb"), btn("Ссылка в профиле", "p:links:bio")],
                                                                 [btn("⬅️ Меню", "p:menu")]]), edit=mid)
        elif data.startswith("p:links:"):
            src = data[8:]
            links = B.load("invite_links.json", {})
            rows = [f"{city(k)}: {links[k][src]}" for k, *_ in C.CITIES if links.get(k, {}).get(src)]
            say(chat, f"🔗 <b>{SOURCES.get(src, src)}</b>: вставляйте эти ссылки в профиль вместо обычных\n\n<code>" + E("\n".join(rows)) + "</code>"
                if rows else "Ссылки создаются при ближайшем часовом запуске, загляните через час.",
                kb([[btn("⬅️ Назад", "p:links")]]), edit=mid)
        elif data == "p:reels":
            say(chat, reels_text(st), kb([[btn("⬅️ Меню", "p:menu")]]), edit=mid)
        elif data == "p:pause":
            say(chat, "Остановить публикацию во всех каналах?", kb([[btn("Да, пауза", "p:pause!"), btn("Отмена", "p:menu")]]), edit=mid)
        elif data == "p:pause!":
            say(chat, pause(st), kb([[btn("⬅️ Меню", "p:menu")]]), edit=mid)
        elif data == "p:resume":
            say(chat, resume(st), kb([[btn("⬅️ Меню", "p:menu")]]), edit=mid)
        elif data.startswith("p:del:"):
            aid = data[6:]
            a = next((x for x in B.load("articles.json", []) if x["id"] == aid), None)
            title = E(a["tr"][C.MAIN_LANG]["title"]) if a else aid
            say(chat, f"Снять пост «{title}» из канала и с сайта?", kb([[btn("🗑 Да, снять", f"p:del!:{aid}"), btn("Отмена", "p:posts")]]), edit=mid)
        elif data.startswith("p:del!:"):
            say(chat, remove_post(data[7:]), kb([[btn("📰 Посты", "p:posts"), btn("⬅️ Меню", "p:menu")]]), edit=mid)
        elif data.startswith("rl:"):
            reel_action(data, chat, mid, st)
        elif data.startswith("t:"):
            import transfer_panel as TP
            TP.on_callback(data, chat, mid, st)
    except Exception as e:
        log("  ! кнопка", data, e)
        say(chat, f"⚠️ Не получилось: {E(str(e))[:300]}")
    return True


def reel_action(data, chat, mid, st):
    _, act, rid = data.split(":", 2)
    r = st.setdefault("reels", {}).setdefault(rid, {"at": NOW.isoformat(timespec="minutes")})

    def caption_note(note):
        try:
            B.tg("editMessageReplyMarkup", {"chat_id": chat, "message_id": mid, "reply_markup": tiktok_kb(rid, r)})
        except Exception:
            pass
        say(chat, note)

    if act == "ok":
        if r.get("status") in ("pub", "done"):
            return say(chat, "Этот ролик уже отправлен на публикацию.")
        dispatch("reels_publish.yml", {"run_id": rid})
        r["status"] = "pub"
        caption_note("⏳ Публикую в Instagram и Facebook. Пришлю ссылки, когда выйдет (обычно 5–10 минут).")
    elif act == "no":
        r["status"] = "skip"
        caption_note("Ролик пропущен. Его всё равно можно выложить в TikTok вручную.")
    elif act == "tt":
        r["tiktok"] = r.get("tiktok") or "да"
        st["await_link"] = rid
        say(chat, "👍 Отметил TikTok. Пришлите ссылку на ролик одним сообщением (или просто /menu, если не нужно).")


def tiktok_kb(rid, r):
    rows = []
    if r.get("status") not in ("pub", "done", "skip"):
        rows.append([btn("✅ Опубликовать в Instagram и Facebook", f"rl:ok:{rid}")])
        rows.append([btn("❌ Пропустить", f"rl:no:{rid}")])
    if not r.get("tiktok"):
        rows.append([btn("📱 Выложил в TikTok", f"rl:tt:{rid}")])
    return kb(rows) if rows else {"inline_keyboard": []}


# ---------------- атрибуция переходов ----------------
def count_join(cm, st):
    """chat_member в канале: если человек пришёл по меченой ссылке (src-ig-hamburg и т.п.), считаем источник."""
    name = (cm.get("invite_link") or {}).get("name", "")
    new, old = cm.get("new_chat_member", {}).get("status"), cm.get("old_chat_member", {}).get("status")
    if new == "member" and old in ("left", "kicked"):
        src = name.split("-")[1] if name.startswith("src-") and name.count("-") >= 2 else ("ref" if name.startswith("ref") else "other")
        j = B.load("joins.json", {})
        d = j.setdefault(DAY, {})
        d[src] = d.get(src, 0) + 1
        B.save("joins.json", {k: j[k] for k in sorted(j)[-60:]})


def ensure_invite_links():
    """Меченые ссылки-приглашения на каждый канал и источник: по ним видно, какая соцсеть приводит подписчиков.
    Хранятся в data/invite_links.json, используются в подписях Reels, на сайте и в профилях."""
    links = B.load("invite_links.json", {})
    info = B.channels()
    changed = False
    for key, *_ in C.CITIES:
        for src in SOURCES:
            if links.get(key, {}).get(src):
                continue
            try:
                r = B.tg("createChatInviteLink", {"chat_id": info[key]["chat_id"], "name": f"src-{src}-{key}"[:32]}).get("result", {})
                if r.get("invite_link"):
                    links.setdefault(key, {})[src] = r["invite_link"]
                    changed = True
            except Exception as e:
                log("  ! ссылка", key, src, e)
                return links
            time.sleep(0.5)
    if changed:
        B.save("invite_links.json", links)
    return links


# ---------------- отчёты и алерты ----------------
def posted_today():
    arts = [a for a in B.load("articles.json", []) if a.get("posted") is True and not a.get("section")]
    start = (BT.replace(hour=0, minute=0, second=0, microsecond=0) - (BT - NOW)).isoformat()
    return [a for a in arts if a["date"] >= start]


def daily_report(st, snap=None):
    today = posted_today()
    per = {}
    for a in today:
        per[a["city"]] = per.get(a["city"], 0) + 1
    fc = B.load("factcheck.json", {}).get(B.TODAY, {})
    b = B.load("budget.json", {})
    txt = f"🌙 <b>Итог дня, {BT.strftime('%d.%m')}</b>\n\n"
    txt += f"📰 Новостей в каналах: <b>{len(today)}</b>"
    if per:
        txt += " (" + ", ".join(f"{city(k)} {n}" for k, n in sorted(per.items(), key=lambda x: -x[1])[:6]) + ")"
    empty = [city(k) for k, *_ in C.CITIES if k not in per]
    if empty:
        txt += f"\n⚪ Без новостей сегодня: {', '.join(empty)}"
    if fc:
        txt += f"\n✂ Факт-чек: убрано фраз {fc.get('removed', 0)}, отклонено новостей {fc.get('dropped', 0)}"
    if b.get("day") == B.TODAY:
        txt += f"\n🤖 Запросов к Gemini: {b.get('calls', 0)}"
    fails = st.get("fails_today", {}).get(DAY, [])
    txt += f"\n{'❌ Сбоев: ' + str(len(fails)) + ' (' + ', '.join(sorted(set(fails))) + ')' if fails else '✅ Сбоев не было'}"
    txt += "\n\n" + stats_text(st, snap)
    return txt


def weekly_report(st, snap):
    hist = B.load("stats.json", {})
    days = sorted(hist)
    week_ago = (BT - dt.timedelta(days=7)).strftime("%Y-%m-%d")
    older = [d for d in days if d <= week_ago]
    base = hist[older[-1]] if older else None
    txt = "📅 <b>Итоги недели</b>\n\n"
    growth = []
    if base:
        for key, *_ in C.CITIES:
            c, o = snap["ch"].get(key), base.get("ch", {}).get(key)
            if isinstance(c, int) and isinstance(o, int):
                growth.append((c - o, key, c))
        growth.sort(reverse=True)
        tw = sum(g for g, *_ in growth)
        txt += f"Каналы: {'+' if tw >= 0 else ''}{tw} подписчиков за неделю (всего {total(snap['ch'])}).\n"
        top = [f"{city(k)} +{g}" for g, k, _ in growth[:3] if g > 0]
        if top:
            txt += "Быстрее всех: " + ", ".join(top) + "\n"
        slow = [city(k) for g, k, _ in growth if g <= 0]
        if slow and len(slow) <= 8:
            txt += f"Без роста: {', '.join(slow)}\n"
    else:
        txt += f"Подписчиков в каналах сейчас: {total(snap['ch'])}. Сравнение с прошлой неделей появится, когда накопится история.\n"
    j = B.load("joins.json", {})
    by_src = {}
    for i in range(7):
        for s, n in j.get((BT - dt.timedelta(days=i)).strftime("%Y-%m-%d"), {}).items():
            by_src[s] = by_src.get(s, 0) + n
    tips = []
    if not os.environ.get("IG_USER_ID"):
        tips.append("Подключить Instagram и Facebook (инструкция INSTAGRAM_UTRO.md): ролики уже готовы, им нужен только ключ.")
    if growth and [k for g, k, _ in growth if g <= 0]:
        k = [k for g, k, _ in growth if g <= 0][-1]
        tips.append(f"{city(k)}: поделиться гайдом «пиар на сегодня» в одной местной группе Facebook, где это разрешено.")
    if by_src:
        best = max(by_src.items(), key=lambda x: x[1])
        tips.append(f"Больше всего людей пришло из источника «{SOURCES.get(best[0], best[0])}» ({best[1]}). Туда стоит вкладывать время.")
    tips.append("Ответить в комментариях под последним роликом в первый час после выхода: это самый дешёвый рост охвата.")
    txt += "\n💡 <b>На эту неделю</b>\n" + "\n".join(f"{i}. {t}" for i, t in enumerate(tips[:3], 1))
    return txt


def check_failures(st):
    """Алерт, если какой-то workflow упал за последние 2 часа (каждый сбой один раз)."""
    seen = set(st.get("seen_fail", []))
    for f, name in [w for w in WORKFLOWS if w[0] != "welcome.yml"]:
        state, runs = wf_state(f)
        for r in runs:
            if r.get("conclusion") in ("failure", "timed_out") and r["id"] not in seen and \
                    (NOW - dt.datetime.fromisoformat(r["created_at"].replace("Z", "+00:00"))).total_seconds() < 7200:
                seen.add(r["id"])
                st.setdefault("fails_today", {}).setdefault(DAY, []).append(name)
                alert(st, f"fail-{r['id']}", f"<b>{name}</b>: запуск упал.\n<a href=\"{r['html_url']}\">Лог</a> · /doctor", 0)
    st["seen_fail"] = sorted(seen)[-50:]
    st["fails_today"] = {k: v for k, v in st.get("fails_today", {}).items() if k >= (BT - dt.timedelta(days=2)).strftime("%Y-%m-%d")}
    # новости давно не выходили, хотя workflow включён
    arts = B.load("articles.json", [])
    if arts and not st.get("paused"):
        last = max(a["date"] for a in arts[:50])
        hours = (NOW - dt.datetime.fromisoformat(last)).total_seconds() / 3600
        if hours > 9 and 7 <= BT.hour <= 22:
            state, _ = wf_state("news.yml")
            if state == "active":
                alert(st, "stale", f"Новых новостей нет уже {int(hours)} ч. Проверьте /doctor (часто это кончился лимит Gemini).", 240)
    b = B.load("budget.json", {})
    lim = int(os.environ.get("GEMINI_DAILY_LIMIT", "40")) * max(1, int(os.environ.get("GEMINI_KEYS_COUNT", "1")))
    if b.get("day") == B.TODAY and b.get("calls", 0) >= lim and BT.hour < 18:
        alert(st, f"gemini-{B.TODAY}", f"Дневной лимит Gemini исчерпан уже к {BT.strftime('%H:%M')}: до завтра новости "
                                        "не будут пересказываться. Помогает второй бесплатный ключ из другого проекта AI Studio "
                                        "(секрет GEMINI_API_KEYS, по ключу на строку) или ключ Groq.", 24 * 60)


def tick():
    st = load_state()
    oid = owner()
    if not oid or not os.environ.get("TELEGRAM_BOT_TOKEN"):
        log("Панель: нет владельца или токена")
        return
    try:
        check_failures(st)
    except Exception as e:
        log("  ! проверка сбоев", e)
    hist = B.load("stats.json", {})
    snap = None
    if BT.hour >= 21 and DAY not in hist:  # снимок подписчиков раз в день + отчёт за день
        snap = snapshot()
        hist[DAY] = snap
        B.save("stats.json", {k: hist[k] for k in sorted(hist)[-120:]})
        if os.environ.get("PANEL_DAILY", "1") == "1":
            try:
                say(oid, daily_report(st, snap))
            except Exception as e:
                log("  ! отчёт", e)
    if BT.weekday() == 0 and BT.hour >= 9 and st.get("weekly") != DAY:
        snap = snap or snapshot()
        try:
            say(oid, weekly_report(st, snap))
        except Exception as e:
            log("  ! недельный отчёт", e)
        st["weekly"] = DAY
    if not st.get("hello"):  # первый запуск: показать владельцу панель
        try:
            t, k = menu(st)
            say(oid, "Новая панель управления сетью. " + t, k)
            st["hello"] = DAY
        except Exception as e:
            log("  ! приветствие владельцу (нажмите Start у бота)", e)
    if not st.get("links_ok"):
        try:
            ensure_invite_links()
            st["links_ok"] = DAY
        except Exception as e:
            log("  ! ссылки", e)
    save_state(st, "tick")


def process_updates(updates):
    """Вызывается из promo.cmd_welcome для событий, которые не относятся к приветствиям: личка владельца,
    нажатия кнопок, вступления в каналы. Возвращает множество update_id, которые обработаны."""
    st = load_state()
    channel_ids = {str(v.get("chat_id")) for v in B.channels().values()}
    handled = 0
    for u in updates:
        try:
            if u.get("callback_query"):
                handled += bool(handle_callback(u["callback_query"], st))
            elif u.get("chat_member") and u["chat_member"].get("chat", {}).get("type") == "channel":
                count_join(u["chat_member"], st)
            elif u.get("message") and u["message"].get("chat", {}).get("type") == "private":
                if u["message"].get("date", 0) > time.time() - 6 * 3600:
                    handled += bool(handle_message(u["message"], st))
        except Exception as e:
            log("  ! панель: событие", e)
    save_state(st, "ui")
    return handled


if __name__ == "__main__":
    {"tick": tick}[sys.argv[1] if len(sys.argv) > 1 else "tick"]()
