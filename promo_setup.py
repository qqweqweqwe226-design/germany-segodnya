# -*- coding: utf-8 -*-
"""Один раз на компьютере, в папке skript (рядом с setka.py, state.json, setka.session).
Запускать, когда setka.py и podklyuchit_bota.py не работают (одну сессию нельзя открыть дважды).

Что делает:
  1) делает вашего бота админом во всех 15 чатах (чтобы он приветствовал новичков и убирал старые приветствия);
  2) создаёт общую папку Telegram «Германия сегодня» со всеми каналами и чатами и получает ссылку t.me/addlist/…;
  3) пишет promo_links.json — загрузите его в папку data/ репозитория на GitHub.

Запуск (PowerShell):
  $env:TG_API_ID="32210036"; $env:TG_API_HASH="ваш_api_hash"; python promo_setup.py @имя_вашего_бота
"""
import asyncio
import json
import os
import sys

from telethon import TelegramClient, functions, types

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDER = "Германия сегодня"


def title_obj(text):
    """В новых версиях Telethon название папки — TextWithEntities, в старых — строка."""
    if hasattr(types, "TextWithEntities"):
        try:
            types.DialogFilterChatlist(id=2, title=types.TextWithEntities(text, []), pinned_peers=[], include_peers=[])
            return types.TextWithEntities(text, [])
        except TypeError:
            pass
    return text


def plain(t):
    return getattr(t, "text", t)


async def main():
    bot = (sys.argv[1] if len(sys.argv) > 1 else input("Юзернейм бота (например @hamburg_news_bot): ")).strip()
    api_id = int(os.environ.get("TG_API_ID") or input("api_id: "))
    api_hash = os.environ.get("TG_API_HASH") or input("api_hash: ")
    with open(os.path.join(HERE, "state.json"), encoding="utf-8") as f:
        state = json.load(f)
    client = TelegramClient(os.path.join(HERE, "setka"), api_id, api_hash)
    await client.start()
    bot_ent = await client.get_entity(bot)

    groups, peers = {}, []
    for key, rec in state.items():
        if not isinstance(rec, dict):
            continue
        ch, chat = rec.get("channel") or {}, rec.get("chat") or {}
        if "id" in ch:
            peers.append(await client.get_input_entity(types.PeerChannel(ch["id"])))
        if "id" not in chat:
            continue
        g = await client.get_entity(types.PeerChannel(chat["id"]))
        peers.append(await client.get_input_entity(g))
        try:
            await client.edit_admin(g, bot_ent, is_admin=True, delete_messages=True, pin_messages=True,
                                    invite_users=True, change_info=False, ban_users=False,
                                    add_admins=False, anonymous=False, manage_call=False, title="Помощник")
            status = "бот — админ чата"
        except Exception as e:
            status = f"ОШИБКА: {e}"
        groups[key] = int(f"-100{chat['id']}")
        print(f"{key:12} {status}")
        await asyncio.sleep(2)

    # --- общая папка ---
    folder = ""
    try:
        res = await client(functions.messages.GetDialogFiltersRequest())
        existing = getattr(res, "filters", res)
        mine = next((f for f in existing if isinstance(f, types.DialogFilterChatlist) and plain(f.title) == FOLDER), None)
        if mine:
            fid = mine.id
        else:
            used = {getattr(f, "id", 0) for f in existing}
            fid = next(i for i in range(2, 256) if i not in used)
        await client(functions.messages.UpdateDialogFilterRequest(
            id=fid, filter=types.DialogFilterChatlist(id=fid, title=title_obj(FOLDER), pinned_peers=[],
                                                      include_peers=peers[:100], emoticon="📰")))
        inv = await client(functions.chatlists.GetExportedInvitesRequest(chatlist=types.InputChatlistDialogFilter(fid)))
        if inv.invites:
            folder = inv.invites[0].url
        else:
            r = await client(functions.chatlists.ExportChatlistInviteRequest(
                chatlist=types.InputChatlistDialogFilter(fid), title=FOLDER, peers=peers[:100]))
            folder = r.invite.url
        print(f"\nПапка: {folder}")
    except Exception as e:
        print(f"\nПапку создать не удалось ({e}). Можно вручную: Настройки → Папки → Создать → добавить каналы и чаты "
              "→ «Поделиться папкой», и вписать ссылку в promo_links.json в поле folder.")

    out = {"folder": folder, "groups": groups}
    path = os.path.join(HERE, "promo_links.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"\nГотово. Файл {path} загрузите в папку data/ репозитория на GitHub.")
    await client.disconnect()


asyncio.run(main())
