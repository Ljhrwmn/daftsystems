from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Body, Depends, Query

from panel_api.config import settings
from panel_api.core.auth import require_api_key
from panel_api.core.errors import ApiError
from panel_api.core.merge import deep_merge
from panel_api.core.repo import ensure_repo_root
from panel_api.core.response import ok

ensure_repo_root()

try:
    from Functions.Auditoria import audit_write_json  # type: ignore
except Exception:  # pragma: no cover - fallback when bot deps are missing
    audit_write_json = None


MODULE_ID = "saldo"
router = APIRouter(prefix="/saldo", tags=["saldo"], dependencies=[Depends(require_api_key)])

REPO_ROOT = settings.repo_root

_DB_SALDOS = REPO_ROOT / "Database" / "Saldo" / "saldos.json"
_DB_TOPUPS = REPO_ROOT / "Database" / "Saldo" / "topups.json"
_DB_CONFIG = REPO_ROOT / "Database" / "Saldo" / "config.json"
_DB_BANCOS_BLOQUEADOS = REPO_ROOT / "Database" / "Vendas" / "bancosbloqueados.json"
_DB_PAGAMENTOS = REPO_ROOT / "Database" / "Vendas" / "pagamentos.json"

_DEFAULT_MAX_BALANCE = 1000.0
_DEFAULT_PAYMENT_TIMEOUT = 10 * 60
_DEFAULT_ADMIN_LIVE_INTERVAL = 5
_DEFAULT_ADMIN_LIVE_DURATION = 2 * 60

_SALDOS_LOCK = Lock()
_TOPUPS_LOCK = Lock()
_CONFIG_LOCK = Lock()
_BANCOS_LOCK = Lock()


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def _load_json(path: Path, default: Any) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:
        return default


def _write_json_atomic(path: Path, payload: Any) -> None:
    _ensure_parent(path)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=4, ensure_ascii=True)
    try:
        tmp_path.replace(path)
    except Exception:
        with path.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=4, ensure_ascii=True)
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass


def _save_json(
    path: Path,
    payload: Any,
    *,
    lock: Optional[Lock] = None,
    actor: Optional[str] = None,
    action: Optional[str] = None,
    category: Optional[str] = None,
    label: Optional[str] = None,
    target: Optional[Dict[str, Any]] = None,
) -> None:
    def _writer(dest: str, data: Any) -> None:
        _write_json_atomic(Path(dest), data)

    extra = {"actor": actor} if actor else None

    def _do_write() -> None:
        if audit_write_json:
            audit_write_json(
                str(path),
                payload,
                writer=_writer,
                action=action,
                category=category,
                label=label,
                target=target,
                extra=extra,
                source="panel.saldo",
            )
        else:
            _writer(str(path), payload)

    if lock:
        with lock:
            _do_write()
    else:
        _do_write()


def _now_utc() -> datetime:
    return datetime.utcnow()


def _now_iso() -> str:
    return _now_utc().replace(microsecond=0).isoformat()


def _parse_dt(value: Optional[str]) -> datetime:
    if not value:
        return datetime.min
    try:
        return datetime.fromisoformat(value)
    except Exception:
        return datetime.min


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def _has_text(value: Any) -> bool:
    return bool(str(value or "").strip())


def _normalize_list(value: Any) -> List[str]:
    if isinstance(value, list):
        items = value
    elif isinstance(value, str):
        items = value.split(",")
    else:
        items = []
    output: List[str] = []
    seen = set()
    for item in items:
        text = str(item).strip()
        if text and text not in seen:
            output.append(text)
            seen.add(text)
    return output


def _normalize_bank_name(name: str) -> str:
    return " ".join(str(name).split()).strip().lower()


def _normalize_actor(payload: Any) -> str:
    if isinstance(payload, dict):
        for key in ("actor", "by", "user", "user_id", "admin", "admin_id"):
            value = payload.get(key)
            if value:
                return str(value).strip()
    return "panel-api"


def _is_valid_snowflake(value: str) -> bool:
    return value.isdigit() and len(value) >= 5


def _load_config() -> Dict[str, Any]:
    data = _load_json(_DB_CONFIG, {})
    if not isinstance(data, dict):
        data = {}
    defaults = {
        "enabled": True,
        "max_balance": _DEFAULT_MAX_BALANCE,
        "payment_timeout": _DEFAULT_PAYMENT_TIMEOUT,
        "admin_live_interval": _DEFAULT_ADMIN_LIVE_INTERVAL,
        "admin_live_duration": _DEFAULT_ADMIN_LIVE_DURATION,
    }
    return deep_merge(defaults, data)


def _save_config(data: Dict[str, Any], *, actor: Optional[str] = None) -> Dict[str, Any]:
    _save_json(
        _DB_CONFIG,
        data,
        lock=_CONFIG_LOCK,
        actor=actor,
        action="saldo.config.update",
        category="saldo",
        label="Saldo - configuracao",
        target={"type": "config", "path": str(_DB_CONFIG)},
    )
    return data


def _max_balance(cfg: Optional[Dict[str, Any]] = None) -> float:
    cfg = cfg or _load_config()
    return _safe_float(cfg.get("max_balance", _DEFAULT_MAX_BALANCE), _DEFAULT_MAX_BALANCE)


