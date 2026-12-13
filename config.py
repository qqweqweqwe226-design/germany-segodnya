# -*- coding: utf-8 -*-
"""Настройки сетки «… сегодня»: города, источники, языки сайта.
Ссылки на чаты и юзернеймы каналов берутся из data/cities.json (его пишет podklyuchit_bota.py),
а если файла нет, из значений по умолчанию ниже."""

SITE_NAME = "Германия сегодня"

# key, ру-название, предложный падеж, немецкое название (для поиска), широта, долгота, ключевые слова для фильтра региональных лент
CITIES = [
    ("germany",     "Германия",    "Германии",     "Deutschland", 51.16570, 10.45153, []),
    ("hamburg",     "Гамбург",     "Гамбурге",     "Hamburg",     53.55073, 9.99302,  ["Hamburg"]),
    ("berlin",      "Берлин",      "Берлине",      "Berlin",      52.52000, 13.40495, ["Berlin"]),
    ("muenchen",    "Мюнхен",      "Мюнхене",      "München",     48.13743, 11.57549, ["München", "Muenchen"]),
    ("koeln",       "Кёльн",       "Кёльне",       "Köln",        50.93753, 6.96028,  ["Köln", "Koeln"]),
    ("frankfurt",   "Франкфурт",   "Франкфурте",   "Frankfurt",   50.11092, 8.68213,  ["Frankfurt"]),
    ("duesseldorf", "Дюссельдорф", "Дюссельдорфе", "Düsseldorf",  51.22172, 6.77616,  ["Düsseldorf", "Duesseldorf"]),
    ("stuttgart",   "Штутгарт",    "Штутгарте",    "Stuttgart",   48.77845, 9.18001,  ["Stuttgart"]),
    ("hannover",    "Ганновер",    "Ганновере",    "Hannover",    52.37589, 9.73201,  ["Hannover"]),
    ("nuernberg",   "Нюрнберг",    "Нюрнберге",    "Nürnberg",    49.45203, 11.07675, ["Nürnberg", "Nuernberg"]),
    ("leipzig",     "Лейпциг",     "Лейпциге",     "Leipzig",     51.33970, 12.37307, ["Leipzig"]),
    ("dresden",     "Дрезден",     "Дрездене",     "Dresden",     51.05041, 13.73726, ["Dresden"]),
    ("bremen",      "Бремен",      "Бремене",      "Bremen",      53.07930, 8.80169,  ["Bremen"]),
    ("dortmund",    "Дортмунд",    "Дортмунде",    "Dortmund",    51.51359, 7.46530,  ["Dortmund"]),
    ("essen",       "Эссен",       "Эссене",       "Essen",       51.45657, 7.01228,  ["Essen"]),
]
CITY = {c[0]: c for c in CITIES}


def gnews(q):
    from urllib.parse import quote
    return f"https://news.google.com/rss/search?q={quote(q)}&hl=de&gl=DE&ceid=DE:de"


# Источники: Google News по каждому городу + региональные общественные СМИ.
# Если лента недоступна, она просто пропускается. Добавлять можно любые RSS.
FEEDS = {
    "germany": [
        "https://www.tagesschau.de/xml/rss2/",
        gnews("Deutschland when:1d"),
        gnews("(Bürgergeld OR Kindergeld OR Mindestlohn OR Deutschlandticket OR Einbürgerung OR Aufenthaltstitel OR Rente OR Krankenkasse) when:2d"),
    ],
    "hamburg": ["https://www.ndr.de/nachrichten/hamburg/index-rss.xml"],
    "hannover": ["https://www.ndr.de/nachrichten/niedersachsen/index-rss.xml"],
    "bremen": ["https://www.ndr.de/nachrichten/niedersachsen/index-rss.xml"],
    "berlin": ["https://www.rbb24.de/aktuell/index.xml/feed=rss.xml"],
    "frankfurt": ["https://www.hessenschau.de/index.rss"],
    "leipzig": ["https://www.mdr.de/nachrichten/sachsen/index-rss.xml"],
    "dresden": ["https://www.mdr.de/nachrichten/sachsen/index-rss.xml"],
    "koeln": ["https://www1.wdr.de/nachrichten/uebersicht-nachrichten-100.feed"],
    "duesseldorf": ["https://www1.wdr.de/nachrichten/uebersicht-nachrichten-100.feed"],
    "dortmund": ["https://www1.wdr.de/nachrichten/uebersicht-nachrichten-100.feed"],
    "essen": ["https://www1.wdr.de/nachrichten/uebersicht-nachrichten-100.feed"],
}
for _c in CITIES[1:]:
    FEEDS.setdefault(_c[0], []).append(gnews(f'"{_c[3]}" when:1d'))

