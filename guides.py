# -*- coding: utf-8 -*-
"""Гайды «Жизнь в <городе>»: вечный контент для роста на месяцы.
Раз в день Gemini пишет один практичный гайд (Anmeldung, квартира, Kita, врач…) для одного города,
он публикуется на telegra.ph (в Telegram открывается красиво через Instant View, Google такие страницы индексирует),
а в канал города уходит короткий анонс с кнопкой «Отправить тому, кто переезжает в …».
Очередь: 14 городов × 10 тем + 8 тем для всей Германии = 148 гайдов, примерно 5 месяцев.
Раз в месяц (20-го) в каждом канале подборка всех гайдов города «сохраните».
Данные: data/guides.json (сайт может строить из него свои страницы), токен Telegraph в секрете TELEGRAPH_TOKEN."""
import datetime as dt
import html
import json
import os
import re
import urllib.parse

import bot as B
import config as C

E = html.escape

PORTALS = {
    "hamburg": "https://www.hamburg.de", "berlin": "https://service.berlin.de", "muenchen": "https://stadt.muenchen.de",
    "koeln": "https://www.stadt-koeln.de", "frankfurt": "https://frankfurt.de", "duesseldorf": "https://www.duesseldorf.de",
    "stuttgart": "https://www.stuttgart.de", "hannover": "https://www.hannover.de", "nuernberg": "https://www.nuernberg.de",
    "leipzig": "https://www.leipzig.de", "dresden": "https://www.dresden.de", "bremen": "https://www.service.bremen.de",
    "dortmund": "https://www.dortmund.de", "essen": "https://www.essen.de",
}
FEDERAL = ["https://www.arbeitsagentur.de", "https://www.bamf.de", "https://www.rundfunkbeitrag.de", "https://www.bzst.de",
           "https://www.bundesregierung.de", "https://www.deutschlandticket.de", "https://www.verbraucherzentrale.de",
           "https://www.116117.de", "https://www.kita.de", "https://www.vhs.de", "https://www.make-it-in-germany.com"]

CITY_TOPICS = [
    ("anmeldung", "Как сделать Anmeldung (прописку): запись на Termin, документы, Wohnungsgeberbestätigung, сроки"),
    ("kvartira", "Как найти квартиру: где искать, документы для арендодателя (SCHUFA, Mietschuldenfreiheit), как не попасть на мошенников"),
    ("vrach", "Как найти врача: Hausarzt, запись к специалисту через 116117, дежурная служба, экстренные номера"),
    ("transport", "Общественный транспорт: билеты, Deutschlandticket, приложения, штрафы за безбилетный проезд"),
    ("kita", "Как получить место в Kita: Kita-Gutschein или аналог, где подавать заявку, сроки, советы"),
    ("musor", "Мусор: какие баки для чего, Sperrmüll, пункты приёма, частые штрафы"),
    ("nemeckiy", "Курсы немецкого: интеграционные курсы, VHS, бесплатные и недорогие варианты"),
    ("vnzh", "Ausländerbehörde: продление документов, запись, что взять с собой, частые ошибки"),
    ("rabota", "Поиск работы: Agentur für Arbeit, сайты вакансий, признание дипломов, мини-джоб"),
    ("dosug", "Недорогой досуг: бесплатные музеи и дни, парки, библиотеки, скидки для семей и студентов"),
]
GERMANY_TOPICS = [
    ("kindergeld", "Kindergeld: кто получает, как подать через Familienkasse, сроки, частые ошибки"),
    ("rundfunk", "Rundfunkbeitrag: кто платит, как зарегистрироваться или освободиться от взноса"),
    ("steuer-id", "Steuer-ID и налоговый класс: где взять номер, как сменить Steuerklasse"),
    ("strahovka", "Медицинская страховка: gesetzlich или privat, как выбрать кассу, что покрывает"),
    ("dticket", "Deutschlandticket: цена, как оформить, где действует, как отменить"),
    ("grazhdanstvo", "Einbürgerung: основные условия, тест, документы, сроки"),
    ("arenda-prava", "Права арендатора: Kaution, Nebenkosten, повышение аренды, расторжение договора"),
    ("bank", "Банковский счёт и SCHUFA: как открыть счёт, как проверить и улучшить SCHUFA"),
]

