# -*- coding: utf-8 -*-
"""Собирает статический многоязычный новостной портал из data/ в _site/ (GitHub Pages).

Главная: live-панель (срочно, погода, курс, DAX, электричество, бензин), вкладки городов,
главная новость с «Сутью за 30 секунд» и развитием событий, «Картина дня», разборы со «Слушать»,
опрос, инфографика, «Пульс Telegram», блоки городов.
SEO/GEO: canonical, hreflang, JSON-LD (NewsArticle+speakable, LiveBlogPosting, CollectionPage, BreadcrumbList,
NewsMediaOrganization, WebSite), sitemap по языкам, news-sitemap (48 ч), RSS, llms.txt, страницы районов."""
import datetime as dt
import html
import json
import os
import re
import shutil
from urllib.parse import quote

import config as C
import photos
import checklist as CL
from guides import PORTALS as _PORTALS
from bot import load, channels, site_url, ROOT

OUT = os.path.join(ROOT, "_site")
E = html.escape
BERLIN = dt.timezone(dt.timedelta(hours=1))
NOW = dt.datetime.now(dt.timezone.utc)
CONTACT = os.environ.get("SITE_CONTACT", "")
COVER_LANGS = {"ru", "de", "en"}
COVER_DAYS = 30

MONTHS = {"ru": "января февраля марта апреля мая июня июля августа сентября октября ноября декабря",
          "uk": "січня лютого березня квітня травня червня липня серпня вересня жовтня листопада грудня",
          "de": "Januar Februar März April Mai Juni Juli August September Oktober November Dezember",
          "en": "January February March April May June July August September October November December"}
WEEKDAYS = {"ru": "Понедельник Вторник Среда Четверг Пятница Суббота Воскресенье",
            "uk": "Понеділок Вівторок Середа Четвер П'ятниця Субота Неділя",
            "de": "Montag Dienstag Mittwoch Donnerstag Freitag Samstag Sonntag",
            "en": "Monday Tuesday Wednesday Thursday Friday Saturday Sunday"}
WD = {"ru": "Пн Вт Ср Чт Пт Сб Вс", "uk": "Пн Вт Ср Чт Пт Сб Нд", "de": "Mo Di Mi Do Fr Sa So", "en": "Mon Tue Wed Thu Fri Sat Sun"}

T2 = {
    "ru": {"breaking": "Срочно", "key": "Важно", "sut": "Суть за 30 секунд", "listen": "Слушать", "stop": "Стоп", "timeline": "Развитие событий",
           "chronicle": "Картина дня", "analysis": "Важное и разборы", "poll": "Опрос недели", "vote": "Голосовать в Telegram",
           "facts": "Главные цифры года", "pulse": "Пульс Telegram", "subs": "подписчиков", "read_min": "мин чтения",
           "transport": "Транспорт и сбои", "districts": "Районы", "theme": "Тема оформления", "regions": "Главное в регионах",
           "power": "Электричество, биржа", "fuel": "Бензин E5", "why": "Что это значит для вас",
           "insert": "Коротко о главном в {g} каждый день: Telegram-канал «{n}»", "open": "Статья",
           "read_tg": "Читать в Telegram", "all_cities": "Все города", "source_fact": "источник",
           "live": "Хроника дня", "germany_all": "Вся Германия", "chat_join": "Вступить в чат"},
    "de": {"breaking": "Eilmeldung", "key": "Wichtig", "sut": "Das Wichtigste in 30 Sekunden", "listen": "Anhören", "stop": "Stopp",
           "timeline": "Chronologie", "chronicle": "Der Tag im Überblick", "analysis": "Wichtig & Hintergrund", "poll": "Umfrage der Woche",
           "vote": "Auf Telegram abstimmen", "facts": "Zahlen, die zählen", "pulse": "Telegram-Puls", "subs": "Abonnenten",
           "read_min": "Min. Lesezeit", "transport": "Verkehr & Störungen", "districts": "Bezirke", "theme": "Design",
           "regions": "Aus den Regionen", "power": "Strom, Börse", "fuel": "Super E5", "why": "Was das für Sie bedeutet",
           "insert": "Das Wichtigste aus {g}, jeden Tag kurz: Telegram-Kanal „{n}“", "open": "Artikel",
           "read_tg": "Auf Telegram lesen", "all_cities": "Alle Städte", "source_fact": "Quelle",
           "live": "Live-Chronik", "germany_all": "Ganz Deutschland", "chat_join": "Chat beitreten"},
    "en": {"breaking": "Breaking", "key": "Key", "sut": "The gist in 30 seconds", "listen": "Listen", "stop": "Stop", "timeline": "Timeline",
           "chronicle": "The day so far", "analysis": "Key stories", "poll": "Poll of the week", "vote": "Vote on Telegram",
           "facts": "Numbers that matter", "pulse": "Telegram pulse", "subs": "subscribers", "read_min": "min read",
           "transport": "Transport & disruptions", "districts": "Districts", "theme": "Theme", "regions": "From the regions",
           "power": "Power, spot", "fuel": "Petrol E5", "why": "What it means for you",
           "insert": "The day’s key news from {g}, in brief: Telegram channel “{n}”", "open": "Article",
           "read_tg": "Read on Telegram", "all_cities": "All cities", "source_fact": "source",
           "live": "Live chronicle", "germany_all": "All Germany", "chat_join": "Join the chat"},
    "uk": {"breaking": "Терміново", "key": "Важливо", "sut": "Суть за 30 секунд", "listen": "Слухати", "stop": "Стоп", "timeline": "Розвиток подій",
           "chronicle": "Картина дня", "analysis": "Важливе", "poll": "Опитування тижня", "vote": "Голосувати в Telegram",
           "facts": "Цифри, які важливі", "pulse": "Пульс Telegram", "subs": "підписників", "read_min": "хв читання",
           "transport": "Транспорт і збої", "districts": "Райони", "theme": "Тема", "regions": "Головне в регіонах", "why": "Що це означає",
           "insert": "Коротко про головне щодня: {g}, Telegram-канал «{n}»", "germany_all": "Уся Німеччина",
           "live": "Хроніка дня", "read_tg": "Читати в Telegram", "all_cities": "Усі міста", "chat_join": "Приєднатися до чату"},
}


def tt(lang, key):
    return T2.get(lang, {}).get(key) or T2["en"][key]


# ---------- helpers ----------
def pre(lang):
    return "" if lang == C.MAIN_LANG else f"/{lang}"


def url(lang, *parts):
    p = "/".join(x for x in parts if x)
    return f"{site_url()}{pre(lang)}/{p + '/' if p else ''}"


def asset(path):
    return f"{site_url()}/{path}"


def write(path, content):
    full = os.path.join(OUT, path.lstrip("/"))
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as f:
        f.write(content)


def local(iso):
    return dt.datetime.fromisoformat(iso).astimezone(BERLIN)


def hm(iso):
    return local(iso).strftime("%H:%M")


def long_date(day, lang, year=True):
    d = dt.date.fromisoformat(day)
    ms = MONTHS.get(lang)
    if not ms:
        return d.strftime("%d.%m.%Y" if year else "%d.%m")
    m = ms.split()[d.month - 1]
    s = f"{d.day}. {m}" if lang == "de" else (f"{m} {d.day}" if lang == "en" else f"{d.day} {m}")
    return f"{s} {d.year}" if year else s


def day_label(day, lang):
    today = dt.datetime.now(BERLIN).date()
    d = dt.date.fromisoformat(day)
    if d == today:
        return C.t(lang, "today")
    if d == today - dt.timedelta(days=1):
        return C.t(lang, "yesterday")
    return long_date(day, lang, year=False)


def dateline(lang):
    d = dt.datetime.now(BERLIN).date()
    w = WEEKDAYS.get(lang)
    return (w.split()[d.weekday()] + ", " if w else "") + long_date(d.isoformat(), lang)


def short_day(day, lang):
    d = dt.date.fromisoformat(day)
    if d == dt.datetime.now(BERLIN).date():
        return C.t(lang, "today")
    w = WD.get(lang)
    return w.split()[d.weekday()] if w else d.strftime("%d.%m")


def ui(lang, i):
    return C.UI[lang][i]


def tr(a, lang):
    return a["tr"][lang]


def read_min(a, lang):
    t = tr(a, lang)
    words = len((t["text"] + " " + t.get("why", "") + " " + " ".join(t.get("bullets", []))).split())
    return max(1, round(words / 180))


def standfirst_split(text):
    m = re.match(r"(.+?[.!?])\s+(.*)", text, re.S)
    return (m.group(1), m.group(2)) if m else (text, "")


def deg(t):
    return f"{'+' if t > 0 else ''}{t}°"


def num(v, lang, d=2):
    s = f"{v:,.{d}f}"
    if lang in ("ru", "uk", "de", "pl", "tr"):
        s = s.replace(",", " ").replace(".", ",")
    return s


