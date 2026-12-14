# -*- coding: utf-8 -*-
"""Автопостинг сетки «… сегодня».
  python bot.py collect   — собрать свежие новости, пересказать через Gemini, перевести, сохранить в data/
  python bot.py post      — отправить неопубликованное в Telegram-каналы
  python bot.py selftest  — проверить ленты (без Gemini и Telegram)
Ключи берутся из переменных окружения: GEMINI_API_KEY и/или GEMINI_API_KEYS (несколько ключей по кругу), TELEGRAM_BOT_TOKEN, SITE_URL.
Только стандартная библиотека Python."""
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
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

import config as C

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")
UA = "Mozilla/5.0 (compatible; SegodnyaNewsBot/1.0)"
NOW = dt.datetime.now(dt.timezone.utc)
TODAY = NOW.strftime("%Y-%m-%d")


def log(*a):
    print(*a, flush=True)


def load(name, default):
    p = os.path.join(DATA, name)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return default


def save(name, obj):
    os.makedirs(DATA, exist_ok=True)
    p = os.path.join(DATA, name)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(p + ".tmp", p)


def http(url, data=None, timeout=30, headers=None):
    h = {"User-Agent": UA}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def channels():
    """{key: {"chat_id": "@hamburg_segodnya" или "-100…", "channel_link": "https://t.me/…", "chat": "https://t.me/+…"}}
    Файл data/cities.json пишет podklyuchit_bota.py из state.json."""
    info = load("cities.json", {})
    for key, *_ in C.CITIES:
        r = info.setdefault(key, {})
        r.setdefault("chat_id", f"@{key}_segodnya")
        r.setdefault("channel_link", f"https://t.me/{key}_segodnya")
    return info