def _payment_timeout(cfg: Optional[Dict[str, Any]] = None) -> int:
    cfg = cfg or _load_config()
    return _safe_int(cfg.get("payment_timeout", _DEFAULT_PAYMENT_TIMEOUT), _DEFAULT_PAYMENT_TIMEOUT)


def _admin_live_interval(cfg: Optional[Dict[str, Any]] = None) -> int:
    cfg = cfg or _load_config()
    return _safe_int(cfg.get("admin_live_interval", _DEFAULT_ADMIN_LIVE_INTERVAL), _DEFAULT_ADMIN_LIVE_INTERVAL)


def _admin_live_duration(cfg: Optional[Dict[str, Any]] = None) -> int:
    cfg = cfg or _load_config()
    return _safe_int(cfg.get("admin_live_duration", _DEFAULT_ADMIN_LIVE_DURATION), _DEFAULT_ADMIN_LIVE_DURATION)


def _load_bancos() -> Dict[str, Any]:
    data = _load_json(_DB_BANCOS_BLOQUEADOS, {})
    if not isinstance(data, dict):
        data = {}
    data.setdefault("bancosdisponiveis", [])
    data.setdefault("bancosbloqueados", [])
    return data


def _save_bancos(data: Dict[str, Any], *, actor: Optional[str] = None) -> Dict[str, Any]:
    _save_json(
        _DB_BANCOS_BLOQUEADOS,
        data,
        lock=_BANCOS_LOCK,
        actor=actor,
        action="pagamentos.bancos.update",
        category="pagamentos",
        label="Pagamentos - bancos bloqueados",
        target={"type": "config", "path": str(_DB_BANCOS_BLOQUEADOS)},
    )
    return data


def _load_bancos_bloqueados() -> List[str]:
    data = _load_bancos()
    items = data.get("bancosbloqueados")
    if isinstance(items, list):
        return [str(x).strip() for x in items if str(x).strip()]
    return []


def _blocked_bank_set() -> set:
    return {_normalize_bank_name(name) for name in _load_bancos_bloqueados()}


def _load_pagamentos() -> Dict[str, Any]:
    data = _load_json(_DB_PAGAMENTOS, {})
    return data if isinstance(data, dict) else {}


def _gateway_summary() -> Dict[str, Any]:
    data = _load_pagamentos()
    mp = data.get("mercadopago", {}) if isinstance(data.get("mercadopago"), dict) else {}
    efi = data.get("efi", {}) if isinstance(data.get("efi"), dict) else {}
    semi = data.get("semiauto", {}) if isinstance(data.get("semiauto"), dict) else {}

    mp_enabled = bool(mp.get("habilitado"))
    mp_access = _has_text(mp.get("access_key"))
    mp_configured = bool(mp.get("configurado")) or mp_access

    efi_enabled = bool(efi.get("habilitado"))
    efi_creds = _has_text(efi.get("clientID")) and _has_text(efi.get("clientSecret"))
    efi_pix = _has_text(efi.get("chavePix"))
    efi_configured = bool(efi.get("configurado")) or (efi_creds and efi_pix)

    semi_enabled = bool(semi.get("habilitado"))
    semi_pix = _has_text(semi.get("chavePix"))
    semi_configured = bool(semi.get("configurado")) or semi_pix

    return {
        "mercadopago": {
            "enabled": mp_enabled,
            "configured": mp_configured,
            "active": mp_enabled and mp_configured,
            "access_key_set": mp_access,
        },
        "efi": {
            "enabled": efi_enabled,
            "configured": efi_configured,
            "active": efi_enabled and efi_configured,
            "pix_key_set": efi_pix,
        },
        "semiauto": {
            "enabled": semi_enabled,
            "configured": semi_configured,
            "active": semi_enabled and semi_configured and semi_pix,
            "pix_key_set": semi_pix,
        },
    }


def _available_methods() -> List[str]:
    gateways = _gateway_summary()
    methods: List[str] = []
    if gateways.get("mercadopago", {}).get("active"):
        methods.append("mercadopago")
    if gateways.get("efi", {}).get("active"):
        methods.append("efi")
    if gateways.get("semiauto", {}).get("active"):
        methods.append("semiauto")
    return methods


def _mp_access_token() -> str:
    data = _load_pagamentos()
    mp = data.get("mercadopago", {}) if isinstance(data.get("mercadopago"), dict) else {}
    return str(mp.get("access_key") or "").strip()


def _load_saldos() -> Dict[str, Dict[str, Dict[str, Any]]]:
    data = _load_json(_DB_SALDOS, {})
    return data if isinstance(data, dict) else {}


def _save_saldos(
    data: Dict[str, Dict[str, Dict[str, Any]]],
    *,
    actor: Optional[str] = None,
    action: Optional[str] = None,
    target: Optional[Dict[str, Any]] = None,
    lock: Optional[Lock] = _SALDOS_LOCK,
) -> None:
    _save_json(
        _DB_SALDOS,
        data,
        lock=lock,
        actor=actor,
        action=action,
        category="saldo",
        label="Saldo - atualizar",
        target=target,
    )


