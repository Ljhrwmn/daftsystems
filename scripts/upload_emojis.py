import base64
import json
import time
from pathlib import Path

import requests


ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config.json"
EMOJI_DIR = ROOT / "Emojis"
DB_PATH = ROOT / "Database" / "emojis.json"
API_BASE = "https://discord.com/api/v10"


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


def save_json(path, data):
    with path.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=4, ensure_ascii=False)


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


def build_image_payload(path):
    extension = path.suffix.lower()
    content = path.read_bytes()
    if extension == ".gif":
        mime = "image/gif"
    else:
        mime = "image/png"
    encoded = base64.b64encode(content).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def upload_emoji(token, app_id, name, image_path):
    headers = {"Authorization": f"Bot {token}", "Content-Type": "application/json"}
    payload = {"name": name, "image": build_image_payload(image_path)}
    return request_with_retry(
        "POST",
        f"{API_BASE}/applications/{app_id}/emojis",
        headers=headers,
        json=payload,
    )


def emoji_tag(name, emoji_id, animated):
    prefix = "a" if animated else ""
    return f"<{prefix}:{name}:{emoji_id}>"


def main():
    config = load_json(CONFIG_PATH, {})
    token = config.get("token")
    if not token:
        raise RuntimeError("bot token missing in config.json")

    emoji_files = {p.stem: p for p in EMOJI_DIR.iterdir() if p.is_file()}
    emoji_db = load_json(DB_PATH, {})
    names = sorted(set(emoji_db.keys()) | set(emoji_files.keys()))
    for name in names:
        emoji_db.setdefault(name, "")

    app_id = get_app_id(token)
    existing = {e["name"]: e for e in list_app_emojis(token, app_id)}

    created = 0
    skipped = 0
    missing = []
    errors = []

    for name in names:
        if name in existing:
            entry = existing[name]
            emoji_db[name] = emoji_tag(name, entry["id"], entry.get("animated", False))
            skipped += 1
            continue

        image_path = emoji_files.get(name)
        if not image_path:
            missing.append(name)
            continue

        try:
            response = upload_emoji(token, app_id, name, image_path)
            if response.status_code != 201:
                try:
                    data = response.json()
                except ValueError:
                    data = {}
                name_errors = data.get("errors", {}).get("name", {}).get("_errors", [])
                if any(err.get("code") == "APPLICATION_EMOJI_NAME_ALREADY_TAKEN" for err in name_errors):
                    skipped += 1
                    continue
                errors.append(f"{name}: {response.status_code} {response.text}")
                continue
            created_emoji = response.json()
            emoji_db[name] = emoji_tag(
                created_emoji["name"],
                created_emoji["id"],
                created_emoji.get("animated", False),
            )
            created += 1
        except Exception as exc:
            errors.append(f"{name}: {exc}")

    existing = {e["name"]: e for e in list_app_emojis(token, app_id)}
    for name, entry in existing.items():
        if name in emoji_db:
            emoji_db[name] = emoji_tag(name, entry["id"], entry.get("animated", False))

    save_json(DB_PATH, emoji_db)

    print(f"emojis created: {created}")
    print(f"emojis skipped (already existed): {skipped}")
    if missing:
        print(f"missing files: {', '.join(sorted(missing))}")
    if errors:
        print("errors:")
        for line in errors:
            print(f"- {line}")


if __name__ == "__main__":
    main()
