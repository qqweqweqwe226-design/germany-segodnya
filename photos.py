# -*- coding: utf-8 -*-
"""Выбор свободного фото для новости из библиотеки data/photos.json (её собирает tools/fetch_photos.py)."""
import hashlib
import json
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
_lib = None
# рубрики, для которых тематическое фото лучше вида города
CAT_FIRST = {"transport", "finansy", "mir", "bezopasnost", "zdorovye", "sport"}


def lib():
    global _lib
    if _lib is None:
        p = os.path.join(ROOT, "data", "photos.json")
        _lib = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    return _lib


def pick(a):
    """{"file","author","license","license_url","page","path"} или None. Одна и та же новость всегда получает одно фото."""
    L = lib()
    cat = a.get("cat", "gorod")
    city = L.get(a.get("city"), [])
    catl = L.get("cat-" + cat, [])
    pool = (catl or city) if cat in CAT_FIRST else (city or catl)
    pool = pool or L.get("germany", [])
    if not pool:
        return None
    h = int(hashlib.md5(a["id"].encode()).hexdigest(), 16)
    p = dict(pool[h % len(pool)])
    p["path"] = os.path.join(ROOT, "static", "photos", p["file"])
    return p if os.path.exists(p["path"]) else None


def credit(p, lang="ru"):
    word = {"ru": "Фото", "uk": "Фото", "de": "Foto"}.get(lang, "Photo")
    return f'{word}: {p["author"]} / {p["license"]}, Wikimedia Commons'
