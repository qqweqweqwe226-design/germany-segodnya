# -*- coding: utf-8 -*-
"""Раздел панели «🔁 Перенос людей» (кнопки с префиксом t:, команда /perenos).

Что умеет:
  • обзор: аккаунты, пары, сколько добавлено сегодня и всего, кто ждёт, у кого проблема;
  • новая пара в 3 нажатия: группа-источник → куда добавлять → аккаунт (свои чаты приходят кнопками);
  • пауза / удаление пары, смена аккаунта у пары;
  • аккаунты: дневной лимит 5–20, «Сбросить стоп» после PEER_FLOOD, добавление нового аккаунта с инструкцией;
  • 🚀 запустить сейчас, 🔍 проверить пары, ⏹ остановить всё (текущий запуск отменяется сразу).

Настройки пишет в data/transfer_pairs.json (его коммитит workflow «Приветствие»), сводку читает из
data/transfer_status.json (его коммитит workflow «Перенос участников»)."""
import datetime as dt
import html
import json
import os
import re
import time

import bot as B
import panel as P

E = html.escape
CFG = "transfer_pairs.json"
STATUS = "transfer_status.json"
WF = "transfer.yml"
HARD_MAX = 20
PAGE = 8
DEFAULT = {"paused": False, "accounts": {"MAIN": {"daily_max": HARD_MAX}},
           "pairs": [{"id": "hamburg", "account": "MAIN", "source": "У нас в Гамбурге",
                      "target": "Гамбург сегодня", "enabled": True}]}


# ---------------- данные ----------------
def load_cfg():
    cfg = B.load(CFG, None) or json.loads(json.dumps(DEFAULT))
    cfg.setdefault("paused", False)
    cfg.setdefault("accounts", {})
    cfg.setdefault("pairs", [])
    return cfg


def save_cfg(cfg):
    B.save(CFG, cfg)


def status():
    s = B.load(STATUS, {})
    s.setdefault("accounts", {})
    s.setdefault("pairs", {})
    s.setdefault("chats", [])
    return s


def accounts(cfg, stt):
    accs = ["MAIN"] + [a for a in cfg["accounts"] if a != "MAIN"]
    for a in list(stt["accounts"]) + [a for c in stt["chats"] for a in c.get("in", [])]:
        if a not in accs:
            accs.append(a)
    return accs


def short(s, n=26):
    s = str(s or "—")
    return s if len(s) <= n else s[:n - 1] + "…"


def chat_by_id(stt, cid):
    return next((c for c in stt["chats"] if str(c["id"]) == str(cid)), None)


def pair(cfg, pid):
    return next((p for p in cfg["pairs"] if p["id"] == pid), None)


def ptitles(p, ps=None):
    ps = ps or {}
    return (ps.get("source") or p.get("source_title") or p["source"],
            ps.get("target") or p.get("target_title") or p["target"])


def when(iso):
    if not iso:
        return ""
    try:
        t = dt.datetime.fromisoformat(iso)
        return t.strftime("%d.%m %H:%M")
    except Exception:
        return iso[:16]


def today_of(a):
    return a.get("added_today", 0) if a.get("day") == P.DAY else 0


def acc_line(acc, cfg, stt):
    a = stt["accounts"].get(acc, {})
    lim = min(int(cfg["accounts"].get(acc, {}).get("daily_max", HARD_MAX)), a.get("daily_limit") or HARD_MAX)
    name = f" — {E(a['name'])}" if a.get("name") else ""
    icon = "🟢" if a.get("connected") else ("🔴" if a else "⚪")
    st = a.get("status") or "ещё не запускался"
    return f"{icon} <b>{E(acc)}</b>{name}\n    сегодня {today_of(a)} из {lim} · {E(st)}"


def pair_icon(p, ps):
    if not p.get("enabled", True):
        return "⏸"
    if ps.get("ok") is False:
        return "⚠️"
    if ps.get("ok"):
        return "✅"
    return "⏳"


# ---------------- GitHub ----------------
def runs_now():
    try:
        r = P.gh("GET", f"actions/workflows/{WF}/runs?per_page=5").get("workflow_runs", [])
        return [x for x in r if x.get("status") in ("queued", "in_progress", "waiting", "pending")]
    except Exception:
        return []


def secret_link():
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    return f"https://github.com/{repo}/settings/secrets/actions/new" if repo else ""