# ---------- icons (one stroke set) ----------
ICONS = {
    "tg": '<path d="M21.5 4.2 2.9 11.4c-1.2.5-1.2 1.2-.2 1.5l4.8 1.5 1.8 5.6c.2.6.4.8.9.8.4 0 .6-.2.9-.5l2.3-2.2 4.8 3.5c.9.5 1.5.2 1.7-.8l3.1-14.7c.3-1.3-.5-1.8-1.5-1.4Z" fill="currentColor" stroke="none"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.6-3.6"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3Z"/>',
    "chat": '<path d="M4 5h16v11H9l-5 4V5Z"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    "wa": '<path d="M4 20l1.2-4A8 8 0 1 1 8 18.8L4 20Z"/>',
    "out": '<path d="M14 4h6v6M20 4l-9 9M18 14v5H5V6h5"/>',
    "x": '<path d="M6 6l12 12M18 6 6 18"/>',
    "play": '<path d="M7 5v14l12-7L7 5Z" fill="currentColor" stroke="none"/>',
    "moon": '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5Z"/>',
    "sun": '<circle cx="12" cy="12" r="4.5"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>',
    "cloud": '<path d="M7 18h10.5a4 4 0 0 0 .4-8 6 6 0 0 0-11.5 1.6A3.3 3.3 0 0 0 7 18Z"/>',
    "partly": '<path d="M8.5 5.5a4 4 0 0 1 6.6 2"/><path d="M8 20h9.5a3.5 3.5 0 0 0 .3-7 5.5 5.5 0 0 0-10.5 1.5A2.8 2.8 0 0 0 8 20Z"/>',
    "rain": '<path d="M7 15h10.5a4 4 0 0 0 .4-8A6 6 0 0 0 6.4 8.6 3.3 3.3 0 0 0 7 15Z"/><path d="m9 18-1 3M13 18l-1 3M17 18l-1 3"/>',
    "snow": '<path d="M7 15h10.5a4 4 0 0 0 .4-8A6 6 0 0 0 6.4 8.6 3.3 3.3 0 0 0 7 15Z"/><path d="M8.5 19h.01M12.5 20.5h.01M16.5 19h.01" stroke-width="2.6"/>',
    "fog": '<path d="M4 9h16M6 13h12M4 17h16"/>',
    "storm": '<path d="M7 15h10.5a4 4 0 0 0 .4-8A6 6 0 0 0 6.4 8.6 3.3 3.3 0 0 0 7 15Z"/><path d="m12.5 15-2 3.5h3L11.5 22"/>',
    "train": '<rect x="5" y="3" width="14" height="14" rx="3"/><path d="M5 11h14M9 21l1.5-4M15 21l-1.5-4"/>',
}


def ic(name, cls="i"):
    return f'<svg class="{cls}" viewBox="0 0 24 24" aria-hidden="true">{ICONS[name]}</svg>'


def wx_icon(code):
    if code in (0, 1):
        return "sun"
    if code == 2:
        return "partly"
    if code in (45, 48):
        return "fog"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code in (95, 96, 99):
        return "storm"
    return "rain" if code >= 51 else "cloud"


LOGO_MARK = ('<svg class="mark" viewBox="0 0 40 40" aria-hidden="true"><rect width="40" height="40" fill="#C8102E"/>'
             '<text x="20" y="31" text-anchor="middle" font-family="Playfair Display,Georgia,serif" font-weight="800" font-size="33" fill="#fff">С</text></svg>')


def logo(lang, big=False):
    return (f'<a class="logo{" big" if big else ""}" href="{url(lang)}" aria-label="{E(ui(lang, 1))}">{LOGO_MARK}'
            f'<span>{E(ui(lang, 1))}</span></a>')


# ---------- covers ----------
_covers = set()


def cover(a, lang):
    """URL обложки; файлы делает make_covers() (Pillow)."""
    fresh = (NOW - dt.datetime.fromisoformat(a["date"])).days < COVER_DAYS
    if lang in COVER_LANGS and fresh:
        _covers.add((a["id"], lang))
        return asset(f"cover/{a['id']}-{lang}.jpg")
    return asset(f"img/og_{a['city']}.png")


_plates = set()


def plate(a, lang):
    """Иллюстрация для сайта: свободное фото из библиотеки, иначе заставка «город + рубрика»."""
    ph = photos.pick(a)
    if ph:
        return asset("photos/" + ph["file"])
    l = lang if lang in COVER_LANGS else "en"
    _plates.add((a["city"], a.get("cat", "gorod"), l))
    return asset(f"plate/{a['city']}-{a.get('cat', 'gorod')}-{l}.jpg")


def make_covers(by_id):
    try:
        import brand
    except Exception as e:
        print("! обложки пропущены (нет Pillow):", e)
        return
    os.makedirs(os.path.join(OUT, "cover"), exist_ok=True)
    for aid, l in _covers:
        a = by_id[aid]
        brand.cover(tr(a, l)["title"], C.cat_name(a.get("cat", "gorod"), l), C.city_name(a["city"], C.MAIN_LANG),
                    os.path.join(OUT, "cover", f"{aid}-{l}.jpg"), a.get("cat", "gorod"),
                    long_date(local(a["date"]).date().isoformat(), l, False),
                    *((ph["path"], photos.credit(ph, l)) if (ph := photos.pick(a)) else ()))
    os.makedirs(os.path.join(OUT, "plate"), exist_ok=True)
    for city, cat, l in _plates:
        brand.plate(C.city_name(city, l), C.cat_name(cat, l), cat, os.path.join(OUT, "plate", f"{city}-{cat}-{l}.jpg"))


# ---------- page parts ----------
def tlink(a, lang):
    return url(lang, a["city"], a["slug"])


def time_tag(iso, lang, with_day=False, rel=True):
    lbl = hm(iso)
    if with_day:
        lbl = f"{day_label(local(iso).date().isoformat(), lang)}, {lbl}"
    dt_attr = f' data-t="{iso}"' if rel else ""
    return f'<time datetime="{iso}"{dt_attr}>{E(lbl)}</time>'


def live_bar(lang, ctx):
    arts, weather, markets = ctx["arts"], ctx["weather"], ctx["markets"]
    since = (NOW - dt.timedelta(hours=24)).isoformat()
    brk = [a for a in arts if a["date"] >= since and a.get("rank", 3) >= 5][:6] or [a for a in arts if a.get("rank", 3) >= 4][:5]
    ticker = "".join(f'<a href="{tlink(a, lang)}"><time>{hm(a["date"])}</time>{E(C.city_name(a["city"], lang))}: {E(tr(a, lang)["title"])}</a>' for a in brk)
    w = "".join(f'<a class="lw" href="{url(lang, k)}">{ic(wx_icon(weather[k]["code"]))}<span>{E(C.city_name(k, lang))}</span><b>{deg(weather[k]["t"])}</b></a>'
                for k in ["hamburg", "berlin", "muenchen", "frankfurt", "koeln"] if k in weather)
    m = []
    fx = markets.get("fx", {})
    if "USD" in fx:
        m.append(f'<span class="lw"><span>EUR/USD</span><b>{num(fx["USD"], lang, 4)}</b></span>')
    if "dax" in markets:
        d = markets["dax"]
        m.append(f'<span class="lw"><span>DAX</span><b>{num(d["v"], lang, 0)}</b><em class="{"up" if d["chg"] >= 0 else "dn"}">'
                 f'{"+" if d["chg"] >= 0 else ""}{num(d["chg"], lang)}%</em></span>')
    if "power" in markets:
        m.append(f'<span class="lw"><span>{E(tt(lang, "power"))}</span><b>{num(markets["power"], lang, 1)} ct</b></span>')
    fuel = markets.get("fuel", {})
    if fuel:
        avg = sum(v["e5"] for v in fuel.values()) / len(fuel)
        m.append(f'<span class="lw"><span>{E(tt(lang, "fuel"))}</span><b>{num(avg, lang, 2)} €</b></span>')
    tick = (f'<div class="ticker"><strong>{E(tt(lang, "breaking"))}</strong><div class="tk"><div class="tk-in">{ticker}<span aria-hidden="true">{ticker}</span></div></div></div>') if brk else ""
    return f'<div class="live"><div class="wrap live-in">{tick}<div class="widgets">{w}{"".join(m)}</div></div></div>'