WEEKEND_QUERY = '"{city}" (Wochenende OR Veranstaltungen OR Tipps OR Weihnachtsmarkt OR Konzert OR Ausstellung) when:3d'

# Сколько новостей в одном запуске (запусков 4 в день)
PER_RUN = {"germany": 3}
PER_RUN_DEFAULT = 2
CANDIDATES_PER_CITY = 8
CITIES_PER_GEMINI_CALL = 5

# ---------- Языки сайта ----------
# Основной язык (корень сайта, он же язык Telegram). Остальные лежат в /<код>/.
MAIN_LANG = "ru"
# Порядок важен: при нехватке лимита Gemini переводятся первые языки.
# Добавить язык: вписать код сюда и строку в UI ниже (можно на английском, если нет перевода).
LANGS = ["ru", "uk", "de", "en", "tr", "ar", "pl", "ro", "fa", "es", "it", "vi", "el", "hr", "sr", "bg", "fr", "ku"]
RTL = {"ar", "fa"}

UI = {
    #      название языка, название сайта, «Подписаться в Telegram», «Источник», «Читать в источнике», «Все города», «Последние новости», «Новости»
    "ru": ("Оригинал", "Германия сегодня", "Подписаться в Telegram", "Источник", "Читать в источнике", "Все города", "Последние новости", "Новости"),
    "uk": ("Українська", "Німеччина сьогодні", "Підписатися в Telegram", "Джерело", "Читати в джерелі", "Усі міста", "Останні новини", "Новини"),
    "de": ("Deutsch", "Deutschland heute", "Auf Telegram abonnieren", "Quelle", "Zur Quelle", "Alle Städte", "Neueste Nachrichten", "Nachrichten"),
    "en": ("English", "Germany Today", "Subscribe on Telegram", "Source", "Read at source", "All cities", "Latest news", "News"),
    "tr": ("Türkçe", "Bugün Almanya", "Telegram'da abone ol", "Kaynak", "Kaynakta oku", "Tüm şehirler", "Son haberler", "Haberler"),
    "ar": ("العربية", "ألمانيا اليوم", "اشترك في تيليجرام", "المصدر", "اقرأ في المصدر", "كل المدن", "آخر الأخبار", "أخبار"),
    "pl": ("Polski", "Niemcy dziś", "Subskrybuj na Telegramie", "Źródło", "Czytaj w źródle", "Wszystkie miasta", "Najnowsze wiadomości", "Wiadomości"),
    "ro": ("Română", "Germania azi", "Abonează-te pe Telegram", "Sursa", "Citește la sursă", "Toate orașele", "Ultimele știri", "Știri"),
    "fa": ("فارسی", "آلمان امروز", "عضویت در تلگرام", "منبع", "خواندن در منبع", "همه شهرها", "آخرین اخبار", "اخبار"),
    "es": ("Español", "Alemania hoy", "Suscríbete en Telegram", "Fuente", "Leer en la fuente", "Todas las ciudades", "Últimas noticias", "Noticias"),
    "it": ("Italiano", "Germania oggi", "Iscriviti su Telegram", "Fonte", "Leggi alla fonte", "Tutte le città", "Ultime notizie", "Notizie"),
    "vi": ("Tiếng Việt", "Nước Đức hôm nay", "Theo dõi trên Telegram", "Nguồn", "Đọc tại nguồn", "Tất cả thành phố", "Tin mới nhất", "Tin tức"),
    "el": ("Ελληνικά", "Η Γερμανία σήμερα", "Εγγραφή στο Telegram", "Πηγή", "Διαβάστε στην πηγή", "Όλες οι πόλεις", "Τελευταία νέα", "Ειδήσεις"),
    "hr": ("Hrvatski", "Njemačka danas", "Pretplati se na Telegramu", "Izvor", "Pročitaj u izvoru", "Svi gradovi", "Najnovije vijesti", "Vijesti"),
    "sr": ("Srpski", "Nemačka danas", "Pretplati se na Telegramu", "Izvor", "Pročitaj u izvoru", "Svi gradovi", "Najnovije vesti", "Vesti"),
    "bg": ("Български", "Германия днес", "Абонирай се в Telegram", "Източник", "Прочети в източника", "Всички градове", "Последни новини", "Новини"),
    "fr": ("Français", "L'Allemagne aujourd'hui", "S'abonner sur Telegram", "Source", "Lire à la source", "Toutes les villes", "Dernières nouvelles", "Actualités"),
    "ku": ("Kurdî", "Almanya îro", "Li Telegramê bibe endam", "Çavkanî", "Li çavkaniyê bixwîne", "Hemû bajar", "Nûçeyên dawî", "Nûçe"),
}