# ---------------- экраны ----------------
def home(st):
    cfg, stt = load_cfg(), status()
    active = runs_now()
    if cfg.get("paused"):
        head = "⏹ <b>Остановлен</b> из панели. Нажмите ▶️, чтобы включить."
    elif active:
        head = "▶️ <b>Сейчас идёт запуск</b>: людей добавляет с паузами 2–7 минут."
    else:
        head = "✅ Включён: сам запускается каждый день в 9:17, людей добавляет с 9 до 22."
    txt = f"🔁 <b>Перенос людей</b>\n{head}"
    if stt.get("updated"):
        txt += f"\n<i>Сводка от {when(stt['updated'])}</i>"
    txt += "\n\n👤 <b>Аккаунты</b>\n" + "\n".join(acc_line(a, cfg, stt) for a in accounts(cfg, stt))
    rows = []
    if cfg["pairs"]:
        lines = []
        for i, p in enumerate(cfg["pairs"], 1):
            ps = stt["pairs"].get(p["id"], {})
            s, t = ptitles(p, ps)
            line = f"{i}. {pair_icon(p, ps)} {E(short(s, 32))} → {E(short(t, 32))} · {E(p['account'])}"
            nums = []
            if ps.get("today") and (ps.get("last") or "")[:10] == P.DAY:
                nums.append(f"сегодня +{ps['today']}")
            if ps.get("done") is not None:
                nums.append(f"всего {ps['done']}")
            if ps.get("queue") is not None:
                nums.append(f"ждут {ps['queue']}")
            if ps.get("failed"):
                nums.append(f"нельзя добавить {ps['failed']}")
            if nums:
                line += "\n    " + " · ".join(nums)
            if ps.get("ok") is False and p.get("enabled", True):
                line += f"\n    ⚠️ {E(ps.get('status', ''))}"
            lines.append(line)
            rows.append([P.btn(f"{i}. {short(s, 18)} → {short(t, 18)}", f"t:p:{p['id']}")])
        txt += "\n\n🔗 <b>Пары</b> (откуда → куда · аккаунт)\n" + "\n".join(lines)
    else:
        txt += "\n\n🔗 Пар пока нет. Нажмите «➕ Новая пара»."
    rows += [
        [P.btn("➕ Новая пара", "t:add"), P.btn("👤 Аккаунты", "t:accs")],
        [P.btn("🚀 Запустить сейчас", "t:run"), P.btn("🔍 Проверить", "t:check")],
        [P.btn("▶️ Включить перенос", "t:go") if cfg.get("paused") else P.btn("⏹ Остановить всё", "t:stop"),
         P.btn("🔄 Обновить", "t:home")],
        [P.btn("❓ Как это работает", "t:help"), P.btn("⬅️ Меню", "p:menu")],
    ]
    return txt, P.kb(rows)


def pair_card(pid):
    cfg, stt = load_cfg(), status()
    p = pair(cfg, pid)
    if not p:
        return "Пара не найдена (уже удалена).", P.kb([[P.btn("⬅️ Назад", "t:home")]])
    ps = stt["pairs"].get(pid, {})
    s, t = ptitles(p, ps)
    on = p.get("enabled", True)
    txt = (f"{pair_icon(p, ps)} <b>Пара</b>\n\nОткуда: <b>{E(s)}</b>\nКуда: <b>{E(t)}</b>\nАккаунт: <b>{E(p['account'])}</b>\n"
           f"Состояние: {E('на паузе' if not on else ps.get('status') or 'ещё не проверялась')}\n")
    if ps.get("active") is not None:
        txt += (f"\nПисали в источнике за 30 дней: {ps['active']}\nУже перенесено: {ps.get('done', 0)}\n"
                f"Ждут переноса: {ps.get('queue', 0)}\nНельзя добавить (приватность и т. п.): {ps.get('failed', 0)}\n")
    if ps.get("last"):
        txt += f"Последнее добавление: {when(ps['last'])}\n"
    return txt, P.kb([
        [P.btn("⏸ Пауза" if on else "▶️ Включить", f"t:tog:{pid}"), P.btn("👤 Сменить аккаунт", f"t:pa:{pid}")],
        [P.btn("🗑 Удалить пару", f"t:del:{pid}")],
        [P.btn("⬅️ Назад", "t:home")],
    ])


