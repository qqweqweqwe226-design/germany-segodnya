# -*- coding: utf-8 -*-
"""Бесплатное автопродвижение сетки «… сегодня». Работает само в GitHub Actions.
  python promo.py post     — промо-посты по расписанию (подборки, соседи по сети, папка, вопрос недели в чатах)
  python promo.py social   — свежие новости в свои Bluesky/Mastodon (если заданы ключи)
  python promo.py indexnow — сообщить Bing/Yandex/Seznam/Naver о новых страницах сайта (IndexNow)
  python promo.py welcome  — приветствие новичков в чатах и ответ на /start боту (отдельный workflow, раз в 15 мин)
  python promo.py all      — post + social + indexnow
Никаких рассылок людям, сбора участников и постов в чужие чаты: только свои каналы, свои чаты, свои страницы.
Ключи (все необязательные, без них соответствующая часть просто пропускается):
  TELEGRAM_BOT_TOKEN, SITE_URL, BLUESKY_HANDLE + BLUESKY_APP_PASSWORD, MASTODON_URL + MASTODON_TOKEN.
Ссылки на папку и id чатов: data/promo_links.json (пишет promo_setup.py на компьютере)."""
import datetime as dt
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse

import bot as B
import config as C
import guides as G
import checklist as CL
import holidays as HD

E = html.escape
NOW = B.NOW
BERLIN = NOW + dt.timedelta(hours=1)  # зимнее время; летом на час раньше, для расписания не критично
HOUR, WD, DAY = BERLIN.hour, BERLIN.weekday(), BERLIN.strftime("%Y-%m-%d")  # WD: 0=пн … 6=вс
INDEXNOW_KEY = "5e7b2c9a4f1d48e3a6c0b9d2e8f17a43"  # файл static/<ключ>.txt лежит в корне сайта

NEIGHBORS = {
    "hamburg": ["bremen", "hannover", "berlin"], "bremen": ["hamburg", "hannover"], "hannover": ["hamburg", "bremen", "berlin"],
    "berlin": ["leipzig", "dresden", "hamburg"], "leipzig": ["dresden", "berlin"], "dresden": ["leipzig", "berlin"],
    "muenchen": ["nuernberg", "stuttgart"], "nuernberg": ["muenchen", "stuttgart", "frankfurt"], "stuttgart": ["muenchen", "frankfurt"],
    "frankfurt": ["koeln", "stuttgart", "nuernberg"], "koeln": ["duesseldorf", "essen", "frankfurt"],
    "duesseldorf": ["koeln", "essen", "dortmund"], "essen": ["dortmund", "duesseldorf", "koeln"], "dortmund": ["essen", "duesseldorf"],
}

# Вопрос недели в чатах (ритуал сообщества: одна понятная просьба, ответы потом читают новички).
QUESTIONS = [
    "Где в {p} лучший завтрак по выходным? Напишите место и что там заказать 🥐",
    "Какой Termin в {p} вы получали дольше всего и как в итоге записались? Ваш способ сэкономит кому-то месяц.",
    "Посоветуйте врача в {p}, к которому можно попасть без очереди на полгода 🩺",
    "Как вы нашли квартиру в {p}? Сайт, знакомые, объявление в подъезде: напишите, что сработало 🏠",
    "Ваше любимое место для прогулки в {p}? Можно с фото 📸",
    "Где в {p} поесть вкусно и до 15 €? Назовите одно место 🍽",
    "Какие курсы немецкого в {p} вы прошли и стоило ли оно того?",
    "Куда вы ведёте гостей в {p} в первый же день? 🗺",
    "Где в {p} реально найти работу без идеального немецкого? Расскажите, как устроились вы 💼",
    "Чем занять детей в {p}, когда дождь третий день подряд? 🧸",
    "Какой спортзал или бассейн в {p} вы бы выбрали снова? 🏊",
    "Один совет тому, кто переехал в {p} на этой неделе. Что бы вы сказали себе в первый месяц?",
    "Самая полезная находка в {p} за последнее время: магазин, сервис или приложение?",
    "Какой район {g} вы бы посоветовали семье с детьми и почему?",
]


def log(*a):
    print(*a, flush=True)


def links():
    return B.load("promo_links.json", {})


def city(key):
    return C.CITY[key][1]


def prep(key):  # «в Гамбурге»
    return "Германии" if key == "germany" else C.CITY[key][2]


def plural(n, one, few, many):
    n10, n100 = n % 10, n % 100
    w = one if n10 == 1 and n100 != 11 else few if 2 <= n10 <= 4 and not 12 <= n100 <= 14 else many
    return f"{n} {w}"


