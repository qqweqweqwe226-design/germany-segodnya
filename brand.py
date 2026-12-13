# -*- coding: utf-8 -*-
"""Фирменная графика: аватарки каналов и чатов, картинки для соцсетей, обложки статей с вотермарком.
python brand.py  — перегенерировать static/img (аватарки, og, иконки)."""
import os
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.abspath(__file__))
FD = os.path.join(ROOT, "tools", "fonts")
PAPER = (250, 249, 246); INK = (17, 17, 17); RED = (200, 16, 46); COBALT = (0, 71, 171); MUTE = (110, 110, 110); WHITE = (255, 255, 255)


def serif(sz):
    return ImageFont.truetype(os.path.join(FD, "pf-800.ttf"), sz)


def sans(sz, bold=True):
    return ImageFont.truetype(os.path.join(FD, "inter-700.ttf" if bold else "inter-500.ttf"), sz)


def mark(d, x, y, s, bg=RED, fg=WHITE):
    d.rectangle([x, y, x + s, y + s], fill=bg)
    d.text((x + s / 2, y + s * 0.53), "С", font=serif(int(s * 0.86)), fill=fg, anchor="mm")


def fit(d, text, maxw, start, f=serif):
    s = start
    while s > 16 and d.textlength(text, font=f(s)) > maxw:
        s -= 2
    return f(s)


def wrap(d, text, font, maxw, maxlines):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=font) <= maxw:
            cur = t
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    if len(lines) > maxlines:
        lines = lines[:maxlines]
        lines[-1] = lines[-1].rstrip(",.;:") + "…"
    return lines


def avatar(name, kind, out):
    S = 1280
    dark = kind == "chat"
    im = Image.new("RGB", (S, S), INK if dark else PAPER)
    d = ImageDraw.Draw(im)
    mark(d, S / 2 - 120, 300, 240)
    up = name.upper()
    d.text((S / 2, 700), up, font=fit(d, up, 860, 150), fill=WHITE if dark else INK, anchor="mm")
    d.line([S / 2 - 110, 800, S / 2 + 110, 800], fill=RED, width=8)
    d.text((S / 2, 880), "ЧАТ" if dark else "СЕГОДНЯ", font=sans(70), fill=RED if not dark else (230, 230, 230), anchor="mm")
    im.resize((640, 640), Image.LANCZOS).save(out, optimize=True)


def og(name, out, sub="Новости · погода · транспорт · события"):
    W, H = 2400, 1260
    im = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 24], fill=INK)
    mark(d, 160, 380, 300)
    d.text((560, 520), name, font=fit(d, name, 1700, 230), fill=INK, anchor="ls")
    d.text((560, 700), "сегодня", font=serif(170), fill=RED, anchor="ls")
    d.line([560, 790, 1100, 790], fill=INK, width=6)
    d.text((560, 900), sub, font=sans(64, False), fill=MUTE, anchor="ls")
    im.resize((1200, 630), Image.LANCZOS).save(out, optimize=True)


def icon(sz, out):
    S = sz * 4
    im = Image.new("RGB", (S, S), RED)
    d = ImageDraw.Draw(im)
    d.text((S / 2, S * 0.53), "С", font=serif(int(S * 0.86)), fill=WHITE, anchor="mm")
    im.resize((sz, sz), Image.LANCZOS).save(out, optimize=True)


def cover(title, kicker, city, out):
    """Обложка статьи 1200×675: фирменная типографика + вотермарк. Без чужих фото (авторское право)."""
    W, H = 1600, 900
    im = Image.new("RGB", (W, H), INK)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 18, H], fill=RED)
    d.text((110, 150), kicker.upper(), font=sans(40), fill=(255, 120, 135), anchor="ls")
    f = serif(92)
    lines = wrap(d, title, f, W - 220, 4)
    if len(lines) == 4:
        f = serif(78)
        lines = wrap(d, title, f, W - 220, 5)
    y = 260
    for ln in lines:
        d.text((110, y), ln, font=f, fill=WHITE, anchor="ls")
        y += int(f.size * 1.18)
    mark(d, 110, H - 150, 70)
    d.text((200, H - 100), f"{city} сегодня", font=serif(44), fill=WHITE, anchor="ls")
    im.resize((1200, 675), Image.LANCZOS).save(out, "JPEG", quality=82, optimize=True, progressive=True)