# Названия городов на языках с другим алфавитом (для остальных берётся немецкое)
CITY_NAMES = {
    "uk": {"germany": "Німеччина", "hamburg": "Гамбург", "berlin": "Берлін", "muenchen": "Мюнхен", "koeln": "Кельн", "frankfurt": "Франкфурт", "duesseldorf": "Дюссельдорф", "stuttgart": "Штутгарт", "hannover": "Ганновер", "nuernberg": "Нюрнберг", "leipzig": "Лейпциг", "dresden": "Дрезден", "bremen": "Бремен", "dortmund": "Дортмунд", "essen": "Ессен"},
    "bg": {"germany": "Германия", "hamburg": "Хамбург", "berlin": "Берлин", "muenchen": "Мюнхен", "koeln": "Кьолн", "frankfurt": "Франкфурт", "duesseldorf": "Дюселдорф", "stuttgart": "Щутгарт", "hannover": "Хановер", "nuernberg": "Нюрнберг", "leipzig": "Лайпциг", "dresden": "Дрезден", "bremen": "Бремен", "dortmund": "Дортмунд", "essen": "Есен"},
    "ar": {"germany": "ألمانيا", "hamburg": "هامبورغ", "berlin": "برلين", "muenchen": "ميونخ", "koeln": "كولونيا", "frankfurt": "فرانكفورت", "duesseldorf": "دوسلدورف", "stuttgart": "شتوتغارت", "hannover": "هانوفر", "nuernberg": "نورنبرغ", "leipzig": "لايبزيغ", "dresden": "دريسدن", "bremen": "بريمن", "dortmund": "دورتموند", "essen": "إيسن"},
    "fa": {"germany": "آلمان", "hamburg": "هامبورگ", "berlin": "برلین", "muenchen": "مونیخ", "koeln": "کلن", "frankfurt": "فرانکفورت", "duesseldorf": "دوسلدورف", "stuttgart": "اشتوتگارت", "hannover": "هانوفر", "nuernberg": "نورنبرگ", "leipzig": "لایپزیگ", "dresden": "درسدن", "bremen": "برمن", "dortmund": "دورتموند", "essen": "اسن"},
    "el": {"germany": "Γερμανία", "hamburg": "Αμβούργο", "berlin": "Βερολίνο", "muenchen": "Μόναχο", "koeln": "Κολωνία", "frankfurt": "Φρανκφούρτη", "duesseldorf": "Ντίσελντορφ", "stuttgart": "Στουτγάρδη", "hannover": "Ανόβερο", "nuernberg": "Νυρεμβέργη", "leipzig": "Λειψία", "dresden": "Δρέσδη", "bremen": "Βρέμη", "dortmund": "Ντόρτμουντ", "essen": "Έσσεν"},
    "en": {"germany": "Germany", "muenchen": "Munich", "koeln": "Cologne", "nuernberg": "Nuremberg"},
    "de": {"germany": "Deutschland"},
}