# ---------------- Сбор ----------------
def strip_tags(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def parse_feed(raw):
    items = []
    root = ET.fromstring(raw)
    ns_atom = "{http://www.w3.org/2005/Atom}"
    for it in root.iter("item"):
        src = it.find("source")
        items.append({
            "title": strip_tags(it.findtext("title")),
            "link": (it.findtext("link") or "").strip(),
            "desc": strip_tags(it.findtext("description"))[:600],
            "date": it.findtext("pubDate") or "",
            "source": (src.text if src is not None else "") or "",
        })
    for it in root.iter(ns_atom + "entry"):
        link = it.find(ns_atom + "link")
        items.append({
            "title": strip_tags(it.findtext(ns_atom + "title")),
            "link": link.get("href") if link is not None else "",
            "desc": strip_tags(it.findtext(ns_atom + "summary") or it.findtext(ns_atom + "content"))[:600],
            "date": it.findtext(ns_atom + "updated") or "",
            "source": "",
        })
    return items


def item_age_hours(it):
    try:
        d = parsedate_to_datetime(it["date"])
    except Exception:
        try:
            d = dt.datetime.fromisoformat(it["date"].replace("Z", "+00:00"))
        except Exception:
            return 0
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return (NOW - d).total_seconds() / 3600


def norm_title(t):
    t = re.sub(r"\s[-–|]\s[^-–|]{2,40}$", "", t)  # « - Quelle» у Google News
    return re.sub(r"\W+", " ", t.lower()).strip()


def source_name(it):
    if it["source"]:
        return it["source"]
    host = urllib.parse.urlparse(it["link"]).netloc.replace("www.", "").replace("www1.", "")
    return host


_feed_cache = {}


def fetch_feed(url):
    if url not in _feed_cache:
        try:
            _feed_cache[url] = parse_feed(http(url, timeout=25))
        except Exception as e:
            log(f"  ! лента недоступна: {url[:90]} ({e})")
            _feed_cache[url] = []
    return _feed_cache[url]


def collect_candidates(seen):
    cands = {}
    for key, name, _, de_name, *_rest in C.CITIES:
        kw = C.CITY[key][6]
        got, titles = [], set()
        urls = list(C.FEEDS.get(key, []))
        if NOW.weekday() in (3, 4) and key != "germany":  # чт-пт: что делать на выходных
            urls.append(C.gnews(C.WEEKEND_QUERY.format(city=de_name)))
        for url in urls:
            for it in fetch_feed(url):
                if not it["title"] or not it["link"]:
                    continue
                if item_age_hours(it) > 36:
                    continue
                state_feed = "news.google.com" not in url and kw
                if state_feed and not any(k.lower() in (it["title"] + " " + it["desc"]).lower() for k in kw):
                    continue
                h = hashlib.sha1(norm_title(it["title"]).encode()).hexdigest()[:16]
                if h in seen or h in titles:
                    continue
                titles.add(h)
                got.append(dict(it, id=h, city=key, source=source_name(it)))
        got.sort(key=item_age_hours)
        cands[key] = got[:C.CANDIDATES_PER_CITY]
        log(f"  {name}: {len(got)} новых, беру {len(cands[key])}")
    for key, sec in getattr(C, "SECTIONS", {}).items():  # разделы «Мир» и «Финансы»
        got, titles = [], set()
        for url in sec["feeds"]:
            for it in fetch_feed(url):
                if not it["title"] or not it["link"] or item_age_hours(it) > 36:
                    continue
                h = hashlib.sha1(norm_title(it["title"]).encode()).hexdigest()[:16]
                if h in seen or h in titles:
                    continue
                titles.add(h)
                got.append(dict(it, id=h, city=key, source=source_name(it)))
        got.sort(key=item_age_hours)
        cands[key] = got[:C.CANDIDATES_PER_CITY]
        log(f"  раздел {key}: {len(got)} новых, беру {len(cands[key])}")
    return cands


# ---------------- Gemini ----------------
MODELS = [m.strip() for m in os.environ.get(
    "GEMINI_MODELS", "gemini-flash-latest,gemini-2.5-flash,gemini-flash-lite-latest,gemini-2.5-flash-lite,gemini-2.0-flash"
).split(",") if m.strip()]
_dead_models = set()


class Budget:
    def __init__(self):
        self.st = load("budget.json", {})
        if self.st.get("day") != TODAY:
            self.st = {"day": TODAY, "calls": 0}
        self.limit = int(os.environ.get("GEMINI_DAILY_LIMIT", "40")) * max(1, len(gemini_keys()))

    def ok(self):
        return self.st["calls"] < self.limit

    def spend(self):
        self.st["calls"] += 1
        save("budget.json", self.st)


BUDGET = None


_keys = None
_dead_keys = set()   # ключи, которые не работают (401/403)
_spent = set()       # (ключ, модель), у которых кончился дневной лимит
_turn = 0


def gemini_keys():
    """Все ключи Gemini: GEMINI_API_KEYS (через запятую или с новой строки) и GEMINI_API_KEY."""
    global _keys
    if _keys is None:
        raw = (os.environ.get("GEMINI_API_KEYS", "") + "\n" + os.environ.get("GEMINI_API_KEY", "")).replace("\ufeff", "")
        _keys = list(dict.fromkeys(k.strip() for k in re.split(r"[\s,;]+", raw) if k.strip()))
    return _keys


def live_key():
    """Первый рабочий ключ (для эмбеддингов)."""
    return next((k for k in gemini_keys() if k not in _dead_keys), None)


def gemini(prompt, max_tokens=16000):
    """Сначала Gemini (все ключи по кругу); если лимиты кончились, запасные бесплатные нейросети."""
    try:
        return _gemini(prompt, max_tokens)
    except RuntimeError as e:
        log("  ! Gemini недоступен, пробую запасные:", str(e)[:200])
        res = fallback_llm(prompt, max_tokens)
        if res is None:
            raise
        return res


# Запасные бесплатные нейросети (OpenAI-совместимый API). Ключи необязательны: какие заданы, те и работают.
FALLBACKS = [
    ("GROQ_API_KEY", "https://api.groq.com/openai/v1/chat/completions",
     os.environ.get("GROQ_MODELS", "llama-3.3-70b-versatile,openai/gpt-oss-120b,qwen/qwen3-32b")),
    ("MISTRAL_API_KEY", "https://api.mistral.ai/v1/chat/completions",
     os.environ.get("MISTRAL_MODELS", "mistral-small-latest,open-mistral-nemo")),
    ("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1/chat/completions",
     os.environ.get("OPENROUTER_MODELS", "deepseek/deepseek-chat-v3-0324:free,meta-llama/llama-3.3-70b-instruct:free")),
]
_fb_dead = set()


def _json_from(text):
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```\w*\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"[\[{].*[\]}]", text, re.S)
        return json.loads(m.group(0)) if m else None


def fallback_llm(prompt, max_tokens=8000):
    for env, url, models in FALLBACKS:
        key = os.environ.get(env, "").replace("\ufeff", "").strip()
        if not key:
            continue
        for model in [m.strip() for m in models.split(",") if m.strip()]:
            if (env, model) in _fb_dead:
                continue
            body = json.dumps({"model": model, "temperature": 0.4, "max_tokens": min(max_tokens, 8000),
                               "response_format": {"type": "json_object"},
                               "messages": [{"role": "system", "content": "Отвечай только валидным JSON, без пояснений."},
                                            {"role": "user", "content": prompt}]}).encode()
            try:
                raw = http(url, data=body, timeout=180, headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
                text = json.loads(raw)["choices"][0]["message"]["content"]
                res = _json_from(text)
                if res is not None:
                    log(f"  запасная нейросеть: {env.split('_')[0].lower()} / {model}")
                    time.sleep(3)
                    return res
            except urllib.error.HTTPError as e:
                msg = e.read().decode(errors="ignore")[:200]
                log(f"  ! {model}: HTTP {e.code} {msg}")
                if e.code in (400, 401, 403, 404, 429):
                    _fb_dead.add((env, model))
            except Exception as e:
                log(f"  ! {model}: {e}")
    return None


def _gemini(prompt, max_tokens=16000):
    global _turn
    keys = gemini_keys()
    if not keys:
        raise RuntimeError("нет GEMINI_API_KEY")
    body = json.dumps({
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": max_tokens,
                             "responseMimeType": "application/json"},
    }).encode()
    last = None
    _turn += 1
    for model in MODELS:
        if model in _dead_models:
            continue
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        # ключи по кругу: каждый запрос начинает со следующего, при лимите переходим к другому ключу
        for i in range(len(keys)):
            key = keys[(_turn + i) % len(keys)]
            if key in _dead_keys or (key, model) in _spent:
                continue
            if not BUDGET.ok():
                raise RuntimeError("дневной лимит запросов к Gemini исчерпан")
            n = (_turn + i) % len(keys) + 1
            for attempt in range(2):
                try:
                    BUDGET.spend()
                    raw = http(url, data=body, timeout=180, headers={"Content-Type": "application/json", "x-goog-api-key": key})
                    res = json.loads(raw)
                    text = "".join(p.get("text", "") for p in res["candidates"][0]["content"]["parts"])
                    time.sleep(6 / len(keys))  # бережём лимит «запросов в минуту»
                    return json.loads(text)
                except urllib.error.HTTPError as e:
                    msg = e.read().decode(errors="ignore")[:300]
                    last = f"{model} (ключ {n}): HTTP {e.code} {msg}"
                    log("  ! Gemini", last)
                    if e.code in (401, 403):
                        _dead_keys.add(key)
                        break
                    if e.code in (404, 400) and "API_KEY" not in msg and "API key" not in msg:
                        _dead_models.add(model)
                        break
                    if e.code == 400:
                        _dead_keys.add(key)
                        break
                    if e.code == 429:
                        if "PerDay" in msg or "per day" in msg.lower() or attempt == 1:
                            _spent.add((key, model))
                            break
                        time.sleep(40 if len(keys) == 1 else 5)
                        if len(keys) > 1:
                            break
                        continue
                    time.sleep(10)
                except (KeyError, IndexError, json.JSONDecodeError) as e:
                    last = f"{model}: плохой ответ {e}"
                    log("  !", last)
                    time.sleep(5)
                except Exception as e:
                    last = f"{model}: {e}"
                    log("  !", last)
                    time.sleep(10)
    raise RuntimeError(f"Gemini не ответил: {last}")


REWRITE_PROMPT = """Ты редактор новостной сети «<Город> сегодня» для жителей Германии, которые читают по-русски.
Ниже свежие немецкие новости, сгруппированные по городам. Для КАЖДОГО города выбери не больше указанного числа
самых полезных и интересных для жителей новостей (город, транспорт, погода, цены, законы, документы, работа, жильё,
события, безопасность). Пропускай рекламу, повторы одной темы, мелкие криминальные заметки, спорт без большого значения,
и новости, которые на самом деле не о данном городе.

Для каждой выбранной новости напиши своими словами (не перевод дословно, не копировать фразы источника):
- "title": короткий понятный заголовок на русском, до 90 символов, без кликбейта;
- "text": 3–5 предложений пересказа на русском: что случилось, где, когда, для кого важно. Только факты из исходного текста, ничего не выдумывай;
- "why": одно короткое предложение «что это значит для жителей» (если нечего сказать, пустая строка);
- "tags": 1–3 тега на русском одним словом (например: транспорт, жильё, погода, документы, работа, события);
- "cat": одна рубрика из списка: {cats};
- "rank": важность для жителей от 1 до 5 (5 = касается почти всех: забастовка транспорта, новый закон, шторм);
- "bullets": ровно 3 коротких пункта «Суть за 30 секунд» (до 90 символов каждый): что произошло, кого касается, что делать;
- "district": если новость про конкретный район города, ключ района из списка ниже, иначе пустая строка.
Первое предложение "text" должно сразу прямо отвечать на вопрос «что случилось» (его покажут в поиске Google).
Пиши нейтрально, без политических оценок, без упоминания России. Немецкие названия ведомств и улиц оставляй как есть.
Пиши как живой редактор, а не нейросеть: конкретные цифры, даты, адреса вместо общих слов; без штампов
(«важно отметить», «стоит подчеркнуть», «ключевой», «уникальный», «не просто…, а…»), без длинных тире как связки,
без восклицаний и рекламного тона, без выводов-афоризмов в конце. Разная длина предложений, прямой порядок слов.

Ответ строго JSON: {{"items":[{{"id":"…","title":"…","text":"…","why":"…","tags":["…"],"cat":"…","rank":3,"bullets":["…","…","…"],"district":""}}]}}

Районы (ключ=название): {districts}

{blocks}"""

TRANSLATE_PROMPT = """Переведи новости на языки: {langs}. Переводи естественно, как редактор-носитель языка,
сохраняй смысл, имена и немецкие названия. Ничего не добавляй. Без штампов машинного перевода и канцелярита.
Ответ строго JSON: {{"items":[{{"id":"…","tr":{{"<код языка>":{{"title":"…","text":"…","why":"…","bullets":["…"]}}}}}}]}}
Коды языков: {codes}.

{blocks}"""

LANG_NAMES = {"ru": "русский", "uk": "украинский", "de": "немецкий", "en": "английский", "tr": "турецкий", "ar": "арабский",
              "pl": "польский", "ro": "румынский", "fa": "персидский (фарси)", "es": "испанский", "it": "итальянский",
              "vi": "вьетнамский", "el": "греческий", "hr": "хорватский", "sr": "сербский (латиница)", "bg": "болгарский",
              "fr": "французский", "ku": "курдский (курманджи, латиница)"}


def translit(s):
    t = {"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z", "и": "i", "й": "y",
         "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f",
         "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
         "ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}
    s = "".join(t.get(ch, ch) for ch in s.lower())
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:70].rstrip("-") or "news"


def rewrite(cands, articles):
    keys = [k for k in cands if cands[k]]
    new = []
    for i in range(0, len(keys), C.CITIES_PER_GEMINI_CALL):
        chunk = keys[i:i + C.CITIES_PER_GEMINI_CALL]
        blocks, by_id = [], {}
        for k in chunk:
            n = C.PER_RUN.get(k, C.PER_RUN_DEFAULT)
            blocks.append(f"### Город: {C.CITY[k][1]} (выбери не больше {n})" if k in C.CITY else f"### Раздел: {C.SECTIONS[k]['label']} (выбери не больше {n}, district пустой)")
            for it in cands[k]:
                by_id[it["id"]] = it
                blocks.append(f"- id={it['id']} | {it['title']} | {it['desc'][:400]} | источник: {it['source']}")
        try:
            dist = "; ".join(f"{C.CITY[k][1]}: " + ", ".join(f"{dk}={dn}" for dk, dn in C.DISTRICTS[k].items()) for k in chunk if k in C.DISTRICTS) or "нет"
            res = gemini(REWRITE_PROMPT.format(blocks="\n".join(blocks), cats=", ".join(c for c in C.CATS if c not in getattr(C, "SECTIONS", {})), districts=dist))
        except Exception as e:
            log("  ! пересказ не удался:", e)
            return new, False
        per_city = {}
        for r in res.get("items", []):
            it = by_id.get(str(r.get("id")))
            if not it or not r.get("title") or not r.get("text"):
                continue
            k = it["city"]
            if per_city.get(k, 0) >= C.PER_RUN.get(k, C.PER_RUN_DEFAULT):
                continue
            per_city[k] = per_city.get(k, 0) + 1
            art = {
                "id": it["id"], "city": k, "date": NOW.isoformat(timespec="minutes"),
                "slug": f"{NOW:%Y-%m-%d}-{translit(r['title'])}-{it['id'][:4]}",
                "source": it["source"], "source_url": it["link"],
                "tags": [str(t).strip("# ").lower() for t in (r.get("tags") or [])][:3],
                "cat": r.get("cat") if r.get("cat") in C.CATS else "gorod",
                "rank": max(1, min(5, int(r.get("rank") or 3))) if str(r.get("rank") or "3").isdigit() else 3,
                "district": r.get("district") if r.get("district") in C.DISTRICTS.get(k, {}) else "",
                "src_title": it["title"],
                "tr": {C.MAIN_LANG: {"title": r["title"].strip(), "text": r["text"].strip(), "why": (r.get("why") or "").strip(),
                                     "bullets": [str(b).strip() for b in (r.get("bullets") or [])][:3]}},
                "posted": False,
            }
            if not fact_check(art, f"{it['title']} {it['desc']} {it['source']}"):
                log("  ✂ факт-чек: неподтверждённые числа в главном, новость пропущена:", r["title"][:80])
                per_city[k] -= 1
                continue
            if k in getattr(C, "SECTIONS", {}):  # раздел: только на сайте, в канал не отправляем
                art.update(city="germany", cat=k, section=k, district="", posted=True)
            articles.insert(0, art)
            new.append(art)
        log(f"  пересказано: {sum(per_city.values())} ({', '.join(chunk)})")
    return new, True


# ---------------- Факт-чек: каждое число в пересказе должно быть в источнике ----------------
_DE_NUM = {"eins": 1, "ein": 1, "eine": 1, "einen": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7,
           "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12, "hälfte": 50, "halb": 50, "dutzend": 12,
           "hundert": 100, "tausend": 1000}
_WORD_NUM = {"million": "000000", "millionen": "000000", "mio": "000000", "milliarde": "000000000", "milliarden": "000000000",
             "mrd": "000000000", "миллион": "000000", "миллиона": "000000", "миллионов": "000000", "млн": "000000",
             "миллиард": "000000000", "миллиарда": "000000000", "миллиардов": "000000000", "млрд": "000000000",
             "тыс": "000", "тысяч": "000", "тысячи": "000", "тысяча": "000", "tausend": "000"}


def _numbers(text):
    """Числа из текста в каноническом виде: «1.500» = «1 500» = «1500», «12,5» = «12.5», «3 млн» = «3000000»."""
    out = set()
    t = text.replace("\u00a0", " ").replace("\u202f", " ")
    for m in re.finditer(r"(?<![\w.,])(\d{1,3}(?:[ .]\d{3})+|\d+)(?:[.,](\d+))?(?:\s*([A-Za-zА-Яа-яäöüÄÖÜ]+))?", t):
        whole, frac, word = m.group(1), m.group(2), (m.group(3) or "").lower().rstrip(".")
        whole = re.sub(r"[ .]", "", whole)
        num = whole + ("." + frac.rstrip("0") if frac and frac.strip("0") else "")
        out.add(num.rstrip("."))
        if word in _WORD_NUM and not frac:
            out.add(whole + _WORD_NUM[word])
        if word in _WORD_NUM and frac:  # 1,5 Millionen → 1500000
            z = len(_WORD_NUM[word]) - len(frac)
            if z >= 0:
                out.add((whole + frac + "0" * z).lstrip("0") or "0")
    return out


def _source_numbers(src):
    nums = _numbers(src)
    low = src.lower()
    for w, n in _DE_NUM.items():
        if re.search(rf"\b{w}\b", low):
            nums.add(str(n))
    for y in range(NOW.year - 1, NOW.year + 3):  # годы рядом с текущим допустимы («в 2027 году»)
        nums.add(str(y))
    if re.search(r"\b(heute|gestern|morgen)\b", low):  # «сегодня, 14 декабря»: число = дата публикации
        for d in (-1, 0, 1):
            nums.add(str((NOW + dt.timedelta(days=d)).day))
    return nums


def unconfirmed(text, src_nums):
    return [n for n in _numbers(text) if n not in src_nums and not (n.isdigit() and int(n) <= 3)]


def _fc_count(kind, n):
    st = load("factcheck.json", {})
    day = st.setdefault(TODAY, {"removed": 0, "dropped": 0})
    day[kind] = day.get(kind, 0) + n
    save("factcheck.json", {k: v for k, v in st.items() if k >= (NOW - dt.timedelta(days=14)).strftime("%Y-%m-%d")})


def fact_check(art, src):
    """Убирает из пересказа предложения и пункты с числами, которых нет в источнике (выдуманные суммы, даты, адреса).
    Возвращает False, если неподтверждённое число в заголовке: такую новость не публикуем."""
    src_nums = _source_numbers(src)
    m = art["tr"][C.MAIN_LANG]
    if unconfirmed(m["title"], src_nums):
        _fc_count("dropped", 1)
        return False
    removed = []
    parts = re.split(r"(?<=[.!?…])\s+", m["text"])
    keep = [p for p in parts if not unconfirmed(p, src_nums)]
    removed += [p for p in parts if p not in keep]
    if keep and len(" ".join(keep)) >= 60:
        m["text"] = " ".join(keep)
    elif removed:
        _fc_count("dropped", 1)
        return False
    if m.get("why") and unconfirmed(m["why"], src_nums):
        removed.append(m["why"])
        m["why"] = ""
    bl = [b for b in m.get("bullets", []) if not unconfirmed(b, src_nums)]
    removed += [b for b in m.get("bullets", []) if b not in bl]
    m["bullets"] = bl
    if removed:
        art["fc_removed"] = len(removed)
        _fc_count("removed", len(removed))
        log(f"  ✂ факт-чек: убрано {len(removed)} фраз с неподтверждёнными числами ({art['city']})")
    return True


def translate(articles, max_calls):
    langs = [l for l in C.LANGS if l != C.MAIN_LANG]
    calls = 0
    fresh = (NOW - dt.timedelta(hours=48)).isoformat()
    recent = [a for a in articles[:400] if a["date"] >= fresh]  # переводим только свежее
    group = int(os.environ.get("LANGS_PER_CALL", "3"))
    batch = int(os.environ.get("ARTICLES_PER_CALL", "12"))
    for gi in range(0, len(langs), group):
        lg = langs[gi:gi + group]
        todo = [a for a in recent if any(l not in a["tr"] for l in lg)]
        while todo:
            if calls >= max_calls or not BUDGET.ok():
                return
            part, todo = todo[:batch], todo[batch:]
            blocks = []
            for a in part:
                m = a["tr"][C.MAIN_LANG]
                blocks.append(json.dumps({"id": a["id"], "title": m["title"], "text": m["text"], "why": m["why"], "bullets": m.get("bullets", [])}, ensure_ascii=False))
            try:
                res = gemini(TRANSLATE_PROMPT.format(langs=", ".join(LANG_NAMES.get(l, l) for l in lg),
                                                     codes=", ".join(lg), blocks="\n".join(blocks)), max_tokens=30000)
            except Exception as e:
                log("  ! перевод не удался:", e)
                return
            calls += 1
            by = {a["id"]: a for a in part}
            for r in res.get("items", []):
                a = by.get(str(r.get("id")))
                if not a:
                    continue
                for l, v in (r.get("tr") or {}).items():
                    if l in lg and isinstance(v, dict) and v.get("title") and v.get("text"):
                        a["tr"][l] = {"title": v["title"].strip(), "text": v["text"].strip(), "why": (v.get("why") or "").strip(),
                                     "bullets": [str(b).strip() for b in (v.get("bullets") or [])][:3]}
            log(f"  перевод {','.join(lg)}: {len(part)} новостей")


# ---------------- Погода и подборки (без ИИ) ----------------
WMO = {0: "☀️ ясно", 1: "🌤 в основном ясно", 2: "⛅️ переменная облачность", 3: "☁️ пасмурно", 45: "🌫 туман", 48: "🌫 туман",
       51: "🌦 морось", 53: "🌦 морось", 55: "🌦 морось", 61: "🌧 небольшой дождь", 63: "🌧 дождь", 65: "🌧 сильный дождь",
       66: "🌧 ледяной дождь", 67: "🌧 ледяной дождь", 71: "🌨 небольшой снег", 73: "🌨 снег", 75: "❄️ сильный снег", 77: "🌨 снежная крупа",
       80: "🌦 ливни", 81: "🌧 ливни", 82: "⛈ сильные ливни", 85: "🌨 снегопад", 86: "❄️ снегопад", 95: "⛈ гроза", 96: "⛈ гроза с градом", 99: "⛈ гроза с градом"}


def weather_text(key):
    _, name, loc, _, lat, lon, _ = C.CITY[key]
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&timezone=Europe%2FBerlin&forecast_days=1"
           "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max,sunrise,sunset")
    d = json.loads(http(url))["daily"]
    tmin, tmax = round(d["temperature_2m_min"][0]), round(d["temperature_2m_max"][0])
    fmt = lambda t: f"+{t}" if t > 0 else str(t)
    rain = d["precipitation_probability_max"][0] or 0
    wind = round(d["wind_speed_10m_max"][0] or 0)
    tip = "☂️ Возьмите зонт." if rain >= 50 else ("🧣 Одевайтесь теплее." if tmax <= 3 else ("🧴 Хороший день для прогулки." if tmax >= 20 and rain < 30 else ""))
    if wind >= 50:
        tip = "💨 Сильный ветер, будьте осторожны."
    return (f"<b>Погода в {loc} сегодня</b>\n\n{WMO.get(d['weather_code'][0], '')}\n🌡 {fmt(tmin)}…{fmt(tmax)}°C\n"
            f"💧 Осадки: {rain}%\n💨 Ветер до {wind} км/ч\n🌅 {d['sunrise'][0][-5:]}  🌇 {d['sunset'][0][-5:]}\n\n{tip}").strip()


def weather_snapshot():
    """Погода для сайта: сейчас + 3 дня по каждому городу (Open-Meteo, бесплатно, без ключа)."""
    out = {}
    for key, _, _, _, lat, lon, _ in C.CITIES:
        try:
            d = json.loads(http(f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&timezone=Europe%2FBerlin"
                                "&current=temperature_2m,weather_code,wind_speed_10m&forecast_days=4"
                                "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"))
            out[key] = {"t": round(d["current"]["temperature_2m"]), "code": d["current"]["weather_code"],
                        "wind": round(d["current"]["wind_speed_10m"]),
                        "days": [{"d": d["daily"]["time"][i], "code": d["daily"]["weather_code"][i],
                                  "max": round(d["daily"]["temperature_2m_max"][i]), "min": round(d["daily"]["temperature_2m_min"][i]),
                                  "rain": d["daily"]["precipitation_probability_max"][i] or 0} for i in range(4)]}
        except Exception as e:
            log("  ! погода для сайта", key, e)
    if out:
        out["_at"] = NOW.isoformat(timespec="minutes")
        save("weather.json", out)


def queue_extras(queue, info):
    """Утренняя погода и раз в неделю перекрёстные ссылки на сеть."""
    berlin_hour = (NOW + dt.timedelta(hours=1)).hour
    st = load("extras.json", {})
    if berlin_hour < 11 and st.get("weather") != TODAY:
        for key, *_ in C.CITIES[1:]:  # у общего канала погоды нет
            try:
                queue.append({"city": key, "text": weather_text(key)})
            except Exception as e:
                log("  ! погода", key, e)
        st["weather"] = TODAY
    week = NOW.strftime("%G-%V")
    if NOW.weekday() == 6 and st.get("network") != week and berlin_hour >= 11:
        lines = []
        for key, name, *_ in C.CITIES:
            lnk = info[key].get("channel_link")
            if lnk:
                lines.append(f"• <a href=\"{html.escape(lnk)}\">{name} сегодня</a>")
        net = "🗺 <b>Новости всех городов Германии</b>\n\nПодпишитесь на свой город и поделитесь с друзьями:\n\n" + "\n".join(lines)
        for key, *_ in C.CITIES:
            queue.append({"city": key, "text": net})
        st["network"] = week
    save("extras.json", st)


def site_url():
    return os.environ.get("SITE_URL", "").rstrip("/")


def article_url(a, lang=None):
    lang = lang or C.MAIN_LANG
    pre = "" if lang == C.MAIN_LANG else f"/{lang}"
    return f"{site_url()}{pre}/{a['city']}/{a['slug']}/"


def utm(a):
    return f"?utm_source=telegram&utm_medium=social&utm_campaign={a['city']}"


CAT_EMOJI = {"mir": "🌍", "finansy": "📈", "gorod": "🏙", "transport": "🚆", "zhilye": "🏠", "rabota": "💼",
             "dokumenty": "📄", "dengi": "💶", "sobytiya": "🎭", "bezopasnost": "🚨", "zdorovye": "🩺",
             "obshchestvo": "👥", "sport": "⚽"}


def _visible(h):
    return len(html.unescape(re.sub(r"<[^>]+>", "", h)))


def format_post(a, info, limit=1024):
    """Подпись к карточке-картинке. Чистая вёрстка: рубрика, заголовок, 2–3 предложения, что это значит, источник.
    Ссылки на сайт и чат вынесены в кнопки под постом."""
    m = a["tr"][C.MAIN_LANG]
    e = html.escape
    cat = a.get("cat", "gorod")
    city = C.CITY[a["city"]][1]
    head = ""  # город и рубрика уже на картинке
    title = f"{CAT_EMOJI.get(cat, '📰')} <b>{e(m['title'])}</b>"
    why = f"💡 <i>{e(m['why'])}</i>" if m.get("why") else ""
    src = f"Источник: <a href=\"{e(a['source_url'])}\">{e(a['source'])}</a>"
    tags = [city.replace(" ", "_").replace("-", "_")] + [re.sub(r"\W+", "_", t).strip("_") for t in a.get("tags", [])[:1] if t]
    foot = src  # без хэштегов: чище читается
    try:
        import photos
        ph = photos.pick(a)
        if ph:  # автор и лицензия фото (условие свободных лицензий)
            foot += f' · Фото: <a href="{e(ph["page"])}">{e(ph["author"][:40])}</a>, {e(ph["license"])}'
    except Exception:
        pass
    sents = re.split(r"(?<=[.!?…])\s+", m["text"].strip())[:3]  # коротко: не больше 3 предложений
    while True:
        body = e(" ".join(sents))
        text = "\n\n".join(x for x in [head, title, body, why, foot] if x)
        if _visible(text) <= limit or len(sents) <= 1:
            break
        sents = sents[:-1]
    if _visible(text) > limit:  # совсем длинное: без «что это значит»
        text = "\n\n".join(x for x in [head, title, body, foot] if x)
    return text


def post_buttons(a, info):
    row = []
    if site_url():
        row.append({"text": "Читать на сайте", "url": article_url(a) + utm(a)})
    chat = info.get(a["city"], {}).get("chat")
    if chat:
        row.append({"text": "💬 Обсудить", "url": chat})
    return {"inline_keyboard": [row]} if row else None


def make_card(a):
    """Картинка-карточка новости (та же, что og:image на сайте). None, если Pillow недоступен."""
    try:
        import brand
        m = a["tr"][C.MAIN_LANG]
        d = dt.datetime.fromisoformat(a["date"]).astimezone(dt.timezone(dt.timedelta(hours=1)))
        months = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
        import photos
        ph = photos.pick(a)
        path = os.path.join(ROOT, "data", f".card-{a['id']}.jpg")
        brand.cover(m["title"], C.cat_name(a.get("cat", "gorod"), C.MAIN_LANG), C.CITY[a["city"]][1], path,
                    a.get("cat", "gorod"), f"{d.day} {months[d.month - 1]}",
                    ph and ph["path"], ph and photos.credit(ph))
        return path
    except Exception as ex:
        log("  ! карточка не сделана:", ex)
        return None


# ---------------- Telegram ----------------
def tg(method, payload):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("нет TELEGRAM_BOT_TOKEN")
    data = json.dumps(payload).encode()
    for attempt in range(3):
        try:
            return json.loads(http(f"https://api.telegram.org/bot{token}/{method}", data=data,
                                   headers={"Content-Type": "application/json"}))
        except urllib.error.HTTPError as e:
            body = json.loads(e.read() or b"{}")
            wait = body.get("parameters", {}).get("retry_after")
            if wait:
                time.sleep(wait + 1)
                continue
            raise RuntimeError(f"{e.code} {body.get('description')}")
    raise RuntimeError("Telegram: слишком много повторов")


def send_photo(chat, path, caption, markup=None):
    """sendPhoto с загрузкой файла (multipart, только stdlib)."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("нет TELEGRAM_BOT_TOKEN")
    bnd = "----seg" + hashlib.md5(caption.encode()).hexdigest()
    fields = {"chat_id": str(chat), "caption": caption, "parse_mode": "HTML"}
    if markup:
        fields["reply_markup"] = json.dumps(markup, ensure_ascii=False)
    parts = []
    for k, v in fields.items():
        parts.append(f'--{bnd}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n'.encode() + v.encode() + b"\r\n")
    with open(path, "rb") as f:
        img = f.read()
    parts.append(f'--{bnd}\r\nContent-Disposition: form-data; name="photo"; filename="card.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'.encode() + img + b"\r\n")
    data = b"".join(parts) + f"--{bnd}--\r\n".encode()
    for attempt in range(3):
        try:
            r = http(f"https://api.telegram.org/bot{token}/sendPhoto", data=data, timeout=60,
                     headers={"Content-Type": f"multipart/form-data; boundary={bnd}"})
            time.sleep(3)
            try:
                return json.loads(r).get("result", {}).get("message_id")
            except Exception:
                return None
        except urllib.error.HTTPError as ex:
            body = json.loads(ex.read() or b"{}")
            wait = body.get("parameters", {}).get("retry_after")
            if wait:
                time.sleep(wait + 1)
                continue
            raise RuntimeError(f"{ex.code} {body.get('description')}")
    raise RuntimeError("Telegram: слишком много повторов")


def send(chat, text, preview_url=None, markup=None):
    p = {"chat_id": chat, "text": text, "parse_mode": "HTML"}
    if preview_url:
        p["link_preview_options"] = {"url": preview_url, "prefer_large_media": True}
    else:
        p["link_preview_options"] = {"is_disabled": True}
    if markup:
        p["reply_markup"] = markup
    r = tg("sendMessage", p)
    time.sleep(3)
    return (r.get("result") or {}).get("message_id")


# ---------------- Дедупликация по смыслу (эмбеддинги Gemini, 1 запрос за запуск) ----------------
def embed(texts):
    key = live_key()
    model = os.environ.get("GEMINI_EMBED_MODEL", "gemini-embedding-001")
    body = json.dumps({"requests": [{"model": f"models/{model}", "content": {"parts": [{"text": t[:500]}]},
                                     "outputDimensionality": 256} for t in texts]}).encode()
    BUDGET.spend()
    res = json.loads(http(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents", data=body,
                          timeout=60, headers={"Content-Type": "application/json", "x-goog-api-key": key}))
    return [e["values"] for e in res["embeddings"]]


def semantic_dedupe(cands, articles):
    """Убирает кандидатов, которые по смыслу повторяют друг друга или уже вышедшие за 3 дня новости того же города."""
    flat = [it for lst in cands.values() for it in lst]
    if not flat or not live_key() or not BUDGET.ok():
        return cands
    since = (NOW - dt.timedelta(days=3)).isoformat()
    recent = [a for a in articles if a["date"] >= since][:150]
    texts = [it["title"] + ". " + it["desc"][:200] for it in flat] + [a.get("src_title") or a["tr"][C.MAIN_LANG]["title"] for a in recent]
    try:
        vecs = []
        for i in range(0, len(texts), 100):
            vecs += embed(texts[i:i + 100])
    except Exception as e:
        log("  ! эмбеддинги недоступны, дедупликация только по заголовкам:", e)
        return cands
    import math
    norm = [(v, math.sqrt(sum(x * x for x in v)) or 1) for v in vecs]
    cos = lambda a, b: sum(x * y for x, y in zip(a[0], b[0])) / (a[1] * b[1])
    keep_idx, dropped = [], 0
    thr = float(os.environ.get("DEDUPE_THRESHOLD", "0.86"))
    for i, it in enumerate(flat):
        old = [len(flat) + j for j, a in enumerate(recent) if a["city"] == it["city"]]
        if any(cos(norm[i], norm[j]) > thr for j in keep_idx + old if j >= len(flat) or flat[j]["city"] == it["city"]):
            dropped += 1
            continue
        keep_idx.append(i)
    keep = {flat[i]["id"] for i in keep_idx}
    log(f"  дедупликация по смыслу: убрано {dropped}")
    return {k: [it for it in lst if it["id"] in keep] for k, lst in cands.items()}


# ---------------- Live-данные для сайта (бесплатные API без ключей) ----------------
def markets_snapshot():
    out = {"_at": NOW.isoformat(timespec="minutes")}
    try:  # курсы ЕЦБ
        d = json.loads(http("https://api.frankfurter.dev/v1/latest?base=EUR&symbols=USD,GBP,CHF,PLN,TRY"))
        out["fx"] = d["rates"]
        out["fx_date"] = d["date"]
    except Exception as e:
        log("  ! курсы", e)
    try:  # DAX 40 (stooq, задержка ~15 мин)
        row = http("https://stooq.com/q/l/?s=^dax&f=sd2t2ohlc&h&e=csv").decode().splitlines()[1].split(",")
        o, c = float(row[3]), float(row[6])
        out["dax"] = {"v": round(c), "chg": round((c - o) / o * 100, 2)}
    except Exception as e:
        log("  ! DAX", e)
    try:  # биржевая цена электричества (aWATTar), ct/kWh без налогов
        d = json.loads(http("https://api.awattar.de/v1/marketdata"))["data"]
        out["power"] = round(sum(x["marketprice"] for x in d) / len(d) / 10, 1)
    except Exception as e:
        log("  ! электричество", e)
    key = os.environ.get("TANKERKOENIG_KEY")
    if key:  # средние цены на бензин по городам (бесплатный ключ creativecommons.tankerkoenig.de)
        fuel = {}
        for k, _, _, _, lat, lon, _ in C.CITIES[1:]:
            try:
                st = json.loads(http(f"https://creativecommons.tankerkoenig.de/json/list.php?lat={lat}&lng={lon}&rad=5&sort=dist&type=all&apikey={key}"))["stations"]
                e5 = [x["e5"] for x in st if x.get("isOpen") and x.get("e5")]
                ds = [x["diesel"] for x in st if x.get("isOpen") and x.get("diesel")]
                if e5:
                    fuel[k] = {"e5": round(sum(e5) / len(e5), 3), "diesel": round(sum(ds) / len(ds), 3) if ds else None}
            except Exception:
                pass
        if fuel:
            out["fuel"] = fuel
    save("markets.json", out)


def pulse_snapshot(info):
    """Число подписчиков каналов (для блока «Пульс Telegram»)."""
    if not os.environ.get("TELEGRAM_BOT_TOKEN"):
        return
    out = load("pulse.json", {})
    for key, *_ in C.CITIES:
        try:
            out[key] = tg("getChatMemberCount", {"chat_id": info[key]["chat_id"]}).get("result")
        except Exception:
            pass
        time.sleep(0.3)
    save("pulse.json", out)


POLL_PROMPT = """Ты редактор. По этим главным новостям недели придумай один опрос для читателей в Telegram:
нейтральный, без политики и оценок, о повседневной жизни в Германии (транспорт, цены, жильё, работа, праздники).
Ответ строго JSON: {{"question":"… (до 200 символов)","options":["…","…","…"]}} (2–4 варианта, до 60 символов).

{news}"""


def maybe_make_poll(articles):
    """Раз в неделю (понедельник) готовит опрос; его отправляет cmd_post, сайт показывает с кнопкой в Telegram."""
    poll = load("poll.json", {})
    week = NOW.strftime("%G-%V")
    if NOW.weekday() != 0 or poll.get("week") == week or not BUDGET.ok():
        return
    top = sorted(articles[:150], key=lambda a: a.get("rank", 3), reverse=True)[:12]
    try:
        res = gemini(POLL_PROMPT.format(news="\n".join("- " + a["tr"][C.MAIN_LANG]["title"] for a in top)), max_tokens=1000)
        opts = [str(o)[:100] for o in res.get("options", [])][:4]
        if res.get("question") and len(opts) >= 2:
            save("poll.json", {"week": week, "question": res["question"][:300], "options": opts, "sent": False})
    except Exception as e:
        log("  ! опрос", e)


def send_poll(info):
    poll = load("poll.json", {})
    if not poll or poll.get("sent"):
        return
    ch = info["germany"]
    try:
        r = tg("sendPoll", {"chat_id": ch["chat_id"], "question": poll["question"], "options": [{"text": o} for o in poll["options"]],
                            "is_anonymous": True})
        mid = r["result"]["message_id"]
        user = ch["chat_id"][1:] if ch["chat_id"].startswith("@") else None
        poll["url"] = f"https://t.me/{user}/{mid}" if user else ch.get("channel_link", "")
        poll["sent"] = True
        save("poll.json", poll)
    except Exception as e:
        log("  ! опрос не отправлен", e)


# ---------------- Команды ----------------
def cmd_collect():
    global BUDGET
    BUDGET = Budget()
    seen = load("seen.json", [])
    seen_set = set(seen)
    articles = load("articles.json", [])
    log("Сбор новостей…")
    cands = collect_candidates(seen_set)
    all_ids = [it["id"] for lst in cands.values() for it in lst]
    cands = semantic_dedupe(cands, articles)
    new, ok = rewrite(cands, articles)
    if ok:  # кандидаты считаются просмотренными только если ИИ их обработал
        seen.extend(all_ids)
    save("seen.json", seen[-30000:])
    log(f"Новых статей: {len(new)}")
    translate(articles, int(os.environ.get("TRANSLATE_CALLS_PER_RUN", "6")))
    old = (NOW - dt.timedelta(days=30)).isoformat()
    for a in articles:  # переводы старше 30 дней убираем, чтобы сайт и репозиторий не разрастались
        if a["date"] < old and len(a["tr"]) > 1:
            a["tr"] = {C.MAIN_LANG: a["tr"][C.MAIN_LANG]}
    save("articles.json", articles[:6000])
    weather_snapshot()
    markets_snapshot()
    pulse_snapshot(channels())
    maybe_make_poll(articles)
    queue = load("queue.json", [])
    queue_extras(queue, channels())
    save("queue.json", queue)
    log(f"Запросов к Gemini сегодня: {BUDGET.st['calls']}/{BUDGET.limit}")


def cmd_post():
    info = channels()
    articles = load("articles.json", [])
    queue = load("queue.json", [])
    sent = 0
    left = []
    for q in queue:  # погода и служебные посты
        try:
            send(info[q["city"]]["chat_id"], q["text"])
            sent += 1
        except Exception as e:
            log("  ! не отправлено", q["city"], e)
            if "chat not found" not in str(e) and "not enough rights" not in str(e):
                left.append(q)
    save("queue.json", left)
    send_poll(info)
    removed = set(load("removed.json", []))  # сняты владельцем через панель
    for a in sorted([a for a in articles if not a.get("posted") and a["id"] not in removed], key=lambda a: a["date"]):
        try:
            chat_id = info[a["city"]]["chat_id"]
            card = make_card(a)
            if card:
                try:
                    mid = send_photo(chat_id, card, format_post(a, info), post_buttons(a, info))
                finally:
                    os.remove(card)
            else:
                mid = send(chat_id, format_post(a, info, 4000), None, post_buttons(a, info))
            a["posted"] = True
            if mid:
                a["msg_id"] = mid
            sent += 1
        except Exception as e:
            log("  ! не отправлено", a["city"], e)
            if "chat not found" in str(e) or "not enough rights" in str(e) or "bot is not a member" in str(e):
                a["posted"] = "skip"  # бот не админ в этом канале: не копим очередь
        save("articles.json", articles)
    log(f"Отправлено в Telegram: {sent}")


def cmd_selftest():
    for key, *_ in C.CITIES:
        for url in C.FEEDS.get(key, []):
            n = len(fetch_feed(url))
            log(f"{key:12} {n:3} {url[:100]}")
    log(weather_text("hamburg"))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "collect"
    {"collect": cmd_collect, "post": cmd_post, "selftest": cmd_selftest}[cmd]()
