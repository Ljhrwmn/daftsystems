import json
import os
import sys
import threading
import traceback
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from connect import runtime


SETTINGS_PATH = runtime.ROOT / "connect" / "settings.json"
FIXED_API_KEY = "nwzjd0A42janoemanw39"
DEFAULT_SETTINGS: Dict[str, Any] = {
    "host": "0.0.0.0",
    "port": 8787,
    "api_key": FIXED_API_KEY,
    "mask_token_default": True,
    "auto_restart_on_ready": True,
}

_CONFIG_LOCK = threading.Lock()
_PERMS_LOCK = threading.Lock()


def _atomic_write(path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=4, ensure_ascii=True)
    tmp_path.replace(path)


def load_settings() -> Tuple[Dict[str, Any], bool]:
    created = False
    settings = dict(DEFAULT_SETTINGS)
    if SETTINGS_PATH.exists():
        try:
            with SETTINGS_PATH.open("r", encoding="utf-8") as handle:
                current = json.load(handle)
            if isinstance(current, dict):
                settings.update(current)
        except Exception:
            pass

    if settings.get("api_key") != FIXED_API_KEY:
        settings["api_key"] = FIXED_API_KEY
        created = True

    _atomic_write(SETTINGS_PATH, settings)
    return settings, created


def _mask_secret(value: Optional[str]) -> str:
    text = str(value or "")
    if len(text) <= 6:
        return "***"
    return f"{text[:2]}***{text[-2:]}"


def _mask_config(config: Dict[str, Any]) -> Dict[str, Any]:
    masked = dict(config)
    if "token" in masked:
        masked["token"] = _mask_secret(masked.get("token"))
    for key in ("ecloud_access_code", "ecloud_access_token", "ecloud_admin_key", "ecloud_master_key"):
        if key in masked:
            masked[key] = _mask_secret(masked.get(key))
    return masked


def _restart_process(delay: float = 0.6) -> None:
    def _runner():
        time.sleep(delay)
        os.execv(sys.executable, [sys.executable] + sys.argv)

    threading.Thread(target=_runner, daemon=True).start()


class _ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True

    def __init__(self, server_address, handler, settings, pending_mode: bool):
        super().__init__(server_address, handler)
        self.settings = settings
        self.pending_mode = pending_mode
        self.restart_scheduled = False


