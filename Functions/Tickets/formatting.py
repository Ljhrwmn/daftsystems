from typing import Any, Dict

import disnake


class SafeFormatter(dict):
    def __missing__(self, key: str) -> str:
        return ""


def render_template(template: str, values: Dict[str, Any]) -> str:
    if not template:
        return ""
    return str(template).format_map(SafeFormatter(values)).strip()


def safe_emoji(value):
    if not value:
        return None
    if isinstance(value, (disnake.Emoji, disnake.PartialEmoji)):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = disnake.PartialEmoji.from_str(text)
    except Exception:
        return None
    if parsed.id is None:
        name = parsed.name or ""
        if not name or name.isascii():
            return None
    return parsed
