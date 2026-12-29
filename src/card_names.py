"""Display-only MTGCH titles. Never mutate Arena names, IDs or export data."""
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import tempfile
import time

_enabled = True
API = "https://mtgch.com/api/v2/result"
SET = re.compile(r"[A-Z0-9]{2,7}")


def set_chinese_names(enabled):
    global _enabled
    _enabled = bool(enabled)


def _key(value):
    value = value.strip().casefold().replace("’", "'").replace("–", "-").replace("—", "-").replace("‑", "-")
    return re.sub(r"\s*\.\s*\.\s*\.", "...", value.replace("…", "..."))


def _read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


@lru_cache(maxsize=1)
def _catalog():
    return _read(Path(__file__).with_name("card_names_zh.json"))


def _cache_file(code):
    from src.configuration import CONFIG_FILE
    return Path(CONFIG_FILE).parent / "MTGCH" / f"set_{code}.json"


@lru_cache(maxsize=64)
def _local(code):
    if not SET.fullmatch(code):
        return {}
    return {k: v for k, v in _read(_cache_file(code)).items() if isinstance(v, str) and v}


@lru_cache(maxsize=16384)
def chinese_name(name, set_code=""):
    if not name:
        return ""
    original = name.strip()
    key = _key(original)
    code = str(set_code or "").upper()
    data = _catalog()
    for table in (_local(code), data.get("printed", {}).get(code, {}), data.get("names", {})):
        if key in table:
            return table[key]
    if " // " in original:
        return " // ".join(chinese_name(face, code) for face in original.split(" // "))
    if key.startswith("a-"):
        return "A-" + chinese_name(original[2:], code)
    return original


def display_name(name, set_code="", *, bilingual=False):
    if not _enabled or not name:
        return name or ""
    zh = chinese_name(name, set_code)
    if bilingual and zh != name:
        return f"{zh}\n{name}"
    return zh


def _translations(items, code):
    for item in items:
        for card in [item] + (item.get("other_faces") or []):
            en = card.get("name")
            if not isinstance(en, str) or not en:
                continue
            printed = card.get("name_zhs") if card.get("set") == code else None
            if printed and "//" in printed and "//" not in en:
                printed = None  # meld names include a second face
            zh = printed or card.get("name_atomic")
            if isinstance(zh, str) and 0 < len(zh.strip()) < 200 and zh.isprintable():
                yield _key(en), zh.strip()


def update_catalog(code):
    """User-triggered batch query; only the validated set code leaves the app."""
    import requests

    if not SET.fullmatch(code):
        raise ValueError(code)
    names = {}
    with requests.Session() as session:
        session.headers["User-Agent"] = "MTGA-Draft-Tool-zh/4.35 (name catalog)"
        for page in range(1, 11):
            if page > 1:
                time.sleep(1.2)
            response = session.get(API, params={"view": 1, "page_size": 1000,
                                   "q": "set:" + code, "page": page}, timeout=(6, 20))
            response.raise_for_status()
            data = response.json()
            if data["total_pages"] > 10 or data["page"] != page:
                raise ValueError(code)
            names.update(_translations(data["items"], code))
            if page >= data["total_pages"]:
                break
    if not names:
        return 0
    target = _cache_file(code)
    target.parent.mkdir(exist_ok=True, parents=True)
    combined = {**_local(code), **names}
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as handle:
        tmp = Path(handle.name)
        handle.write(json.dumps(combined, ensure_ascii=False).encode("utf-8"))
    try:
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    _local.cache_clear()
    chinese_name.cache_clear()
    return len(names)
