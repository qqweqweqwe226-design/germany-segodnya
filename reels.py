# -*- coding: utf-8 -*-
"""Reels для Instagram «Германия сегодня»: 3 главные новости в вертикальном ролике 9:16.
Фирменные титры (бренд brand.py), диктор (нейроголос Microsoft через edge-tts, бесплатно),
своя новостная музыка (reels_music.py), фото из библиотеки Wikimedia Commons с подписью автора.

python reels.py build            — собрать out/reel.mp4 + out/caption.txt (ничего не публикует)
python reels.py publish          — опубликовать out/reel.mp4 в Instagram (нужны IG_USER_ID и IG_ACCESS_TOKEN)
python reels.py auto             — build + publish + отметка в data/reels.json

Переменные: IG_USER_ID, IG_ACCESS_TOKEN (секреты), IG_GRAPH (по умолчанию https://graph.facebook.com/v23.0;
для входа через Instagram — https://graph.instagram.com/v23.0), REEL_VOICE (ru-RU-DmitryNeural), REEL_RATE (+6%),
PIPER_MODEL (запасной офлайн-голос, путь к .onnx)."""
import asyncio
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import config as C
import photos
from reels_music import music

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "out")
FD = os.path.join(ROOT, "tools", "fonts")
W, H, FPS = 1080, 1920, 30
PAPER = (250, 249, 246); INK = (17, 17, 17); RED = (200, 16, 46); COBALT = (0, 71, 171)
GREY = (160, 160, 160); LIGHT = (232, 232, 232); WHITE = (255, 255, 255)
BERLIN = dt.timezone(dt.timedelta(hours=1))
MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
DAYS = "понедельник вторник среда четверг пятница суббота воскресенье".split()
STORIES = int(os.environ.get("REEL_STORIES", "3"))


def log(*a):
    print(*a, flush=True)


def serif(s):
    return ImageFont.truetype(os.path.join(FD, "pf-800.ttf"), s)


def sans(s, bold=True):
    return ImageFont.truetype(os.path.join(FD, "inter-700.ttf" if bold else "inter-500.ttf"), s)


# ───────────────────────── выбор новостей и текст диктора ─────────────────────────

def load_json(name, default):
    p = os.path.join(ROOT, "data", name)
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return default


def pick_stories(n=STORIES):
    arts = load_json("articles.json", [])
    used = set(load_json("reels.json", {}).get("used", []))
    now = dt.datetime.now(dt.timezone.utc)
    fresh = []
    for a in arts:
        try:
            age = (now - dt.datetime.fromisoformat(a["date"])).total_seconds() / 3600
        except Exception:
            continue
        m = a.get("tr", {}).get(C.MAIN_LANG)
        if age > 48 or not m or a["id"] in used or not photos.pick(a):
            continue
        fresh.append((a.get("rank", 3) - age / 24, a))
    fresh.sort(key=lambda x: -x[0])
    out, cities = [], set()
    for _, a in fresh:              # сначала разные города
        if a["city"] not in cities:
            out.append(a); cities.add(a["city"])
        if len(out) == n:
            break
    for _, a in fresh:
        if len(out) >= n:
            break
        if a not in out:
            out.append(a)
    return out


SCRIPT_PROMPT = """Ты выпускающий редактор и диктор вертикальных видео-новостей «Германия сегодня» для жителей Германии.
По этим новостям напиши текст для диктора и подпись к Reels в Instagram.

Правила:
- Для каждой новости "voice": 2 коротких предложения, всего 16–22 слова, живой разговорный язык ТВ-новостей,
  без канцелярита, без скобок и сокращений, числа словами не обязательно. Первое предложение — суть, второе — что это значит для жителей.
  Город упомяни естественно, если новость городская.
- "short": заголовок для экрана, до 9 слов, без точки.
- "hook": фраза диктора в первые 2 секунды, до 8 слов. Правила хука: конкретное число, город или последствие вместо
  общих слов («Забастовка в Гамбурге: завтра не поедет U-Bahn», а не «Вы не поверите, что случилось»); без «привет», «сегодня расскажу»,
  без обещания, которого ролик не выполнит. Сначала придумай три варианта разных типов (число, последствие для зрителя, вопрос-польза)
  и верни лучший.
- "caption": подпись к Reels. Первая строка до 110 знаков: ключевые слова, как их ищут люди («новости Гамбурга», «Anmeldung Берлин»), и
  польза. Дальше 3 строки «• …» по новостям. В конце ОДНА просьба, одно действие: «Отправьте тому, кто живёт в <город>» (отправка
  весит больше лайка). Без «подпишись, поставь лайк, ставь огонь» и без «пиши ДА в комментариях» (это приманка, Instagram режет охват).
  До 600 знаков. Без хэштегов. Без штампов («важно отметить», «ключевой», «не просто… а…»), без длинных тире.
  Никаких упоминаний России, «русскоязычных» и слова «ру».
- "tags": ровно 5 хэштегов без #: один про страну, один про город или тему, остальные узкие, на русском и немецком
  (Instagram с декабря 2025 учитывает не больше 5). Запрещены теги со словами рус/ru/россия.

Новости:
{items}

Ответ строго JSON: {{"hook":"…","caption":"…","tags":["…"],"items":[{{"id":"…","short":"…","voice":"…"}}]}}"""