if __name__ == "__main__":
    import config as C
    out = os.path.join(ROOT, "static", "img")
    for f in os.listdir(out):
        os.remove(os.path.join(out, f))
    for k, name, *_ in C.CITIES:
        avatar(name, "news", os.path.join(out, f"{k}_news.png"))
        avatar(name, "chat", os.path.join(out, f"{k}_chat.png"))
        og(name, os.path.join(out, f"og_{k}.png"))
    for sz, n in [(512, "icon-512.png"), (192, "icon-192.png"), (180, "apple-touch-icon.png"), (48, "favicon-48.png")]:
        icon(sz, os.path.join(out, n))
    cover("Забастовка в транспорте: в понедельник не будут ходить U-Bahn и автобусы", "Транспорт", "Гамбург", "/tmp/cover.jpg")
    print("ok")


CAT_BG = {"mir": (18, 40, 58), "finansy": (16, 48, 36), "transport": (14, 38, 74), "zhilye": (58, 34, 30), "rabota": (24, 52, 44), "dokumenty": (36, 36, 40), "dengi": (52, 44, 18),
          "sobytiya": (64, 20, 38), "bezopasnost": (40, 16, 20), "zdorovye": (16, 50, 58), "obshchestvo": (34, 30, 52),
          "sport": (20, 54, 30), "gorod": (20, 22, 26)}


def plate(city, cat_label, cat, out):
    """Иллюстрация раздела: спокойный градиент цвета рубрики, «топографические» кольца, точка-событие, город."""
    import random
    from PIL import ImageFilter
    W, H = 1600, 900
    bg = CAT_BG.get(cat, (20, 22, 26))
    rnd = random.Random(city + cat)
    dark = tuple(max(0, int(c * .55)) for c in bg)
    light = tuple(min(255, int(c * 1.9) + 30) for c in bg)
    gv = Image.linear_gradient("L").resize((W, H)); g = Image.blend(gv, gv.transpose(Image.Transpose.ROTATE_90).resize((W, H)).transpose(Image.Transpose.FLIP_LEFT_RIGHT), .5)
    im = Image.composite(Image.new("RGB", (W, H), dark), Image.new("RGB", (W, H), bg), g)
    cx, cy = rnd.randint(int(W * .52), int(W * .82)), rnd.randint(int(H * .25), int(H * .6))
    glow = Image.new("L", (W, H), 0)
    ImageDraw.Draw(glow).ellipse([cx - 420, cy - 420, cx + 420, cy + 420], fill=150)
    glow = glow.filter(ImageFilter.GaussianBlur(160))
    im = Image.composite(Image.new("RGB", (W, H), light), im, glow)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for k in range(1, 15):  # кольца-изолинии
        r = 46 * k + rnd.randint(-6, 6)
        sx = 1 + rnd.uniform(.05, .35)
        d.ellipse([cx - r * sx, cy - r, cx + r * sx, cy + r], outline=(255, 255, 255, max(14, 70 - k * 4)), width=2)
    for x in range(40, W, 40):  # мелкая сетка точек
        for y in range(40, H, 40):
            d.point((x, y), fill=(255, 255, 255, 26))
    d.ellipse([cx - 13, cy - 13, cx + 13, cy + 13], fill=RED + (255,))
    d.ellipse([cx - 34, cy - 34, cx + 34, cy + 34], outline=RED + (200,), width=3)
    im = Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB")
    d = ImageDraw.Draw(im)
    lab = cat_label.upper()
    x = 90
    for ch in lab:  # разрядка
        d.text((x, 104), ch, font=sans(30), fill=(235, 235, 235), anchor="lm"); x += d.textlength(ch, font=sans(30)) + 4
    d.rectangle([90, 128, 150, 132], fill=RED)
    f = fit(d, city, W - 420, 150)
    d.text((86, H - 86), city, font=f, fill=WHITE, anchor="ls")
    mark(d, W - 146, H - 146, 56)
    im.resize((1200, 675), Image.LANCZOS).save(out, "JPEG", quality=82, optimize=True, progressive=True)
