# -*- coding: utf-8 -*-
"""Чек-лист «Переезд в <город>» текстом: сообщение в Telegram (закреп в канале) и страница на сайте /gid/<город>/pereezd/.
Без PDF: пользователь попросил сообщением."""
import html

import config as C

E = html.escape
BLOCKS = [
    ("🗓 Первые 14 дней", [
        ("Anmeldung (прописка)", "Termin в Bürgeramt, с собой паспорт и Wohnungsgeberbestätigung от арендодателя. По закону 14 дней после заселения."),
        ("Табличка на ящике", "Фамилия на почтовом ящике и звонке, иначе письма из ведомств не дойдут."),
        ("Медстраховка", "Обязательна. Gesetzliche Krankenkasse или частная, потом карточка."),
        ("Банковский счёт", "Girokonto для зарплаты, аренды и пособий. Онлайн-банки открывают за день."),
        ("Steuer-ID", "Придёт письмом сам после Anmeldung через несколько недель. Сохраните письмо."),
    ]),
    ("📅 Первый месяц", [
        ("Rundfunkbeitrag", "Платит одна квартира, а не каждый жилец: rundfunkbeitrag.de."),
        ("Hausarzt", "Найдите семейного врача. Срочно или ночью: 116117."),
        ("Проездной", "Deutschlandticket: весь местный транспорт по Германии, по подписке."),
        ("Haftpflicht", "Страховка ответственности: не обязательна, но недорогая и часто выручает."),
        ("Мусор", "Бумага, упаковка, био, остаточный. Крупный мусор (Sperrmüll) по записи."),
    ]),
    ("👶 Если есть дети", [
        ("Kindergeld", "Заявление в Familienkasse (arbeitsagentur.de)."),
        ("Kita и школа", "Заявку в Kita подавайте сразу, очереди длинные. Школа: Schulamt города."),
    ]),
    ("💼 Язык и работа", [
        ("Немецкий", "Интеграционные курсы BAMF и курсы VHS, часть стоимости могут оплатить."),
        ("Работа и дипломы", "Agentur für Arbeit; признание дипломов: anerkennung-in-deutschland.de."),
    ]),
]
NUMBERS = "112 скорая и пожарные · 110 полиция · 116117 дежурный врач"


def where(key):
    return "Германию" if key == "germany" else C.CITY[key][1]


def tg_text(key, portal=""):
    """HTML для sendMessage (< 4096 символов). Каждый блок раскрывается по нажатию."""
    out = [f"📋 <b>Переезд в {E(where(key))}: чек-лист первых недель</b>",
           "Сохраните себе и отправьте тому, кто только приехал. Нажмите на блок, чтобы раскрыть."]
    for title, items in BLOCKS:
        rows = "\n".join(f"☐ <b>{E(h)}</b>: {E(t)}" for h, t in items)
        out.append(f"<b>{E(title)}</b>\n<blockquote expandable>{rows}</blockquote>")
    out.append(f"☎️ <b>Важные номера</b>\n{NUMBERS}")
    if portal:
        out.append(f'🏛 <a href="{E(portal)}">Портал города</a>')
    out.append("<i>Правила меняются: перед визитом в ведомство сверяйтесь с официальным сайтом.</i>")
    return "\n\n".join(out)


def page_html(key):
    """Тело статьи для страницы сайта."""
    out = []
    for title, items in BLOCKS:
        lis = "".join(f"<li><b>{E(h)}</b>: {E(t)}</li>" for h, t in items)
        out.append(f'<h2>{E(title)}</h2><ul class="check">{lis}</ul>')
    out.append(f"<h2>☎️ Важные номера</h2><p>{NUMBERS}</p>")
    return "".join(out)


def tg_nodes(key, portal=""):
    """Контент страницы telegra.ph (Instant View в Telegram)."""
    n = [{"tag": "p", "children": [{"tag": "em", "children": [
        "Что сделать в первые 14 дней и первый месяц. Сохраните себе и отправьте тому, кто только приехал."]}]}]
    for title, items in BLOCKS:
        n.append({"tag": "h3", "children": [title]})
        n.append({"tag": "ul", "children": [{"tag": "li", "children": [{"tag": "b", "children": [h]}, f": {t}"]}
                                            for h, t in items]})
    n.append({"tag": "h3", "children": ["☎️ Важные номера"]})
    n.append({"tag": "p", "children": [NUMBERS]})
    if portal:
        n.append({"tag": "p", "children": [{"tag": "a", "attrs": {"href": portal}, "children": ["🏛 Портал города"]}]})
    n.append({"tag": "p", "children": [{"tag": "em", "children": [
        "Правила меняются: перед визитом в ведомство сверяйтесь с официальным сайтом."]}]})
    return n