# Родительный падеж для заголовков «Новости Гамбурга»
GEN = {"germany": "Германии", "hamburg": "Гамбурга", "berlin": "Берлина", "muenchen": "Мюнхена", "koeln": "Кёльна",
       "frankfurt": "Франкфурта", "duesseldorf": "Дюссельдорфа", "stuttgart": "Штутгарта", "hannover": "Ганновера",
       "nuernberg": "Нюрнберга", "leipzig": "Лейпцига", "dresden": "Дрездена", "bremen": "Бремена",
       "dortmund": "Дортмунда", "essen": "Эссена"}

# Рубрики: ключ (латиницей, для URL) → название на языках (нет перевода → английский)
CATS = {
    "gorod":      {"ru": "Город", "uk": "Місто", "de": "Stadt", "en": "City", "tr": "Şehir", "ar": "المدينة", "pl": "Miasto"},
    "transport":  {"ru": "Транспорт", "uk": "Транспорт", "de": "Verkehr", "en": "Transport", "tr": "Ulaşım", "ar": "المواصلات", "pl": "Transport"},
    "zhilye":     {"ru": "Жильё", "uk": "Житло", "de": "Wohnen", "en": "Housing", "tr": "Konut", "ar": "السكن", "pl": "Mieszkanie"},
    "rabota":     {"ru": "Работа", "uk": "Робота", "de": "Arbeit", "en": "Jobs", "tr": "İş", "ar": "العمل", "pl": "Praca"},
    "dokumenty":  {"ru": "Документы и законы", "uk": "Документи і закони", "de": "Behörden & Gesetze", "en": "Documents & law", "tr": "Belgeler ve yasalar", "ar": "الوثائق والقوانين", "pl": "Dokumenty i prawo"},
    "dengi":      {"ru": "Деньги и цены", "uk": "Гроші та ціни", "de": "Geld & Preise", "en": "Money & prices", "tr": "Para ve fiyatlar", "ar": "المال والأسعار", "pl": "Pieniądze i ceny"},
    "sobytiya":   {"ru": "Афиша", "uk": "Афіша", "de": "Veranstaltungen", "en": "Events", "tr": "Etkinlikler", "ar": "فعاليات", "pl": "Wydarzenia"},
    "bezopasnost": {"ru": "Происшествия", "uk": "Події", "de": "Polizei & Sicherheit", "en": "Safety", "tr": "Güvenlik", "ar": "الأمن", "pl": "Bezpieczeństwo"},
    "zdorovye":   {"ru": "Здоровье", "uk": "Здоров'я", "de": "Gesundheit", "en": "Health", "tr": "Sağlık", "ar": "الصحة", "pl": "Zdrowie"},
    "obshchestvo": {"ru": "Общество", "uk": "Суспільство", "de": "Gesellschaft", "en": "Society", "tr": "Toplum", "ar": "المجتمع", "pl": "Społeczeństwo"},
    "sport":      {"ru": "Спорт", "uk": "Спорт", "de": "Sport", "en": "Sport", "tr": "Spor", "ar": "الرياضة", "pl": "Sport"},
    "mir":        {"ru": "Мир", "uk": "Світ", "de": "Welt", "en": "World", "tr": "Dünya", "ar": "العالم", "pl": "Świat"},
    "finansy":    {"ru": "Финансы", "uk": "Фінанси", "de": "Finanzen", "en": "Finance", "tr": "Finans", "ar": "المال", "pl": "Finanse"},
}


