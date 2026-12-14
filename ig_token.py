# -*- coding: utf-8 -*-
"""Подключить Instagram к роботу Reels (один раз, на своём ПК).

1. Положите рядом файл ig.txt из трёх строк: App ID, App Secret, токен из Graph API Explorer.
2. python ig_token.py
Скрипт получает вечный токен страницы Facebook, находит ваш Instagram-аккаунт,
записывает секреты IG_USER_ID, IG_ACCESS_TOKEN и FB_PAGE_ID (для Facebook Reels) в GitHub (нужен gh, вход уже выполнен) и удаляет ig.txt."""
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request

G = "https://graph.facebook.com/v23.0"
REPO = os.environ.get("REPO", "qqweqweqwe226-design/germany-segodnya")


def get(path, **p):
    with urllib.request.urlopen(f"{G}/{path}?" + urllib.parse.urlencode(p), timeout=30) as r:
        return json.loads(r.read().decode())


here = os.path.dirname(os.path.abspath(__file__))
f = os.path.join(here, "ig.txt")
lines = [l.strip().lstrip("﻿") for l in open(f, encoding="utf-8-sig") if l.strip()]
if len(lines) < 3:
    sys.exit("В ig.txt нужно 3 строки: App ID, App Secret, токен")
app_id, secret, short = lines[:3]
long_user = get("oauth/access_token", grant_type="fb_exchange_token", client_id=app_id,
                client_secret=secret, fb_exchange_token=short)["access_token"]
pages = get("me/accounts", fields="name,access_token,instagram_business_account{username}", access_token=long_user)["data"]
found = [p for p in pages if p.get("instagram_business_account")]
if not found:
    sys.exit("Не найдена страница Facebook со связанным Instagram (профессиональный аккаунт). Свяжите их и повторите.")
p = found[0]
ig = p["instagram_business_account"]
print(f"Страница: {p['name']}  →  Instagram: @{ig.get('username')}")
for name, val in (("IG_USER_ID", ig["id"]), ("IG_ACCESS_TOKEN", p["access_token"]), ("FB_PAGE_ID", p["id"])):
    subprocess.run(["gh", "secret", "set", name, "-R", REPO], input=val.encode(), check=True)
    print("секрет записан:", name)
os.remove(f)
print("Готово, ig.txt удалён. Токен страницы бессрочный.")