PROMPT = """Ты редактор сети «{name} сегодня» для жителей Германии, которые читают по-русски.
Напиши практичный гайд на тему: {topic}. Город: {city}.
Требования:
- Только проверенные, общеизвестные факты. Если деталь зависит от района или часто меняется, так и напиши: «уточните на официальном сайте».
- Не выдумывай адреса, телефоны, цены и названия ведомств, в которых не уверен. Лучше меньше, но верно.
- Немецкие термины оставляй по-немецки (Termin, Bürgeramt), при первом упоминании поясняй по-русски.
- Простым языком, без канцелярита, без тире-конструкций «не X, а Y», без восклицаний и рекламных слов.
- Ссылки можно давать только на эти сайты: {links}.
Верни JSON:
{{"title": "заголовок до 70 знаков, с названием города, например «Anmeldung в Гамбурге: пошагово»",
  "lead": "1–2 предложения: кому и чем поможет гайд",
  "sections": [{{"h": "подзаголовок", "items": ["пункт", "пункт"]}}],
  "tips": ["2–4 коротких совета из жизни"],
  "faq": [{{"q": "частый вопрос", "a": "короткий ответ"}}],
  "links": [{{"text": "название", "url": "ссылка только из разрешённых"}}]}}
Разделов 3–6, в каждом 2–6 пунктов, FAQ 2–4."""


def queue():
    """По теме за раз: все 14 городов, потом одна общая тема для всей Германии."""
    q = []
    for i, (slug, topic) in enumerate(CITY_TOPICS):
        q += [(key, slug, topic) for key, *_ in C.CITIES[1:]]
        if i < len(GERMANY_TOPICS):
            q.append(("germany",) + GERMANY_TOPICS[i])
    q += [("germany",) + g for g in GERMANY_TOPICS[len(CITY_TOPICS):]]
    return q


def allowed(url, key):
    ok = [PORTALS.get(key, "")] + FEDERAL
    host = urllib.parse.urlparse(url).netloc.lower()
    return any(a and host == urllib.parse.urlparse(a).netloc.lower() for a in ok)


# ---------------- Telegraph ----------------
def tgraph(method, params):
    data = urllib.parse.urlencode(params).encode()
    r = json.loads(B.http(f"https://api.telegra.ph/{method}", data))
    if not r.get("ok"):
        raise RuntimeError(f"telegraph {method}: {r.get('error')}")
    return r["result"]


_token = None


def tgraph_token(st=None):
    """Токен Telegraph берётся из секрета TELEGRAPH_TOKEN (репозиторий публичный, в файлы его класть нельзя).
    Если секрета нет, на запуск создаётся новый аккаунт: страницы публикуются, но потом их не отредактировать."""
    global _token
    _token = _token or os.environ.get("TELEGRAPH_TOKEN") or \
        tgraph("createAccount", {"short_name": "segodnya", "author_name": "Германия сегодня"})["access_token"]
    return _token


def nodes(g, key, info, site):
    n = [{"tag": "p", "children": [{"tag": "em", "children": [g["lead"]]}]}]
    for s in g.get("sections", [])[:6]:
        n.append({"tag": "h3", "children": [s["h"]]})
        n.append({"tag": "ul", "children": [{"tag": "li", "children": [str(i)]} for i in s.get("items", [])[:8]]})
    if g.get("tips"):
        n.append({"tag": "h3", "children": ["Советы из жизни"]})
        n.append({"tag": "ul", "children": [{"tag": "li", "children": [str(t)]} for t in g["tips"][:5]]})
    for f in g.get("faq", [])[:5]:
        n.append({"tag": "h4", "children": [f["q"]]})
        n.append({"tag": "p", "children": [f["a"]]})
    links = [l for l in g.get("links", []) if allowed(l.get("url", ""), key)]
    portal = PORTALS.get(key)
    if portal and not any(l["url"].startswith(portal) for l in links):
        links.insert(0, {"text": "Официальный портал города", "url": portal})
    if links:
        n.append({"tag": "h3", "children": ["Официальные источники"]})
        n.append({"tag": "ul", "children": [{"tag": "li", "children": [{"tag": "a", "attrs": {"href": l["url"]}, "children": [l["text"]]}]}
                                           for l in links[:6]]})
    ch = info[key].get("channel_link")
    tail = [f"Актуально на {dt.date.today():%d.%m.%Y}. Правила меняются, перед визитом в ведомство сверяйтесь с официальным сайтом. "]
    if ch:
        tail += ["Новости и полезное каждый день: ", {"tag": "a", "attrs": {"href": ch}, "children": [f"{C.CITY[key][1]} сегодня"]}]
    if site:
        tail += [" · ", {"tag": "a", "attrs": {"href": g.get("_page") or site + "/"}, "children": ["этот гайд на сайте"]}]
    n += [{"tag": "hr"}, {"tag": "p", "children": tail}]
    return n


