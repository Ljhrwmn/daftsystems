import asyncio
import base64
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import aiohttp
import disnake
from disnake.ext import commands

from Functions.VerificarPerms import verificar_owner

API_BASE = "https://discord.com/api/v10"
EMOJI_FOLDER = Path("Emojis")
EMOJIS_DB = Path("Database/emojis.json")
MAX_EMOJI_SIZE = 256 * 1024
EMOJI_RE = re.compile(r"<(?P<animated>a?):(?P<name>[A-Za-z0-9_]{2,32}):(?P<id>\d+)>")
VALID_NAME_RE = re.compile(r"^[A-Za-z0-9_]{2,32}$")


def _load_token() -> Optional[str]:
    try:
        with Path("config.json").open("r", encoding="utf-8") as file:
            config = json.load(file)
            return config.get("token")
    except Exception:
        return None


def _load_emojis() -> Dict[str, str]:
    if EMOJIS_DB.exists():
        with EMOJIS_DB.open("r", encoding="utf-8") as file:
            data = json.load(file)
            return data if isinstance(data, dict) else {}
    return {}


def _save_emojis(data: Dict[str, str]) -> None:
    with EMOJIS_DB.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)


def _get_app_id(bot: commands.Bot) -> int:
    app_id = getattr(bot, "application_id", None) or getattr(bot.user, "id", None)
    if not app_id:
        raise RuntimeError("app id not available")
    return int(app_id)


def _emoji_tag(name: str, emoji_id: str, animated: bool) -> str:
    prefix = "a" if animated else ""
    return f"<{prefix}:{name}:{emoji_id}>"


def _is_valid_name(name: str) -> bool:
    return bool(VALID_NAME_RE.fullmatch(name))


def _parse_emoji_input(raw: str) -> Optional[Dict[str, Any]]:
    raw = (raw or "").strip()
    if not raw:
        return None
    match = EMOJI_RE.fullmatch(raw)
    if match:
        animated = bool(match.group("animated"))
        name = match.group("name")
        emoji_id = match.group("id")
        ext = "gif" if animated else "png"
        url = f"https://cdn.discordapp.com/emojis/{emoji_id}.{ext}?quality=lossless"
        return {"name": name, "id": emoji_id, "animated": animated, "url": url}
    if raw.startswith("http://") or raw.startswith("https://"):
        animated = raw.lower().split("?", 1)[0].endswith(".gif")
        return {"name": None, "id": None, "animated": animated, "url": raw}
    return None


def _build_image_payload(image_bytes: bytes, animated: bool) -> str:
    mime = "image/gif" if animated else "image/png"
    encoded = base64.b64encode(image_bytes).decode("ascii")
    return f"data:{mime};base64,{encoded}"


async def _request_json(
    session: aiohttp.ClientSession,
    method: str,
    url: str,
    *,
    headers: Optional[Dict[str, str]] = None,
    **kwargs: Any,
) -> Tuple[int, Optional[Dict[str, Any]], str]:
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


async def _list_app_emojis(
    session: aiohttp.ClientSession, token: str, app_id: int
) -> List[Dict[str, Any]]:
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


async def _create_app_emoji(
    session: aiohttp.ClientSession, token: str, app_id: int, name: str, image_payload: str
) -> Tuple[int, Optional[Dict[str, Any]], str]:
    headers = {"Authorization": f"Bot {token}", "Content-Type": "application/json"}
    payload = {"name": name, "image": image_payload}
    return await _request_json(
        session,
        "POST",
        f"{API_BASE}/applications/{app_id}/emojis",
        headers=headers,
        json=payload,
    )


async def _delete_app_emoji(
    session: aiohttp.ClientSession, token: str, app_id: int, emoji_id: str
) -> int:
    headers = {"Authorization": f"Bot {token}"}
    status, _data, _text = await _request_json(
        session,
        "DELETE",
        f"{API_BASE}/applications/{app_id}/emojis/{emoji_id}",
        headers=headers,
    )
    return status


async def _download_image(
    session: aiohttp.ClientSession, url: str
) -> Tuple[bytes, bool]:
    async with session.get(url) as response:
        if response.status != 200:
            raise RuntimeError(f"download failed: {response.status}")
        data = await response.read()
        if len(data) > MAX_EMOJI_SIZE:
            raise RuntimeError("emoji file too large (max 256KB)")
        content_type = response.headers.get("Content-Type", "")
        animated = "gif" in content_type or url.lower().split("?", 1)[0].endswith(".gif")
        return data, animated