def shell(lang, title, desc, canon, body, ctx, *, alternates=None, image=None, graph=None, og_type="website",
          city=None, rss=None, noindex=False, extra_head=""):
    # seo-audit: заголовок до ~65 символов, описание 70–160
    if len(title) > 65 and " | " in title:
        title = title.rsplit(" | ", 1)[0]
    if len(desc) < 70:
        extra = C.t(lang, "news_of_desc").format(g=C.city_gen(city or "germany", lang))
        desc = (desc.rstrip(". ") + ". " + extra) if desc else extra
    if len(desc) > 160:
        desc = desc[:157].rsplit(" ", 1)[0].rstrip(",.;:") + "…"
    alts = "".join(f'<link rel="alternate" hreflang="{l}" href="{E(u)}">' for l, u in (alternates or {}).items())
    if alternates and C.MAIN_LANG in alternates:
        alts += f'<link rel="alternate" hreflang="x-default" href="{E(alternates[C.MAIN_LANG])}">'
    alternates = alternates or {lang: canon}
    quick = "".join(f'<a href="{E(alternates[l])}" lang="{l}"{" aria-current=true" if l == lang else ""}>{"RU" if l == C.MAIN_LANG else l.upper()}</a>'
                    for l in (C.MAIN_LANG, "de") if l in alternates)
    more = "".join(f'<a href="{E(u)}" hreflang="{l}" lang="{l}"{" aria-current=true" if l == lang else ""}>{E(C.UI[l][0])}</a>'
                   for l, u in alternates.items() if l not in (C.MAIN_LANG, "de"))
    more = f'<details class="lang"><summary aria-label="Language">{ic("globe")}</summary><div class="menu">{more}</div></details>' if more else ""
    verify = os.environ.get("GOOGLE_VERIFICATION", "")
    verify = f'<meta name="google-site-verification" content="{E(verify)}">' if verify else ""
    img = image or asset(f"img/og_{city or 'germany'}.png")
    ld = f'<script type="application/ld+json">{json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False)}</script>' if graph else ""
    info = ctx["info"]
    nav = "".join(f'<a href="{url(lang, k)}"{" aria-current=page" if k == city else ""}>{E(C.city_name(k, lang) if k != "germany" else tt(lang, "germany_all"))}</a>' for k, *_ in C.CITIES)
    _sec = list(getattr(C, "SECTIONS", {}))
    cats = "".join(f'<a href="{url(lang, "tema", c)}"{" class=sec" if c in _sec else ""}'
                   f'{" aria-current=page" if canon.startswith(url(lang, "tema", c)) else ""}>{E(C.cat_name(c, lang))}</a>'
                   for c in (_sec + [c for c in C.CATS if c not in _sec]))
    ch = info.get(city or "germany", {})
    sticky = ""
    if ch.get("channel_link"):
        nm = f'{C.city_name(city or "germany", C.MAIN_LANG)} сегодня'
        sticky = (f'<div class="tgbar" id="tgbar" hidden><a href="{E(ch["channel_link"])}" rel="noopener">{ic("tg")}'
                  f'<span><b>{E(C.t(lang, "tg_cta"))}</b><small>{E(nm)}</small></span><em>{E(C.t(lang, "tg_sub"))}</em></a>'
                  f'<button type="button" aria-label="{E(C.t(lang, "close"))}" data-close>{ic("x")}</button></div>')
    rss_link = f'<link rel="alternate" type="application/rss+xml" title="{E(title)}" href="{E(rss)}">' if rss else ""
    robots = '<meta name="robots" content="noindex,follow">' if noindex else '<meta name="robots" content="max-image-preview:large,max-snippet:-1">'
    cyr = lang in ("ru", "uk", "bg", "sr")
    return f"""<!doctype html>
<html lang="{lang}"{' dir="rtl"' if lang in C.RTL else ''}>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{E(title)}</title>
<meta name="description" content="{E(desc)}">
{robots}
<link rel="canonical" href="{E(canon)}">
{alts}{rss_link}
<meta property="og:type" content="{og_type}"><meta property="og:title" content="{E(title)}"><meta property="og:description" content="{E(desc)}">
<meta property="og:url" content="{E(canon)}"><meta property="og:image" content="{E(img)}"><meta property="og:site_name" content="{E(ui(lang, 1))}">
<meta property="og:locale" content="{lang}"><meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#111111"><meta name="color-scheme" content="light dark">
<link rel="icon" type="image/png" sizes="48x48" href="{asset('img/favicon-48.png')}"><link rel="apple-touch-icon" href="{asset('img/apple-touch-icon.png')}">
<link rel="manifest" href="{asset('manifest.webmanifest')}">
<link rel="preload" href="{asset('fonts/pf-cyrillic.woff2' if cyr else 'fonts/pf-latin.woff2')}" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="{asset('fonts/inter-cyrillic.woff2' if cyr else 'fonts/inter-latin.woff2')}" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{asset('style.css')}">
<script>try{{var t=localStorage.getItem("theme");if(t)document.documentElement.dataset.theme=t}}catch(e){{}}</script>
{verify}{ld}{extra_head}
</head>
<body data-lang="{lang}" data-min="{E(C.t(lang, 'min'))}" data-hrs="{E(C.t(lang, 'hrs'))}" data-copied="{E(C.t(lang, 'copied'))}" data-listen="{E(tt(lang, 'listen'))}" data-stop="{E(tt(lang, 'stop'))}">
<a class="skip" href="#main">{E(C.t(lang, 'more'))}</a>
{live_bar(lang, ctx)}
<header class="mast"><div class="wrap mast-in">
<div class="dateline">{E(dateline(lang))}</div>
{logo(lang, True)}
<div class="tools">
<nav class="ql" aria-label="Language">{quick}</nav>{more}
<button type="button" class="ib" data-theme-toggle aria-label="{E(tt(lang, 'theme'))}">{ic('moon')}</button>
<a class="ib" href="{url(lang, 'poisk')}" aria-label="{E(C.t(lang, 'search'))}">{ic('search')}</a>
<a class="btn-tg" href="{url(lang, 'telegram')}">{ic('tg')}<span>Telegram</span></a>
</div></div>
<nav class="sections" aria-label="{E(ui(lang, 5))}"><div class="wrap sec-in"><div class="cities">{nav}</div></div></nav>
</header>
<div class="page"><main id="main" class="wrap">{body}</main>
<nav class="rail" aria-label="{E(C.t(lang, 'topics'))}"><h2>{E(C.t(lang, 'topics'))}</h2><div class="cats">{cats}</div></nav></div>
<footer class="foot"><div class="wrap foot-in">
<div>{logo(lang)}<p>{E(C.t(lang, 'news_of_desc').format(g=C.city_gen('germany', lang)))}</p>
<a class="btn-tg" href="{url(lang, 'telegram')}">{ic('tg')}{E(C.t(lang, 'network'))}</a></div>
<div><h3>{E(C.t(lang, 'topics'))}</h3><ul>{"".join(f'<li><a href="{url(lang, "tema", c)}">{E(C.cat_name(c, lang))}</a></li>' for c in C.CATS)}</ul></div>
<div><h3>{E(ui(lang, 5))}</h3><ul>{"".join(f'<li><a href="{url(lang, k)}">{E(C.city_name(k, lang))}</a></li>' for k, *_ in C.CITIES)}</ul></div>
<div><h3>{E(ui(lang, 1))}</h3><ul><li><a href="{url(C.MAIN_LANG, 'o-proekte')}">{E(C.t(lang, 'about'))}</a></li>
<li><a href="{url(C.MAIN_LANG, 'gid')}" hreflang="{C.MAIN_LANG}">Гайды и чек-листы</a></li>
<li><a href="{url(C.MAIN_LANG, 'o-proekte')}#impressum">Impressum</a></li><li><a href="{url(lang, 'poisk')}">{E(C.t(lang, 'search'))}</a></li>
<li><a href="{url(lang, 'germany')}rss.xml">RSS</a></li></ul></div>
</div></footer>
{sticky}
<dialog id="qr" aria-label="{E(tt(lang, 'open'))}"><button type="button" class="qr-x" data-qr-close aria-label="{E(C.t(lang, 'close'))}">{ic('x')}</button><div class="qr-body"></div></dialog>
<script src="{asset('app.js')}" defer></script>
</body></html>"""


def badge(a, lang):
    r = a.get("rank", 3)
    if r >= 5:
        return f'<span class="bd red">{E(tt(lang, "breaking"))}</span>'
    if r >= 4:
        return f'<span class="bd">{E(tt(lang, "key"))}</span>'
    return ""


def kicker(a, lang, show_city=True):
    parts = [badge(a, lang)]
    if show_city:
        parts.append(f'<a class="k-city" href="{url(lang, a["city"])}">{E(C.city_name(a["city"], lang))}</a>')
    parts.append(f'<a class="k-cat" href="{url(lang, "tema", a.get("cat", "gorod"))}">{E(C.cat_name(a.get("cat", "gorod"), lang))}</a>')
    return '<div class="kick">' + "".join(p for p in parts if p) + "</div>"


def sut_box(a, lang):
    b = tr(a, lang).get("bullets") or []
    if not b:
        return ""
    return f'<section class="sut"><h3>{E(tt(lang, "sut"))}</h3><ul>{"".join(f"<li>{E(x)}</li>" for x in b)}</ul></section>'


def listen_btn(lang, target):
    return f'<button type="button" class="listen" data-listen="{target}">{ic("play")}<span>{E(tt(lang, "listen"))}</span></button>'