def _load_topups() -> Dict[str, Dict[str, Any]]:
    data = _load_json(_DB_TOPUPS, {})
    return data if isinstance(data, dict) else {}


def _save_topups(
    data: Dict[str, Dict[str, Any]],
    *,
    actor: Optional[str] = None,
    action: Optional[str] = None,
    label: Optional[str] = None,
    target: Optional[Dict[str, Any]] = None,
    lock: Optional[Lock] = _TOPUPS_LOCK,
) -> None:
    _save_json(
        _DB_TOPUPS,
        data,
        lock=lock,
        actor=actor,
        action=action,
        category="saldo",
        label=label or "Saldo - recargas",
        target=target,
    )


def _get_balance(data: Dict[str, Dict[str, Dict[str, Any]]], guild_id: str, user_id: str) -> float:
    guild = data.get(guild_id, {})
    entry = guild.get(user_id, {}) if isinstance(guild, dict) else {}
    return _safe_float(entry.get("saldo", 0.0), 0.0)


def _set_balance(
    data: Dict[str, Dict[str, Dict[str, Any]]],
    guild_id: str,
    user_id: str,
    balance: float,
    *,
    actor: Optional[str] = None,
) -> None:
    guild = data.setdefault(guild_id, {})
    guild[user_id] = {
        "saldo": round(balance, 2),
        "updated_at": _now_iso(),
        "updated_by": actor or "system",
    }


def _sum_balances_for_guild(saldos: Dict[str, Dict[str, Dict[str, Any]]], guild_id: str) -> Tuple[float, int]:
    total = 0.0
    users = 0
    guild = saldos.get(guild_id, {})
    if not isinstance(guild, dict):
        return 0.0, 0
    for entry in guild.values():
        if not isinstance(entry, dict):
            continue
        val = _safe_float(entry.get("saldo", 0.0), 0.0)
        if val > 0:
            users += 1
        total += val
    return round(total, 2), users


def _count_topups_for_guild(topups: Dict[str, Dict[str, Any]], guild_id: str) -> Dict[str, int]:
    counts: Dict[str, int] = {
        "draft": 0,
        "pending": 0,
        "paid": 0,
        "cancelled": 0,
        "expired": 0,
        "blocked": 0,
        "error": 0,
        "total": 0,
    }
    for entry in topups.values():
        if not isinstance(entry, dict):
            continue
        if str(entry.get("guild_id")) != guild_id:
            continue
        status = str(entry.get("status", "pending"))
        counts["total"] += 1
        if status in counts:
            counts[status] += 1
        else:
            counts["error"] += 1
    return counts


def _normalize_topup(topup_id: str, entry: Dict[str, Any]) -> Dict[str, Any]:
    output = dict(entry)
    output.setdefault("id", topup_id)
    return output


def _append_history(entry: Dict[str, Any], event: Dict[str, Any], *, actor: Optional[str]) -> None:
    history = entry.get("history")
    if not isinstance(history, list):
        history = []
    payload = dict(event)
    payload.setdefault("at", _now_iso())
    if actor and "by" not in payload:
        payload["by"] = actor
    history.append(payload)
    entry["history"] = history