class ConnectHandler(BaseHTTPRequestHandler):
    server_version = "DaftConnect/1.0"

    def _send_json(self, status: int, payload: Any) -> None:
        data = json.dumps(payload, ensure_ascii=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> Any:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8", errors="ignore")
        try:
            return json.loads(raw)
        except Exception:
            return None

    def _is_authorized(self) -> bool:
        api_key = self.server.settings.get("api_key")
        if not api_key:
            return False
        header_key = self.headers.get("X-Api-Key")
        if header_key and header_key == api_key:
            return True
        auth = self.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            return auth.split(" ", 1)[1].strip() == api_key
        query = parse_qs(urlparse(self.path).query)
        query_key = (query.get("api_key") or [None])[0]
        return bool(query_key and query_key == api_key)

    def _require_auth(self) -> bool:
        if self._is_authorized():
            return True
        self._send_json(401, {"error": "unauthorized"})
        return False

    def _maybe_restart(self, status: Dict[str, Any], *, forced: bool = False) -> None:
        if self.server.restart_scheduled:
            return
        if forced:
            self.server.restart_scheduled = True
            _restart_process()
            return
        if not self.server.pending_mode:
            return
        if status.get("pending", True):
            return
        if not bool(self.server.settings.get("auto_restart_on_ready", True)):
            return
        self.server.restart_scheduled = True
        _restart_process()

    def do_GET(self) -> None:
        if not self._require_auth():
            return

        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        query = parse_qs(parsed.query)

        if path == "/status":
            status = runtime.get_status()
            status["api"] = {
                "pending_mode": bool(self.server.pending_mode),
                "mask_token_default": bool(self.server.settings.get("mask_token_default", True)),
            }
            self._send_json(200, status)
            return

        if path == "/config":
            config = runtime.load_config()
            mask = query.get("mask_token")
            if mask is None:
                mask_token = bool(self.server.settings.get("mask_token_default", True))
            else:
                mask_token = mask[0].lower() not in ("0", "false", "no")
            payload = _mask_config(config) if mask_token else config
            self._send_json(200, payload)
            return

        if path == "/perms":
            perms = runtime.load_perms()
            users = perms.get("users", {}) if isinstance(perms.get("users", {}), dict) else {}
            self._send_json(200, {"count": len(users), "ids": sorted(users.keys())})
            return

        self._send_json(404, {"error": "not_found"})

    def do_PUT(self) -> None:
        if not self._require_auth():
            return
        try:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            query = parse_qs(parsed.query)
            payload = self._read_json()
            if payload is None:
                self._send_json(400, {"error": "invalid_json"})
                return

            if path == "/config":
                replace = (query.get("replace") or ["0"])[0].lower() in ("1", "true", "yes")
                restart = (query.get("restart") or ["0"])[0].lower() in ("1", "true", "yes")
                try:
                    with _CONFIG_LOCK:
                        updated = runtime.save_config(payload, replace=replace)
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
                status = runtime.get_status()
                self._send_json(200, {"config": _mask_config(updated), "status": status})
                self._maybe_restart(status, forced=restart)
                return

            if path == "/perms":
                restart = (query.get("restart") or ["0"])[0].lower() in ("1", "true", "yes")
                with _PERMS_LOCK:
                    updated = runtime.save_perms(payload, replace=True)
                status = runtime.get_status()
                users = updated.get("users", {}) if isinstance(updated.get("users", {}), dict) else {}
                self._send_json(200, {"count": len(users), "status": status})
                self._maybe_restart(status, forced=restart)
                return

            self._send_json(404, {"error": "not_found"})
        except Exception as exc:
            traceback.print_exc()
            try:
                self._send_json(
                    500,
                    {
                        "error": "internal_error",
                        "type": exc.__class__.__name__,
                        "detail": str(exc),
                    },
                )
            except Exception:
                pass

    def do_POST(self) -> None:
        if not self._require_auth():
            return
        try:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            query = parse_qs(parsed.query)
            payload = self._read_json()
            if payload is None:
                self._send_json(400, {"error": "invalid_json"})
                return

            if path == "/perms/add":
                restart = (query.get("restart") or ["0"])[0].lower() in ("1", "true", "yes")
                ids = payload.get("ids") if isinstance(payload, dict) else payload
                with _PERMS_LOCK:
                    updated = runtime.save_perms(ids, replace=False)
                status = runtime.get_status()
                users = updated.get("users", {}) if isinstance(updated.get("users", {}), dict) else {}
                self._send_json(200, {"count": len(users), "status": status})
                self._maybe_restart(status, forced=restart)
                return

            if path == "/perms/remove":
                restart = (query.get("restart") or ["0"])[0].lower() in ("1", "true", "yes")
                ids = payload.get("ids") if isinstance(payload, dict) else payload
                with _PERMS_LOCK:
                    updated = runtime.remove_perms(ids or [])
                status = runtime.get_status()
                users = updated.get("users", {}) if isinstance(updated.get("users", {}), dict) else {}
                self._send_json(200, {"count": len(users), "status": status})
                self._maybe_restart(status, forced=restart)
                return

            if path == "/actions/restart":
                self._send_json(202, {"status": "restarting"})
                self._maybe_restart(runtime.get_status(), forced=True)
                return

            self._send_json(404, {"error": "not_found"})
        except Exception as exc:
            traceback.print_exc()
            try:
                self._send_json(
                    500,
                    {
                        "error": "internal_error",
                        "type": exc.__class__.__name__,
                        "detail": str(exc),
                    },
                )
            except Exception:
                pass

    def log_message(self, format: str, *args: Any) -> None:
        print(f"[connect] {self.address_string()} - {format % args}")


def start_server(pending_mode: bool) -> Tuple[_ThreadedHTTPServer, threading.Thread]:
    settings, created = load_settings()
    if created:
        print("[connect] API key fixed and saved.")
    host = settings.get("host", "0.0.0.0")
    port = int(settings.get("port", 8787))
    server = _ThreadedHTTPServer((host, port), ConnectHandler, settings, pending_mode)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(f"[connect] listening on {host}:{port}")
    return server, thread


def serve_forever(pending_mode: bool) -> None:
    settings, created = load_settings()
    if created:
        print("[connect] API key fixed and saved.")
    host = settings.get("host", "0.0.0.0")
    port = int(settings.get("port", 8787))
    server = _ThreadedHTTPServer((host, port), ConnectHandler, settings, pending_mode)
    print(f"[connect] listening on {host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
