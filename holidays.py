# -*- coding: utf-8 -*-
"""«Праздники <год> в <городе>»: выходные дни по земле, считаются по закону (без ИИ, без ошибок).
Такой пост сохраняют и пересылают, его ищут в декабре и январе. Публикуется раз в год (с 14 декабря)
в каждый канал + страница на telegra.ph для поиска Google."""
import datetime as dt

STATE_OF = {"hamburg": "HH", "berlin": "BE", "muenchen": "BY", "nuernberg": "BY", "koeln": "NW", "duesseldorf": "NW",
            "dortmund": "NW", "essen": "NW", "frankfurt": "HE", "stuttgart": "BW", "hannover": "NI", "leipzig": "SN",
            "dresden": "SN", "bremen": "HB", "germany": None}
LAND = {"HH": "Гамбург", "BE": "Берлин", "BY": "Бавария", "NW": "Северный Рейн-Вестфалия", "HE": "Гессен",
        "BW": "Баден-Вюртемберг", "NI": "Нижняя Саксония", "SN": "Саксония", "HB": "Бремен"}
WD = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]


def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return dt.date(y, month, day)


def holidays(year, land):
    E = easter(year)
    D = dt.date
    hs = [(D(year, 1, 1), "Новый год (Neujahr)", None),
          (D(year, 1, 6), "Богоявление (Heilige Drei Könige)", {"BW", "BY", "ST"}),
          (D(year, 3, 8), "Международный женский день (Frauentag)", {"BE", "MV"}),
          (E - dt.timedelta(2), "Страстная пятница (Karfreitag)", None),
          (E + dt.timedelta(1), "Пасхальный понедельник (Ostermontag)", None),
          (D(year, 5, 1), "День труда (Tag der Arbeit)", None),
          (E + dt.timedelta(39), "Вознесение (Christi Himmelfahrt)", None),
          (E + dt.timedelta(50), "Духов понедельник (Pfingstmontag)", None),
          (E + dt.timedelta(60), "Праздник Тела Христова (Fronleichnam)", {"BW", "BY", "HE", "NW", "RP", "SL"}),
          (D(year, 10, 3), "День германского единства (Tag der Deutschen Einheit)", None),
          (D(year, 10, 31), "День Реформации (Reformationstag)", {"BB", "HB", "HH", "MV", "NI", "SN", "ST", "SH", "TH"}),
          (D(year, 11, 1), "День всех святых (Allerheiligen)", {"BW", "BY", "NW", "RP", "SL"}),
          (D(year, 12, 25), "Рождество (1. Weihnachtstag)", None),
          (D(year, 12, 26), "Второй день Рождества (2. Weihnachtstag)", None)]
    # Buß- und Bettag: среда перед 23 ноября, только Саксония
    bb = D(year, 11, 22)
    while bb.weekday() != 2:
        bb -= dt.timedelta(1)
    hs.append((bb, "День покаяния и молитвы (Buß- und Bettag)", {"SN"}))
    out = [(d, n) for d, n, only in hs if only is None or (land and land in only)]
    return sorted(out)


def fmt(d):
    return f"{d.day} {MONTHS[d.month - 1]}, {WD[d.weekday()]}"


def text(key, year, city_prep):
    land = STATE_OF.get(key)
    hs = holidays(year, land)
    long = [d for d, _ in hs if d.weekday() in (0, 4)]
    where = "по всей Германии" if land is None else f"в {city_prep}"
    lines = [f"• {fmt(d)}: {n}" for d, n in hs]
    note = ""
    if key == "muenchen":
        note = "\nВ Мюнхене выходной ещё 15 августа (Mariä Himmelfahrt)."
    if key == "germany":
        note = "\nВ некоторых землях есть дополнительные праздники: их мы публикуем в каналах городов."
    work = sum(1 for d, _ in hs if d.weekday() < 5)
    return (f"🗓 <b>Праздники {year} {where}</b>\n\n" + "\n".join(lines) + note +
            f"\n\nИз них на будни выпадает {work}, а длинных выходных (праздник в пятницу или понедельник) будет {len(long)}. "
            "Сохраните, чтобы планировать отпуск.")