def timeline(a, lang, arts, n=5):
    since = (dt.datetime.fromisoformat(a["date"]) - dt.timedelta(hours=36)).isoformat()
    rel = [b for b in arts if b["city"] == a["city"] and b["id"] != a["id"] and b["date"] >= since
           and b.get("cat") == a.get("cat")][:n]  # только та же тема, иначе это не «развитие событий»
    if not rel:
        return ""
    rows = "".join(f'<li{" class=cur" if b is a else ""}>{time_tag(b["date"], lang, rel=False)}<a href="{tlink(b, lang)}" data-quick>{E(tr(b, lang)["title"])}</a></li>'
                   for b in sorted(rel + [a], key=lambda x: x["date"], reverse=True))
    return f'<section class="tl"><h3>{E(tt(lang, "timeline"))}</h3><ol>{rows}</ol></section>'


def hero(a, lang, arts, hidden=False, tab="all"):
    t = tr(a, lang)
    hid = f"h-{tab}-{a['id']}"
    return (f'<article class="hero" data-hero="{tab}"{" hidden" if hidden else ""}>'
            f'<a class="hero-img" href="{tlink(a, lang)}" data-quick tabindex="-1" aria-hidden="true"><img src="{plate(a, lang)}" alt="" width="1200" height="675"'
            f'{" fetchpriority=high" if not hidden else " loading=lazy"}></a>'
            f'<div class="hero-txt" id="{hid}">{kicker(a, lang)}<h2><a href="{tlink(a, lang)}" data-quick>{E(t["title"])}</a></h2>'
            f'<p class="dek">{E(t["text"])}</p>{sut_box(a, lang)}</div>'
            f'<div class="row">{listen_btn(lang, hid)}<span class="meta">{time_tag(a["date"], lang, True)} · {E(a["source"])} · {read_min(a, lang)} {E(tt(lang, "read_min"))}</span></div>'
            f'{timeline(a, lang, arts)}</article>')


def chron_item(a, lang, show_city=True):
    return (f'<li data-city="{a["city"]}"><div class="ct">{time_tag(a["date"], lang, rel=False)}</div>'
            f'<div>{kicker(a, lang, show_city)}<a class="ch" href="{tlink(a, lang)}" data-quick>{E(tr(a, lang)["title"])}</a></div></li>')


def card(a, lang, size="m", show_city=True):
    t = tr(a, lang)
    lid = f"c-{a['id']}"
    listen = listen_btn(lang, lid) if size == "l" else ""
    return (f'<article class="card {size}" data-city="{a["city"]}"><a class="cimg" href="{tlink(a, lang)}" data-quick tabindex="-1" aria-hidden="true">'
            f'<img src="{plate(a, lang)}" alt="" width="1200" height="675" loading="lazy"></a><div class="cbody" id="{lid}">{kicker(a, lang, show_city)}'
            f'<h3><a href="{tlink(a, lang)}" data-quick>{E(t["title"])}</a></h3><p>{E(t["text"][:180])}{"…" if len(t["text"]) > 180 else ""}</p>'
            f'<div class="meta">{time_tag(a["date"], lang, True)} · {read_min(a, lang)} {E(tt(lang, "read_min"))}</div>{listen}</div></article>')


def feed_item(a, lang, show_city=True):
    t = tr(a, lang)
    return (f'<article class="item" data-cat="{a.get("cat", "gorod")}"><div class="it">{time_tag(a["date"], lang, rel=False)}</div>'
            f'<div>{kicker(a, lang, show_city)}<h3><a href="{tlink(a, lang)}" data-quick>{E(t["title"])}</a></h3>'
            f'<p>{E(t["text"][:200])}{"…" if len(t["text"]) > 200 else ""}</p></div></article>')


def headline(a, lang, show_city=True):
    city = f'<span class="hl-city">{E(C.city_name(a["city"], lang))}</span>' if show_city else ""
    return f'<li>{city}<a href="{tlink(a, lang)}" data-quick>{E(tr(a, lang)["title"])}</a>{time_tag(a["date"], lang)}</li>'


def art_figure(a, lang):
    """Свободное фото (Wikimedia Commons) с подписью автора и лицензии; если библиотеки нет, фирменная заставка."""
    ph = photos.pick(a)
    alt = f'{C.city_name(a["city"], lang)}: {C.cat_name(a.get("cat", "gorod"), lang)}'
    if not ph:
        return f'<figure class="art-img"><img src="{plate(a, lang)}" alt="{E(alt)}" width="1200" height="675" fetchpriority="high"></figure>'
    lic = f'<a href="{E(ph["license_url"])}" rel="license nofollow">{E(ph["license"])}</a>' if ph.get("license_url") else E(ph["license"])
    return (f'<figure class="art-img photo"><img src="{asset("photos/" + ph["file"])}" alt="{E(alt)}" width="1600" height="900" fetchpriority="high">'
            f'<figcaption>{E(photos.credit(ph, lang).split(":")[0])}: <a href="{E(ph["page"])}" rel="nofollow">{E(ph["author"])}</a>, {lic}, Wikimedia Commons</figcaption></figure>')


def subs_fmt(n, lang):
    if not n or n < 1000:  # маленькие числа отпугивают, показываем только от 1000
        return ""
    s = (f"{n / 1000:.1f}".rstrip("0").rstrip(".") + "K") if n >= 1000 else str(n)
    return f"{s} {tt(lang, 'subs')}"


def tg_insert(lang, key, ctx, big=True):
    ch = ctx["info"].get(key, {})
    if not ch.get("channel_link"):
        return ""
    nm = f'{C.city_name(key, C.MAIN_LANG)} сегодня'
    g = C.city_gen(key, lang) if lang == C.MAIN_LANG else C.city_name(key, lang)
    if lang == C.MAIN_LANG:
        g = C.CITY[key][2]
    subs = subs_fmt(ctx["pulse"].get(key), lang)
    chat = f'<a class="btn ghost" href="{E(ch["chat"])}" rel="noopener">{ic("chat")}{E(tt(lang, "chat_join"))}</a>' if ch.get("chat") and big else ""
    return (f'<aside class="tgi{" big" if big else ""}"><img src="{asset(f"img/{key}_news.png")}" alt="" width="72" height="72" loading="lazy">'
            f'<div class="tgi-t"><b>{E(tt(lang, "insert").format(g=g, n=nm))}</b><span>{ic("tg")} Telegram{(" · " + E(subs)) if subs else ""}</span></div>'
            f'<div class="tgi-a"><a class="btn-tg" href="{E(ch["channel_link"])}" rel="noopener">{E(C.t(lang, "tg_sub"))}</a>{chat}</div></aside>')


def weather_card(lang, key, weather, hidden=False):
    w = weather.get(key)
    if not w:
        return ""
    days = "".join(f'<li><span>{E(short_day(d["d"], lang))}</span>{ic(wx_icon(d["code"]))}<b>{deg(d["max"])}</b><small>{deg(d["min"])}</small><small class="rain">{d["rain"]}%</small></li>' for d in w["days"])
    return (f'<section class="wx" data-wx="{key}"{" hidden" if hidden else ""}><div class="wx-now">{ic(wx_icon(w["code"]), "i wx-ic")}<div><b>{deg(w["t"])}</b>'
            f'<span>{E(C.t(lang, "weather"))} · {E(C.city_name(key, lang))}</span></div></div><ul>{days}</ul></section>')


def transport_box(lang, arts, key=None):
    items = [a for a in arts if a.get("cat") == "transport" and (key is None or a["city"] == key)][:5]
    if not items:
        return ""
    return f'<section class="box trn"><h2>{ic("train")}{E(tt(lang, "transport"))}</h2><ul class="hl">{"".join(headline(a, lang, key is None) for a in items)}</ul></section>'


def poll_box(lang, ctx):
    p = ctx["poll"]
    if not p.get("question") or lang != C.MAIN_LANG:
        return ""
    link = p.get("url") or ctx["info"]["germany"].get("channel_link", "#")
    opts = "".join(f'<a class="opt" href="{E(link)}" rel="noopener">{E(o)}</a>' for o in p["options"])
    return (f'<section class="box poll"><h2>{E(tt(lang, "poll"))}</h2><p class="q">{E(p["question"])}</p><div class="opts">{opts}</div>'
            f'<a class="more" href="{E(link)}" rel="noopener">{E(tt(lang, "vote"))} →</a></section>')


def facts_box(lang):
    rows = ""
    for f in C.FACTS:
        lab = f["label"].get(lang) or f["label"]["en"]
        unit = f["unit"].get(lang) or f["unit"]["en"]
        rows += (f'<li><b>{E(f["value"])}</b><span>{E(lab)}</span><small>{E(unit)} · <s>{E(f["prev"])}</s> · '
                 f'<a href="{E(f["src"])}" rel="nofollow noopener">{E(tt(lang, "source_fact"))}</a></small></li>')
    return f'<section class="box facts"><h2>{E(tt(lang, "facts"))}</h2><ul>{rows}</ul></section>'


