# -*- coding: utf-8 -*-
"""Запускать на компьютере в папке skript (рядом с setka.py, state.json, setka.session),
когда setka.py уже закончил работу (одну сессию нельзя запускать дважды одновременно).

Что делает:
  1) добавляет вашего бота админом во все каналы сетки (право публиковать, редактировать и удалять посты);
  2) записывает cities.json — его нужно положить в папку data/ репозитория на GitHub.

Запуск (PowerShell):
  $env:TG_API_ID="32210036"; $env:TG_API_HASH="ваш_api_hash"; python podklyuchit_bota.py @имя_вашего_бота
"""
import asyncio
import json
import os
import sys

from telethon import TelegramClient, types

HERE = os.path.dirname(os.path.abspath(__file__))


async def main():
    bot = (sys.argv[1] if len(sys.argv) > 1 else input("Юзернейм бота (например @hamburg_news_bot): ")).strip()
    api_id = int(os.environ.get("TG_API_ID") or input("api_id: "))
    api_hash = os.environ.get("TG_API_HASH") or input("api_hash: ")
    with open(os.path.join(HERE, "state.json"), encoding="utf-8") as f:
        state = json.load(f)
    client = TelegramClient(os.path.join(HERE, "setka"), api_id, api_hash)
    await client.start()
    bot_ent = await client.get_entity(bot)
    out = {}
    for key, rec in state.items():
        if not isinstance(rec, dict) or not isinstance(rec.get("channel"), dict) or "id" not in rec["channel"]:
            continue
        ch, chat = rec["channel"], rec.get("chat") or {}
        entity = await client.get_entity(types.PeerChannel(ch["id"]))
        try:
            await client.edit_admin(entity, bot_ent, is_admin=True, post_messages=True, edit_messages=True,
                                    delete_messages=True, title="Новости")
            status = "бот добавлен"
        except Exception as e:
            status = f"ОШИБКА: {e}"
        username = getattr(entity, "username", None) or ch.get("username")
        link = f"https://t.me/{username}" if username else ch.get("invite", "")
        chat_link = f"https://t.me/{chat['username']}" if chat.get("username") else chat.get("invite", "")
        out[key] = {"chat_id": f"@{username}" if username else f"-100{ch['id']}", "channel_link": link, "chat": chat_link}
        print(f"{key:12} {link:40} {status}")
        await asyncio.sleep(2)
    path = os.path.join(HERE, "cities.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"\nГотово. Файл {path} загрузите в папку data/ репозитория на GitHub (замените старый).")
    await client.disconnect()


asyncio.run(main())