def cat_name(cat, lang):
    c = CATS.get(cat) or CATS["gorod"]
    return c.get(lang) or c["en"]


# Остальные строки интерфейса (нет перевода → английский)
T = {
    "ru": {"today": "Сегодня", "yesterday": "Вчера", "updated": "Обновлено", "search": "Поиск", "search_ph": "Найти новость, город, тему…",
           "weather": "Погода", "main": "Главное", "more": "Все новости", "archive": "Архив по дням", "topics": "Рубрики",
           "share": "Поделиться", "copy": "Копировать ссылку", "copied": "Ссылка скопирована", "network": "Все каналы сети",
           "net_lead": "Свежие новости каждого города Германии прямо в Telegram. Выберите свой город.",
           "chat": "Чат города", "join": "Вступить", "tg_cta": "Новости города и утренняя погода в Telegram", "tg_sub": "Подписаться",
           "about": "О проекте", "all": "Все", "nores": "Ничего не найдено", "news_of": "Новости {g} сегодня",
           "news_of_desc": "Свежие новости {g}: город, транспорт, погода, документы, события. Обновляется несколько раз в день.",
           "day_title": "Новости {g} за {d}", "close": "Закрыть", "min": "мин назад", "hrs": "ч назад", "read_tg": "Читать в Telegram"},
    "uk": {"today": "Сьогодні", "yesterday": "Вчора", "updated": "Оновлено", "search": "Пошук", "search_ph": "Знайти новину, місто, тему…",
           "weather": "Погода", "main": "Головне", "more": "Усі новини", "archive": "Архів за днями", "topics": "Рубрики",
           "share": "Поділитися", "copy": "Копіювати посилання", "copied": "Посилання скопійовано", "network": "Усі канали мережі",
           "net_lead": "Свіжі новини кожного міста Німеччини просто в Telegram. Оберіть своє місто.",
           "chat": "Чат міста", "join": "Приєднатися", "tg_cta": "Новини міста та ранкова погода в Telegram", "tg_sub": "Підписатися",
           "about": "Про проєкт", "all": "Усі", "nores": "Нічого не знайдено", "news_of": "Новини: {g} сьогодні",
           "news_of_desc": "Свіжі новини: {g}. Місто, транспорт, погода, документи, події.", "day_title": "Новини: {g}, {d}",
           "close": "Закрити", "min": "хв тому", "hrs": "год тому", "read_tg": "Читати в Telegram"},
    "de": {"today": "Heute", "yesterday": "Gestern", "updated": "Aktualisiert", "search": "Suche", "search_ph": "Nachricht, Stadt, Thema suchen…",
           "weather": "Wetter", "main": "Top-Themen", "more": "Alle Nachrichten", "archive": "Archiv nach Tagen", "topics": "Rubriken",
           "share": "Teilen", "copy": "Link kopieren", "copied": "Link kopiert", "network": "Alle Kanäle",
           "net_lead": "Aktuelle Nachrichten aus jeder Stadt in Deutschland direkt auf Telegram. Wähle deine Stadt.",
           "chat": "Stadt-Chat", "join": "Beitreten", "tg_cta": "Stadtnachrichten und Morgenwetter auf Telegram", "tg_sub": "Abonnieren",
           "about": "Über uns", "all": "Alle", "nores": "Nichts gefunden", "news_of": "{g} aktuell: Nachrichten heute",
           "news_of_desc": "Aktuelle Nachrichten aus {g}: Stadt, Verkehr, Wetter, Behörden, Veranstaltungen.", "day_title": "Nachrichten {g} vom {d}",
           "close": "Schließen", "min": "Min.", "hrs": "Std.", "read_tg": "Auf Telegram lesen"},
    "en": {"today": "Today", "yesterday": "Yesterday", "updated": "Updated", "search": "Search", "search_ph": "Search news, city, topic…",
           "weather": "Weather", "main": "Top stories", "more": "All news", "archive": "Archive by day", "topics": "Topics",
           "share": "Share", "copy": "Copy link", "copied": "Link copied", "network": "All channels",
           "net_lead": "Fresh news from every German city right in Telegram. Pick your city.",
           "chat": "City chat", "join": "Join", "tg_cta": "City news and morning weather on Telegram", "tg_sub": "Subscribe",
           "about": "About", "all": "All", "nores": "Nothing found", "news_of": "{g} news today",
           "news_of_desc": "Latest news from {g}: city, transport, weather, paperwork, events. Updated several times a day.",
           "day_title": "{g} news, {d}", "close": "Close", "min": "min ago", "hrs": "h ago", "read_tg": "Read on Telegram"},
    "tr": {"today": "Bugün", "yesterday": "Dün", "updated": "Güncellendi", "search": "Ara", "search_ph": "Haber, şehir, konu ara…",
           "weather": "Hava durumu", "main": "Öne çıkanlar", "more": "Tüm haberler", "archive": "Günlük arşiv", "topics": "Konular",
           "share": "Paylaş", "copy": "Bağlantıyı kopyala", "copied": "Bağlantı kopyalandı", "network": "Tüm kanallar",
           "net_lead": "Almanya'nın her şehrinden güncel haberler Telegram'da. Şehrini seç.",
           "chat": "Şehir sohbeti", "join": "Katıl", "tg_cta": "Şehir haberleri önce Telegram'da", "tg_sub": "Abone ol",
           "about": "Hakkımızda", "all": "Tümü", "nores": "Sonuç yok", "news_of": "{g} haberleri bugün",
           "news_of_desc": "{g} güncel haberleri: şehir, ulaşım, hava, resmi işler, etkinlikler.", "day_title": "{g} haberleri, {d}",
           "close": "Kapat", "min": "dk önce", "hrs": "sa önce", "read_tg": "Telegram'da oku"},
    "ar": {"today": "اليوم", "yesterday": "أمس", "updated": "آخر تحديث", "search": "بحث", "search_ph": "ابحث عن خبر أو مدينة أو موضوع…",
           "weather": "الطقس", "main": "أهم الأخبار", "more": "كل الأخبار", "archive": "الأرشيف اليومي", "topics": "الأقسام",
           "share": "مشاركة", "copy": "نسخ الرابط", "copied": "تم نسخ الرابط", "network": "كل القنوات",
           "net_lead": "آخر أخبار كل مدينة ألمانية على تيليجرام. اختر مدينتك.",
           "chat": "دردشة المدينة", "join": "انضم", "tg_cta": "أخبار مدينتك أولاً على تيليجرام", "tg_sub": "اشترك",
           "about": "من نحن", "all": "الكل", "nores": "لا توجد نتائج", "news_of": "أخبار {g} اليوم",
           "news_of_desc": "آخر أخبار {g}: المدينة والمواصلات والطقس والمعاملات والفعاليات.", "day_title": "أخبار {g}، {d}",
           "close": "إغلاق", "min": "د", "hrs": "س", "read_tg": "اقرأ على تيليجرام"},
    "pl": {"today": "Dziś", "yesterday": "Wczoraj", "updated": "Aktualizacja", "search": "Szukaj", "search_ph": "Szukaj wiadomości, miasta, tematu…",
           "weather": "Pogoda", "main": "Najważniejsze", "more": "Wszystkie wiadomości", "archive": "Archiwum dni", "topics": "Działy",
           "share": "Udostępnij", "copy": "Kopiuj link", "copied": "Skopiowano", "network": "Wszystkie kanały",
           "net_lead": "Najnowsze wiadomości z każdego miasta w Niemczech na Telegramie. Wybierz swoje miasto.",
           "chat": "Czat miasta", "join": "Dołącz", "tg_cta": "Wiadomości z miasta najpierw na Telegramie", "tg_sub": "Subskrybuj",
           "about": "O projekcie", "all": "Wszystkie", "nores": "Brak wyników", "news_of": "{g}: wiadomości dziś",
           "news_of_desc": "Najnowsze wiadomości: {g}. Miasto, transport, pogoda, urzędy, wydarzenia.", "day_title": "{g}: wiadomości, {d}",
           "close": "Zamknij", "min": "min temu", "hrs": "godz. temu", "read_tg": "Czytaj na Telegramie"},
}