def pulse_box(lang, ctx, keys=None):
    rows = ""
    for k in keys or C.PULSE:
        ch = ctx["info"].get(k, {})
        if not ch.get("channel_link"):
            continue
        last = next((a for a in ctx["arts"] if a["city"] == k), None)
        subs = subs_fmt(ctx["pulse"].get(k), lang)
        rows += (f'<li><img src="{asset(f"img/{k}_news.png")}" alt="" width="44" height="44" loading="lazy"><div class="pl">'
                 f'<b>{E(C.city_name(k, C.MAIN_LANG))} сегодня</b><small>{E(subs) if subs else "Telegram"}</small>'
                 + (f'<a href="{tlink(last, lang)}" data-quick>{E(tr(last, lang)["title"])}</a>' if last else "")
                 + f'</div><a class="btn-tg sm" href="{E(ch["channel_link"])}" rel="noopener" aria-label="{E(tt(lang, "read_tg"))}">{ic("tg")}</a></li>')
    if not rows:
        return ""
    return (f'<section class="box pulse"><h2>{ic("tg")}{E(tt(lang, "pulse"))}</h2><ul>{rows}</ul>'
            f'<a class="more" href="{url(lang, "telegram")}">{E(C.t(lang, "network"))} →</a></section>')


def share_row(a, lang):
    u = tlink(a, lang)
    title = tr(a, lang)["title"]
    return (f'<div class="share"><span>{E(C.t(lang, "share"))}</span>'
            f'<a href="https://t.me/share/url?url={quote(u)}&text={quote(title)}" rel="noopener" aria-label="Telegram">{ic("tg")}</a>'
            f'<a href="https://wa.me/?text={quote(title + " " + u)}" rel="noopener" aria-label="WhatsApp">{ic("wa")}</a>'
            f'<button type="button" data-copy="{E(u)}" aria-label="{E(C.t(lang, "copy"))}">{ic("link")}</button></div>')


def chips(lang, arts):
    cats = [c for c in C.CATS if any(a.get("cat") == c for a in arts)]
    if len(cats) < 2:
        return ""
    return ('<div class="chips" role="toolbar">' + f'<button type="button" class="on" data-filter="">{E(C.t(lang, "all"))}</button>'
            + "".join(f'<button type="button" data-filter="{c}">{E(C.cat_name(c, lang))}</button>' for c in cats) + "</div>")


def by_day(arts, lang, show_city):
    out, cur = "", None
    for a in arts:
        d = local(a["date"]).date().isoformat()
        if d != cur:
            out += ("</div>" if cur else "") + f'<h2 class="day">{E(day_label(d, lang))}</h2><div class="feed">'
            cur = d
        out += feed_item(a, lang, show_city)
    return out + ("</div>" if cur else "")


def crumbs_html(items):
    return '<nav class="crumbs" aria-label="breadcrumb">' + '<span>/</span>'.join(f'<a href="{u}">{E(n)}</a>' for n, u in items) + "</nav>"


# ---------- schema ----------
def org(lang):
    return {"@type": "NewsMediaOrganization", "@id": f"{site_url()}/#org", "name": ui(lang, 1), "url": url(lang),
            "logo": {"@type": "ImageObject", "url": asset("img/icon-512.png"), "width": 512, "height": 512},
            "publishingPrinciples": url(C.MAIN_LANG, "o-proekte"), "correctionsPolicy": url(C.MAIN_LANG, "o-proekte"),
            "sameAs": [c["channel_link"] for c in channels().values() if c.get("channel_link", "").startswith("https://t.me/") and "+" not in c["channel_link"]]}


def website(lang):
    return {"@type": "WebSite", "@id": f"{url(lang)}#site", "name": ui(lang, 1), "url": url(lang), "inLanguage": lang, "publisher": {"@id": f"{site_url()}/#org"}}