def write_script(stories):
    items = "\n".join(f'- id={a["id"]} | {C.CITY[a["city"]][1]} | {a["tr"][C.MAIN_LANG]["title"]} | {a["tr"][C.MAIN_LANG]["text"]}'
                      for a in stories)
    res = None
    try:
        import bot
        bot.BUDGET = bot.Budget()
        bot.BUDGET.limit += 3      # одному ролику — свой маленький запас сверх лимита новостей
        res = bot.gemini(SCRIPT_PROMPT.format(items=items), max_tokens=4000)
    except Exception as e:
        log("  ! нейросеть недоступна, беру тексты новостей:", str(e)[:200])
    by = {x.get("id"): x for x in (res or {}).get("items", []) if isinstance(x, dict)}
    for a in stories:
        m = a["tr"][C.MAIN_LANG]
        x = by.get(a["id"], {})
        sent = re.split(r"(?<=[.!?])\s+", m["text"])
        a["_voice"] = clean(x.get("voice") or (m["title"].rstrip(".") + ". " + sent[0]))
        a["_short"] = clean(x.get("short") or m["title"]).rstrip(".")
        a["_bullets"] = [b for b in (m.get("bullets") or [])][:3]
    hook = clean((res or {}).get("hook") or "Главное в Германии к этому часу")
    tags = [t.strip("# ").lower() for t in (res or {}).get("tags", []) if t]
    tags = [t for t in tags if not re.search(r"рус|росс|(^|[^a-z])ru([^a-z]|$)", t)]
    base = ["германия", "новостигермании", "жизньвгермании", "deutschland", "nachrichten"]
    tags = list(dict.fromkeys(tags + base + [C.CITY[a["city"]][1].lower().replace(" ", "") for a in stories]))[:5]
    cap = (res or {}).get("caption") or ("Главное в Германии сегодня\n" + "\n".join("• " + a["_short"] for a in stories))
    credits = "\n".join("📷 " + photos.credit(photos.pick(a)) for a in stories)
    tgline = "Все новости и ваш город — ссылка в профиле. Telegram: @germany_segodnya\nТекст подготовлен с помощью ИИ и проверен редакцией, озвучка синтезирована."
    caption = f"{cap.strip()}\n\n{tgline}\n\n{' '.join('#' + t for t in tags)}\n\n{credits}"
    return hook, caption[:2150]


def clean(s):
    s = re.sub(r"\s+", " ", str(s)).strip()
    return re.sub(r"\b[Рр]усск\w*|\bРосси\w*", "", s).strip()


# ───────────────────────── диктор ─────────────────────────

STYLE = os.environ.get("REEL_STYLE", "Опытный диктор вечерних теленовостей: уверенно, живо и по-человечески, "
                       "естественная интонация, смысловые ударения на главном, короткие паузы между мыслями, без спешки")


def _gemini_keys():
    try:
        import bot
        return bot.gemini_keys()
    except Exception:
        return [k for k in re.split(r"[\s,;]+", os.environ.get("GEMINI_API_KEYS", "") + " " + os.environ.get("GEMINI_API_KEY", "")) if k]


def _post(url, body, key):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": key})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read().decode())


def _save_audio(b64, mime, path):
    import base64
    raw = base64.b64decode(b64)
    if raw[:4] == b"RIFF":
        open(path + ".g.wav", "wb").write(raw)
        src = ["-i", path + ".g.wav"]
    else:                       # голый PCM 16 бит, 24 кГц, моно
        rate = re.search(r"rate=(\d+)", mime or "")
        open(path + ".g.pcm", "wb").write(raw)
        src = ["-f", "s16le", "-ar", rate.group(1) if rate else "24000", "-ac", "1", "-i", path + ".g.pcm"]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *src, "-ar", "44100", "-ac", "1", path], check=True)
    return path


def _sane(path, text):
    """Длина записи должна соответствовать тексту: 0.18–0.75 с на слово."""
    try:
        with wave.open(path) as w:
            sec = w.getnframes() / w.getframerate()
    except Exception:
        return False
    words = max(1, len(text.split()))
    ok = 0.18 * words <= sec <= 0.75 * words + 1.5
    if not ok:
        log(f"  ! странная длина голоса {sec:.1f} c на {words} слов — пробую иначе")
    return ok