def _summarize_errors(errors: List[str], limit: int = 5) -> str:
    if not errors:
        return ""
    lines = errors[:limit]
    more = len(errors) - len(lines)
    output = "\n".join(f"- {line}" for line in lines)
    if more:
        output += f"\n- ...and {more} more"
    return output


class CreateEmojis(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def _handle_single(
        self,
        inter: disnake.ApplicationCommandInteraction,
        session: aiohttp.ClientSession,
        token: str,
        app_id: int,
        emoji_raw: str,
        name_override: Optional[str],
        replace: bool,
    ) -> Tuple[str, bool]:
        parsed = _parse_emoji_input(emoji_raw)
        if not parsed:
            return "Invalid emoji. Use custom emoji like <:name:id> or a direct URL.", False

        chosen_name = name_override or parsed.get("name")
        if not chosen_name or not _is_valid_name(chosen_name):
            return "Invalid name. Use 2-32 chars: letters, numbers, underscore.", False

        existing = await _list_app_emojis(session, token, app_id)
        existing_by_name = {entry.get("name"): entry for entry in existing}
        if chosen_name in existing_by_name and not replace:
            entry = existing_by_name[chosen_name]
            db = _load_emojis()
            db[chosen_name] = _emoji_tag(entry["name"], entry["id"], entry.get("animated", False))
            _save_emojis(db)
            return f"Emoji '{chosen_name}' already exists. Database synced.", True

        if chosen_name in existing_by_name and replace:
            status = await _delete_app_emoji(session, token, app_id, existing_by_name[chosen_name]["id"])
            if status not in (200, 204):
                return f"Failed to delete existing emoji ({status}).", False

        try:
            image_bytes, animated = await _download_image(session, parsed["url"])
        except Exception as exc:
            return f"Failed to download emoji: {exc}", False

        payload = _build_image_payload(image_bytes, animated)
        status, data, text = await _create_app_emoji(session, token, app_id, chosen_name, payload)
        if status != 201 or not isinstance(data, dict):
            return f"Failed to create emoji: {status} {text}", False

        db = _load_emojis()
        db[chosen_name] = _emoji_tag(data["name"], data["id"], data.get("animated", False))
        _save_emojis(db)
        return f"Emoji '{chosen_name}' added and saved.", True

    async def _handle_sync(
        self,
        session: aiohttp.ClientSession,
        token: str,
        app_id: int,
    ) -> Tuple[str, bool]:
        existing = await _list_app_emojis(session, token, app_id)
        db = _load_emojis()
        updated = 0
        for entry in existing:
            name = entry.get("name")
            if not name:
                continue
            tag = _emoji_tag(name, entry["id"], entry.get("animated", False))
            if db.get(name) != tag:
                db[name] = tag
                updated += 1
        _save_emojis(db)
        return f"Sync complete. Updated {updated} emoji(s).", updated > 0

    async def _handle_bulk(
        self,
        inter: disnake.ApplicationCommandInteraction,
        session: aiohttp.ClientSession,
        token: str,
        app_id: int,
    ) -> Tuple[str, bool]:
        db = _load_emojis()
        emoji_files = {path.stem: path for path in EMOJI_FOLDER.iterdir() if path.is_file()}
        names = sorted(set(db.keys()) | set(emoji_files.keys()))
        for name in names:
            db.setdefault(name, "")

        existing = await _list_app_emojis(session, token, app_id)
        existing_by_name = {entry.get("name"): entry for entry in existing if entry.get("name")}

        created = 0
        skipped = 0
        missing = 0
        errors: List[str] = []

        total = len(names) if names else 0
        for index, name in enumerate(names, start=1):
            entry = existing_by_name.get(name)
            if entry:
                db[name] = _emoji_tag(name, entry["id"], entry.get("animated", False))
                skipped += 1
            else:
                image_path = emoji_files.get(name)
                if not image_path:
                    missing += 1
                    continue

                if not _is_valid_name(name):
                    errors.append(f"{name}: invalid name")
                    continue

                try:
                    image_bytes = image_path.read_bytes()
                except Exception:
                    errors.append(f"{name}: failed to read file")
                    continue

                animated = image_path.suffix.lower() == ".gif"
                if len(image_bytes) > MAX_EMOJI_SIZE:
                    errors.append(f"{name}: file too large")
                    continue

                payload = _build_image_payload(image_bytes, animated)
                status, data, text = await _create_app_emoji(session, token, app_id, name, payload)
                if status == 201 and isinstance(data, dict):
                    db[name] = _emoji_tag(data["name"], data["id"], data.get("animated", False))
                    created += 1
                else:
                    name_errors = (
                        data.get("errors", {}).get("name", {}).get("_errors", []) if isinstance(data, dict) else []
                    )
                    if any(err.get("code") == "APPLICATION_EMOJI_NAME_ALREADY_TAKEN" for err in name_errors):
                        skipped += 1
                    else:
                        errors.append(f"{name}: {status} {text}")

            if total and (index == 1 or index == total or index % 5 == 0):
                await inter.edit_original_message(content=f"Processing {index}/{total} emojis...")

        refreshed = await _list_app_emojis(session, token, app_id)
        for entry in refreshed:
            name = entry.get("name")
            if not name:
                continue
            db[name] = _emoji_tag(name, entry["id"], entry.get("animated", False))

        _save_emojis(db)

        summary = [
            "Bulk upload complete.",
            f"Created: {created}",
            f"Skipped (existing): {skipped}",
            f"Missing files: {missing}",
            f"Errors: {len(errors)}",
        ]
        error_block = _summarize_errors(errors)
        if error_block:
            summary.append("")
            summary.append(error_block)
        return "\n".join(summary), created > 0

    async def _run(
        self,
        inter: disnake.ApplicationCommandInteraction,
        modo: str,
        emoji_raw: Optional[str],
        name_override: Optional[str],
        replace: bool,
        restart: bool,
    ) -> None:
        await inter.response.defer(ephemeral=True)
        if not verificar_owner(inter.user.id):
            await inter.edit_original_message("You do not have permission to use this command.")
            return

        token = _load_token()
        if not token:
            await inter.edit_original_message("Token not found in config.json.")
            return

        try:
            app_id = _get_app_id(self.bot)
        except Exception as exc:
            await inter.edit_original_message(f"Failed to resolve app id: {exc}")
            return

        async with aiohttp.ClientSession() as session:
            if modo == "sync":
                message, updated = await self._handle_sync(session, token, app_id)
            elif modo == "bulk":
                message, updated = await self._handle_bulk(inter, session, token, app_id)
            else:
                if not emoji_raw:
                    await inter.edit_original_message("Missing emoji input for single mode.")
                    return
                message, updated = await self._handle_single(
                    inter, session, token, app_id, emoji_raw, name_override, replace
                )

        if updated:
            message += "\nRestart the bot to reload emojis."
        await inter.edit_original_message(message)

        if restart and updated:
            os.execv(sys.executable, ["python"] + sys.argv)

    @commands.slash_command(name="add_emoji", description="Add/sync application emojis.")
    async def add_emoji(
        self,
        inter: disnake.ApplicationCommandInteraction,
        modo: str = commands.Param(
            default="single",
            choices=["single", "bulk", "sync"],
            description="single, bulk (Emojis/), or sync (app -> db)",
        ),
        emoji: Optional[str] = commands.Param(
            default=None,
            description="Custom emoji (<:name:id>) or URL (single mode)",
        ),
        nome: Optional[str] = commands.Param(
            default=None,
            description="Override emoji name (optional)",
        ),
        substituir: bool = commands.Param(
            default=False,
            description="Replace existing emoji if name already exists",
        ),
        reiniciar: bool = commands.Param(
            default=False,
            description="Restart bot after update",
        ),
    ):
        await self._run(inter, modo, emoji, nome, substituir, reiniciar)

    @commands.slash_command(name="add_emojis", description="Bulk upload emojis from Emojis/.")
    async def add_emojis(
        self,
        inter: disnake.ApplicationCommandInteraction,
        reiniciar: bool = commands.Param(
            default=True,
            description="Restart bot after upload",
        ),
    ):
        await self._run(inter, "bulk", None, None, False, reiniciar)


def setup(bot: commands.Bot):
    bot.add_cog(CreateEmojis(bot))