def crumbs(items):
    return {"@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(items)]}


def news_ld(a, lang, canon):
    t = tr(a, lang)
    place = C.CITY[a["city"]][3] + (f", {C.DISTRICTS[a['city']][a['district']]}" if a.get("district") else "")
    return {"@type": "NewsArticle", "@id": canon + "#article", "headline": t["title"][:110], "description": t["text"][:300],
            "articleBody": " ".join([t["text"]] + t.get("bullets", []) + [t.get("why", "")]).strip(),
            "datePublished": a["date"], "dateModified": a["date"], "inLanguage": lang, "mainEntityOfPage": canon,
            "image": [cover(a, lang)], "articleSection": C.cat_name(a.get("cat", "gorod"), lang), "keywords": a.get("tags", []),
            "speakable": {"@type": "SpeakableSpecification", "cssSelector": [".standfirst", ".sut"]},
            "contentLocation": {"@type": "Place", "name": place,
                                "geo": {"@type": "GeoCoordinates", "latitude": C.CITY[a["city"]][4], "longitude": C.CITY[a["city"]][5]}},
            "author": {"@type": "Organization", "name": ui(lang, 1), "url": url(C.MAIN_LANG, "o-proekte")},
            "publisher": {"@id": f"{site_url()}/#org"}, "isBasedOn": a["source_url"],
            "citation": {"@type": "CreativeWork", "name": a.get("src_title") or a["source"], "url": a["source_url"]}}


# ---------- build ----------
def build():
    removed = set(load("removed.json", []))  # сняты владельцем через панель (ошибка, поправка)
    articles = [a for a in load("articles.json", []) if C.MAIN_LANG in a.get("tr", {}) and a.get("posted") != "skip"
                and a["id"] not in removed]
    articles.sort(key=lambda a: a["date"], reverse=True)
    by_id = {a["id"]: a for a in articles}
    info = channels()
    ctx0 = {"info": info, "weather": load("weather.json", {}), "markets": load("markets.json", {}),
            "pulse": load("pulse.json", {}), "poll": load("poll.json", {})}
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    shutil.copytree(os.path.join(ROOT, "static"), OUT, dirs_exist_ok=True)
    langs = [l for l in C.LANGS if l in C.UI and (l == C.MAIN_LANG or any(l in a["tr"] for a in articles))]
    sitemaps, news_items = {}, []
    updated = articles[0]["date"] if articles else NOW.isoformat(timespec="minutes")

    for lang in langs:
        arts = [a for a in articles if lang in a["tr"]]
        ctx = dict(ctx0, arts=arts)
        urls = []

        def S(*a, **k):
            return shell(lang, *a[:4], ctx, **k)

        # --- статьи ---
        for a in arts:
            t = tr(a, lang)
            canon = tlink(a, lang)
            alts = {l: url(l, a["city"], a["slug"]) for l in langs if l in a["tr"]}
            city_arts = [b for b in arts if b["city"] == a["city"] and b["id"] != a["id"]]
            same_cat = [b for b in arts if b.get("cat") == a.get("cat") and b["city"] != a["city"]][:5]
            lead, rest = standfirst_split(t["text"])
            why = f'<div class="why"><b>{E(tt(lang, "why"))}</b><p>{E(t["why"])}</p></div>' if t.get("why") else ""
            dist = a.get("district")
            dlink = f' · {E(C.DISTRICTS[a["city"]][dist])}' if dist else ""
            cr = [(ui(lang, 1), url(lang)), (C.city_name(a["city"], lang), url(lang, a["city"])),
                  (C.cat_name(a.get("cat", "gorod"), lang), url(lang, "tema", a.get("cat", "gorod")))]
            body = (crumbs_html(cr) + '<div class="art-grid"><article class="art" id="art">' + kicker(a, lang)
                    + f'<h1>{E(t["title"])}</h1><p class="standfirst">{E(lead)}</p>'
                    + f'<div class="byline"><span class="meta">{time_tag(a["date"], lang, True, rel=False)} · {E(C.city_name(a["city"], lang))}{dlink} · '
                    + f'{E(ui(lang, 3))}: {E(a["source"])} · {read_min(a, lang)} {E(tt(lang, "read_min"))}</span>{listen_btn(lang, "art")}</div>'
                    + art_figure(a, lang)
                    + (sut_box(a, lang) if len(t["text"]) > 700 else "") + (f'<p class="body">{E(rest)}</p>' if rest else "") + why
                    + f'<a class="src" href="{E(a["source_url"])}" rel="nofollow noopener" target="_blank">{E(ui(lang, 4))}: {E(a["source"])}{ic("out")}</a>'
                    + tg_insert(lang, a["city"], ctx) + share_row(a, lang) + timeline(a, lang, arts, 6) + "</article>"
                    + '<aside class="side">'
                    + (f'<section class="box"><h2>{E(C.t(lang, "news_of").format(g=C.city_gen(a["city"], lang)))}</h2><ul class="hl">{"".join(headline(b, lang, False) for b in city_arts[:6])}</ul>'
                       f'<a class="more" href="{url(lang, a["city"])}">{E(C.t(lang, "more"))} →</a></section>' if city_arts else "")

                    + (f'<section class="box"><h2>{E(C.cat_name(a.get("cat", "gorod"), lang))}</h2><ul class="hl">{"".join(headline(b, lang) for b in same_cat)}</ul></section>' if same_cat else "")
                    + "</aside></div>")
            graph = [org(lang), crumbs(cr + [(t["title"], canon)]), news_ld(a, lang, canon)]
            write(f'{pre(lang)}/{a["city"]}/{a["slug"]}/index.html',
                  S(f'{t["title"]} | {C.city_name(a["city"], lang)} | {ui(lang, 1)}', t["text"][:158], canon, body,
                    alternates=alts, image=cover(a, lang), graph=graph, og_type="article", city=a["city"],
                    extra_head=f'<meta property="article:published_time" content="{a["date"]}">'))
            urls.append((canon, a["date"]))
            if (NOW - dt.datetime.fromisoformat(a["date"])).total_seconds() < 48 * 3600:
                news_items.append((canon, lang, a["date"], t["title"]))

        # --- города, районы, хроника дня ---
        for key, *_ in C.CITIES:
            ca = [a for a in arts if a["city"] == key and not a.get("section")]
            gname = C.city_gen(key, lang)
            canon = url(lang, key)
            days = sorted({local(a["date"]).date().isoformat() for a in ca}, reverse=True)
            dists = {d: [a for a in ca if a.get("district") == d] for d in C.DISTRICTS.get(key, {})}
            dists = {d: v for d, v in dists.items() if len(v) >= 2}
            h1 = C.t(lang, "news_of").format(g=gname)
            upd = f'<p class="upd">{E(C.t(lang, "updated"))}: {time_tag(ca[0]["date"], lang, True)}</p>' if ca else ""
            top = max(ca[:20], key=lambda a: (a.get("rank", 3), a["date"])) if ca else None
            dist_html = "".join(f'<a href="{url(lang, key, d)}">{E(C.DISTRICTS[key][d])}</a>' for d in dists)
            arch = "".join(f'<a href="{url(lang, key, d)}">{E(long_date(d, lang))}</a>' for d in days[:30])
            others = "".join(f'<a href="{url(lang, k)}">{E(C.city_name(k, lang))}</a>' for k, *_ in C.CITIES if k != key)
            body = (f'<div class="page-head"><div><h1>{E(h1)}</h1>{upd}</div>{tg_insert(lang, key, ctx, False)}</div>'
                    + f'<div class="front"><div class="lead-col">{hero(top, lang, arts) if top else ""}</div>'
                    + f'<aside class="chron-col">{weather_card(lang, key, ctx["weather"])}{transport_box(lang, arts, key)}</aside></div>'
                    + f'<div class="art-grid"><div>{chips(lang, ca)}{by_day([a for a in ca if a is not top][:60], lang, key == "germany")}'
                    + ("<p class=empty>…</p>" if not ca else "") + "</div><aside class=side>"
                    + (f'<section class="box"><h2>Гайды</h2><p><a href="{url(lang, "gid")}#{key}">📋 Чек-лист переезда и гайды: Anmeldung, квартира, врач</a></p></section>' if lang == C.MAIN_LANG else "")
                    + (f'<section class="box"><h2>{E(tt(lang, "districts"))}</h2><div class="links">{dist_html}</div></section>' if dist_html else "")
                    + (f'<section class="box"><h2>{E(C.t(lang, "archive"))}</h2><div class="links">{arch}</div></section>' if arch else "")
                    + pulse_box(lang, ctx, [key] + [k for k in C.PULSE if k != key][:3])
                    + f'<section class="box"><h2>{E(tt(lang, "all_cities"))}</h2><div class="links">{others}</div></section></aside></div>')
            cr = [(ui(lang, 1), url(lang)), (C.city_name(key, lang), canon)]
            graph = [org(lang), crumbs(cr), {"@type": "CollectionPage", "@id": canon, "name": h1, "inLanguage": lang, "isPartOf": {"@id": f"{url(lang)}#site"},
                                             "about": {"@type": "City" if key != "germany" else "Country", "name": C.CITY[key][3], "sameAs": "https://de.wikipedia.org/wiki/" + {"frankfurt": "Frankfurt_am_Main"}.get(key, C.CITY[key][3]) if key != "germany" else "https://de.wikipedia.org/wiki/Deutschland", "geo": {"@type": "GeoCoordinates", "latitude": C.CITY[key][4], "longitude": C.CITY[key][5]}},
                                             "mainEntity": {"@type": "ItemList", "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": tlink(a, lang)} for i, a in enumerate(ca[:20])]}}]
            write(f"{pre(lang)}/{key}/index.html", S(f"{h1} | {ui(lang, 1)}", C.t(lang, "news_of_desc").format(g=gname), canon, body,
                                                     alternates={l: url(l, key) for l in langs}, graph=graph, city=key, rss=url(lang, key) + "rss.xml"))
            urls.append((canon, ca[0]["date"] if ca else updated))
            for d, da in dists.items():
                dn = C.DISTRICTS[key][d]
                dc = url(lang, key, d)
                h = f"{h1}: {dn}"
                write(f"{pre(lang)}/{key}/{d}/index.html",
                      S(f"{h} | {ui(lang, 1)}", f"{dn}, {C.CITY[key][3]}: " + "; ".join(tr(a, lang)["title"] for a in da[:3])[:150], dc,
                        crumbs_html(cr) + f'<h1>{E(h)}</h1><div class="feed">{"".join(feed_item(a, lang, False) for a in da)}</div>' + tg_insert(lang, key, ctx),
                        city=key, graph=[org(lang), crumbs(cr + [(dn, dc)]), {"@type": "CollectionPage", "name": h, "about": {"@type": "Place", "name": f"{dn}, {C.CITY[key][3]}"}}]))
                urls.append((dc, da[0]["date"]))
            for d in days[:120]:
                da = [a for a in ca if local(a["date"]).date().isoformat() == d]
                dc = url(lang, key, d)
                h = C.t(lang, "day_title").format(g=gname, d=long_date(d, lang))
                live = {"@type": "LiveBlogPosting", "@id": dc + "#live", "headline": h, "inLanguage": lang, "url": dc,
                        "coverageStartTime": f"{d}T00:00:00+01:00", "coverageEndTime": f"{d}T23:59:59+01:00",
                        "datePublished": da[-1]["date"], "dateModified": da[0]["date"], "about": {"@type": "Place", "name": C.CITY[key][3]},
                        "publisher": {"@id": f"{site_url()}/#org"},
                        "liveBlogUpdate": [{"@type": "BlogPosting", "headline": tr(a, lang)["title"][:110], "datePublished": a["date"],
                                            "url": tlink(a, lang), "articleBody": tr(a, lang)["text"]} for a in da[:40]]}
                write(f"{pre(lang)}/{key}/{d}/index.html",
                      S(f"{h} | {ui(lang, 1)}", f'{h}: ' + "; ".join(tr(a, lang)["title"] for a in da[:3])[:150], dc,
                        crumbs_html(cr) + f'<h1>{E(h)}</h1><p class="upd">{E(tt(lang, "live"))}</p><ol class="chron big">{"".join(chron_item(a, lang, False) for a in da)}</ol>' + tg_insert(lang, key, ctx),
                        alternates={l: url(l, key, d) for l in langs if any(l in a["tr"] for a in da)}, city=key,
                        graph=[org(lang), crumbs(cr + [(h, dc)]), live]))
                urls.append((dc, da[0]["date"]))
            items = "".join(f'<item><title>{E(tr(a, lang)["title"])}</title><link>{tlink(a, lang)}</link><guid>{tlink(a, lang)}</guid>'
                            f'<pubDate>{dt.datetime.fromisoformat(a["date"]).strftime("%a, %d %b %Y %H:%M:%S +0000")}</pubDate>'
                            f'<description>{E(tr(a, lang)["text"])}</description></item>' for a in ca[:30])
            write(f"{pre(lang)}/{key}/rss.xml", f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>{E(h1)}</title>'
                  f'<link>{canon}</link><description>{E(C.t(lang, "news_of_desc").format(g=gname))}</description><language>{lang}</language>{items}</channel></rss>')

        # --- рубрики ---
        for c in C.CATS:
            ca = [a for a in arts if a.get("cat") == c]
            canon = url(lang, "tema", c)
            name = C.cat_name(c, lang)
            write(f"{pre(lang)}/tema/{c}/index.html",
                  S(f"{name}: {ui(lang, 7)} | {ui(lang, 1)}", f"{name}: {ui(lang, 6)} — {ui(lang, 1)}", canon,
                    f'<h1>{E(name)}</h1>' + (facts_box(lang) if c == "finansy" else "") + (by_day(ca[:60], lang, True) if ca else "<p class=empty>…</p>"),
                    alternates={l: url(l, "tema", c) for l in langs}, noindex=not ca,
                    graph=[org(lang), crumbs([(ui(lang, 1), url(lang)), (name, canon)])]))
            if ca:
                urls.append((canon, ca[0]["date"]))

        # --- главная ---
        recent = [a for a in arts if not a.get("section")][:120]

        def top_of(pool):
            return max(pool, key=lambda a: (a.get("rank", 3), a["date"])) if pool else None
        lead = top_of(recent[:40])
        heroes = hero(lead, lang, arts, False, "all") if lead else ""
        for k in C.HUB_TABS:
            h = top_of([a for a in recent if a["city"] == k][:15])
            if h:
                heroes += hero(h, lang, arts, True, k)
        tabs = "".join(f'<button type="button" role="tab" data-tab="{k}" aria-selected="{"true" if k == "all" else "false"}">{E(n)}</button>'
                       for k, n in [("all", tt(lang, "germany_all"))] + [(k, C.city_name(k, lang)) for k in C.HUB_TABS if k != "germany"])
        chron = "".join(chron_item(a, lang) for a in recent[:60])
        used = {lead["id"]} if lead else set()
        analysis = [a for a in recent if a.get("rank", 3) >= 4 and a["id"] not in used][:5]
        aid = {a["id"] for a in analysis} | used
        seen_c, reg = set(), []
        for a in recent:
            if a["city"] != "germany" and a["id"] not in aid and a["city"] not in seen_c:
                reg.append(a)
                seen_c.add(a["city"])
        blocks = "".join(f'<a class="cityl" href="{url(lang, key)}"><b>{E(C.city_name(key, lang))}</b></a>'
                         for key, *_ in C.CITIES[1:])
        wx_all = "".join(weather_card(lang, k, ctx["weather"], hidden=(k != "hamburg")) for k in C.HUB_TABS if k != "germany")
        body = (f'<div class="home"><h1 class="sr">{E(ui(lang, 1))}: {E(ui(lang, 6))}</h1>'
                f'<div class="hub" role="tablist">{tabs}</div>'
                f'<div class="front"><div class="lead-col">{heroes}</div>'
                f'<aside class="chron-col"><h2 class="sec-t">{E(tt(lang, "chronicle"))}</h2>'
                f'<ol class="chron" id="chron">{chron}</ol></aside></div>'
                + (f'<section class="band"><h2 class="sec-t">{E(tt(lang, "regions"))}</h2><div class="grid4">{"".join(card(a, lang) for a in (analysis + reg)[:4])}</div></section>' if reg or analysis else "")
                + tg_insert(lang, "germany", ctx)
                + f'<div class="widgets-row two">{wx_all}{facts_box(lang)}</div>'
                + f'<section class="band"><h2 class="sec-t">{E(tt(lang, "all_cities"))}</h2><nav class="citygrid">{blocks}</nav></section></div>')
        hub_title = {"ru": "Новости Германии сегодня: Гамбург, Берлин, Мюнхен и другие города",
                     "de": "Nachrichten aus Deutschland heute: Hamburg, Berlin, München und mehr",
                     "en": "Germany news today: Hamburg, Berlin, Munich and more"}.get(lang, f"{ui(lang, 1)}: {ui(lang, 6)}")
        write(f"{pre(lang)}/index.html", S(f"{hub_title} | {ui(lang, 1)}", C.t(lang, "news_of_desc").format(g=C.city_gen("germany", lang)), url(lang), body,
                                          alternates={l: url(l) for l in langs}, graph=[org(lang), website(lang)], rss=url(lang, "germany") + "rss.xml"))
        urls.append((url(lang), updated))

        # --- Telegram-сеть ---
        rows = ""
        for key, *_ in C.CITIES:
            ch = info.get(key, {})
            if not ch.get("channel_link"):
                continue
            chat = f'<a class="btn ghost" href="{E(ch["chat"])}" rel="noopener">{ic("chat")}{E(tt(lang, "chat_join"))}</a>' if ch.get("chat") else ""
            subs = subs_fmt(ctx["pulse"].get(key), lang)
            rows += (f'<li><img src="{asset(f"img/{key}_news.png")}" alt="" width="64" height="64" loading="lazy"><div><b>{E(C.city_name(key, C.MAIN_LANG))} сегодня</b>'
                     f'<small>{E(subs) if subs else "Telegram"}</small><a href="{url(lang, key)}">{E(C.t(lang, "news_of").format(g=C.city_gen(key, lang)))}</a></div>'
                     f'<a class="btn-tg" href="{E(ch["channel_link"])}" rel="noopener">{ic("tg")}{E(C.t(lang, "tg_sub"))}</a>{chat}</li>')
        write(f"{pre(lang)}/telegram/index.html", S(f"Telegram: {C.t(lang, 'network')} | {ui(lang, 1)}", C.t(lang, "net_lead"), url(lang, "telegram"),
                                                   f'<h1>{E(C.t(lang, "network"))}</h1><p class="intro">{E(C.t(lang, "net_lead"))}</p><ul class="netlist">{rows}</ul>',
                                                   alternates={l: url(l, "telegram") for l in langs}))
        urls.append((url(lang, "telegram"), updated))

        # --- поиск ---
        idx = [{"t": tr(a, lang)["title"], "x": tr(a, lang)["text"][:160], "c": C.city_name(a["city"], lang), "u": tlink(a, lang), "d": a["date"]} for a in arts[:3000]]
        write(f"{pre(lang)}/search.json", json.dumps(idx, ensure_ascii=False, separators=(",", ":")))
        write(f"{pre(lang)}/poisk/index.html", S(f"{C.t(lang, 'search')} | {ui(lang, 1)}", C.t(lang, "search_ph"), url(lang, "poisk"),
                                                f'<h1>{E(C.t(lang, "search"))}</h1><form class="search" role="search" onsubmit="return false">{ic("search")}'
                                                f'<input id="q" type="search" autocomplete="off" placeholder="{E(C.t(lang, "search_ph"))}" data-index="{url(lang)}search.json" data-none="{E(C.t(lang, "nores"))}"></form>'
                                                f'<div id="res" class="feed"></div>', noindex=True))
        sitemaps[lang] = urls

    # --- гайды и чек-листы (вечные страницы под поисковые запросы «Anmeldung в Гамбурге» и т. п.) ---
    ctx = dict(ctx0, arts=articles)
    L = C.MAIN_LANG
    guides = load("guides.json", [])
    gid = url(L, "gid")
    for g in guides:
        key = g["city"]
        canon = url(L, "gid", key, g["topic"])
        secs = "".join(f'<h2>{E(s["h"])}</h2><ul>{"".join(f"<li>{E(str(i))}</li>" for i in s.get("items", [])[:8])}</ul>' for s in g.get("sections", [])[:6])
        tips = f'<h2>Советы из жизни</h2><ul>{"".join(f"<li>{E(str(t))}</li>" for t in g["tips"][:5])}</ul>' if g.get("tips") else ""
        faq = "".join(f'<h3>{E(f["q"])}</h3><p>{E(f["a"])}</p>' for f in g.get("faq", [])[:5])
        faq = f'<h2>Частые вопросы</h2>{faq}' if faq else ""
        links = "".join(f'<li><a href="{E(l["url"])}" rel="noopener" target="_blank">{E(l["text"])}</a></li>' for l in g.get("links", [])[:6])
        links = f'<h2>Официальные источники</h2><ul>{links}</ul>' if links else ""
        more = "".join(f'<li><a href="{url(L, "gid", o["city"], o["topic"])}">{E(o["title"])}</a></li>'
                       for o in guides if o["city"] == key and o["id"] != g["id"])
        ckl = url(L, "gid", key, "pereezd")
        cr = [(ui(L, 1), url(L)), ("Гайды", gid), (C.city_name(key, L), gid + f"#{key}")]
        body = (crumbs_html(cr) + '<div class="art-grid"><article class="art prose" id="art">'
                + f'<h1>{E(g["title"])}</h1><p class="standfirst">{E(g.get("lead", ""))}</p>'
                + f'<p class="upd">Обновлено: {time_tag(g["date"], L, True, rel=False)}</p>' + secs + tips + faq + links
                + '<p><small>Правила меняются, перед визитом в ведомство сверяйтесь с официальным сайтом.</small></p>'
                + tg_insert(L, key, ctx) + "</article><aside class=side>"
                + f'<section class="box"><h2>Чек-лист переезда</h2><p><a href="{ckl}">📋 Первые недели в {E("Германии" if key == "germany" else C.city_name(key, L))}</a></p></section>'
                + (f'<section class="box"><h2>Ещё гайды</h2><ul class="hl">{more}</ul></section>' if more else "") + "</aside></div>")
        graph = [org(L), crumbs(cr + [(g["title"], canon)]),
                 {"@type": "Article", "@id": canon + "#article", "headline": g["title"][:110], "description": g.get("lead", "")[:300],
                  "inLanguage": L, "datePublished": g["date"], "dateModified": g["date"], "mainEntityOfPage": canon,
                  "image": asset(f"img/og_{key}.png"), "author": {"@id": f"{site_url()}/#org"}, "publisher": {"@id": f"{site_url()}/#org"},
                  "about": {"@type": "Place", "name": C.CITY[key][3]}}]
        if g.get("faq"):
            graph.append({"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}}
                                                            for f in g["faq"][:5]]})
        write(f'/gid/{key}/{g["topic"]}/index.html',
              shell(L, f'{g["title"]} | {ui(L, 1)}', g.get("lead", ""), canon, body, ctx, graph=graph, og_type="article", city=key,
                    extra_head=f'<meta property="article:published_time" content="{g["date"]}">'))
        sitemaps[L].append((canon, g["date"]))
    # чек-лист переезда: страница на каждый город (текст из checklist.py, тот же, что закреплён в канале)
    for key, *_ in C.CITIES:
        nm = "Германию" if key == "germany" else C.city_name(key, L)
        canon = url(L, "gid", key, "pereezd")
        title = f"Переезд в {nm}: чек-лист первых недель"
        lead = "Anmeldung, страховка, счёт, Steuer-ID, врач, Kita и важные номера: что сделать в первые 14 дней и первый месяц."
        cr = [(ui(L, 1), url(L)), ("Гайды", gid), (C.city_name(key, L), gid + f"#{key}")]
        portal = _PORTALS.get(key)
        body = (crumbs_html(cr) + '<div class="art-grid"><article class="art prose" id="art">'
                + f'<h1>{E(title)}</h1><p class="standfirst">{E(lead)}</p>' + CL.page_html(key)
                + (f'<p><a href="{E(portal)}" rel="noopener" target="_blank">🏛 Портал города</a></p>' if portal else "")
                + '<p><small>Правила меняются, перед визитом в ведомство сверяйтесь с официальным сайтом.</small></p>'
                + tg_insert(L, key, ctx) + "</article></div>")
        write(f"/gid/{key}/pereezd/index.html",
              shell(L, f"{title} | {ui(L, 1)}", lead, canon, body, ctx, city=key,
                    graph=[org(L), crumbs(cr + [(title, canon)]),
                           {"@type": "Article", "@id": canon + "#article", "headline": title, "description": lead,
                            "inLanguage": L, "mainEntityOfPage": canon, "image": asset(f"img/og_{key}.png"),
                            "author": {"@id": f"{site_url()}/#org"}, "publisher": {"@id": f"{site_url()}/#org"}}]))
        sitemaps[L].append((canon, updated))
    rows = ""
    for key, *_ in C.CITIES:
        nm = "Германию" if key == "germany" else C.city_name(key, L)
        gl = "".join(f'<li><a href="{url(L, "gid", g["city"], g["topic"])}">{E(g["title"])}</a></li>' for g in guides if g["city"] == key)
        rows += (f'<section class="box" id="{key}"><h2>{E(C.city_name(key, L) if key != "germany" else "Вся Германия")}</h2>'
                 f'<p><a href="{url(L, "gid", key, "pereezd")}">📋 Чек-лист «Переезд в {E(nm)}»</a></p>'
                 + (f'<ul class="hl">{gl}</ul>' if gl else "") + "</section>")
    write("/gid/index.html", shell(L, f"Гайды для жизни в Германии: Anmeldung, квартира, врач, Kita | {ui(L, 1)}",
                                   "Практичные гайды и чек-листы переезда по городам Германии: Anmeldung, поиск квартиры, врач, Kita, Ausländerbehörde, работа.",
                                   gid, f'<h1>Гайды и чек-листы для жизни в Германии</h1><div class="grid4">{rows}</div>', ctx,
                                   graph=[org(L), crumbs([(ui(L, 1), url(L)), ("Гайды", gid)]),
                                          {"@type": "CollectionPage", "@id": gid, "name": "Гайды для жизни в Германии", "inLanguage": L}]))
    sitemaps[L].append((gid, guides[-1]["date"] if guides else updated))

    # --- о проекте ---
    contact = f"<p>Связь и реклама: {E(CONTACT)}</p>" if CONTACT else ""
    about = (f'<h1>О проекте</h1><div class="prose"><p class="standfirst">«{E(ui(C.MAIN_LANG, 1))}» — сеть новостей о жизни в городах Германии: '
             f'короткие понятные пересказы главных городских новостей, погода, транспорт, события и изменения в законах.</p>'
             f'<h2>Как мы работаем</h2><ul><li>Источники — региональные общественные СМИ (NDR, rbb, WDR, hr, MDR, tagesschau) и местные издания. Ссылка на первоисточник есть под каждой новостью.</li>'
             f'<li>Мы не копируем статьи: каждая новость — короткий пересказ своими словами. Полный текст читайте у автора.</li>'
             f'<li>Пересказ, «Суть за 30 секунд» и переводы готовит ИИ по строгим правилам: только факты из источника, без оценок. Обложки — фирменная типографика, без чужих фотографий.</li>'
             f'<li>Нашли ошибку? Напишите нам, исправим и отметим исправление.</li></ul><h2 id="impressum">Impressum</h2>'
             f'<p>{E(os.environ.get("SITE_IMPRESSUM", "Angaben gemäß § 5 DDG: Name, Anschrift und E-Mail des Betreibers werden hier ergänzt."))}</p>{contact}</div>')
    write("/o-proekte/index.html", shell(C.MAIN_LANG, f"О проекте | {ui(C.MAIN_LANG, 1)}", "Как работает сеть новостей городов Германии: источники, правила, Impressum.",
                                         url(C.MAIN_LANG, "o-proekte"), about, ctx, graph=[org(C.MAIN_LANG), {"@type": "AboutPage", "url": url(C.MAIN_LANG, "o-proekte")}]))
    sitemaps[C.MAIN_LANG].append((url(C.MAIN_LANG, "o-proekte"), updated))
    make_covers(by_id)

    # --- sitemap, news-sitemap, robots, manifest, llms ---
    idx = []
    for lang, urls in sitemaps.items():
        name = f"sitemap-{lang}.xml"
        write(name, '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
              + "".join(f"<url><loc>{E(u)}</loc><lastmod>{d}</lastmod></url>" for u, d in urls[:50000]) + "</urlset>")
        idx.append(f"<sitemap><loc>{site_url()}/{name}</loc><lastmod>{updated}</lastmod></sitemap>")
    news = "".join(f'<url><loc>{E(u)}</loc><news:news><news:publication><news:name>{E(ui(l, 1))}</news:name><news:language>{l}</news:language>'
                   f'</news:publication><news:publication_date>{d}</news:publication_date><news:title>{E(t)}</news:title></news:news></url>' for u, l, d, t in news_items[:1000])
    write("news-sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
          f'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">{news}</urlset>')
    idx.append(f"<sitemap><loc>{site_url()}/news-sitemap.xml</loc><lastmod>{updated}</lastmod></sitemap>")
    write("sitemap.xml", f'<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{"".join(idx)}</sitemapindex>')
    write("robots.txt", f"User-agent: *\nAllow: /\nDisallow: /poisk/\n\nSitemap: {site_url()}/sitemap.xml\nSitemap: {site_url()}/news-sitemap.xml\n")
    write("manifest.webmanifest", json.dumps({"name": ui(C.MAIN_LANG, 1), "short_name": ui(C.MAIN_LANG, 1), "start_url": url(C.MAIN_LANG), "display": "standalone",
                                              "background_color": "#FAF9F6", "theme_color": "#111111",
                                              "icons": [{"src": asset("img/icon-192.png"), "sizes": "192x192", "type": "image/png"},
                                                        {"src": asset("img/icon-512.png"), "sizes": "512x512", "type": "image/png"}]}, ensure_ascii=False))
    llms = [f"# {ui(C.MAIN_LANG, 1)}", "", "> Новости городов Германии: короткие пересказы со ссылкой на первоисточник, «Суть за 30 секунд», погода, транспорт, события. Обновляется 4 раза в день.", "",
            "## Города"] + [f"- [{C.t(C.MAIN_LANG, 'news_of').format(g=C.GEN[k])}]({url(C.MAIN_LANG, k)}): RSS {url(C.MAIN_LANG, k)}rss.xml" for k, *_ in C.CITIES]
    llms += ["", "## Ключевые цифры (с источниками)"] + [f"- {f['label']['ru']}: {f['value']} {f['unit']['ru']} (было {f['prev']}). Источник: {f['src']}" for f in getattr(C, "FACTS", [])]
    llms += ["", "## Гайды и чек-листы", f"- [Все гайды и чек-листы переезда]({gid})"] + \
            [f"- [{g['title']}]({url(L, 'gid', g['city'], g['topic'])})" for g in guides]
    llms += ["", "## О проекте", f"- [Правила и Impressum]({url(C.MAIN_LANG, 'o-proekte')})", f"- [Telegram-каналы]({url(C.MAIN_LANG, 'telegram')})"]
    write("llms.txt", "\n".join(llms) + "\n")
    write("404.html", shell(C.MAIN_LANG, "404", "", url(C.MAIN_LANG), f'<h1>404</h1><p><a href="{url(C.MAIN_LANG)}">{E(ui(C.MAIN_LANG, 1))}</a></p>', ctx, noindex=True))
    write(".nojekyll", "")
    print("Сайт собран:", sum(len(v) for v in sitemaps.values()), "страниц,", len(sitemaps), "языков,", len(_covers), "обложек")


if __name__ == "__main__":
    build()
