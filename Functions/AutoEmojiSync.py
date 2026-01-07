import asyncio
import base64
import json
import re
import sys
from pathlib import Path

import aiohttp


API_BASE = "https://discord.com/api/v10"
MAX_EMOJI_SIZE = 256 * 1024
VALID_NAME_RE = re.compile(r"^[A-Za-z0-9_]{2,32}$")

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config.json"
EMOJI_DIR = ROOT / "Emojis"
DB_PATH = ROOT / "Database" / "emojis.json"

IMAGE_MIME = {
    ".png": "image/png",
    ".gif": "image/gif",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
EXT_PRIORITY = [".gif", ".png", ".webp", ".jpg", ".jpeg"]


def _load_json(path, default):
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    return data if isinstance(data, dict) else default


def _save_json(path, data):
    with path.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=4, ensure_ascii=False)


def _load_token():
    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as handle:
            config = json.load(handle)
    except Exception:
        return None
    return config.get("token")


def _emoji_tag(name, emoji_id, animated):
    prefix = "a" if animated else ""
    return f"<{prefix}:{name}:{emoji_id}>"


def _build_image_payload(image_bytes, mime_type):
    encoded = base64.b64encode(image_bytes).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"


def _ext_priority(ext):
    try:
        return EXT_PRIORITY.index(ext)
    except ValueError:
        return len(EXT_PRIORITY)


def _collect_emoji_files():
    emoji_files = {}
    if not EMOJI_DIR.exists():
        return emoji_files
    for path in EMOJI_DIR.iterdir():
        if not path.is_file():
            continue
        ext = path.suffix.lower()
        if ext not in IMAGE_MIME:
            continue
        name = path.stem
        if not VALID_NAME_RE.fullmatch(name):
            continue
        existing = emoji_files.get(name)
        if not existing:
            emoji_files[name] = path
            continue
        if _ext_priority(ext) < _ext_priority(existing.suffix.lower()):
            emoji_files[name] = path
    return emoji_files


async def _request_json(session, method, url, headers=None, **kwargs):
    while True:
        async with session.request(method, url, headers=headers, **kwargs) as response:
            if response.status == 429:
                try:
                    data = await response.json()
                except Exception:
                    data = {}
                retry_after = float(data.get("retry_after", 1))
                await asyncio.sleep(retry_after)
                continue
            text = await response.text()
            try:
                data = json.loads(text) if text else None
            except Exception:
                data = None
            return response.status, data, text


async def _list_app_emojis(session, token, app_id):
    headers = {"Authorization": f"Bot {token}"}
    status, data, text = await _request_json(
        session,
        "GET",
        f"{API_BASE}/applications/{app_id}/emojis",
        headers=headers,
        params={"limit": 100},
    )
    if status != 200:
        raise RuntimeError(f"failed to list app emojis: {status} {text}")
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return data.get("items", [])
    return []


async def _create_app_emoji(session, token, app_id, name, image_payload):
    headers = {"Authorization": f"Bot {token}", "Content-Type": "application/json"}
    payload = {"name": name, "image": image_payload}
    return await _request_json(
        session,
        "POST",
        f"{API_BASE}/applications/{app_id}/emojis",
        headers=headers,
        json=payload,
    )


async def sync_emojis(bot):
    try:
        token = _load_token()
        if not token:
            return

        app_id = getattr(bot, "application_id", None) or getattr(bot.user, "id", None)
        if not app_id:
            return

        EMOJI_DIR.mkdir(parents=True, exist_ok=True)
        emoji_files = _collect_emoji_files()
        emoji_db = _load_json(DB_PATH, {})
        for name in emoji_files:
            emoji_db.setdefault(name, "")
        names = sorted(set(emoji_db.keys()) | set(emoji_files.keys()))
        if not names:
            return

        errors = []
        async with aiohttp.ClientSession() as session:
            existing = {e["name"]: e for e in await _list_app_emojis(session, token, int(app_id))}
            for name in names:
                entry = existing.get(name)
                if entry:
                    emoji_db[name] = _emoji_tag(name, entry["id"], entry.get("animated", False))
                    continue

                image_path = emoji_files.get(name)
                if not image_path:
                    continue

                try:
                    image_bytes = image_path.read_bytes()
                except Exception as exc:
                    errors.append(f"{name}: {exc}")
                    continue

                if len(image_bytes) > MAX_EMOJI_SIZE:
                    errors.append(f"{name}: file too large (max 256KB)")
                    continue

                mime_type = IMAGE_MIME.get(image_path.suffix.lower(), "image/png")
                payload = _build_image_payload(image_bytes, mime_type)
                status, data, text = await _create_app_emoji(
                    session, token, int(app_id), name, payload
                )
                if status != 201 or not isinstance(data, dict):
                    name_errors = []
                    if isinstance(data, dict):
                        name_errors = data.get("errors", {}).get("name", {}).get("_errors", [])
                    if any(err.get("code") == "APPLICATION_EMOJI_NAME_ALREADY_TAKEN" for err in name_errors):
                        continue
                    errors.append(f"{name}: {status} {text}")
                    continue

                emoji_db[name] = _emoji_tag(
                    data["name"], data["id"], data.get("animated", False)
                )

            refreshed = {e["name"]: e for e in await _list_app_emojis(session, token, int(app_id))}
            for name in names:
                entry = refreshed.get(name)
                if entry:
                    emoji_db[name] = _emoji_tag(name, entry["id"], entry.get("animated", False))

        _save_json(DB_PATH, emoji_db)
        _refresh_emoji_bindings()

        if errors:
            print(f"Emoji sync: {len(errors)} erro(s)")
            for line in errors[:5]:
                print(f"- {line}")
    except Exception as exc:
        print(f"Emoji sync failed: {exc}")


def _refresh_emoji_bindings() -> None:
    try:
        from Functions import CarregarEmojis
    except Exception:
        return

    try:
        old, new = CarregarEmojis.reload_emojis()
    except Exception:
        return

    if not new:
        return

    root = ROOT
    for module in list(sys.modules.values()):
        module_path = getattr(module, "__file__", None)
        if not module_path:
            continue
        try:
            path = Path(module_path).resolve()
        except Exception:
            continue
        try:
            if not path.is_relative_to(root):
                continue
        except Exception:
            if str(path).lower().startswith(str(root).lower()):
                pass
            else:
                continue
        for key, value in new.items():
            if not hasattr(module, key):
                continue
            old_value = old.get(key)
            if old_value is not None and getattr(module, key) != old_value:
                continue
            try:
                setattr(module, key, value)
            except Exception:
                continue