def share_url(link, text):
    if not link:
        return ""
    return "https://t.me/share/url?" + urllib.parse.urlencode({"url": link, "text": text})


def buttons(rows):
    return {"inline_keyboard": [[{"text": t, "url": u} for t, u in row if u] for row in rows if any(u for _, u in row)]}


_chat_city = None


def chat_city(chat):
    """Город по chat_id канала или чата (для фото города в посте)."""
    global _chat_city
    if _chat_city is None:
        _chat_city = {}
        for k, v in B.channels().items():
            _chat_city[str(v.get("chat_id"))] = k
        for k, v in links().get("groups", {}).items():
            _chat_city[str(v)] = k
    return _chat_city.get(str(chat))


def card(key, text, kicker="Сегодня"):
    """Фото-карточка 1600×900 (свободное фото города + заголовок поста), как у новостей. None, если нет Pillow/фото."""
    try:
        import brand
        import photos
        m = re.search(r"<b>(.*?)</b>", text, re.S)
        title = re.sub(r"<[^>]+>", "", m.group(1) if m else text.split("\n")[0])
        title = re.sub(r"^[^\wА-Яа-яЁё«]+", "", html.unescape(title)).strip()[:110]
        ph = photos.pick({"id": hashlib.md5(text.encode()).hexdigest(), "city": key, "cat": "gorod"})
        path = os.path.join(B.ROOT, "data", f".promo-{hashlib.md5(text.encode()).hexdigest()[:10]}.jpg")
        brand.cover(title, kicker, C.CITY[key][1], path, "gorod", "", ph and ph["path"], ph and photos.credit(ph))
        return path
    except Exception as e:
        log("  (без фото)", e)
        return None