def tts_gemini(text, path):
    """Голос Gemini TTS: живой, с интонацией. Бесплатный ключ тот же, что для новостей."""
    voice = os.environ.get("REEL_GEMINI_VOICE", "Charon")
    models = [m.strip() for m in os.environ.get("REEL_TTS_MODELS", "gemini-3.8-flash-tts,gemini-3.8-flash-lite-tts,"
                                                 "gemini-3.1-flash-tts-preview,gemini-2.5-flash-preview-tts").split(",") if m.strip()]
    api = "https://generativelanguage.googleapis.com/v1beta"
    for key in _gemini_keys():
        for model in models:
            # новый API interactions (стиль подачи — аннотация speech_metadata)
            for with_style in (True, False):
                item = {"type": "text", "text": text}
                if with_style:
                    item["annotations"] = [{"type": "speech_metadata", "style": STYLE}]
                try:
                    r = _post(f"{api}/interactions", {"model": model, "input": [{"type": "user_input", "content": [item]}],
                                                      "response_format": {"type": "audio"},
                                                      "generation_config": {"speech_config": [{"voice": voice}]}}, key)
                    aud = [c for st in r.get("steps", []) if st.get("type") == "model_output"
                           for c in st.get("content", []) if c.get("type") == "audio" and c.get("data")]
                    if aud and _sane(_save_audio(aud[-1]["data"], aud[-1].get("mime_type", ""), path), text):
                        log(f"  голос: Gemini {model} / {voice}")
                        return path
                except urllib.error.HTTPError as e:
                    msg = e.read().decode(errors="ignore")[:160]
                    log(f"  ! {model} interactions: {e.code} {msg}")
                    if e.code in (401, 403, 429):
                        break
                except Exception as e:
                    log(f"  ! {model}: {e}")
            # прежний способ generateContent (модели 2.5)
            try:
                r = _post(f"{api}/models/{model}:generateContent", {
                    "contents": [{"parts": [{"text": f"{STYLE}. Прочитай текст:\n{text}"}]}],
                    "generationConfig": {"responseModalities": ["AUDIO"],
                                         "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}, key)
                part = r["candidates"][0]["content"]["parts"][0]["inlineData"]
                if _sane(_save_audio(part["data"], part.get("mimeType", ""), path), text):
                    log(f"  голос: Gemini {model} / {voice}")
                    return path
            except urllib.error.HTTPError as e:
                log(f"  ! {model} generateContent: {e.code} {e.read().decode(errors='ignore')[:160]}")
            except Exception as e:
                log(f"  ! {model}: {e}")
    return None


def tts(text, path):
    """wav с голосом. Gemini TTS (живой диктор) → edge-tts (Microsoft) → piper (офлайн)."""
    if os.environ.get("REEL_TTS", "gemini") == "gemini" and tts_gemini(text, path):
        return path
    voice = os.environ.get("REEL_VOICE", "ru-RU-DmitryNeural")
    rate = os.environ.get("REEL_RATE", "+6%")
    try:
        import edge_tts

        async def go():
            await edge_tts.Communicate(text, voice, rate=rate, pitch="-2Hz").save(path + ".mp3")
        for i in range(3):
            try:
                asyncio.run(go())
                break
            except Exception as e:
                log("  ! edge-tts:", e); time.sleep(3 * (i + 1))
        if os.path.exists(path + ".mp3") and os.path.getsize(path + ".mp3") > 1000:
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", path + ".mp3", "-ar", "44100", "-ac", "1", path], check=True)
            return path
    except ImportError:
        pass
    model = os.environ.get("PIPER_MODEL")
    if model and os.path.exists(model):
        subprocess.run([sys.executable, "-m", "piper", "-m", model, "-f", path + ".raw.wav", "--length-scale", os.environ.get("PIPER_SCALE", "0.88")],
                       input=text.encode(), check=True, capture_output=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", path + ".raw.wav", "-ar", "44100", "-ac", "1", path], check=True)
        return path
    raise RuntimeError("нет голоса: установите edge-tts или задайте PIPER_MODEL")


def wav_read(path):
    with wave.open(path) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768, w.getframerate()


# ───────────────────────── графика ─────────────────────────

def ease(x):
    x = min(1, max(0, x))
    return 1 - (1 - x) ** 3


def back(x):
    x = min(1, max(0, x))
    c = 1.7
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def wrap(d, text, font, maxw):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=font) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur); cur = w
    return lines + [cur] if cur else lines


def text_layer(text, font, fill, track=0):
    """RGBA-слой с текстом (для плавного появления)."""
    d0 = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    if track:
        wdt = sum(d0.textlength(ch, font=font) + track for ch in text) - track
    else:
        wdt = d0.textlength(text, font=font)
    asc, desc = font.getmetrics()
    im = Image.new("RGBA", (int(wdt) + 8, asc + desc + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if track:
        x = 2
        for ch in text:
            d.text((x, 2), ch, font=font, fill=fill); x += d.textlength(ch, font=font) + track
    else:
        d.text((2, 2), text, font=font, fill=fill)
    return im


def paste(base, layer, x, y, alpha=1.0):
    if alpha <= 0.01:
        return
    if alpha < 0.99:
        layer = layer.copy()
        layer.putalpha(layer.getchannel("A").point(lambda v: int(v * alpha)))
    base.paste(layer, (int(x), int(y)), layer)


def mark(d, x, y, s):
    d.rectangle([x, y, x + s, y + s], fill=RED)
    d.text((x + s / 2, y + s * 0.53), "С", font=serif(int(s * 0.86)), fill=WHITE, anchor="mm")


def cover_crop(im, w, h):
    r = max(w / im.width, h / im.height)
    im = im.resize((max(w, int(im.width * r + 1)), max(h, int(im.height * r + 1))), Image.LANCZOS)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


def blurred_bg(photo):
    small = cover_crop(photo, W // 4, H // 4).filter(ImageFilter.GaussianBlur(10))
    small = Image.blend(small, Image.new("RGB", small.size, INK), 0.72)
    return small.resize((W, H), Image.BILINEAR)


PH_Y, PH_H = 232, 880        # фото-окно
X0, TXT_W = 64, 880          # поля: справа запас под кнопки Instagram


class Story:
    def __init__(self, a, idx, total, dur):
        self.a, self.idx, self.total, self.dur = a, idx, total, dur
        ph = photos.pick(a)
        self.photo = Image.open(ph["path"]).convert("RGB")
        r = max(W * 1.12 / self.photo.width, PH_H * 1.12 / self.photo.height)
        self.photo = self.photo.resize((int(self.photo.width * r), int(self.photo.height * r)), Image.LANCZOS)
        self.bg = blurred_bg(self.photo)
        d = ImageDraw.Draw(self.bg)
        # верх: сегменты прогресса рисуются в кадре; бренд — один раз
        mark(d, X0, 138, 54)
        d.text((X0 + 74, 165), "ГЕРМАНИЯ СЕГОДНЯ", font=sans(30), fill=WHITE, anchor="lm")
        now = dt.datetime.now(BERLIN)
        d.text((W - X0, 165), f"{now.day} {MONTHS[now.month - 1]}", font=sans(28, False), fill=GREY, anchor="rm")
        cr = photos.credit(ph)
        d.text((W - X0, PH_Y + PH_H + 22), cr if len(cr) < 70 else cr[:68] + "…", font=sans(20, False), fill=(120, 120, 120), anchor="rm")
        city = C.CITY[a["city"]][1].upper() if a["city"] != "germany" else "ГЕРМАНИЯ"
        self.tag = text_layer(city, sans(30), WHITE, track=3)
        self.cat = text_layer(C.cat_name(a.get("cat", "gorod"), C.MAIN_LANG).upper(), sans(26), INK, track=2)
        # заголовок
        size = 78
        while True:
            f = serif(size)
            lines = wrap(d, a["_short"], f, TXT_W)
            if len(lines) <= 3 or size <= 54:
                break
            size -= 4
        self.head = [text_layer(l, f, WHITE) for l in lines[:4]]
        self.head_lh = int(size * 1.18)
        y = PH_Y + PH_H + 70
        self.head_y = y
        y += self.head_lh * len(self.head) + 26
        self.rule_y = y
        y += 44
        self.bul = []
        fb = sans(41, False)
        for b in a["_bullets"]:
            bl = wrap(d, b, fb, TXT_W - 44)[:2]
            hgt = 56 * len(bl)
            if y + hgt > 1650:
                break
            self.bul.append((y, [text_layer(l, fb, LIGHT) for l in bl]))
            y += hgt + 20

    def frame(self, t):
        im = self.bg.copy()
        d = ImageDraw.Draw(im)
        p = t / self.dur
        # прогресс-сегменты (как в историях)
        seg = (W - 2 * X0 - (self.total - 1) * 10) / self.total
        for i in range(self.total):
            x = X0 + i * (seg + 10)
            d.rectangle([x, 96, x + seg, 102], fill=(80, 80, 80))
            fill = 1 if i < self.idx else (min(1, p) if i == self.idx else 0)
            if fill:
                d.rectangle([x, 96, x + seg * fill, 102], fill=WHITE)
        # фото с медленным наездом (Ken Burns)
        z = 1.0 + 0.10 * p
        cw, ch = int(W * 1.12 / z), int(PH_H * 1.12 / z)
        sx = (self.photo.width - cw) * (0.35 + 0.3 * p)
        sy = (self.photo.height - ch) * 0.5
        crop = self.photo.crop((int(sx), int(sy), int(sx) + cw, int(sy) + ch)).resize((W, PH_H), Image.BILINEAR)
        im.paste(crop, (0, PH_Y))
        # красная шторка открывает фото
        if t < 0.55:
            wx = int(W * ease(t / 0.5))
            d.rectangle([wx, PH_Y, W, PH_Y + PH_H], fill=RED)
            d.rectangle([max(0, wx - 14), PH_Y, wx, PH_Y + PH_H], fill=INK)
        # плашки город + рубрика
        k = ease((t - 0.35) / 0.4)
        if k > 0:
            tx = X0 - 40 * (1 - k)
            ty = PH_Y + PH_H - 92
            tw = self.tag.width + 36
            d.rectangle([tx, ty, tx + tw, ty + 58], fill=RED)
            paste(im, self.tag, tx + 18, ty + 9, k)
            k2 = ease((t - 0.5) / 0.4)
            if k2 > 0:
                cx = tx + tw
                d.rectangle([cx, ty, cx + self.cat.width + 30, ty + 58], fill=PAPER)
                paste(im, self.cat, cx + 15, ty + 12, k2)
        # заголовок: строки поднимаются по очереди
        for i, l in enumerate(self.head):
            k = ease((t - 0.55 - i * 0.12) / 0.45)
            paste(im, l, X0 - 2, self.head_y + i * self.head_lh + 36 * (1 - k), k)
        k = ease((t - 0.9) / 0.5)
        if k > 0:
            d.rectangle([X0, self.rule_y, X0 + 130 * k, self.rule_y + 7], fill=RED)
        # тезисы появляются по ходу текста диктора
        span = max(1.0, self.dur - 2.6)
        for i, (y, ls) in enumerate(self.bul):
            k = ease((t - 1.3 - i * span / max(1, len(self.bul))) / 0.4)
            if k <= 0:
                continue
            d.rectangle([X0, y + 20, X0 + 15, y + 35], fill=RED)
            for j, l in enumerate(ls):
                paste(im, l, X0 + 38 + 24 * (1 - k), y + j * 56, k)
        # уход: быстрое затемнение к следующему сюжету
        if t > self.dur - 0.18:
            im = Image.blend(im, Image.new("RGB", (W, H), INK), ease((t - self.dur + 0.18) / 0.18) * 0.6)
        return im


class Intro:
    def __init__(self, hook, dur, photo):
        self.dur = dur
        self.bg = Image.blend(cover_crop(photo, W // 4, H // 4).filter(ImageFilter.GaussianBlur(6)),
                              Image.new("RGB", (W // 4, H // 4), INK), 0.82).resize((W, H), Image.BILINEAR)
        now = dt.datetime.now(BERLIN)
        self.l1 = text_layer("Германия", serif(150), WHITE)
        self.l2 = text_layer("сегодня", serif(130), RED)
        self.l3 = text_layer(f"{DAYS[now.weekday()].upper()}, {now.day} {MONTHS[now.month - 1].upper()}", sans(32), GREY, track=4)
        d = ImageDraw.Draw(self.bg)
        lines = wrap(d, hook, sans(46), 900)[:3]
        self.hook = [text_layer(l, sans(46), WHITE) for l in lines]

    def frame(self, t):
        im = self.bg.copy()
        d = ImageDraw.Draw(im)
        s = 260 * back(t / 0.55)
        if s > 4:
            mark(d, W / 2 - s / 2, 430 + (260 - s) / 2, s)
        k = ease((t - 0.35) / 0.5)
        paste(im, self.l1, (W - self.l1.width) / 2, 760 + 40 * (1 - k), k)
        k = ease((t - 0.5) / 0.5)
        paste(im, self.l2, (W - self.l2.width) / 2, 930 + 40 * (1 - k), k)
        k = ease((t - 0.75) / 0.5)
        if k > 0:
            d.rectangle([W / 2 - 150 * k, 1135, W / 2 + 150 * k, 1141], fill=RED)
        paste(im, self.l3, (W - self.l3.width) / 2, 1172, ease((t - 0.9) / 0.4))
        for i, l in enumerate(self.hook):
            k = ease((t - 1.1 - i * 0.12) / 0.45)
            paste(im, l, (W - l.width) / 2, 1290 + i * 64 + 30 * (1 - k), k)
        if t > self.dur - 0.18:
            im = Image.blend(im, Image.new("RGB", (W, H), INK), ease((t - self.dur + 0.18) / 0.18) * 0.6)
        return im


class Outro:
    def __init__(self, dur):
        self.dur = dur
        self.bg = Image.new("RGB", (W, H), INK)
        self.l1 = text_layer("Подписывайтесь", serif(104), WHITE)
        self.l2 = text_layer("Новости вашего города — каждый день", sans(40, False), LIGHT)
        self.btn = text_layer("ССЫЛКА В ПРОФИЛЕ", sans(40), WHITE, track=3)
        self.l3 = text_layer("Telegram · @germany_segodnya", sans(36, False), GREY)

    def frame(self, t):
        im = self.bg.copy()
        d = ImageDraw.Draw(im)
        s = 200 * back(t / 0.5)
        if s > 4:
            mark(d, W / 2 - s / 2, 520 + (200 - s) / 2, s)
        k = ease((t - 0.3) / 0.5)
        paste(im, self.l1, (W - self.l1.width) / 2, 800 + 40 * (1 - k), k)
        paste(im, self.l2, (W - self.l2.width) / 2, 960, ease((t - 0.55) / 0.5))
        k = ease((t - 0.8) / 0.5)
        if k > 0:
            bw, bh = self.btn.width + 90, 110
            x, y = (W - bw) / 2, 1080 + 30 * (1 - k)
            d.rectangle([x, y, x + bw, y + bh], fill=RED)
            paste(im, self.btn, x + 45, y + 26, k)
        paste(im, self.l3, (W - self.l3.width) / 2, 1270, ease((t - 1.1) / 0.5))
        return im


# ───────────────────────── сборка ─────────────────────────

def build(out_dir=OUT):
    os.makedirs(out_dir, exist_ok=True)
    stories = pick_stories()
    if len(stories) < 2:
        raise SystemExit("мало свежих новостей с фото — ролик не собран")
    hook, caption = write_script(stories)
    log("Сюжеты:", *[f"\n  {a['city']}: {a['_short']}" for a in stories])
    outro_text = "Подписывайтесь. Новости вашего города — по ссылке в профиле."
    texts = [f"Германия сегодня. {hook}."] + [a["_voice"] for a in stories] + [outro_text]
    voices = []
    for i, tx in enumerate(texts):
        raw = tts(tx, os.path.join(out_dir, f"v{i}.wav"))
        tight = os.path.join(out_dir, f"v{i}t.wav")
        # срезать тишину в начале и в конце записи — паузы задаёт таймлайн
        trim = "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-af",
                        f"{trim},areverse,{trim},areverse", tight], check=True)
        voices.append(wav_read(tight if os.path.getsize(tight) > 20000 else raw))
    sr = voices[0][1]
    # таймлайн
    lead = [0.75] + [0.55] * len(stories) + [0.5]
    tail = [0.45] + [0.55] * len(stories) + [1.4]
    durs = [max(3.4 if i == 0 else 2.5, lead[i] + len(v) / sr + tail[i]) for i, (v, _) in enumerate(voices)]
    starts = list(np.cumsum([0] + durs[:-1]))
    total = float(sum(durs))
    # дорожка диктора
    vo = np.zeros(int((total + 0.5) * sr), dtype=np.float32)
    for (v, _), st, ld in zip(voices, starts, lead):
        i = int((st + ld) * sr); vo[i:i + len(v)] += v[: len(vo) - i]
    vpath = os.path.join(out_dir, "voice.wav")
    with wave.open(vpath, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((np.clip(vo, -1, 1) * 32767).astype(np.int16).tobytes())
    mpath = music(total, hits=starts[1:-1], path=os.path.join(out_dir, "music.wav"), final_at=starts[-1])
    # кадры → ffmpeg
    scenes = [Intro(hook, durs[0], Image.open(photos.pick(stories[0])["path"]).convert("RGB"))]
    scenes += [Story(a, i, len(stories), durs[i + 1]) for i, a in enumerate(stories)]
    scenes += [Outro(durs[-1])]
    silent = os.path.join(out_dir, "video.mp4")
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                           "-pix_fmt", "yuv420p", silent], stdin=subprocess.PIPE)
    nframes = int(total * FPS)
    t0 = time.time()
    for f in range(nframes):
        t = f / FPS
        k = max(i for i, s in enumerate(starts) if s <= t + 1e-6)
        ff.stdin.write(scenes[k].frame(t - starts[k]).tobytes())
    ff.stdin.close(); ff.wait()
    log(f"Кадры: {nframes} за {time.time() - t0:.0f} c, длина {total:.1f} c")
    final = os.path.join(out_dir, "reel.mp4")
    # музыка приглушается под голос (sidechain), громкость под соцсети −14 LUFS
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-i", silent, "-i", vpath, "-i", mpath, "-filter_complex",
        "[1:a]aresample=48000,highpass=f=70,acompressor=threshold=-20dB:ratio=3:attack=5:release=80,"
        "equalizer=f=3500:t=q:w=1:g=2,asplit=2[v][sc];"
        "[2:a]aresample=48000,volume=0.55[m];"
        "[m][sc]sidechaincompress=threshold=0.03:ratio=8:attack=30:release=450[md];"
        "[v][md]amix=inputs=2:duration=longest:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=9[a]",
        "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-shortest", "-movflags", "+faststart", final], check=True)
    open(os.path.join(out_dir, "caption.txt"), "w", encoding="utf-8").write(caption)
    json.dump([a["id"] for a in stories], open(os.path.join(out_dir, "ids.json"), "w"))
    log("Готово:", final)
    return final


# ───────────────────────── публикация в Instagram ─────────────────────────

def graph(method, url, params=None, data=None, headers=None, timeout=120):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Instagram API {e.code}: {e.read().decode(errors='ignore')[:500]}")


def publish(video=os.path.join(OUT, "reel.mp4"), caption_path=os.path.join(OUT, "caption.txt")):
    uid = os.environ.get("IG_USER_ID", "").strip()
    tok = os.environ.get("IG_ACCESS_TOKEN", "").replace("﻿", "").strip()
    if not uid or not tok:
        log("Нет IG_USER_ID / IG_ACCESS_TOKEN — публикация пропущена, ролик лежит в Artifacts")
        return None
    base = os.environ.get("IG_GRAPH", "https://graph.facebook.com/v23.0").rstrip("/")
    ver = base.rsplit("/", 1)[-1]
    caption = open(caption_path, encoding="utf-8").read()
    c = graph("POST", f"{base}/{uid}/media", data=urllib.parse.urlencode({
        "media_type": "REELS", "upload_type": "resumable", "caption": caption,
        "share_to_feed": "true", "thumb_offset": "1800", "access_token": tok}).encode())
    cid = c["id"]
    size = os.path.getsize(video)
    graph("POST", f"https://rupload.facebook.com/ig-api-upload/{ver}/{cid}", data=open(video, "rb").read(),
          headers={"Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(size)}, timeout=600)
    for _ in range(60):
        st = graph("GET", f"{base}/{cid}", {"fields": "status_code,status", "access_token": tok})
        log("  статус:", st.get("status_code"))
        if st.get("status_code") == "FINISHED":
            break
        if st.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram не принял видео: {st}")
        time.sleep(10)
    r = graph("POST", f"{base}/{uid}/media_publish", data=urllib.parse.urlencode({"creation_id": cid, "access_token": tok}).encode())
    log("Опубликовано в Instagram, id", r.get("id"))
    return r.get("id")


def publish_facebook(video=os.path.join(OUT, "reel.mp4"), caption_path=os.path.join(OUT, "caption.txt")):
    """Reels на страницу Facebook (тот же ролик). Нужны секрет FB_PAGE_ID и токен страницы (IG_ACCESS_TOKEN
    от ig_token.py подходит, если при выдаче прав отмечены pages_manage_posts и publish_video). Без них мягко пропускает."""
    pid = os.environ.get("FB_PAGE_ID", "").strip()
    tok = (os.environ.get("FB_PAGE_TOKEN") or os.environ.get("IG_ACCESS_TOKEN", "")).replace("\ufeff", "").strip()
    if not pid or not tok:
        log("Нет FB_PAGE_ID — Facebook пропущен")
        return None
    base = os.environ.get("IG_GRAPH", "https://graph.facebook.com/v23.0").rstrip("/")
    caption = open(caption_path, encoding="utf-8").read()
    fb_caption = re.sub(r"(?m)^📷.*$\n?", "", caption).strip()  # Facebook: без хэштег-простыни и подписей к фото
    fb_caption = re.sub(r"(#\S+\s*){3,}", lambda m: " ".join(m.group(0).split()[:2]), fb_caption)[:2000]
    st = graph("POST", f"{base}/{pid}/video_reels", data=urllib.parse.urlencode({"upload_phase": "start", "access_token": tok}).encode())
    vid = st["video_id"]
    size = os.path.getsize(video)
    graph("POST", st.get("upload_url") or f"https://rupload.facebook.com/video-upload/{base.rsplit('/', 1)[-1]}/{vid}",
          data=open(video, "rb").read(), headers={"Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(size)}, timeout=600)
    graph("POST", f"{base}/{pid}/video_reels", data=urllib.parse.urlencode({
        "upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED", "description": fb_caption, "access_token": tok}).encode())
    log("Facebook Reels отправлен, видео", vid)
    return vid


def tg_api(method, fields, files=None):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    bnd = "----reel" + str(int(time.time()))
    parts = [f'--{bnd}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n'.encode() + str(v).encode() + b"\r\n" for k, v in fields.items()]
    for k, (name, data, ctype) in (files or {}).items():
        parts.append(f'--{bnd}\r\nContent-Disposition: form-data; name="{k}"; filename="{name}"\r\nContent-Type: {ctype}\r\n\r\n'.encode() + data + b"\r\n")
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", data=b"".join(parts) + f"--{bnd}--\r\n".encode(),
                                 headers={"Content-Type": f"multipart/form-data; boundary={bnd}"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read().decode())


def tiktok_caption(caption):
    """Подпись для TikTok: поисковая первая строка, 1–3 предложения, 4 хэштега, без 📷-подписей и ссылок."""
    body = re.sub(r"(?m)^📷.*$\n?", "", caption)
    tags = re.findall(r"#\w+", body)
    text = re.sub(r"#\w+", "", body)
    text = re.sub(r"\n{3,}", "\n\n", re.sub(r"(?m)^Все новости.*$\n?", "", text)).strip()
    pick = [t for t in tags if t.lower() in ("#германия", "#новостигермании", "#жизньвгермании")][:3] + [t for t in tags if t.lower() not in ("#германия", "#новостигермании", "#жизньвгермании")][:1]
    return (text[:1700] + "\n\n" + " ".join(pick[:4])).strip()


def notify(video=os.path.join(OUT, "reel.mp4"), caption_path=os.path.join(OUT, "caption.txt")):
    """Присылает владельцу готовый ролик с кнопками: «Опубликовать в Instagram и Facebook» / «Пропустить» / «Выложил в TikTok».
    Публикация идёт только после нажатия (panel.py → workflow reels_publish.yml). Подпись для TikTok — отдельным сообщением
    с кнопкой копирования. Ничего не публикует сам."""
    oid = os.environ.get("OWNER_ID") or (json.load(open(os.path.join(ROOT, "data", "promo_state.json"))).get("owner_id") if os.path.exists(os.path.join(ROOT, "data", "promo_state.json")) else None)
    if not oid or not os.environ.get("TELEGRAM_BOT_TOKEN"):
        log("Нет владельца/токена Telegram — ролик остаётся в Artifacts")
        return None
    rid = os.environ.get("GITHUB_RUN_ID", "local")
    caption = open(caption_path, encoding="utf-8").read()
    ig_on = bool(os.environ.get("IG_USER_ID") and os.environ.get("IG_ACCESS_TOKEN"))
    rows = []
    if ig_on:
        rows.append([{"text": "✅ Опубликовать в Instagram и Facebook", "callback_data": f"rl:ok:{rid}"}])
        rows.append([{"text": "❌ Пропустить", "callback_data": f"rl:no:{rid}"}])
    rows.append([{"text": "📱 Выложил в TikTok", "callback_data": f"rl:tt:{rid}"}])
    head = ("🎬 Новый ролик готов. " + ("Нажмите «Опубликовать», и он выйдет в Instagram и Facebook." if ig_on else
            "Instagram пока не подключён: скачайте ролик и выложите в TikTok/Instagram вручную.")) + "\n\n" + caption.split("\n\n")[0][:300]
    r = tg_api("sendVideo", {"chat_id": oid, "caption": head[:1000], "supports_streaming": "true", "width": 1080, "height": 1920,
                              "reply_markup": json.dumps({"inline_keyboard": rows})},
               {"video": ("reel.mp4", open(video, "rb").read(), "video/mp4")})
    tt = tiktok_caption(caption)
    copy = [[{"text": "📋 Скопировать подпись", "copy_text": {"text": tt[:256]}}]] if len(tt) <= 256 else None
    msg = {"chat_id": oid, "parse_mode": "HTML", "text": "Подпись для TikTok (нажмите, чтобы скопировать):\n\n<code>" + html_escape(tt) + "</code>\n\n"
           "Перед публикацией: включите метку «ИИ-контент» (голос синтетический), обложка — первый кадр, комментарии включены. "
           "Звук добавьте в приложении (тренд из «Звуки» → «Для бизнеса» не годится, берите из общей библиотеки)."}
    if copy:
        msg["reply_markup"] = json.dumps({"inline_keyboard": copy})
    tg_api("sendMessage", msg)
    log("Ролик отправлен владельцу, id запуска", rid)
    return rid


def html_escape(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def done_notice(ig_id, fb_id):
    oid = os.environ.get("OWNER_ID") or json.load(open(os.path.join(ROOT, "data", "promo_state.json"))).get("owner_id")
    if not oid or not os.environ.get("TELEGRAM_BOT_TOKEN"):
        return
    got = [n for n, v in (("Instagram", ig_id), ("Facebook", fb_id)) if v]
    text = ("✅ Ролик опубликован: " + " и ".join(got) + ". Загляните в комментарии в первый час: ответы поднимают охват.") if got else \
           "⚠️ Ролик не удалось опубликовать ни в Instagram, ни в Facebook. Смотрите лог запуска: /doctor"
    tg_api("sendMessage", {"chat_id": oid, "text": text})


def mark_used(media_id):
    if not media_id:
        return
    p = os.path.join(ROOT, "data", "reels.json")
    st = load_json("reels.json", {})
    ids = json.load(open(os.path.join(OUT, "ids.json")))
    st["used"] = (st.get("used", []) + ids)[-300:]
    st.setdefault("posted", []).append({"date": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "media": media_id, "ids": ids})
    st["posted"] = st["posted"][-100:]
    json.dump(st, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    if cmd == "build":
        build()
    elif cmd == "publish":
        mark_used(publish())
    elif cmd == "auto":
        build()
        mark_used(publish())
    elif cmd == "notify":
        notify()
    elif cmd == "publish_all":  # после одобрения владельцем: оба сервиса независимо друг от друга
        ig_id = fb_id = None
        try:
            ig_id = publish()
        except Exception as e:
            log("  ! Instagram:", e)
        try:
            fb_id = publish_facebook()
        except Exception as e:
            log("  ! Facebook:", e)
        mark_used(ig_id or fb_id)
        try:
            done_notice(ig_id, fb_id)
        except Exception as e:
            log("  ! уведомление", e)
        if not (ig_id or fb_id):
            sys.exit(1)