def t(lang, key):
    return T.get(lang, {}).get(key) or T["en"][key]


def city_gen(key, lang):
    """Город в форме для «Новости …»"""
    return GEN[key] if lang == MAIN_LANG else city_name(key, lang)


_LOCAL = {
    "tr": "Almanya Hamburg Berlin Münih Köln Frankfurt Düsseldorf Stuttgart Hannover Nürnberg Leipzig Dresden Bremen Dortmund Essen",
    "pl": "Niemcy|Hamburg|Berlin|Monachium|Kolonia|Frankfurt nad Menem|Düsseldorf|Stuttgart|Hanower|Norymberga|Lipsk|Drezno|Brema|Dortmund|Essen",
    "ro": "Germania Hamburg Berlin München Köln Frankfurt Düsseldorf Stuttgart Hanovra Nürnberg Leipzig Dresda Bremen Dortmund Essen",
    "es": "Alemania Hamburgo Berlín Múnich Colonia Fráncfort Düsseldorf Stuttgart Hannover Núremberg Leipzig Dresde Bremen Dortmund Essen",
    "it": "Germania|Amburgo|Berlino|Monaco di Baviera|Colonia|Francoforte|Düsseldorf|Stoccarda|Hannover|Norimberga|Lipsia|Dresda|Brema|Dortmund|Essen",
    "vi": "Đức Hamburg Berlin München Köln Frankfurt Düsseldorf Stuttgart Hannover Nürnberg Leipzig Dresden Bremen Dortmund Essen",
    "hr": "Njemačka Hamburg Berlin München Köln Frankfurt Düsseldorf Stuttgart Hannover Nürnberg Leipzig Dresden Bremen Dortmund Essen",
    "sr": "Nemačka Hamburg Berlin Minhen Keln Frankfurt Diseldorf Štutgart Hanover Nirnberg Lajpcig Drezden Bremen Dortmund Esen",
    "fr": "Allemagne Hambourg Berlin Munich Cologne Francfort Düsseldorf Stuttgart Hanovre Nuremberg Leipzig Dresde Brême Dortmund Essen",
    "ku": "Almanya Hamburg Berlîn München Köln Frankfurt Düsseldorf Stuttgart Hannover Nürnberg Leipzig Dresden Bremen Dortmund Essen",
}
for _l, _s in _LOCAL.items():
    _names = _s.split("|") if "|" in _s else _s.split()
    CITY_NAMES[_l] = dict(zip([c[0] for c in CITIES], _names))