def _update_topup(
    topup_id: str,
    updates: Dict[str, Any],
    *,
    actor: str,
    extra_events: Optional[List[Dict[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    with _TOPUPS_LOCK:
        topups = _load_topups()
        entry = topups.get(topup_id)
        if not isinstance(entry, dict):
            return None

        old_status = str(entry.get("status", "pending"))
        new_status = str(updates.get("status", old_status))

        entry.update(updates)
        entry["updated_at"] = _now_iso()

        if new_status != old_status:
            _append_history(entry, {"event": "status", "from": old_status, "to": new_status}, actor=actor)

        if extra_events:
            for event in extra_events:
                if isinstance(event, dict):
                    _append_history(entry, event, actor=actor)

        topups[topup_id] = entry
        _save_topups(
            topups,
            actor=actor,
            action="saldo.topup.update",
            target={"type": "topup", "id": topup_id},
            lock=None,
        )

        entry["id"] = topup_id
        return entry


def _apply_credit(topup: Dict[str, Any], *, actor: str, extra_events: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    guild_id = str(topup.get("guild_id"))
    user_id = str(topup.get("user_id"))
    amount = _safe_float(topup.get("amount", 0.0), 0.0)
    max_bal = _max_balance()

    with _SALDOS_LOCK:
        saldos = _load_saldos()
        current = _get_balance(saldos, guild_id, user_id)
        new_balance = min(max_bal, current + amount)
        credited = round(new_balance - current, 2)

        _set_balance(saldos, guild_id, user_id, new_balance, actor=actor)
        _save_saldos(
            saldos,
            actor=actor,
            action="saldo.balance.update",
            target={"type": "saldo", "guild_id": guild_id, "user_id": user_id},
            lock=None,
        )

    events = list(extra_events or [])
    events.append({"event": "credit", "amount": credited, "new_balance": new_balance})
    updated = _update_topup(
        str(topup.get("id")),
        {"status": "paid", "credited": credited, "paid_at": _now_iso()},
        actor=actor,
        extra_events=events,
    )
    output = updated or {"id": str(topup.get("id")), **topup}
    output["_meta"] = {
        "credited": credited,
        "new_balance": new_balance,
        "capped": credited < amount,
    }
    return output


def _expires_at(topup: Dict[str, Any], *, cfg: Optional[Dict[str, Any]] = None) -> Optional[datetime]:
    created = _parse_dt(topup.get("created_at"))
    if created == datetime.min:
        return None
    return created + timedelta(seconds=_payment_timeout(cfg))


def _expires_in_seconds(topup: Dict[str, Any], *, cfg: Optional[Dict[str, Any]] = None) -> Optional[int]:
    if topup.get("status") != "pending":
        return None
    exp = _expires_at(topup, cfg=cfg)
    if not exp:
        return None
    return int((exp - _now_utc()).total_seconds())


def _enrich_topup(entry: Dict[str, Any], *, cfg: Optional[Dict[str, Any]] = None, details: bool = True) -> Dict[str, Any]:
    output = dict(entry)
    ttl = _expires_in_seconds(entry, cfg=cfg)
    if ttl is not None:
        output["expires_in_seconds"] = max(0, ttl)
        output["expired"] = ttl <= 0
        exp_at = _expires_at(entry, cfg=cfg)
        if exp_at:
            output["expires_at"] = exp_at.replace(microsecond=0).isoformat()
    if not details:
        output.pop("history", None)
        output.pop("proofs", None)
    return output


def _filter_topups(
    topups: Dict[str, Dict[str, Any]],
    guild_id: str,
    filter_key: str,
    *,
    user_id: Optional[str] = None,
    method: Optional[str] = None,
    search: Optional[str] = None,
) -> List[Dict[str, Any]]:
    filtered: List[Dict[str, Any]] = []
    normalized_filter = str(filter_key or "pending").strip().lower()
    search_text = str(search or "").strip().lower()

    for topup_id, entry in topups.items():
        if not isinstance(entry, dict):
            continue
        if str(entry.get("guild_id")) != guild_id:
            continue

        status = str(entry.get("status") or "pending")

        if normalized_filter == "all":
            pass
        elif normalized_filter == "final":
            if status not in {"cancelled", "expired", "blocked", "error"}:
                continue
        elif normalized_filter in {"pending", "paid", "draft", "blocked", "expired", "cancelled", "error"}:
            if status != normalized_filter:
                continue
        else:
            continue

        if user_id and str(entry.get("user_id")) != user_id:
            continue
        if method and str(entry.get("method") or "").strip() != method:
            continue

        if search_text:
            payment = entry.get("payment") or {}
            payment_id = None
            txid = None
            if isinstance(payment, dict):
                payment_id = payment.get("payment_id") or payment.get("paymentID") or payment.get("paymentId")
                txid = payment.get("txid")
            haystack_parts = [
                topup_id,
                entry.get("user_id"),
                entry.get("status"),
                entry.get("method"),
                payment_id,
                txid,
            ]
            haystack = " ".join(str(part).lower() for part in haystack_parts if part)
            if search_text not in haystack:
                continue

        filtered.append(_normalize_topup(topup_id, entry))

    return filtered


def _sort_topups(items: List[Dict[str, Any]], sort_key: str) -> List[Dict[str, Any]]:
    mapping = {
        "created_desc": (lambda e: _parse_dt(e.get("created_at")), True),
        "created_asc": (lambda e: _parse_dt(e.get("created_at")), False),
        "updated_desc": (lambda e: _parse_dt(e.get("updated_at")), True),
        "updated_asc": (lambda e: _parse_dt(e.get("updated_at")), False),
        "amount_desc": (lambda e: _safe_float(e.get("amount", 0.0), 0.0), True),
        "amount_asc": (lambda e: _safe_float(e.get("amount", 0.0), 0.0), False),
    }
    key, reverse = mapping.get(sort_key, (None, False))
    if key is None:
        raise ApiError(status=400, code="invalid_sort", message="sort invalido.")
    return sorted(items, key=key, reverse=reverse)


def _sort_balances(items: List[Dict[str, Any]], sort_key: str) -> List[Dict[str, Any]]:
    mapping = {
        "balance_desc": (lambda e: _safe_float(e.get("balance", 0.0), 0.0), True),
        "balance_asc": (lambda e: _safe_float(e.get("balance", 0.0), 0.0), False),
        "updated_desc": (lambda e: _parse_dt(e.get("updated_at")), True),
        "updated_asc": (lambda e: _parse_dt(e.get("updated_at")), False),
        "user_id": (lambda e: str(e.get("user_id") or ""), False),
    }
    key, reverse = mapping.get(sort_key, (None, False))
    if key is None:
        raise ApiError(status=400, code="invalid_sort", message="sort invalido.")
    return sorted(items, key=key, reverse=reverse)


def _get_topup_or_404(topup_id: str) -> Dict[str, Any]:
    topups = _load_topups()
    entry = topups.get(topup_id)
    if not isinstance(entry, dict):
        raise ApiError(status=404, code="topup_not_found", message="Recarga nao encontrada.")
    return _normalize_topup(topup_id, entry)


def _http_json(
    url: str,
    *,
    method: str = "GET",
    headers: Optional[Dict[str, str]] = None,
    body: Optional[Dict[str, Any]] = None,
    timeout: int = 15,
) -> Dict[str, Any]:
    """HTTP JSON via stdlib (evita dependencia de requests)."""
    import urllib.error
    import urllib.request

    data_bytes: Optional[bytes] = None
    if body is not None:
        data_bytes = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url=url, data=data_bytes, method=method)
    req.add_header("Content-Type", "application/json")
    if headers:
        for key, value in headers.items():
            req.add_header(key, value)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw)
                return parsed if isinstance(parsed, dict) else {"_raw": parsed}
            except Exception:
                return {"_raw": raw}
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read().decode("utf-8", errors="replace")
        except Exception:
            raw = ""
        return {"_http_error": True, "status": getattr(exc, "code", None), "body": raw}
    except Exception as exc:
        return {"_error": str(exc)}


def _mercadopago_get_payment(payment_id: str, access_token: str) -> Dict[str, Any]:
    url = f"https://api.mercadopago.com/v1/payments/{payment_id}"
    headers = {"Authorization": f"Bearer {access_token}"}
    return _http_json(url, method="GET", headers=headers, timeout=15)


def _mercadopago_cancel_payment(payment_id: str, access_token: str) -> bool:
    url = f"https://api.mercadopago.com/v1/payments/{payment_id}"
    headers = {"Authorization": f"Bearer {access_token}"}
    resp = _http_json(url, method="PUT", headers=headers, body={"status": "cancelled"}, timeout=15)
    if resp.get("_http_error"):
        return False
    return True


def _mercadopago_refund_payment(payment_id: str, access_token: str) -> bool:
    url = f"https://api.mercadopago.com/v1/payments/{payment_id}/refunds"
    headers = {"Authorization": f"Bearer {access_token}"}
    resp = _http_json(url, method="POST", headers=headers, body={}, timeout=20)
    if resp.get("_http_error"):
        return False
    return True


def _extract_mp_bank_long_name(payment_info: Dict[str, Any]) -> str:
    try:
        poi = payment_info.get("point_of_interaction") or {}
        tx = poi.get("transaction_data") or {}
        bank_info = tx.get("bank_info") or {}
        payer = bank_info.get("payer") or {}
        return str(payer.get("long_name") or "").strip()
    except Exception:
        return ""


async def _check_payment_status(topup: Dict[str, Any]) -> str:
    """Retorna: approved | pending | blocked | cancelled | error"""
    method = str(topup.get("method") or "").strip()
    payment = topup.get("payment") or {}
    if not isinstance(payment, dict):
        payment = {}

    if method == "mercadopago":
        payment_id = str(
            payment.get("payment_id") or payment.get("paymentID") or payment.get("paymentId") or ""
        ).strip()
        if not payment_id:
            return "error"
        token = _mp_access_token()
        if not token:
            return "error"

        info = _mercadopago_get_payment(payment_id, token)
        if info.get("_http_error") or info.get("_error"):
            return "pending"

        status = str(info.get("status") or "").strip().lower()
        if status == "approved":
            bancos = _blocked_bank_set()
            bank_name = _extract_mp_bank_long_name(info)
            if bank_name and _normalize_bank_name(bank_name) in bancos:
                _mercadopago_refund_payment(payment_id, token)
                return "blocked"
            return "approved"

        if status in {"pending", "in_process"}:
            return "pending"
        return "cancelled"

    if method == "efi":
        txid = str(payment.get("txid") or "").strip()
        if not txid:
            return "error"
        try:
            from Functions.Config.FormasPagamentos import EfiBankPagamento  # type: ignore
        except Exception as exc:
            raise ApiError(
                status=501,
                code="efi_not_available",
                message="Integracao Efi indisponivel no ambiente.",
                details={"error": str(exc)},
            )
        try:
            status_val = EfiBankPagamento.VerificarPagamento(txid, "saldo")
        except Exception:
            return "pending"
        if status_val is True:
            return "approved"
        normalized = str(status_val or "").strip().lower()
        if normalized == "bloqueado":
            return "blocked"
        if normalized in {"cancelled", "canceled"}:
            return "cancelled"
        return "pending"

    return "pending"


@router.get("/config")
def saldo_config_get() -> Dict[str, Any]:
    return ok(_load_config())


@router.put("/config")
def saldo_config_put(
    payload: Dict[str, Any] = Body(...),
    merge: bool = Query(True),
) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ApiError(status=400, code="invalid_payload", message="Payload precisa ser objeto JSON.")

    actor = _normalize_actor(payload)
    normalized: Dict[str, Any] = {}

    if "enabled" in payload:
        normalized["enabled"] = bool(payload.get("enabled"))

    if "max_balance" in payload:
        max_balance = _safe_float(payload.get("max_balance"), -1.0)
        if max_balance < 0:
            raise ApiError(status=400, code="invalid_payload", message="max_balance precisa ser >= 0.")
        normalized["max_balance"] = round(max_balance, 2)

    if "payment_timeout_min" in payload:
        minutes = _safe_int(payload.get("payment_timeout_min"), 0)
        if minutes < 1:
            raise ApiError(status=400, code="invalid_payload", message="payment_timeout_min precisa ser >= 1.")
        normalized["payment_timeout"] = int(minutes * 60)
    elif "payment_timeout" in payload:
        seconds = _safe_int(payload.get("payment_timeout"), 0)
        if seconds < 60:
            raise ApiError(status=400, code="invalid_payload", message="payment_timeout precisa ser >= 60.")
        normalized["payment_timeout"] = int(seconds)

    if "admin_live_interval" in payload:
        interval = _safe_int(payload.get("admin_live_interval"), 0)
        if interval < 3:
            raise ApiError(status=400, code="invalid_payload", message="admin_live_interval precisa ser >= 3.")
        normalized["admin_live_interval"] = int(interval)

    if "admin_live_duration_min" in payload:
        minutes = _safe_int(payload.get("admin_live_duration_min"), 0)
        if minutes < 1:
            raise ApiError(status=400, code="invalid_payload", message="admin_live_duration_min precisa ser >= 1.")
        normalized["admin_live_duration"] = int(minutes * 60)
    elif "admin_live_duration" in payload:
        seconds = _safe_int(payload.get("admin_live_duration"), 0)
        if seconds < 60:
            raise ApiError(status=400, code="invalid_payload", message="admin_live_duration precisa ser >= 60.")
        normalized["admin_live_duration"] = int(seconds)

    current = _load_config()
    merged = deep_merge(current, normalized) if merge else normalized
    saved = _save_config(merged, actor=actor)
    return ok(saved)


@router.post("/toggle")
def saldo_toggle(payload: Optional[Dict[str, Any]] = Body(None)) -> Dict[str, Any]:
    cfg = _load_config()
    actor = _normalize_actor(payload)
    if isinstance(payload, dict) and "enabled" in payload:
        cfg["enabled"] = bool(payload.get("enabled"))
    else:
        cfg["enabled"] = not bool(cfg.get("enabled", True))
    saved = _save_config(cfg, actor=actor)
    return ok({"enabled": bool(saved.get("enabled", True)), "config": saved})


@router.get("/dashboard")
def saldo_dashboard(guild_id: str = Query(..., description="ID do servidor (guild)")) -> Dict[str, Any]:
    if not _is_valid_snowflake(guild_id):
        raise ApiError(status=400, code="invalid_guild_id", message="guild_id invalido.")

    cfg = _load_config()
    saldos = _load_saldos()
    topups = _load_topups()

    total_balance, users_with_balance = _sum_balances_for_guild(saldos, str(guild_id))
    counts = _count_topups_for_guild(topups, str(guild_id))
    gateways = _gateway_summary()

    return ok(
        {
            "guild_id": str(guild_id),
            "config": cfg,
            "balances": {"total": total_balance, "users_with_balance": users_with_balance},
            "topups": {"counts": counts},
            "gateways": gateways,
            "methods_available": _available_methods(),
        }
    )


@router.get("/topups")
def saldo_topups_list(
    guild_id: str = Query(..., description="ID do servidor (guild)"),
    filter_key: str = Query("pending", alias="filter"),
    status: Optional[str] = Query(None, description="Sobrescreve filter."),
    method: Optional[str] = Query(None, description="mercadopago|efi|semiauto"),
    user_id: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    sort: str = Query("created_desc", description="created_desc|created_asc|updated_desc|updated_asc|amount_desc|amount_asc"),
    details: bool = Query(False),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Dict[str, Any]:
    if not _is_valid_snowflake(guild_id):
        raise ApiError(status=400, code="invalid_guild_id", message="guild_id invalido.")

    allowed_filters = {"pending", "paid", "final", "draft", "all", "blocked", "cancelled", "expired", "error"}
    chosen_filter = str(status or filter_key or "").strip().lower()
    if chosen_filter not in allowed_filters:
        raise ApiError(status=400, code="invalid_filter", message=f"filter invalido. Use: {sorted(allowed_filters)}")

    if method and method not in {"mercadopago", "efi", "semiauto"}:
        raise ApiError(status=400, code="invalid_method", message="method invalido.")

    if user_id and not _is_valid_snowflake(str(user_id)):
        raise ApiError(status=400, code="invalid_user_id", message="user_id invalido.")

    cfg = _load_config()
    topups = _load_topups()
    items = _filter_topups(
        topups,
        str(guild_id),
        chosen_filter,
        user_id=str(user_id) if user_id else None,
        method=method,
        search=search,
    )
    items = _sort_topups(items, sort)
    total = len(items)
    slice_items = items[offset : offset + limit]

    out: List[Dict[str, Any]] = []
    for entry in slice_items:
        enriched = _enrich_topup(entry, cfg=cfg, details=details)
        out.append(enriched)

    return ok(
        {
            "guild_id": str(guild_id),
            "filter": chosen_filter,
            "items": out,
            "total": total,
            "limit": limit,
            "offset": offset,
        }
    )


@router.get("/topups/{topup_id}")
def saldo_topup_get(topup_id: str) -> Dict[str, Any]:
    cfg = _load_config()
    entry = _get_topup_or_404(topup_id)
    return ok(_enrich_topup(entry, cfg=cfg, details=True))


@router.get("/topups/{topup_id}/pix")
def saldo_topup_pix(topup_id: str) -> Dict[str, Any]:
    topup = _get_topup_or_404(topup_id)
    payment = topup.get("payment") or {}
    if not isinstance(payment, dict):
        payment = {}
    pix = str(payment.get("copiacola") or "").strip()
    qr_url = str(payment.get("qr_url") or "").strip()
    if not pix and not qr_url:
        raise ApiError(status=404, code="pix_not_found", message="Sem PIX/QR para esta recarga.")
    return ok({"id": topup_id, "pix": pix or None, "qr_url": qr_url or None})


@router.post("/topups/{topup_id}/approve")
def saldo_topup_approve(topup_id: str, payload: Optional[Dict[str, Any]] = Body(None)) -> Dict[str, Any]:
    topup = _get_topup_or_404(topup_id)
    actor = _normalize_actor(payload)
    force = bool(payload.get("force")) if isinstance(payload, dict) else False

    if str(topup.get("status")) != "pending":
        raise ApiError(status=409, code="invalid_status", message="Apenas recargas pendentes podem ser aprovadas.")

    if str(topup.get("method")) != "semiauto" and not force:
        raise ApiError(
            status=400,
            code="invalid_method",
            message="Aprovacao manual e destinada ao metodo semiauto. Use force=true em emergencias.",
        )

    updated = _apply_credit({"id": topup_id, **topup}, actor=actor, extra_events=[{"event": "approve"}])
    return ok({"credited": updated.get("_meta", {}).get("credited"), "topup": updated})


@router.post("/topups/{topup_id}/cancel")
def saldo_topup_cancel(topup_id: str, payload: Optional[Dict[str, Any]] = Body(None)) -> Dict[str, Any]:
    topup = _get_topup_or_404(topup_id)
    actor = _normalize_actor(payload)
    reason = "admin_cancel"
    if isinstance(payload, dict) and payload.get("reason"):
        reason = str(payload.get("reason") or "").strip()[:120] or reason

    status = str(topup.get("status"))
    if status not in {"pending", "draft"}:
        raise ApiError(status=409, code="invalid_status", message="Apenas recargas draft/pendentes podem ser canceladas.")

    gateway_cancelled: Optional[bool] = None
    gateway_error: Optional[str] = None

    method = str(topup.get("method") or "").strip()
    payment = topup.get("payment") or {}
    if not isinstance(payment, dict):
        payment = {}

    if method == "mercadopago":
        payment_id = str(payment.get("payment_id") or payment.get("paymentID") or payment.get("paymentId") or "").strip()
        token = _mp_access_token() or ""
        if payment_id and token:
            try:
                gateway_cancelled = _mercadopago_cancel_payment(payment_id, token)
            except Exception as exc:
                gateway_cancelled = False
                gateway_error = str(exc)
        else:
            gateway_cancelled = False
            gateway_error = "payment_id/access_token ausente"

    updated = _update_topup(
        topup_id,
        {"status": "cancelled", "cancelled_at": _now_iso(), "cancel_reason": reason},
        actor=actor,
        extra_events=[{"event": "cancel", "reason": reason, "gateway": gateway_cancelled}],
    )
    return ok({"topup": updated, "gateway_cancelled": gateway_cancelled, "gateway_error": gateway_error})


@router.post("/topups/{topup_id}/check")
async def saldo_topup_check(topup_id: str, payload: Optional[Dict[str, Any]] = Body(None)) -> Dict[str, Any]:
    topup = _get_topup_or_404(topup_id)
    actor = _normalize_actor(payload)

    if str(topup.get("status")) != "pending":
        raise ApiError(status=409, code="invalid_status", message="Apenas recargas pendentes podem ser verificadas.")

    method = str(topup.get("method") or "").strip()
    if not method:
        raise ApiError(status=400, code="invalid_topup", message="Recarga sem metodo de pagamento.")
    if method == "semiauto":
        raise ApiError(status=400, code="invalid_method", message="SemiAuto e manual: use /approve.")

    cfg = _load_config()
    exp_at = _expires_at(topup, cfg=cfg)
    if exp_at and _now_utc() >= exp_at:
        updated = _update_topup(
            topup_id,
            {"status": "expired", "expired_at": _now_iso()},
            actor=actor,
            extra_events=[{"event": "expired"}],
        )
        return ok({"result": "expired", "topup": updated})

    status = await _check_payment_status(topup)
    _update_topup(
        topup_id,
        {"last_check_at": _now_iso()},
        actor=actor,
        extra_events=[{"event": "check", "result": status}],
    )

    if status == "approved":
        updated = _apply_credit(
            {"id": topup_id, **topup},
            actor=actor,
            extra_events=[{"event": "check", "result": "approved"}],
        )
        return ok({"result": "approved", "credited": updated.get("_meta", {}).get("credited"), "topup": updated})

    if status == "blocked":
        updated = _update_topup(
            topup_id,
            {"status": "blocked", "blocked_at": _now_iso()},
            actor=actor,
            extra_events=[{"event": "blocked"}],
        )
        return ok({"result": "blocked", "topup": updated})

    if status == "cancelled":
        updated = _update_topup(
            topup_id,
            {"status": "expired", "expired_at": _now_iso()},
            actor=actor,
            extra_events=[{"event": "expired"}],
        )
        return ok({"result": "cancelled", "topup": updated})

    if status == "error":
        return ok({"result": "error", "topup": topup})

    return ok({"result": "pending", "topup": topup})


@router.get("/balances")
def saldo_balances_list(
    guild_id: str = Query(..., description="ID do servidor (guild)"),
    include_zero: bool = Query(False),
    min_balance: Optional[float] = Query(None, ge=0),
    max_balance: Optional[float] = Query(None, ge=0),
    sort: str = Query("balance_desc", description="balance_desc|balance_asc|updated_desc|updated_asc|user_id"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> Dict[str, Any]:
    if not _is_valid_snowflake(guild_id):
        raise ApiError(status=400, code="invalid_guild_id", message="guild_id invalido.")

    saldos = _load_saldos()
    guild = saldos.get(str(guild_id), {})
    if not isinstance(guild, dict):
        guild = {}

    items: List[Dict[str, Any]] = []
    for user_id, entry in guild.items():
        if not isinstance(entry, dict):
            continue
        balance = _safe_float(entry.get("saldo", 0.0), 0.0)
        if not include_zero and balance <= 0:
            continue
        if min_balance is not None and balance < float(min_balance):
            continue
        if max_balance is not None and balance > float(max_balance):
            continue
        items.append(
            {
                "user_id": str(user_id),
                "balance": round(balance, 2),
                "updated_at": entry.get("updated_at"),
                "updated_by": entry.get("updated_by"),
            }
        )

    items = _sort_balances(items, sort)
    total = len(items)
    slice_items = items[offset : offset + limit]

    total_balance, users_with_balance = _sum_balances_for_guild(saldos, str(guild_id))
    return ok(
        {
            "guild_id": str(guild_id),
            "items": slice_items,
            "total": total,
            "limit": limit,
            "offset": offset,
            "summary": {"total_balance": total_balance, "users_with_balance": users_with_balance},
        }
    )


@router.get("/balances/{user_id}")
def saldo_balance_get(
    user_id: str,
    guild_id: str = Query(..., description="ID do servidor (guild)"),
    include_topups: bool = Query(False),
    topups_limit: int = Query(20, ge=1, le=200),
) -> Dict[str, Any]:
    if not _is_valid_snowflake(guild_id):
        raise ApiError(status=400, code="invalid_guild_id", message="guild_id invalido.")
    if not _is_valid_snowflake(user_id):
        raise ApiError(status=400, code="invalid_user_id", message="user_id invalido.")

    saldos = _load_saldos()
    guild = saldos.get(str(guild_id), {})
    entry = guild.get(str(user_id), {}) if isinstance(guild, dict) else {}
    exists = isinstance(entry, dict) and bool(entry)
    balance = _safe_float(entry.get("saldo", 0.0), 0.0) if exists else 0.0

    payload: Dict[str, Any] = {
        "guild_id": str(guild_id),
        "user_id": str(user_id),
        "exists": exists,
        "balance": round(balance, 2),
        "updated_at": entry.get("updated_at") if exists else None,
        "updated_by": entry.get("updated_by") if exists else None,
    }

    if include_topups:
        topups = _load_topups()
        items = _filter_topups(topups, str(guild_id), "all", user_id=str(user_id))
        items = _sort_topups(items, "created_desc")
        payload["topups"] = items[:topups_limit]

    return ok(payload)


@router.get("/bancos")
def saldo_bancos_get() -> Dict[str, Any]:
    data = _load_bancos()
    return ok(
        {
            "bancosdisponiveis": _normalize_list(data.get("bancosdisponiveis")),
            "bancosbloqueados": _normalize_list(data.get("bancosbloqueados")),
        }
    )


@router.post("/bancos/bloqueados")
def saldo_bancos_bloqueados_update(
    payload: Any = Body(...),
    replace: bool = Query(False),
) -> Dict[str, Any]:
    actor = _normalize_actor(payload)
    data = _load_bancos()
    current = _normalize_list(data.get("bancosbloqueados"))

    add_items: List[str] = []
    remove_items: List[str] = []
    items: List[str] = []

    if isinstance(payload, dict):
        add_items = _normalize_list(payload.get("add"))
        remove_items = _normalize_list(payload.get("remove"))
        items = _normalize_list(
            payload.get("items")
            or payload.get("bancosbloqueados")
            or payload.get("blocked")
            or payload.get("banks")
        )
    else:
        items = _normalize_list(payload)

    if add_items or remove_items:
        updated = [bank for bank in current if bank not in remove_items]
        for bank in add_items:
            if bank not in updated:
                updated.append(bank)
    elif items:
        if replace:
            updated = items
        else:
            updated = list(current)
            for bank in items:
                if bank not in updated:
                    updated.append(bank)
    else:
        raise ApiError(status=400, code="invalid_payload", message="Informe bancos para atualizar.")

    data["bancosbloqueados"] = updated
    saved = _save_bancos(data, actor=actor)
    return ok({"bancosbloqueados": _normalize_list(saved.get("bancosbloqueados"))})