def send_card(chat, path, caption, markup=None, thread=None):
    """sendPhoto файлом, возвращает message_id."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    bnd = "----seg" + hashlib.md5(caption.encode()).hexdigest()
    fields = {"chat_id": str(chat), "caption": caption, "parse_mode": "HTML"}
    if markup and markup.get("inline_keyboard"):
        fields["reply_markup"] = json.dumps(markup, ensure_ascii=False)
    if thread:
        fields["message_thread_id"] = str(thread)
    parts = [f'--{bnd}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n'.encode() + v.encode() + b"\r\n"
             for k, v in fields.items()]
    with open(path, "rb") as f:
        parts.append(f'--{bnd}\r\nContent-Disposition: form-data; name="photo"; filename="card.jpg"\r\n'
                     f'Content-Type: image/jpeg\r\n\r\n'.encode() + f.read() + b"\r\n")
    r = json.loads(B.http(f"https://api.telegram.org/bot{token}/sendPhoto", data=b"".join(parts) + f"--{bnd}--\r\n".encode(),
                          timeout=60, headers={"Content-Type": f"multipart/form-data; boundary={bnd}"}))
    time.sleep(3)
    return r.get("result", {}).get("message_id")


def send(chat, text, markup=None, thread=None, photo=True):
    """Пост с фото-карточкой города, если текст влезает в подпись (1024), иначе обычным сообщением."""
    key = chat_city(chat) if photo else None
    if key and len(re.sub(r"<[^>]+>", "", text)) <= 1000 and os.environ.get("TELEGRAM_BOT_TOKEN"):
        path = card(key, text)
        if path:
            try:
                return send_card(chat, path, text, markup, thread)
            except Exception as e:
                log("  ! фото, шлю текстом", e)
            finally:
                try:
                    os.remove(path)
                except OSError:
                    pass
    p = {"chat_id": chat, "text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}}
    if markup and markup.get("inline_keyboard"):
        p["reply_markup"] = markup
    if thread:
        p["message_thread_id"] = thread
    r = B.tg("sendMessage", p)
    time.sleep(3)
    return r.get("result", {}).get("message_id")


def share_buttons(key, info, lk):
    """Одна кнопка, одно действие: переслать тому, кому это пригодится (пересылки сильнее лайков)."""
    ch = info[key]
    return buttons([[("📤 Отправить тому, кто живёт в " + ("Германии" if key == "germany" else C.CITY[key][2]),
                      share_url(ch.get("channel_link", ""), f"{city(key)} сегодня: местные новости, погода и полезное каждый день"))]])


# ---------------- Промо-посты по расписанию ----------------
def articles_for(key, days, cats=None, min_rank=1):
    since = (NOW - dt.timedelta(days=days)).isoformat()
    res = [a for a in B.load("articles.json", []) if a["date"] >= since
           and (a["city"] == key or (key != "germany" and a["city"] == "germany" and cats))
           and (cats is None or a.get("cat") in cats) and a.get("rank", 3) >= min_rank]
    res.sort(key=lambda a: a["date"], reverse=True)
    return sorted(res, key=lambda a: (a["city"] != key, -a.get("rank", 3)))  # сначала свой город, потом важность, потом свежесть


def digest(key, title, arts, n):
    if len(arts) < 2:
        return None
    rows = []
    for a in arts[:n]:
        t = E(a["tr"][C.MAIN_LANG]["title"])
        rows.append(f"• <a href=\"{E(B.article_url(a))}\">{t}</a>" if B.site_url() else f"• {t}")
    return f"{title}\n\n" + "\n".join(rows)


def neighbor_post(key, other, info):
    lnk = info[other].get("channel_link")
    if not lnk:
        return None
    return (f"🤝 <b>У {C.GEN.get(other, city(other))} есть свой канал</b>\n\n"
            f"Если у вас там родные, друзья или работа, подпишитесь: новости, погода и афиша {C.GEN.get(other, '')} в одном месте.\n"
            f"👉 <a href=\"{E(lnk)}\">{city(other)} сегодня</a>")


def folder_post(lk):
    return ("📁 <b>15 городов Германии в одной папке</b>\n\nКаналы и чаты сети собраны в папку Telegram. "
            f"Нажмите и отметьте свои города:\n👉 <a href=\"{E(lk['folder'])}\">Добавить папку «Германия сегодня»</a>")


def cmd_post():
    info, lk = B.channels(), links()
    st = B.load("promo_state.json", {})
    done = st.setdefault("done", {})
    groups = lk.get("groups", {})
    out = []  # (ключ задачи, chat_id, текст, кнопки, тема)

    def once(task, period):
        tag = f"{task}:{period}"
        if done.get(task) == period:
            return False
        done[task] = period
        log("  задача", tag)
        return True

    week = BERLIN.strftime("%G-%V")
    cities = [c[0] for c in C.CITIES]
    rot = int(BERLIN.strftime("%V"))

    # пн, день: вопрос недели в каждом чате
    if WD == 0 and HOUR >= 11 and once("question", week):
        for i, key in enumerate(cities):
            gid = groups.get(key)
            if gid:
                q = QUESTIONS[(rot + i) % len(QUESTIONS)].format(p=prep(key), g=C.GEN.get(key, city(key)))
                out.append((gid, f"💬 <b>Вопрос недели</b>\n\n{q}", None))
    # вт, день: соседи по сети (каждый город советует соседний, по кругу)
    if WD == 1 and HOUR >= 11 and once("neighbors", week):
        for key in cities[1:]:
            nb = NEIGHBORS.get(key, [])
            if nb:
                txt = neighbor_post(key, nb[rot % len(nb)], info)
                if txt:
                    out.append((info[key]["chat_id"], txt, None))
    # пн/ср/пт, день: «город дня» в общем канале Германии
    if WD in (0, 2, 4) and HOUR >= 11 and once("spotlight", DAY):
        other = cities[1:][(BERLIN.toordinal() // 2) % (len(cities) - 1)]
        lnk = info[other].get("channel_link")
        if lnk:
            out.append((info["germany"]["chat_id"],
                        f"📍 <b>Город дня: {city(other)}</b>\n\nЖивёте в {C.CITY[other][2]} или рядом? "
                        f"В местном канале только то, что касается вашего города: перекрытия, Termin, погода, афиша.\n"
                        f"👉 <a href=\"{E(lnk)}\">{city(other)} сегодня</a>",
                        share_buttons(other, info, lk)))
    # ср, вечер: полезное за неделю (жильё, работа, документы, деньги)
    if WD == 2 and HOUR >= 17 and once("useful", week):
        for key in cities:
            arts = articles_for(key, 7, {"zhilye", "rabota", "dokumenty", "dengi"})
            n = min(len(arts), 6)
            txt = digest(key, f"📌 <b>{plural(n, 'новость', 'новости', 'новостей')} недели про жильё, работу и документы{(' в ' + prep(key)) if key != 'germany' else ''}</b>\n"
                              "Сохраните, чтобы не искать потом.", arts, 6)
            if txt:
                out.append((info[key]["chat_id"], txt, share_buttons(key, info, lk)))
    # чт, вечер: афиша выходных
    if WD == 3 and HOUR >= 17 and once("weekend", week):
        for key in cities[1:]:
            arts = articles_for(key, 5, {"sobytiya"})
            txt = digest(key, f"🎉 <b>{plural(min(len(arts), 6), 'идея', 'идеи', 'идей')} на выходные в {prep(key)}</b>", arts, 6)
            if txt:
                out.append((info[key]["chat_id"], txt, share_buttons(key, info, lk)))
    # сб, день: главное за неделю
    if WD == 5 and HOUR >= 11 and once("week", week):
        for key in cities:
            arts = articles_for(key, 7, min_rank=2)
            txt = digest(key, f"🗓 <b>Неделя в {prep(key)}: {plural(min(len(arts), 7), 'главная новость', 'главные новости', 'главных новостей')}</b>", arts, 7)
            if txt:
                out.append((info[key]["chat_id"], txt, share_buttons(key, info, lk)))
    # 1-го и 15-го: ссылка на папку со всеми городами
    if lk.get("folder") and BERLIN.day in (1, 15) and HOUR >= 11 and once("folder", DAY):
        for key in cities:
            out.append((info[key]["chat_id"], folder_post(lk), None))
    if BERLIN.day in (1, 15) and HOUR >= 11 and once("invite_promo", DAY):
        for key in cities:
            if groups.get(key):
                out.append((groups[key], f"📨 <b>Знаете кого-то в {prep(key)}, кому пригодится этот чат?</b>\n\n"
                                         "Напишите здесь /invite, и бот пришлёт вашу личную ссылку-приглашение. "
                                         "В начале месяца поблагодарим тех, кто позвал больше всех соседей.", None))

    # запуск, один раз: приветственный пост в каждом канале и первый вопрос в каждом чате
    if once("launch", "v1"):
        for i, key in enumerate(cities):
            ch = info[key]
            about = "по всей Германии" if key == "germany" else f"в {prep(key)}"
            rows = [f"Здесь каждый день главное, что происходит {about}: транспорт и перекрытия, документы и законы, "
                    "погода по утрам, афиша на выходные."]
            rows.append("Каждый день выходит практичный гайд: Anmeldung, квартира, врач, Kita и другое.")
            if ch.get("chat"):
                rows.append(f"Вопросы и советы соседей обсуждаем в <a href=\"{E(ch['chat'])}\">чате</a>.")
            if lk.get("folder"):
                rows.append(f"Другие города сети: <a href=\"{E(lk['folder'])}\">папка «Германия сегодня»</a>.")
            out.append((ch["chat_id"], f"👋 <b>{city(key)} сегодня: мы запустились</b>\n\n" + "\n\n".join(rows),
                        share_buttons(key, info, lk)))
            if groups.get(key):
                q = QUESTIONS[(i + 11) % len(QUESTIONS)].format(p=prep(key), g=C.GEN.get(key, city(key)))
                out.append((groups[key], f"💬 <b>Первый вопрос в чате</b>\n\n{q}", None))
        for chat, text, markup in out:  # запуск отправляем сразу, до чек-листов и гайда
            try:
                send(chat, text, markup)
            except Exception as e:
                log("  ! запуск", chat, e)
        out.clear()
    # быстрый старт, один раз: чек-лист «Переезд в <город>» статьёй telegra.ph (открывается прямо в Telegram)
    # + короткий пост со ссылкой в канал (закреп) и чат. Старые PDF удаляет skript/udalit_pdf.py на ПК.
    if HOUR >= 10 and once("magnet", "v3"):
        urls = st.setdefault("magnet_url", {})
        for key in cities:
            try:
                if not urls.get(key):
                    urls[key] = G.tgraph("createPage", {
                        "access_token": G.tgraph_token(st), "title": f"Переезд в {CL.where(key)}: чек-лист первых недель",
                        "author_name": f"{city(key)} сегодня", "author_url": info[key].get("channel_link", ""),
                        "content": json.dumps(CL.tg_nodes(key, G.PORTALS.get(key, "")), ensure_ascii=False)})["url"]
            except Exception as e:
                log("  ! чек-лист telegraph", key, e)
                done.pop("magnet", None)  # повторим в следующий час
                continue
            u = urls[key]
            text = (f"📋 <b>Переезд в {E(CL.where(key))}: чек-лист первых недель</b>\n\n"
                    "Anmeldung, страховка, счёт, Steuer-ID, врач, Kita и важные номера. Всё по шагам.\n\n"
                    f"<a href=\"{E(u)}\">Открыть чек-лист</a> (откроется прямо в Telegram)")
            for chat, pin in ((info[key]["chat_id"], True), (groups.get(key), False)):
                if not chat:
                    continue
                try:
                    mid = send(chat, text, share_buttons(key, info, lk))
                    if pin and mid:
                        st.setdefault("magnet_msg", {})[key] = mid
                        B.tg("pinChatMessage", {"chat_id": chat, "message_id": mid, "disable_notification": True})
                except Exception as e:
                    log("  ! чек-лист", key, e)
    # гайд дня (первые 3 недели по два в день, потом по одному): telegra.ph + анонс в канале города + свои соцсети
    st.setdefault("guides_start", DAY)
    fast = DAY < (dt.date.fromisoformat(st["guides_start"]) + dt.timedelta(days=21)).isoformat()
    slot = DAY + ("-b" if fast and HOUR >= 17 else "")
    if HOUR >= 9 and once("guide", slot):
        try:
            g = G.write_one(st, info)
            if g:
                G.announce(g, info, send, share_buttons, lk)
                fake = {"id": "g-" + g["id"], "city": g["city"], "url": g["url"],
                        "tr": {C.MAIN_LANG: {"title": g["title"], "text": g["lead"]}}}
                for net, fn in (("bluesky", bluesky), ("mastodon", mastodon)):
                    try:
                        fn([fake])
                    except Exception as e:
                        log("  !", net, e)
                log("  гайд:", g["id"], g["url"])
        except Exception as e:
            done.pop("guide", None)  # не вышло: попробуем в следующий запуск
            log("  ! гайд", e)
    # с 14 декабря: праздники следующего года для каждой земли (считаются по закону, без ИИ)
    if BERLIN.month == 12 and BERLIN.day >= 13 and HOUR >= 11 and once("holidays", str(BERLIN.year + 1)):
        for key in cities:
            out.append((info[key]["chat_id"], HD.text(key, BERLIN.year + 1, prep(key)), share_buttons(key, info, lk)))
    # каждое утро: личное сообщение владельцу с готовым текстом и местами, где им поделиться (5 минут ручного пиара)
    if HOUR >= 8 and once("owner_tip", DAY):
        try:
            owner_tip(st, info)
        except Exception as e:
            log("  ! подсказка владельцу", e)
    # 20-го: подборка всех гайдов города «сохраните»
    if BERLIN.day == 20 and HOUR >= 11 and once("guide_list", BERLIN.strftime("%Y-%m")):
        for key in cities:
            txt = G.monthly_list(key, info)
            if txt:
                out.append((info[key]["chat_id"], txt, share_buttons(key, info, lk)))

    sent = 0
    for chat, text, markup in out:
        try:
            send(chat, text, markup)
            sent += 1
        except Exception as e:
            log("  ! не отправлено", chat, e)
    B.save("promo_state.json", st)
    log(f"Промо-постов: {sent}")


def owner_id(st, info):
    """Создатель канала Германии = владелец сети. Бот может написать ему, если тот хоть раз нажал Start у бота."""
    if not st.get("owner_id"):
        adm = B.tg("getChatAdministrators", {"chat_id": info["germany"]["chat_id"]}).get("result", [])
        st["owner_id"] = next((a["user"]["id"] for a in adm if a.get("status") == "creator"), None)
    return st["owner_id"]


def owner_tip(st, info):
    oid = owner_id(st, info)
    if not oid:
        return
    keys = [c[0] for c in C.CITIES]
    n = BERLIN.toordinal()
    key = keys[n % len(keys)]
    nm, pr = city(key), prep(key)
    where = "Германию" if key == "germany" else nm
    gl = [g for g in G.load_guides() if g["city"] == key]
    kind = n // len(keys) % 3
    if kind == 1 and gl:
        g = gl[-1]
        link, paste = g["url"], f"Нашёл понятный разбор: «{g['title']}». Может, кому-то пригодится: {g['url']}"
    elif kind == 2 and BERLIN.month in (12, 1):
        link = info[key].get("channel_link", "")
        paste = f"Кто планирует отпуск: вот все праздники {BERLIN.year + (1 if BERLIN.month == 12 else 0)} {('в ' + pr) if key != 'germany' else 'по Германии'} с днями недели и длинными выходными: {link}"
    else:
        cl, mid = info[key].get("channel_link", ""), st.get("magnet_msg", {}).get(key)
        un = cl.rstrip("/").rsplit("/", 1)[-1] if cl.startswith("https://t.me/") and "/+" not in cl and "joinchat" not in cl else ""
        link = (st.get("magnet_url", {}).get(key) or (f"https://t.me/{un}/{mid}" if un and mid else None) or
                (f"{B.site_url()}/gid/{key}/pereezd/" if B.site_url() else info[key].get("channel_link", "")))
        paste = (f"Собрал чек-лист для тех, кто недавно переехал в {where}: Anmeldung, страховка, счёт, врач, Kita "
                 f"и важные номера, всё по шагам. Может, кому-то пригодится: {link}")
    q = urllib.parse.quote(f"Русские в {pr}" if key != "germany" else "Русские в Германии")
    txt = (f"☀️ <b>Пиар на сегодня: {E(nm)}</b> (5 минут)\n\nТекст, который можно скопировать:\n<code>{E(paste)}</code>\n\n"
           "Куда поделиться (только где это разрешено правилами группы):\n"
           f"• <a href=\"https://www.facebook.com/search/groups/?q={q}\">группы Facebook «Русские в {E(pr)}»</a>: раздел «полезное» или ответ на свежий вопрос о переезде\n"
           f"• поиск Telegram: «{E(nm)} чат», ответ тому, кто спрашивает про документы или квартиру\n"
           "• знакомым, которые недавно переехали\n\n"
           "Один-два места в день достаточно. Не копируйте в много групп подряд: модераторы банят за одинаковые сообщения.")
    B.tg("sendMessage", {"chat_id": oid, "text": txt, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}})


# ---------------- Свои страницы в соцсетях ----------------
def post_text(a, limit):
    m = a["tr"][C.MAIN_LANG]
    tag = C.CITY[a["city"]][3].replace(" ", "").replace("ü", "ue").replace("ö", "oe").replace("ä", "ae")
    tags = f"#{tag} #{'Nachrichten' if a['city'] == 'germany' else 'News'}"
    text = m["text"]
    head = f"{m['title']}\n\n"
    tail = f"\n\n{tags}"
    room = limit - len(head) - len(tail) - 1
    if len(text) > room:
        text = text[:max(0, room - 1)].rsplit(" ", 1)[0] + "…"
    return head + text + tail


def bluesky(arts):
    handle, pw = os.environ.get("BLUESKY_HANDLE"), os.environ.get("BLUESKY_APP_PASSWORD")
    if not (handle and pw):
        return []
    api = "https://bsky.social/xrpc/"
    hdr = {"Content-Type": "application/json"}
    sess = json.loads(B.http(api + "com.atproto.server.createSession",
                             json.dumps({"identifier": handle, "password": pw}).encode(), headers=hdr))
    auth = dict(hdr, Authorization="Bearer " + sess["accessJwt"])
    ok = []
    for a in arts:
        text = post_text(a, 290)
        rec = {"$type": "app.bsky.feed.post", "text": text, "langs": [C.MAIN_LANG],
               "createdAt": NOW.strftime("%Y-%m-%dT%H:%M:%S.000Z")}
        tags = []  # хэштеги кликабельны только через facets (позиции в байтах UTF-8)
        b = text.encode()
        for mt in re.finditer(rb"#(\w+)", b):
            tags.append({"index": {"byteStart": mt.start(), "byteEnd": mt.end()},
                         "features": [{"$type": "app.bsky.richtext.facet#tag", "tag": mt.group(1).decode()}]})
        if tags:
            rec["facets"] = tags
        if a.get("url") or B.site_url():
            rec["embed"] = {"$type": "app.bsky.embed.external", "external": {
                "uri": a.get("url") or B.article_url(a), "title": a["tr"][C.MAIN_LANG]["title"][:300], "description": f"{city(a['city'])} сегодня"}}
        try:
            B.http(api + "com.atproto.repo.createRecord",
                   json.dumps({"repo": sess["did"], "collection": "app.bsky.feed.post", "record": rec}).encode(), headers=auth)
            ok.append(a["id"])
            time.sleep(2)
        except urllib.error.HTTPError as e:
            log("  ! bluesky", e.code, e.read()[:200])
    return ok


def mastodon(arts):
    base, token = (os.environ.get("MASTODON_URL") or "").rstrip("/"), os.environ.get("MASTODON_TOKEN")
    if not (base and token):
        return []
    ok = []
    for a in arts:
        url = a.get("url") or (B.article_url(a) if B.site_url() else a["source_url"])
        text = post_text(a, 470 - 25) + f"\n{url}"
        data = urllib.parse.urlencode({"status": text, "language": C.MAIN_LANG, "visibility": "public"}).encode()
        try:
            B.http(base + "/api/v1/statuses", data, headers={"Authorization": "Bearer " + token,
                                                              "Idempotency-Key": hashlib.md5(a["id"].encode()).hexdigest()})
            ok.append(a["id"])
            time.sleep(2)
        except urllib.error.HTTPError as e:
            log("  ! mastodon", e.code, e.read()[:200])
    return ok


def cmd_social():
    st = B.load("promo_state.json", {})
    since = (NOW - dt.timedelta(hours=12)).isoformat()
    for net, fn in (("bluesky", bluesky), ("mastodon", mastodon)):
        done = set(st.get(net, []))
        fresh = [a for a in B.load("articles.json", []) if a["date"] >= since and a["id"] not in done]
        fresh.sort(key=lambda a: (-a.get("rank", 3), a["city"] != "germany"))
        try:
            ok = fn(fresh[:int(os.environ.get("SOCIAL_PER_RUN", "5"))])
        except Exception as e:
            log("  !", net, e)
            ok = []
        if ok:
            st[net] = (st.get(net, []) + ok)[-500:]
            log(f"{net}: опубликовано {len(ok)}")
    B.save("promo_state.json", st)


# ---------------- IndexNow ----------------
def cmd_indexnow():
    site = B.site_url()
    if not site:
        return
    st = B.load("promo_state.json", {})
    last = st.get("indexnow_at", (NOW - dt.timedelta(hours=8)).isoformat())
    urls = [B.article_url(a) for a in B.load("articles.json", []) if a["date"] > last]
    if not urls:
        return
    urls = list(dict.fromkeys([site + "/"] + [f"{site}/{k}/" for k in {a.split('/')[-3] for a in urls}] + urls))[:1000]
    host = urllib.parse.urlparse(site).netloc
    body = {"host": host, "key": INDEXNOW_KEY, "keyLocation": f"{site}/{INDEXNOW_KEY}.txt", "urlList": urls}
    try:
        B.http("https://api.indexnow.org/indexnow", json.dumps(body).encode(),
               headers={"Content-Type": "application/json; charset=utf-8"})
        st["indexnow_at"] = NOW.isoformat(timespec="minutes")
        log(f"IndexNow: отправлено {len(urls)} адресов")
    except urllib.error.HTTPError as e:
        log("  ! IndexNow", e.code, e.read()[:200])
    B.save("promo_state.json", st)


# ---------------- Бот: приветствие и /start ----------------
def network_text(info, lk):
    rows = [f"• <a href=\"{E(info[k]['channel_link'])}\">{city(k)} сегодня</a>" for k, *_ in C.CITIES if info[k].get("channel_link")]
    txt = "🗺 <b>Новости городов Германии в Telegram</b>\n\nВыберите свой город:\n" + "\n".join(rows)
    if lk.get("folder"):
        txt += f"\n\n📁 Или все сразу одной папкой: <a href=\"{E(lk['folder'])}\">добавить</a>"
    if B.site_url():
        txt += f"\n🌐 Сайт: {E(B.site_url())}/"
    return txt


def invite_link(cid, key, user, st):
    """Личная ссылка-приглашение участника (реферальная петля). Telegram сам считает, кто по ней вошёл."""
    links_ = st.setdefault("invites", {}).setdefault(str(cid), {})
    uid = str(user["id"])
    if uid in links_:
        return links_[uid]["url"]
    r = B.tg("createChatInviteLink", {"chat_id": cid, "name": f"ref{uid}"[:32]}).get("result", {})
    links_[uid] = {"url": r.get("invite_link", ""), "name": (user.get("first_name") or "участник")[:30]}
    return links_[uid]["url"]


def cmd_welcome():
    """Раз в 15 минут: читает события бота (getUpdates), приветствует новичков одним сообщением на чат
    (прошлое приветствие удаляет), выдаёт личные ссылки-приглашения по /invite, считает приглашённых,
    раз в месяц благодарит тех, кто позвал больше всех. Состояние: data/welcome_state.json (кэш Actions)."""
    info, lk = B.channels(), links()
    by_group = {int(v): k for k, v in lk.get("groups", {}).items()}
    sp = os.path.join(B.DATA, "welcome_state.json")
    st = json.load(open(sp, encoding="utf-8")) if os.path.exists(sp) else {}
    off = st.get("offset", 0)
    res = B.tg("getUpdates", {"offset": off, "timeout": 0, "allowed_updates": ["message", "chat_member", "callback_query"]}).get("result", [])
    joins, starts, invites = {}, set(), []
    month = BERLIN.strftime("%Y-%m")
    try:  # панель владельца: личка, кнопки, вступления в каналы
        import panel
        panel.process_updates(res)
        panel_owners = panel.owners()
    except Exception as e:
        log("  ! панель", e)
        panel_owners = set()
    for u in res:
        off = max(off, u["update_id"] + 1)
        cm = u.get("chat_member")
        if cm and cm.get("chat", {}).get("id") in by_group:  # кто по чьей ссылке вошёл
            name = (cm.get("invite_link") or {}).get("name", "")
            if name.startswith("ref") and cm.get("new_chat_member", {}).get("status") == "member" \
                    and cm.get("old_chat_member", {}).get("status") in ("left", "kicked"):
                c = st.setdefault("ref_count", {}).setdefault(month, {}).setdefault(str(cm["chat"]["id"]), {})
                c[name[3:]] = c.get(name[3:], 0) + 1
            continue
        m = u.get("message") or {}
        if m.get("date", 0) < time.time() - 3 * 3600:
            continue
        cid = m.get("chat", {}).get("id")
        text = m.get("text") or ""
        if cid in by_group and m.get("new_chat_members"):
            people = [p for p in m["new_chat_members"] if not p.get("is_bot")]
            joins.setdefault(cid, []).extend(people)
        elif m.get("chat", {}).get("type") == "private" and text.startswith("/start"):
            if (m.get("from") or {}).get("id") not in panel_owners:  # владельцу отвечает панель
                starts.add(cid)
        elif cid in by_group and re.match(r"^/(invite|priglasit)(@\w+)?$", text) and m.get("from"):
            invites.append((cid, m))
        elif cid in by_group and re.match(r"^/(goroda|start|kanaly)(@\w+)?$", text):
            starts.add(cid)
    for cid, people in joins.items():
        if not people:
            continue
        key = by_group[cid]
        names = ", ".join(E((p.get("first_name") or "сосед")[:30]) for p in people[:10])
        ch = info[key]
        txt = (f"👋 {names}, добро пожаловать в чат {C.GEN.get(key, city(key))}!\n\n"
               "Расскажите в двух словах, в каком вы районе и что сейчас ищете: квартиру, работу, врача, компанию. "
               "Здесь много людей, которые через это уже прошли. Правила и темы в закрепе.")
        mk = buttons([[("📰 Новости города", ch.get("channel_link")), ("📁 Все города", lk.get("folder"))]])
        old = st.get("last", {}).get(str(cid))
        if old:
            try:
                B.tg("deleteMessage", {"chat_id": cid, "message_id": old})
            except Exception:
                pass
        try:
            st.setdefault("last", {})[str(cid)] = send(cid, txt, mk)
        except Exception as e:
            log("  ! приветствие", by_group[cid], e)
    for cid, m in invites:
        try:
            url = invite_link(cid, by_group[cid], m["from"], st)
            p = {"chat_id": cid, "parse_mode": "HTML", "reply_parameters": {"message_id": m["message_id"]},
                 "text": f"🔗 Ваша личная ссылка в чат: {E(url)}\n\nОтправьте её тем, кому чат пригодится. "
                         "В начале месяца бот поблагодарит тех, кто позвал больше всех соседей.",
                 "link_preview_options": {"is_disabled": True}}
            if m.get("message_thread_id"):
                p["message_thread_id"] = m["message_thread_id"]
            B.tg("sendMessage", p)
        except Exception as e:
            log("  ! /invite", e)
    for cid in starts:
        try:
            send(cid, network_text(info, lk), photo=False)
        except Exception as e:
            log("  ! /start", e)
    # 1-го числа: спасибо тем, кто пригласил больше всех за прошлый месяц (признание вместо денег)
    prev = (BERLIN.replace(day=1) - dt.timedelta(days=1)).strftime("%Y-%m")
    if BERLIN.day == 1 and HOUR >= 12 and st.get("thanked") != prev:
        for cid_s, counts in st.get("ref_count", {}).get(prev, {}).items():
            top = sorted(counts.items(), key=lambda x: -x[1])[:5]
            names = st.get("invites", {}).get(cid_s, {})
            rows = [f"{i}. {E(names.get(u, {}).get('name', 'участник'))}: {n}" for i, (u, n) in enumerate(top, 1)]
            if rows:
                try:
                    send(int(cid_s), "🏆 <b>Спасибо, что зовёте соседей!</b>\n\nБольше всех пригласили в прошлом месяце:\n"
                         + "\n".join(rows) + "\n\nСвою личную ссылку можно получить командой /invite")
                except Exception as e:
                    log("  ! спасибо", e)
        st["thanked"] = prev
        st.get("ref_count", {}).pop(prev, None)
    if res:
        B.tg("getUpdates", {"offset": off, "timeout": 0, "limit": 1})  # подтвердить прочитанное
    st["offset"] = off
    os.makedirs(B.DATA, exist_ok=True)
    json.dump(st, open(sp, "w", encoding="utf-8"))
    log(f"Событий: {len(res)}, приветствий: {len(joins)}, /invite: {len(invites)}, /start: {len(starts)}")

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd == "all":
        for f in (cmd_post, cmd_social, cmd_indexnow):
            try:
                f()
            except Exception as e:
                log("  !", f.__name__, e)
    else:
        {"post": cmd_post, "social": cmd_social, "indexnow": cmd_indexnow, "welcome": cmd_welcome}[cmd]()