CITY_NAMES["de"] = {c[0]: c[3] for c in CITIES}
CITY_NAMES.setdefault("en", {})["germany"] = "Germany"


def city_name(key, lang):
    if lang == MAIN_LANG:
        return CITY[key][1]
    return CITY_NAMES.get(lang, {}).get(key) or CITY_NAMES["en"].get(key) or CITY[key][3]


# ---------- Районы (программные локальные хабы) ----------
# Страница района создаётся, только когда о нём набралось 2+ новости (без пустых страниц).
DISTRICTS = {
    "hamburg": {"altona": "Altona", "eimsbuettel": "Eimsbüttel", "mitte": "Hamburg-Mitte", "nord": "Hamburg-Nord",
                "wandsbek": "Wandsbek", "bergedorf": "Bergedorf", "harburg": "Harburg"},
    "berlin": {"mitte": "Mitte", "friedrichshain-kreuzberg": "Friedrichshain-Kreuzberg", "pankow": "Pankow",
               "charlottenburg-wilmersdorf": "Charlottenburg-Wilmersdorf", "spandau": "Spandau", "steglitz-zehlendorf": "Steglitz-Zehlendorf",
               "tempelhof-schoeneberg": "Tempelhof-Schöneberg", "neukoelln": "Neukölln", "treptow-koepenick": "Treptow-Köpenick",
               "marzahn-hellersdorf": "Marzahn-Hellersdorf", "lichtenberg": "Lichtenberg", "reinickendorf": "Reinickendorf"},
    "koeln": {"innenstadt": "Innenstadt", "rodenkirchen": "Rodenkirchen", "lindenthal": "Lindenthal", "ehrenfeld": "Ehrenfeld",
              "nippes": "Nippes", "chorweiler": "Chorweiler", "porz": "Porz", "kalk": "Kalk", "muelheim": "Mülheim"},
    "muenchen": {"altstadt": "Altstadt-Lehel", "schwabing": "Schwabing", "maxvorstadt": "Maxvorstadt", "sendling": "Sendling",
                 "pasing": "Pasing", "bogenhausen": "Bogenhausen", "giesing": "Giesing", "neuhausen": "Neuhausen-Nymphenburg"},
}

