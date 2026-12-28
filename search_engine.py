from typing import Dict, List

# QWERTY <-> Russian ЙЦУКЕН keyboard layout mapping
_EN_CHARS = "qwertyuiop[]asdfghjkl;'zxcvbnm,./`QWERTYUIOP{}ASDFGHJKL:\"ZXCVBNM<>?~"
_RU_CHARS = "йцукенгшщзхъфывапролджэячсмитьбю.ёЙЦУКЕНГШЩЗХЪФЫВАПРОЛДЖЭЯЧСМИТЬБЮ,Ё"

_RU_TO_EN = str.maketrans(_RU_CHARS, _EN_CHARS)
_EN_TO_RU = str.maketrans(_EN_CHARS, _RU_CHARS)

# Russian -> Latin phonetic transliteration
_TRANSLIT_MAP: Dict[str, str] = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "c", "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "",
    "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}

# Built-in aliases / abbreviations for popular apps & games
_ALIASES: Dict[str, List[str]] = {
    "chrome": ["скр", "хром", "браузер", "chr", "chrm", "gc", "google"],
    "discord": ["дс", "дискорд", "диск", "ds", "dc", "disc"],
    "steam": ["стим", "стм", "stm"],
    "dota": ["дота", "д2", "d2", "dota2"],
    "path of exile": ["пое", "пое2", "poe", "poe2"],
    "project zomboid": ["пз", "pz", "зомбоид", "zomboid"],
    "obs": ["обс", "запись", "стрим"],
    "roblox": ["роблокс", "рб", "rb", "rblx"],
    "telegram": ["тг", "телега", "телеграм", "tg"],
    "spotify": ["споти", "спотифай", "музыка", "spot"],
    "epic games": ["эпик", "эпики", "egs", "егс", "epic"],
    "rockstar": ["рокстар", "гта", "gta", "rgl"],
    "ubisoft": ["юбисофт", "юбик", "uplay", "ubi"],
    "battlestate": ["тарков", "бсг", "bsg", "eft", "tarkov"],
    "capcut": ["капкат", "монтаж", "cc"],
    "faceit": ["фейсит", "фс", "fc"],
    "visual studio code": ["вскод", "vscode", "код", "vsc"],
    "counter-strike": ["кс", "кс2", "cs", "cs2", "csgo"],
    "valorant": ["валорант", "вал", "val"],
    "minecraft": ["майн", "майнкрафт", "mc", "мк"],
    "soundpad": ["саундпад", "сп", "sp"],
    "lossless scaling": ["лослесс", "лс", "ls", "фг"],
    "software inc": ["софтвер", "si"],
    "wiztree": ["визтри", "диск", "память"],
    "paradox": ["парадокс", "пдх", "pdx"],
    "antigravity": ["антигравити", "аг", "ag", "agy"],
    "gemini": ["гемини", "джемини", "ии", "ai"],
}


def swap_layout_ru_to_en(text: str) -> str:
    return text.translate(_RU_TO_EN)


def swap_layout_en_to_ru(text: str) -> str:
    return text.translate(_EN_TO_RU)


def transliterate_ru_to_lat(text: str) -> str:
    return "".join(_TRANSLIT_MAP.get(ch, ch) for ch in text.lower())


def _is_subsequence(needle: str, haystack: str) -> bool:
    if not needle or len(needle) > len(haystack):
        return False
    it = iter(haystack)
    return all(ch in it for ch in needle)


def _initials(name: str) -> str:
    words = [w for w in name.replace("-", " ").replace("_", " ").split() if w]
    return "".join(w[0] for w in words).lower()


def score_match(query: str, item_name: str) -> int:
    """Return a positive relevance score if item_name matches query (higher is better), or 0."""
    q = query.strip().lower()
    if not q:
        return 1

    name = item_name.lower()
    init = _initials(name)

    # Build query variants: original, RU->EN layout, EN->RU layout, phonetic translit
    variants = {
        q,
        swap_layout_ru_to_en(q),
        swap_layout_en_to_ru(q),
        transliterate_ru_to_lat(q),
    }
    # Also handle phonetic 'с'->'c' and 'к'->'c' for queries like "скр" -> "ccr"/"cr"
    t = transliterate_ru_to_lat(q)
    if "s" in t or "k" in t:
        variants.add(t.replace("s", "c").replace("k", "c"))
        variants.add(t.replace("s", "c").replace("k", "h"))

    # Collect aliases applicable to this app name
    app_aliases: List[str] = []
    for key, alias_list in _ALIASES.items():
        if key in name:
            app_aliases.extend(alias_list)

    best = 0
    for v in variants:
        if not v:
            continue
        if name == v:
            best = max(best, 100)
        elif name.startswith(v):
            best = max(best, 90)
        elif any(word.startswith(v) for word in name.split()):
            best = max(best, 80)
        elif v in name:
            best = max(best, 70)
        elif init and init.startswith(v):
            best = max(best, 65)
        elif any(a == v or a.startswith(v) for a in app_aliases):
            best = max(best, 75)
        elif len(v) >= 2 and _is_subsequence(v, name.replace(" ", "")):
            best = max(best, 40)

    return best
