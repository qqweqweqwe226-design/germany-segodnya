# -*- coding: utf-8 -*-
"""Собирает библиотеку свободных фото (Wikimedia Commons) для карточек новостей.

Берём только «Quality images» и свободные лицензии (CC0, Public domain, CC BY, CC BY-SA),
сохраняем автора и лицензию: они печатаются на карточке, на сайте и в посте.
Запуск один раз (и иногда для обновления): python tools/fetch_photos.py
Результат: static/photos/<ключ>-<n>.jpg и data/photos.json. Во время работы робота сеть не нужна."""
import html
import io
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "static", "photos")
PER_KEY = 8
UA = "GermanySegodnyaPhotoLibrary/1.0 (news site; contact via site)"

# что ищем: города (виды, достопримечательности) и рубрики (обобщённые сюжеты без узнаваемых людей)
QUERIES = {
    "germany": ["Reichstag building Berlin", "Brandenburger Tor", "Deutschland Landschaft Rhein"],
    "hamburg": ["Hamburg Speicherstadt", "Hamburg Elbphilharmonie", "Hamburg Binnenalster"],
    "berlin": ["Berlin Fernsehturm", "Berlin Spree skyline", "Berlin Gendarmenmarkt"],
    "muenchen": ["München Marienplatz", "München Frauenkirche", "München Englischer Garten"],
    "koeln": ["Köln Dom Rhein", "Köln Altstadt Rhein", "Köln Hohenzollernbrücke"],
    "frankfurt": ["Frankfurt am Main skyline", "Frankfurt Römerberg", "Frankfurt Main Eiserner Steg"],
    "duesseldorf": ["Düsseldorf Medienhafen", "Düsseldorf Rheinufer Altstadt", "Düsseldorf Königsallee"],
    "stuttgart": ["Stuttgart Schlossplatz", "Stuttgart Neues Schloss", "Stuttgart panorama"],
    "hannover": ["Hannover Neues Rathaus", "Hannover Maschsee", "Hannover Herrenhausen"],
    "nuernberg": ["Nürnberg Altstadt Pegnitz", "Nürnberg Kaiserburg", "Nürnberg Hauptmarkt"],
    "leipzig": ["Leipzig Augustusplatz", "Leipzig Markt Altes Rathaus", "Leipzig Hauptbahnhof"],
    "dresden": ["Dresden Frauenkirche", "Dresden Elbe Altstadt", "Dresden Zwinger"],
    "bremen": ["Bremen Marktplatz Rathaus", "Bremen Schnoor", "Bremen Weser Schlachte"],
    "dortmund": ["Dortmund Phoenix-See", "Dortmund U-Turm", "Dortmund Innenstadt"],
    "essen": ["Essen Zeche Zollverein", "Essen Baldeneysee", "Essen Innenstadt"],
    # рубрики: подходят к любому городу
    "cat-transport": ["ICE Deutsche Bahn train", "S-Bahn Deutschland Zug", "Autobahn Deutschland Verkehr"],
    "cat-finansy": ["Frankfurt Börse Bulle", "Euro Banknoten Münzen", "Europäische Zentralbank Frankfurt"],
    "cat-mir": ["Globe world map", "Europäisches Parlament Straßburg", "Vereinte Nationen Genf Flaggen"],
    "cat-zhilye": ["Altbau Wohnhaus Deutschland", "Wohnhäuser Fassade Deutschland"],
    "cat-bezopasnost": ["Polizei Deutschland Streifenwagen", "Feuerwehr Deutschland Löschfahrzeug"],
    "cat-zdorovye": ["Krankenhaus Deutschland Gebäude", "Apotheke Deutschland Schild"],
    "cat-sport": ["Fußballstadion Deutschland", "Allianz Arena"],
    "cat-sobytiya": ["Weihnachtsmarkt Deutschland", "Konzert Bühne Deutschland"],
    "cat-rabota": ["Bürogebäude Deutschland", "Industrie Fabrik Deutschland"],
    "cat-dokumenty": ["Bundesverfassungsgericht Karlsruhe", "Rathaus Bürgeramt Deutschland"],
}

OK_LICENSES = re.compile(r"^(cc0|public domain|pd|cc by(-sa)? \d)", re.I)


def get(url, binary=False):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    return data if binary else json.loads(data)


def clean(s):
    s = re.sub(r"<[^>]+>", "", html.unescape(s or "")).strip()
    return re.sub(r"\s+", " ", s)[:80]


def search(q, n=20):
    params = {"action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": n,
              "gsrsearch": f'{q} incategory:"Quality_images" filetype:bitmap',
              "prop": "imageinfo", "iiprop": "url|size|extmetadata|mime", "iiurlwidth": 1600}
    res = get("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params))
    pages = sorted(res.get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
    out = []
    for p in pages:
        ii = (p.get("imageinfo") or [{}])[0]
        md = ii.get("extmetadata", {})
        lic = clean(md.get("LicenseShortName", {}).get("value"))
        if not OK_LICENSES.match(lic) or ii.get("mime") != "image/jpeg":
            continue
        w, h = ii.get("width", 0), ii.get("height", 0)
        if w < 1600 or w < h * 1.25:  # только горизонтальные и крупные
            continue
        out.append({"title": p["title"], "thumb": ii.get("thumburl") or ii["url"], "page": ii.get("descriptionurl"),
                    "author": clean(md.get("Artist", {}).get("value")) or "Wikimedia Commons",
                    "license": lic, "license_url": md.get("LicenseUrl", {}).get("value", "")})
    return out


def save_jpg(raw, path):
    im = Image.open(io.BytesIO(raw)).convert("RGB")
    W, H = 1600, 900
    s = max(W / im.width, H / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    x, y = (im.width - W) // 2, (im.height - H) // 2
    im.crop((x, y, x + W, y + H)).save(path, "JPEG", quality=80, optimize=True, progressive=True)


def main(only=None):
    os.makedirs(OUT, exist_ok=True)
    lib_path = os.path.join(ROOT, "data", "photos.json")
    lib = json.load(open(lib_path, encoding="utf-8")) if os.path.exists(lib_path) else {}
    for key, qs in QUERIES.items():
        if only and key not in only:
            continue
        got, seen = [], set()
        per_q = max(2, PER_KEY // len(qs) + 1)
        for q in qs:
            try:
                cands = search(q)
            except Exception as e:
                print("!", key, q, e)
                continue
            for c in cands[:per_q]:
                if c["title"] in seen or len(got) >= PER_KEY:
                    continue
                fn = f"{key}-{len(got) + 1}.jpg"
                try:
                    save_jpg(get(c["thumb"], True), os.path.join(OUT, fn))
                except Exception as e:
                    print("!", c["title"], e)
                    continue
                seen.add(c["title"])
                got.append({"file": fn, "author": c["author"], "license": c["license"],
                            "license_url": c["license_url"], "page": c["page"]})
                time.sleep(0.5)
            time.sleep(1)
        if got:
            lib[key] = got
        print(f"{key:16} {len(got)} фото")
    json.dump(lib, open(lib_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(set(sys.argv[1:]) or None)