def chooser(stt, step, page=0, exclude=None):
    """Кнопки выбора своего чата. step: 'as' (источник, только группы) или 'at' (цель)."""
    chats = [c for c in stt["chats"] if str(c["id"]) != str(exclude)]
    if step == "as":
        chats = [c for c in chats if c.get("kind") == "group"]
    else:
        chats.sort(key=lambda c: (c.get("kind") != "channel", c["title"].casefold()))
    pages = max(1, (len(chats) + PAGE - 1) // PAGE)
    page = max(0, min(page, pages - 1))
    rows = [[P.btn(("📢 " if c.get("kind") == "channel" else "👥 ") + short(c["title"], 40), f"t:{step}:{c['id']}")]
            for c in chats[page * PAGE:(page + 1) * PAGE]]
    nav = []
    if page > 0:
        nav.append(P.btn("◀️", f"t:{step}pg:{page - 1}"))
    if page < pages - 1:
        nav.append(P.btn(f"▶️ ещё ({page + 2}/{pages})", f"t:{step}pg:{page + 1}"))
    rows.append(nav)
    rows.append([P.btn("❌ Отмена", "t:home")])
    return chats, P.kb(rows)


def ask_source(st, page=0):
    stt = status()
    st["tr_new"] = {}
    st["await"] = "tr_src"
    chats, k = chooser(stt, "as", page)
    txt = "➕ <b>Новая пара — шаг 1 из 3</b>\n\n<b>Откуда</b> берём людей? Это группа, где они пишут.\n"
    txt += ("Выберите свою группу кнопкой или пришлите название, @username или ссылку сообщением."
            if chats else
            "Списка ваших чатов ещё нет: он появится после 🔍 Проверить (1–3 минуты). "
            "А пока можно прислать название, @username или ссылку группы сообщением.")
    return txt, k


def ask_target(st, page=0):
    stt = status()
    new = st.get("tr_new") or {}
    st["await"] = "tr_dst"
    chats, k = chooser(stt, "at", page, exclude=new.get("source"))
    txt = (f"➕ <b>Новая пара — шаг 2 из 3</b>\n\nОткуда: <b>{E(new.get('source_title', ''))}</b>\n\n"
           "<b>Куда</b> добавлять людей? Канал или группа.\n"
           + ("Выберите кнопкой или пришлите название, @username или ссылку." if chats else
              "Пришлите название, @username или ссылку сообщением."))
    return txt, k


def ask_account(st):
    cfg, stt = load_cfg(), status()
    new = st.get("tr_new") or {}
    st.pop("await", None)
    accs = accounts(cfg, stt)
    src, dst = chat_by_id(stt, new.get("source")), chat_by_id(stt, new.get("target"))
    if src and dst:
        good = [a for a in accs if a in src.get("in", []) and a in dst.get("inv", [])]
    else:
        good = []
    if len(good) == 1 or (len(accs) == 1 and not (src and dst)):
        new["account"] = (good or accs)[0]
        return confirm(st)
    txt = (f"➕ <b>Новая пара — шаг 3 из 3</b>\n\nОткуда: <b>{E(new.get('source_title', ''))}</b>\n"
           f"Куда: <b>{E(new.get('target_title', ''))}</b>\n\n<b>Каким аккаунтом</b> переносить?")
    if src and dst and not good:
        txt += ("\n\n⚠️ Ни один подключённый аккаунт сейчас не может это сделать: аккаунт должен состоять в источнике "
                "и иметь право «Добавлять участников» в цели. Можно выбрать аккаунт и выдать ему право потом, "
                "пара заработает после следующей проверки.")
    pick = good or accs
    rows = [[P.btn(f"👤 {a}" + (f" — {short(stt['accounts'].get(a, {}).get('name'), 24)}" if stt['accounts'].get(a, {}).get('name') else ""),
                   f"t:aa:{a}")] for a in pick]
    rows.append([P.btn("❌ Отмена", "t:home")])
    return txt, P.kb(rows)


def confirm(st):
    new = st.get("tr_new") or {}
    txt = (f"➕ <b>Проверьте новую пару</b>\n\nОткуда: <b>{E(new.get('source_title', ''))}</b>\n"
           f"Куда: <b>{E(new.get('target_title', ''))}</b>\nАккаунт: <b>{E(new.get('account', ''))}</b>\n\n"
           "Каждый день аккаунт добавит в цель часть тех, кто писал в источнике за последние 30 дней.")
    return txt, P.kb([[P.btn("✅ Сохранить", "t:save"), P.btn("❌ Отмена", "t:home")]])


def save_new(st):
    new = st.pop("tr_new", None) or {}
    st.pop("await", None)
    if not (new.get("source") and new.get("target") and new.get("account")):
        return "Мастер устарел, начните заново.", P.kb([[P.btn("➕ Новая пара", "t:add"), P.btn("⬅️ Назад", "t:home")]])
    cfg = load_cfg()
    for p in cfg["pairs"]:
        if str(p["source"]) == str(new["source"]) and str(p["target"]) == str(new["target"]):
            return "Такая пара уже есть.", P.kb([[P.btn("⬅️ К переносу", "t:home")]])
    pid = "p" + format(int(time.time()) % 10 ** 8, "x")
    cfg["pairs"].append({"id": pid, "account": new["account"], "source": str(new["source"]),
                         "source_title": new.get("source_title", ""), "target": str(new["target"]),
                         "target_title": new.get("target_title", ""), "enabled": True})
    cfg["accounts"].setdefault(new["account"], {"daily_max": HARD_MAX})
    save_cfg(cfg)
    return ("✅ Пара сохранена. Её проверит ближайший запуск (каждый день в 9:17), "
            "или нажмите 🔍 Проверить, чтобы узнать сразу, всё ли в порядке."), \
        P.kb([[P.btn("🔍 Проверить сейчас", "t:check"), P.btn("⬅️ К переносу", "t:home")]])


def accounts_screen():
    cfg, stt = load_cfg(), status()
    accs = accounts(cfg, stt)
    txt = ("👤 <b>Аккаунты для переноса</b>\n\n" + "\n".join(acc_line(a, cfg, stt) for a in accs) +
           "\n\nУ каждого аккаунта свой дневной лимит (не больше 20), он делится на все его пары. "
           "Несколько аккаунтов = больше людей в день без риска для одного.")
    rows = [[P.btn(f"👤 {a} · {cfg['accounts'].get(a, {}).get('daily_max', HARD_MAX)}/день", f"t:a:{a}")] for a in accs]
    rows += [[P.btn("➕ Добавить аккаунт", "t:aadd")], [P.btn("⬅️ Назад", "t:home")]]
    return txt, P.kb(rows)


def account_card(acc):
    cfg, stt = load_cfg(), status()
    a = stt["accounts"].get(acc, {})
    cur = int(cfg["accounts"].get(acc, {}).get("daily_max", HARD_MAX))
    used = [p for p in cfg["pairs"] if p["account"] == acc]
    txt = acc_line(acc, cfg, stt)
    txt += f"\n\nСекрет в GitHub: <code>{'TG_SESSION' if acc == 'MAIN' else 'TG_SESSION_' + E(acc)}</code>"
    txt += f"\nПар у аккаунта: {len(used)}\nПотолок в день: <b>{cur}</b> (лимит растёт с 8 до потолка, если день прошёл без ошибок)"
    if a.get("pause_until"):
        txt += f"\nПауза до: {when(a['pause_until'])}"
    rows = [[P.btn(("● " if n == cur else "") + str(n), f"t:lim:{acc}:{n}") for n in (5, 10, 15, 20)]]
    if a.get("peer_floods") or a.get("pause_until") or "остановлен" in (a.get("status") or ""):
        rows.append([P.btn("♻️ Сбросить стоп", f"t:rst:{acc}")])
    if acc != "MAIN" and not used:
        rows.append([P.btn("🗑 Убрать аккаунт", f"t:adel:{acc}")])
    rows.append([P.btn("⬅️ Аккаунты", "t:accs")])
    return txt, P.kb(rows)


def connect_help(acc):
    sec = "TG_SESSION" if acc == "MAIN" else f"TG_SESSION_{acc}"
    link = secret_link()
    return (f"👤 Аккаунт <b>{E(acc)}</b> добавлен. Подключите его один раз:\n\n"
            "1. На ПК в папке <code>perenos</code> запустите <code>zapusk_login.bat</code> и войдите в Telegram "
            "<b>этого</b> аккаунта (номер и код).\n"
            "2. Запустите <code>kopirovat_sessiyu.bat</code>: строка сессии окажется в буфере обмена.\n"
            f"3. GitHub → Settings → Secrets → Actions → New repository secret. Имя: <code>{sec}</code>, значение: Ctrl+V."
            + (f" <a href=\"{link}\">Открыть</a>" if link else "") + "\n"
            "4. Удалите файл tg_session.txt и нажмите 🔍 Проверить.\n\n"
            "Строку сессии никому не показывайте: по ней можно войти в аккаунт.")


HELP = ("❓ <b>Как работает перенос</b>\n\n"
        "• Пара = откуда (группа, где люди пишут) → куда (ваш канал или группа). Аккаунт берёт тех, "
        "кто писал в источнике за 30 дней, и понемногу добавляет их в цель.\n"
        "• Подходят только ваши чаты: хотя бы один из подключённых аккаунтов должен быть там админом или владельцем. "
        "Сам переносящий аккаунт админом быть не обязан: ему нужно состоять в источнике и иметь право "
        "«Добавлять участников» в цели.\n"
        "• Темп: до 20 человек в день на аккаунт, паузы 2–7 минут, только с 9 до 22. Так Telegram не режет аккаунт.\n"
        "• Если Telegram всё же ограничит (PEER_FLOOD), аккаунт сам уходит в паузу на 3 дня, после трёх раз "
        "останавливается. Снять: Аккаунты → «Сбросить стоп».\n"
        "• Люди со строгой приватностью не добавляются, их видно как «нельзя добавить».\n"
        "• ⏹ Остановить всё срабатывает сразу: текущий запуск отменяется.\n"
        "• Кнопки срабатывают за 1–5 минут: бот живёт в GitHub Actions.")


# ---------------- действия ----------------
def stop_all():
    cfg = load_cfg()
    cfg["paused"] = True
    save_cfg(cfg)
    n = 0
    for r in runs_now():
        try:
            P.gh("POST", f"actions/runs/{r['id']}/cancel")
            n += 1
        except Exception as e:
            P.log("  ! отмена запуска", e)
    return "⏹ Перенос остановлен." + (" Текущий запуск отменён." if n else "") + " Включить обратно: ▶️."


def start_run(mode):
    cfg = load_cfg()
    if mode == "run" and cfg.get("paused"):
        return "Перенос остановлен. Сначала нажмите ▶️ «Включить перенос»."
    if runs_now():
        return "Запуск уже идёт или стоит в очереди. Итог придёт сообщением."
    P.dispatch(WF, {"mode": mode})
    if mode == "check":
        return "🔍 Проверяю пары и список ваших чатов. Итог придёт сообщением через 1–3 минуты."
    if not (9 <= P.BT.hour < 22):
        return "Сейчас вне рабочих часов (9–22), поэтому запуск только проверит пары. Добавлять начнёт утром."
    return "🚀 Запуск поставлен: через 1–3 минуты начнёт добавлять людей с паузами 2–7 минут. Итог придёт сообщением."


def on_callback(data, chat, mid, st):
    back = P.kb([[P.btn("⬅️ К переносу", "t:home")]])
    parts = data.split(":")
    act, arg = parts[1], parts[2] if len(parts) > 2 else ""
    st.pop("await", None)  # ждём текст только на шаге, который сам это попросит заново
    if act == "home":
        st.pop("tr_new", None)
        t, k = home(st)
    elif act == "p":
        t, k = pair_card(arg)
    elif act == "tog":
        cfg = load_cfg()
        p = pair(cfg, arg)
        if p:
            p["enabled"] = not p.get("enabled", True)
            save_cfg(cfg)
        t, k = pair_card(arg)
    elif act == "del":
        cfg = load_cfg()
        p = pair(cfg, arg)
        if not p:
            t, k = home(st)
        else:
            s, d = ptitles(p, status()["pairs"].get(arg))
            t, k = (f"Удалить пару «{E(s)} → {E(d)}»? Перенесённые люди останутся в цели.",
                    P.kb([[P.btn("🗑 Да, удалить", f"t:del!:{arg}"), P.btn("Отмена", f"t:p:{arg}")]]))
    elif act == "del!":
        cfg = load_cfg()
        cfg["pairs"] = [p for p in cfg["pairs"] if p["id"] != arg]
        save_cfg(cfg)
        t, k = home(st)
        t = "🗑 Пара удалена.\n\n" + t
    elif act == "pa":
        cfg, stt = load_cfg(), status()
        t = "Каким аккаунтом переносить в этой паре?"
        k = P.kb([[P.btn(f"👤 {a}", f"t:pa2:{arg}:{a}")] for a in accounts(cfg, stt)] + [[P.btn("⬅️ Назад", f"t:p:{arg}")]])
    elif act == "pa2":
        cfg = load_cfg()
        p = pair(cfg, arg)
        if p and len(parts) > 3:
            p["account"] = parts[3]
            save_cfg(cfg)
        t, k = pair_card(arg)
    elif act == "add":
        t, k = ask_source(st)
    elif act == "aspg":
        t, k = ask_source(st, int(arg or 0))
    elif act == "atpg":
        t, k = ask_target(st, int(arg or 0))
    elif act == "as":
        c = chat_by_id(status(), arg)
        st["tr_new"] = {"source": arg, "source_title": c["title"] if c else arg}
        t, k = ask_target(st)
    elif act == "at":
        c = chat_by_id(status(), arg)
        st.setdefault("tr_new", {}).update(target=arg, target_title=c["title"] if c else arg)
        t, k = ask_account(st)
    elif act == "aa":
        st.setdefault("tr_new", {})["account"] = arg
        t, k = confirm(st)
    elif act == "save":
        t, k = save_new(st)
    elif act == "accs":
        t, k = accounts_screen()
    elif act == "a":
        t, k = account_card(arg)
    elif act == "lim":
        cfg = load_cfg()
        n = max(1, min(HARD_MAX, int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else HARD_MAX))
        cfg["accounts"].setdefault(arg, {})["daily_max"] = n
        save_cfg(cfg)
        t, k = account_card(arg)
    elif act == "rst":
        cfg = load_cfg()
        cfg["accounts"].setdefault(arg, {"daily_max": HARD_MAX})["reset_at"] = P.NOW.isoformat(timespec="seconds")
        save_cfg(cfg)
        t, k = account_card(arg)
        t = ("♻️ Стоп будет снят при следующем запуске, лимит начнётся с 5 в день. "
             "Если Telegram ограничил аккаунт недавно, лучше подождать неделю.\n\n") + t
    elif act == "adel":
        cfg = load_cfg()
        if arg != "MAIN" and not any(p["account"] == arg for p in cfg["pairs"]):
            cfg["accounts"].pop(arg, None)
            save_cfg(cfg)
        t, k = accounts_screen()
        t = f"Аккаунт {E(arg)} убран из списка. Секрет TG_SESSION_{E(arg)} в GitHub удалите вручную.\n\n" + t
    elif act == "aadd":
        st["await"] = "tr_acc"
        t, k = ("👤 <b>Новый аккаунт</b>\n\nПришлите короткое имя латиницей, например <code>ALT1</code> "
                "(буквы, цифры, _). По нему будет называться секрет TG_SESSION_ИМЯ."), \
            P.kb([[P.btn("❌ Отмена", "t:accs")]])
    elif act == "run":
        t, k = start_run("run"), back
    elif act == "check":
        t, k = start_run("check"), back
    elif act == "stop":
        t, k = stop_all(), P.kb([[P.btn("▶️ Включить перенос", "t:go"), P.btn("⬅️ К переносу", "t:home")]])
    elif act == "go":
        cfg = load_cfg()
        cfg["paused"] = False
        save_cfg(cfg)
        t, k = ("▶️ Перенос снова включён. Следующий запуск завтра в 9:17 или кнопкой 🚀.",
                P.kb([[P.btn("🚀 Запустить сейчас", "t:run"), P.btn("⬅️ К переносу", "t:home")]]))
    elif act == "help":
        t, k = HELP, back
    else:
        t, k = home(st)
    P.say(chat, t, k, edit=mid)


def on_text(text, chat, st):
    """Ответ текстом на шаге мастера (название/ссылка чата, имя аккаунта)."""
    step = st.get("await")
    text = text.strip()[:200]
    if step == "tr_src":
        stt = status()
        c = next((c for c in stt["chats"] if c["title"].casefold() == text.casefold()), None)
        st["tr_new"] = {"source": str(c["id"]) if c else text, "source_title": c["title"] if c else text}
        t, k = ask_target(st)
    elif step == "tr_dst":
        stt = status()
        c = next((c for c in stt["chats"] if c["title"].casefold() == text.casefold()), None)
        st.setdefault("tr_new", {}).update(target=str(c["id"]) if c else text, target_title=c["title"] if c else text)
        t, k = ask_account(st)
    elif step == "tr_acc":
        name = re.sub(r"[^A-Z0-9_]", "", text.upper())[:16]
        if not name or name == "MAIN":
            t, k = ("Нужно имя латиницей, например ALT1 (MAIN уже есть). Пришлите ещё раз.",
                    P.kb([[P.btn("❌ Отмена", "t:accs")]]))
        else:
            st.pop("await", None)
            cfg = load_cfg()
            cfg["accounts"].setdefault(name, {"daily_max": HARD_MAX})
            save_cfg(cfg)
            t, k = connect_help(name), P.kb([[P.btn("🔍 Проверить", "t:check"), P.btn("👤 Аккаунты", "t:accs")]])
    else:
        return False
    P.say(chat, t, k)
    return True
