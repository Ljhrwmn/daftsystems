import json
import time
from pathlib import Path

import requests


ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config.json"
EMOJI_DIR = ROOT / "Emojis"
API_BASE = "https://discord.com/api/v10"
IMAGE_SUFFIXES = (".png", ".gif", ".jpg", ".jpeg", ".webp")


def request_with_retry(method, url, headers=None, **kwargs):
    while True:
        response = requests.request(method, url, headers=headers, **kwargs)
        if response.status_code != 429:
            return response
        try:
            data = response.json()
        except ValueError:
            data = {}
        retry_after = float(data.get("retry_after", 1))
        time.sleep(retry_after)


def load_json(path, default):
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def get_app_id(token):
    headers = {"Authorization": f"Bot {token}"}
    response = request_with_retry("GET", f"{API_BASE}/users/@me", headers=headers)
    if response.status_code != 200:
        raise RuntimeError(f"failed to fetch app id: {response.status_code} {response.text}")
    return response.json()["id"]


def list_app_emojis(token, app_id):
    headers = {"Authorization": f"Bot {token}"}
    params = {"limit": 100}
    response = request_with_retry(
        "GET",
        f"{API_BASE}/applications/{app_id}/emojis",
        headers=headers,
        params=params,
    )
    if response.status_code != 200:
        raise RuntimeError(f"failed to list app emojis: {response.status_code} {response.text}")
    data = response.json()
    if isinstance(data, list):
        return data
    return data.get("items", [])


def iter_cdn_candidates(emoji_id, animated):
    exts = ("gif", "png", "webp") if animated else ("png", "webp", "gif")
    seen = set()
    for ext in exts:
        for query in ("?quality=lossless", ""):
            url = f"https://cdn.discordapp.com/emojis/{emoji_id}.{ext}{query}"
            if url in seen:
                continue
            seen.add(url)
            yield url, f".{ext}"


def main():
    config = load_json(CONFIG_PATH, {})
    token = config.get("token")
    if not token:
        raise RuntimeError("bot token missing in config.json")

    EMOJI_DIR.mkdir(parents=True, exist_ok=True)

    app_id = get_app_id(token)
    emojis = list_app_emojis(token, app_id)

    downloaded = 0
    errors = []
    duplicates = []

    for entry in emojis:
        name = entry["name"]
        try:
            statuses = []
            chosen_suffix = None
            for url, suffix in iter_cdn_candidates(entry["id"], entry.get("animated", False)):
                response = request_with_retry("GET", url)
                if response.status_code == 200:
                    content_type = response.headers.get("Content-Type", "")
                    if content_type.startswith("image/"):
                        destination = EMOJI_DIR / f"{name}{suffix}"
                        destination.write_bytes(response.content)
                        downloaded += 1
                        chosen_suffix = suffix
                        break
                statuses.append(f"{suffix}:{response.status_code}")
            if not chosen_suffix:
                errors.append(f"{name}: failed ({', '.join(statuses)})")
                continue
            for extra_suffix in IMAGE_SUFFIXES:
                if extra_suffix == chosen_suffix:
                    continue
                extra_path = EMOJI_DIR / f"{name}{extra_suffix}"
                if extra_path.exists():
                    duplicates.append(f"{name}{extra_suffix}")
        except Exception as exc:
            errors.append(f"{name}: {exc}")

    print(f"emojis downloaded: {downloaded}")
    if duplicates:
        print("duplicates with same name:")
        for item in sorted(set(duplicates)):
            print(f"- {item}")
    if errors:
        print("errors:")
        for line in errors:
            print(f"- {line}")


if __name__ == "__main__":
    main()