def load_guides():
    return B.load("guides.json", [])


def write_one(st, info):
    done = {g["id"] for g in B.load("guides.json", [])}
    todo = [(k, s, t) for k, s, t in queue() if f"{k}-{s}" not in done]
    if not todo:
        return None
    key, slug, topic = todo[0]
    city = "вся Германия" if key == "germany" else C.CITY[key][1]
    links = ", ".join(([PORTALS[key]] if key in PORTALS else []) + FEDERAL)
    if B.BUDGET is None:
        B.BUDGET = B.Budget()
    g = B.gemini(PROMPT.format(name=C.CITY[key][1], topic=topic, city=city, links=links), max_tokens=6000)
    if not g.get("title") or not g.get("sections"):
        raise RuntimeError("пустой гайд")
    g["title"] = re.sub(r"\s+", " ", g["title"]).strip()[:120]
    g["_page"] = f"{B.site_url()}/gid/{key}/{slug}/" if B.site_url() else None
    page = tgraph("createPage", {
        "access_token": tgraph_token(st), "title": g["title"], "author_name": f"{C.CITY[key][1]} сегодня",
        "author_url": info[key].get("channel_link", ""),
        "content": json.dumps(nodes(g, key, info, B.site_url()), ensure_ascii=False), "return_content": "false"})
    item = {"id": f"{key}-{slug}", "city": key, "topic": slug, "date": B.NOW.isoformat(timespec="minutes"),
            "url": page["url"], "title": g["title"], "lead": g.get("lead", ""), "sections": g.get("sections", []),
            "tips": g.get("tips", []), "faq": g.get("faq", []),
            "links": [l for l in g.get("links", []) if allowed(l.get("url", ""), key)]}
    guides = B.load("guides.json", [])
    guides.append(item)
    B.save("guides.json", guides)
    return item


def announce(g, info, send, share_buttons, lk):
    city_prep = "Германию" if g["city"] == "germany" else C.CITY[g["city"]][1]
    txt = (f"📘 <b>{E(g['title'])}</b>\n\n{E(g['lead'])}\n\n"
           f"<a href=\"{E(g['url'])}\">Читать гайд</a> (откроется прямо в Telegram)")
    mk = {"inline_keyboard": [[{"text": f"📤 Отправить тому, кто переезжает в {city_prep}"[:64],
                                "url": "https://t.me/share/url?" + urllib.parse.urlencode({"url": g["url"], "text": g["title"]})}]]}
    p = {"chat_id": info[g["city"]]["chat_id"], "text": txt, "parse_mode": "HTML", "reply_markup": mk,
         "link_preview_options": {"url": g["url"], "prefer_large_media": False, "show_above_text": False}}
    B.tg("sendMessage", p)


def monthly_list(key, info):
    gs = [g for g in B.load("guides.json", []) if g["city"] == key]
    if len(gs) < 3:
        return None
    name = "Германии" if key == "germany" else C.CITY[key][2]
    rows = "\n".join(f"• <a href=\"{E(g['url'])}\">{E(g['title'])}</a>" for g in gs[-12:])
    return f"🗂 <b>Все гайды про жизнь в {name}</b>\n\nСохраните сообщение, чтобы не искать потом:\n\n{rows}"