# ---------- Цифры для инфографики (проверяйте раз в год, указан источник) ----------
FACTS = [
    {"label": {"ru": "Минимальная зарплата с 1.1.2027", "de": "Mindestlohn ab 1.1.2027", "en": "Minimum wage from 1 Jan 2027"},
     "value": "14,60 €", "unit": {"ru": "в час", "de": "pro Stunde", "en": "per hour"}, "prev": "13,90 €",
     "src": "https://www.bundesregierung.de/breg-de/aktuelles/mindestlohn"},
    {"label": {"ru": "Kindergeld 2026", "de": "Kindergeld 2026", "en": "Child benefit 2026"},
     "value": "259 €", "unit": {"ru": "в месяц на ребёнка", "de": "pro Kind/Monat", "en": "per child/month"}, "prev": "255 €",
     "src": "https://www.arbeitsagentur.de/familie-und-kinder/kindergeld-anspruch-hoehe-dauer"},
    {"label": {"ru": "Deutschlandticket 2026", "de": "Deutschlandticket 2026", "en": "Deutschlandticket 2026"},
     "value": "63 €", "unit": {"ru": "в месяц", "de": "pro Monat", "en": "per month"}, "prev": "58 €",
     "src": "https://www.bundesregierung.de/breg-de/aktuelles/deutschlandticket"},
]

# Каналы в «Пульсе Telegram» на главной (первые — самые крупные)
PULSE = ["germany", "hamburg", "berlin", "muenchen", "frankfurt", "koeln"]
# Вкладки городов на главной
HUB_TABS = ["germany", "hamburg", "berlin", "muenchen", "frankfurt", "duesseldorf", "stuttgart", "koeln"]


# Отдельные разделы сайта (не на главной, не в Telegram): мировые новости и финансы
SECTIONS = {
    "mir": {"label": "Мировые новости (не про Германию)", "feeds": [
        "https://www.tagesschau.de/ausland/index~rss2.xml",
        gnews("Welt Nachrichten when:1d")]},
    "finansy": {"label": "Финансы, биржа, экономика", "feeds": [
        "https://www.tagesschau.de/wirtschaft/index~rss2.xml",
        gnews("(DAX OR Börse OR EZB OR Leitzins OR Inflation OR Aktien) when:1d")]},
}
PER_RUN.update({"mir": 3, "finansy": 3})
