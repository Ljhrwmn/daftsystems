from __future__ import annotations

import json
import random
import re
import time
from datetime import datetime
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


MODULE_ID = "giveaways"
router = APIRouter(prefix="/giveaways", tags=["giveaways"], dependencies=[Depends(require_api_key)])

REPO_ROOT = settings.repo_root

_DB_GIVEAWAYS = REPO_ROOT / "Database" / "Giveaways" / "giveaways.json"
_DB_DRAFTS = REPO_ROOT / "Database" / "Giveaways" / "drafts.json"
_DB_CONFIG = REPO_ROOT / "Database" / "Giveaways" / "config.json"
_DB_PRODUTOS = REPO_ROOT / "Database" / "Vendas" / "produtos.json"

_CONFIG_LOCK = Lock()
_DRAFTS_LOCK = Lock()
_GIVEAWAYS_LOCK = Lock()
_PRODUTOS_LOCK = Lock()

_DURATION_RE = re.compile(r"(\\d+)\\s*([smhdw])")


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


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
    extra: Optional[Dict[str, Any]] = None,
) -> None:
    def _writer(dest: str, data: Any) -> None:
        _write_json_atomic(Path(dest), data)

    merged_extra: Dict[str, Any] = {}
    if isinstance(extra, dict):
        merged_extra.update(extra)
    if actor:
        merged_extra.setdefault("actor", actor)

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
                extra=merged_extra or None,
                source="panel.giveaways",
            )
        else:
            _writer(str(path), payload)

    if lock:
        with lock:
            _do_write()
    else:
        _do_write()


def _load_json(path: Path, default: Any) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:
        return default


def _now_ts() -> int:
    return int(time.time())


def _now_iso() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat()


def _generate_id(length: int = 10) -> str:
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    return "".join(random.choice(alphabet) for _ in range(length))


def _safe_int(value: Any, default: int = 0, min_value: Optional[int] = None, max_value: Optional[int] = None) -> int:
    try:
        num = int(str(value).strip())
    except Exception:
        return default
    if min_value is not None and num < min_value:
        num = min_value
    if max_value is not None and num > max_value:
        num = max_value
    return num


def _safe_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return default


def _normalize_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    text = text.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", "\t")
    return text


def _normalize_actor(payload: Any) -> str:
    if isinstance(payload, dict):
        for key in ("actor", "by", "user", "user_id", "admin", "admin_id", "created_by", "host_id"):
            value = payload.get(key)
            if value:
                return str(value).strip()
    return "panel-api"


def _parse_duration(text: Any) -> Optional[int]:
    if not text:
        return None
    cleaned = str(text).strip().lower()
    if cleaned.isdigit():
        seconds = int(cleaned) * 60
        return seconds if seconds > 0 else None

    total = 0
    for number, unit in _DURATION_RE.findall(cleaned):
        value = int(number)
        if unit == "s":
            total += value
        elif unit == "m":
            total += value * 60
        elif unit == "h":
            total += value * 3600
        elif unit == "d":
            total += value * 86400
        elif unit == "w":
            total += value * 604800
    return total if total > 0 else None


def _default_card_config() -> Dict[str, Any]:
    return {
        "layout": "detailed",
        "show_description": True,
        "show_rules": False,
        "show_host": True,
        "show_bonus_roles": False,
        "show_entries": True,
        "show_total_entries": True,
        "show_end_time": True,
        "show_status": True,
        "show_product": True,
        "info_enabled": True,
        "leave_enabled": True,
        "thumbnail_mode": "brand",
        "thumbnail_url": "",
        "join_label": "Participar",
        "info_label": "Info",
        "leave_label": "Sair",
        "join_emoji": "mais2",
        "info_emoji": "mensagem",
        "leave_emoji": "apagar",
    }


def _default_config() -> Dict[str, Any]:
    return {
        "defaults": {
            "title": "Giveaway",
            "description": "Clique no botao para participar.",
            "prize": "Premio",
            "rules": "",
            "duration": "1h",
            "winners": 1,
            "entries_per_user": 1,
            "max_entries_per_user": 1,
            "cap_entries_to_max": False,
            "channel_id": "",
            "message_template": (
                "**{title}**\n"
                "{description}\n\n"
                "**Premio**\n{prize}\n\n"
                "**Detalhes**\n"
                "- Fim: {ends_at}\n"
                "- Ganhadores: {winners}\n"
                "- Entradas base: {entries}\n"
                "{rules_block}"
            ),
            "reserve_stock": True,
            "update_message": True,
            "bonus_roles": {},
            "card": _default_card_config(),
        }
    }


def _normalize_bonus_roles(value: Any) -> Dict[str, int]:
    if not isinstance(value, dict):
        return {}
    output: Dict[str, int] = {}
    for role_id, bonus in value.items():
        role_text = str(role_id).strip()
        if not role_text:
            continue
        bonus_int = _safe_int(bonus, 0, 0)
        output[role_text] = bonus_int
    return output


def _normalize_card(card: Any, *, base: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    defaults = _default_card_config()
    normalized = dict(base or defaults)
    if isinstance(card, dict):
        normalized.update(card)

    layout = str(normalized.get("layout", "detailed")).strip().lower()
    if layout not in {"detailed", "compact"}:
        layout = "detailed"
    normalized["layout"] = layout

    thumb_mode = str(normalized.get("thumbnail_mode", "brand")).strip().lower()
    if thumb_mode not in {"brand", "guild", "custom", "none"}:
        thumb_mode = "brand"
    normalized["thumbnail_mode"] = thumb_mode

    for key in [
        "show_description",
        "show_rules",
        "show_host",
        "show_bonus_roles",
        "show_entries",
        "show_total_entries",
        "show_end_time",
        "show_status",
        "show_product",
        "info_enabled",
        "leave_enabled",
    ]:
        normalized[key] = bool(normalized.get(key, defaults.get(key)))

    for key in ["thumbnail_url", "join_label", "info_label", "leave_label", "join_emoji", "info_emoji", "leave_emoji"]:
        value = normalized.get(key, defaults.get(key) or "")
        normalized[key] = str(value or "")

    return normalized


def _load_config() -> Dict[str, Any]:
    data = _load_json(_DB_CONFIG, {})
    if not isinstance(data, dict):
        data = {}
    merged = deep_merge(_default_config(), data)
    defaults = merged.get("defaults", {})
    if not isinstance(defaults, dict):
        defaults = {}
    defaults = deep_merge(_default_config()["defaults"], defaults)
    defaults["bonus_roles"] = _normalize_bonus_roles(defaults.get("bonus_roles"))
    defaults["card"] = _normalize_card(defaults.get("card"))
    merged["defaults"] = defaults
    return merged


def _save_config(data: Dict[str, Any], *, actor: Optional[str] = None) -> Dict[str, Any]:
    _save_json(
        _DB_CONFIG,
        data,
        lock=_CONFIG_LOCK,
        actor=actor,
        action="giveaways.config.update",
        category="giveaways",
        label="Giveaways - configuracoes",
        target={"type": "config", "path": str(_DB_CONFIG)},
    )
    return data


def _load_drafts() -> Dict[str, Any]:
    data = _load_json(_DB_DRAFTS, {})
    return data if isinstance(data, dict) else {}


def _save_drafts(
    data: Dict[str, Any],
    *,
    lock: Optional[Lock] = _DRAFTS_LOCK,
    actor: Optional[str] = None,
    action: Optional[str] = None,
    target: Optional[Dict[str, Any]] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> None:
    _save_json(
        _DB_DRAFTS,
        data,
        lock=lock,
        actor=actor,
        action=action or "giveaways.drafts.update",
        category="giveaways",
        label="Giveaways - rascunhos",
        target=target,
        extra=extra,
    )


def _load_giveaways() -> Dict[str, Any]:
    data = _load_json(_DB_GIVEAWAYS, {})
    return data if isinstance(data, dict) else {}


def _save_giveaways(
    data: Dict[str, Any],
    *,
    lock: Optional[Lock] = _GIVEAWAYS_LOCK,
    actor: Optional[str] = None,
    action: Optional[str] = None,
    target: Optional[Dict[str, Any]] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> None:
    _save_json(
        _DB_GIVEAWAYS,
        data,
        lock=lock,
        actor=actor,
        action=action or "giveaways.data.update",
        category="giveaways",
        label="Giveaways - sorteios",
        target=target,
        extra=extra,
    )


def _load_produtos() -> Dict[str, Any]:
    data = _load_json(_DB_PRODUTOS, {})
    return data if isinstance(data, dict) else {}


def _save_produtos(
    data: Dict[str, Any],
    *,
    lock: Optional[Lock] = _PRODUTOS_LOCK,
    actor: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> None:
    _save_json(
        _DB_PRODUTOS,
        data,
        lock=lock,
        actor=actor,
        action="produtos.update",
        category="produtos",
        label="Produtos - estoque",
        target={"type": "produtos", "path": str(_DB_PRODUTOS)},
        extra=extra,
    )


def _reserve_stock(
    produto_id: str,
    campo_id: str,
    quantidade: int,
    *,
    actor: Optional[str] = None,
    giveaway_id: Optional[str] = None,
) -> Tuple[Optional[List[str]], Optional[str]]:
    if quantidade <= 0:
        return [], None
    with _PRODUTOS_LOCK:
        db = _load_produtos()
        produto = db.get(produto_id)
        if not isinstance(produto, dict):
            return None, "Produto nao encontrado."
        campos = produto.get("campos", {})
        if not isinstance(campos, dict):
            return None, "Produto sem itens configurados."
        campo = campos.get(campo_id)
        if not isinstance(campo, dict):
            return None, "Item nao encontrado."
        estoque = campo.get("estoque", [])
        if not isinstance(estoque, list):
            estoque = []
        if quantidade > len(estoque):
            return None, "Estoque insuficiente."
        items = list(estoque[:quantidade])
        campo["estoque"] = estoque[quantidade:]
        produto["campos"][campo_id] = campo
        db[produto_id] = produto
        _save_produtos(
            db,
            lock=None,
            actor=actor,
            extra={"event": "reserve", "giveaway_id": giveaway_id, "produto_id": produto_id, "campo_id": campo_id},
        )
        return items, None


def _return_stock(
    produto_id: str,
    campo_id: str,
    items: List[str],
    *,
    actor: Optional[str] = None,
    giveaway_id: Optional[str] = None,
) -> Optional[str]:
    if not items:
        return None
    with _PRODUTOS_LOCK:
        db = _load_produtos()
        produto = db.get(produto_id)
        if not isinstance(produto, dict):
            return "Produto nao encontrado."
        campos = produto.get("campos", {})
        if not isinstance(campos, dict):
            return "Produto sem itens configurados."
        campo = campos.get(campo_id)
        if not isinstance(campo, dict):
            return "Item nao encontrado."
        estoque = campo.get("estoque", [])
        if not isinstance(estoque, list):
            estoque = []
        campo["estoque"] = list(items) + estoque
        produto["campos"][campo_id] = campo
        db[produto_id] = produto
        _save_produtos(
            db,
            lock=None,
            actor=actor,
            extra={"event": "return", "giveaway_id": giveaway_id, "produto_id": produto_id, "campo_id": campo_id},
        )
    return None


def _choose_winners(participants: Dict[str, Any], winners_count: int) -> List[str]:
    pool: List[str] = []
    for user_id, data in participants.items():
        entries = _safe_int(data.get("entries", 0), 0, 0) if isinstance(data, dict) else 0
        if entries > 0:
            pool.extend([str(user_id)] * entries)

    winners: List[str] = []
    used: set[str] = set()
    while pool and len(winners) < winners_count:
        pick = random.choice(pool)
        if pick in used:
            pool = [x for x in pool if x != pick]
            continue
        winners.append(pick)
        used.add(pick)
        pool = [x for x in pool if x != pick]
    return winners


def _participants_text(giveaway_id: str, giveaway: Dict[str, Any]) -> str:
    participants = giveaway.get("participants", {})
    if not isinstance(participants, dict):
        participants = {}

    lines = [
        f"Giveaway: {giveaway.get('title','')}",
        f"ID: {giveaway_id}",
        f"Status: {giveaway.get('status','')}",
        f"Gerado em: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}",
        "",
        "user_id\\tentries\\tjoined_at",
    ]

    for user_id, pdata in participants.items():
        if not isinstance(pdata, dict):
            continue
        entries = _safe_int(pdata.get("entries", 0), 0, 0)
        joined_at = pdata.get("joined_at")
        joined = datetime.fromtimestamp(joined_at).strftime("%Y-%m-%d %H:%M:%S") if joined_at else "-"
        lines.append(f"{user_id}\\t{entries}\\t{joined}")

    return "\n".join(lines)


def _draft_from_defaults(defaults: Dict[str, Any], *, actor: Optional[str] = None) -> Dict[str, Any]:
    draft_id = _generate_id(10)
    card = _normalize_card(defaults.get("card"))
    entries_per_user = _safe_int(defaults.get("entries_per_user", 1), 1, 1)
    max_entries = _safe_int(defaults.get("max_entries_per_user", entries_per_user), entries_per_user, entries_per_user)
    now = _now_ts()
    created_by = actor if actor and str(actor).isdigit() else None
    return {
        "id": draft_id,
        "created_by": created_by,
        "title": defaults.get("title", "Giveaway"),
        "description": defaults.get("description", ""),
        "prize": defaults.get("prize", "Premio"),
        "rules": defaults.get("rules", ""),
        "duration": defaults.get("duration", "1h"),
        "winners": _safe_int(defaults.get("winners", 1), 1, 1),
        "entries_per_user": entries_per_user,
        "max_entries_per_user": max_entries,
        "cap_entries_to_max": bool(defaults.get("cap_entries_to_max", False)),
        "channel_id": defaults.get("channel_id", ""),
        "message_template": defaults.get("message_template", ""),
        "reserve_stock": bool(defaults.get("reserve_stock", True)),
        "bonus_roles": dict(defaults.get("bonus_roles", {}) or {}),
        "product_id": "",
        "campo_id": "",
        "created_at": now,
        "updated_at": now,
        "update_message": bool(defaults.get("update_message", True)),
        "card": card,
    }


def _apply_draft_updates(draft: Dict[str, Any], payload: Dict[str, Any]) -> None:
    if "title" in payload:
        draft["title"] = str(payload.get("title") or "").strip() or "Giveaway"
    if "description" in payload:
        draft["description"] = _normalize_text(payload.get("description", ""))
    if "prize" in payload:
        draft["prize"] = str(payload.get("prize") or "").strip()
    if "rules" in payload:
        draft["rules"] = _normalize_text(payload.get("rules", ""))
    if "duration" in payload:
        duration = str(payload.get("duration") or "").strip()
        if _parse_duration(duration) is None:
            raise ApiError(status=400, code="invalid_duration", message="Duracao invalida. Use ex: 1h, 30m.")
        draft["duration"] = duration
    if "winners" in payload:
        draft["winners"] = _safe_int(payload.get("winners"), 1, 1)
    if "entries_per_user" in payload:
        draft["entries_per_user"] = _safe_int(payload.get("entries_per_user"), 1, 1)
    if "max_entries_per_user" in payload:
        draft["max_entries_per_user"] = _safe_int(
            payload.get("max_entries_per_user"), draft.get("entries_per_user", 1), draft.get("entries_per_user", 1)
        )
    if "cap_entries_to_max" in payload:
        draft["cap_entries_to_max"] = _safe_bool(payload.get("cap_entries_to_max"), False)
    if "channel_id" in payload:
        draft["channel_id"] = str(payload.get("channel_id") or "").strip()
    if "message_template" in payload:
        draft["message_template"] = _normalize_text(payload.get("message_template", ""))
    if "reserve_stock" in payload:
        draft["reserve_stock"] = _safe_bool(payload.get("reserve_stock"), True)
    if "update_message" in payload:
        draft["update_message"] = _safe_bool(payload.get("update_message"), True)
    if "bonus_roles" in payload:
        draft["bonus_roles"] = _normalize_bonus_roles(payload.get("bonus_roles"))
    if "product_id" in payload:
        draft["product_id"] = str(payload.get("product_id") or "").strip()
        if not draft.get("product_id"):
            draft["campo_id"] = ""
    if "campo_id" in payload:
        draft["campo_id"] = str(payload.get("campo_id") or "").strip()
    if "card" in payload:
        draft["card"] = _normalize_card(payload.get("card"), base=_normalize_card(draft.get("card")))

    base_entries = _safe_int(draft.get("entries_per_user", 1), 1, 1)
    draft["entries_per_user"] = base_entries
    draft["max_entries_per_user"] = _safe_int(draft.get("max_entries_per_user", base_entries), base_entries, base_entries)

    draft["updated_at"] = _now_ts()


def _apply_config_updates(defaults: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
    if "defaults" in payload and isinstance(payload.get("defaults"), dict):
        payload = payload["defaults"]

    if "title" in payload:
        defaults["title"] = str(payload.get("title") or "").strip() or "Giveaway"
    if "description" in payload:
        defaults["description"] = _normalize_text(payload.get("description", ""))
    if "prize" in payload:
        defaults["prize"] = str(payload.get("prize") or "").strip()
    if "rules" in payload:
        defaults["rules"] = _normalize_text(payload.get("rules", ""))
    if "duration" in payload:
        duration = str(payload.get("duration") or "").strip()
        if _parse_duration(duration) is None:
            raise ApiError(status=400, code="invalid_duration", message="Duracao invalida. Use ex: 1h, 30m.")
        defaults["duration"] = duration
    if "winners" in payload:
        defaults["winners"] = _safe_int(payload.get("winners"), 1, 1)
    if "entries_per_user" in payload:
        defaults["entries_per_user"] = _safe_int(payload.get("entries_per_user"), 1, 1)
    if "max_entries_per_user" in payload:
        defaults["max_entries_per_user"] = _safe_int(
            payload.get("max_entries_per_user"), defaults.get("entries_per_user", 1), defaults.get("entries_per_user", 1)
        )
    if "cap_entries_to_max" in payload:
        defaults["cap_entries_to_max"] = _safe_bool(payload.get("cap_entries_to_max"), False)
    if "channel_id" in payload:
        defaults["channel_id"] = str(payload.get("channel_id") or "").strip()
    if "message_template" in payload:
        defaults["message_template"] = _normalize_text(payload.get("message_template", ""))
    if "reserve_stock" in payload:
        defaults["reserve_stock"] = _safe_bool(payload.get("reserve_stock"), True)
    if "update_message" in payload:
        defaults["update_message"] = _safe_bool(payload.get("update_message"), True)
    if "bonus_roles" in payload:
        defaults["bonus_roles"] = _normalize_bonus_roles(payload.get("bonus_roles"))
    if "card" in payload:
        defaults["card"] = _normalize_card(payload.get("card"), base=_normalize_card(defaults.get("card")))

    base_entries = _safe_int(defaults.get("entries_per_user", 1), 1, 1)
    defaults["entries_per_user"] = base_entries
    defaults["max_entries_per_user"] = _safe_int(defaults.get("max_entries_per_user", base_entries), base_entries, base_entries)

    defaults["bonus_roles"] = _normalize_bonus_roles(defaults.get("bonus_roles"))
    defaults["card"] = _normalize_card(defaults.get("card"))
    return defaults


def _normalize_giveaway_entry(giveaway_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
    entry = dict(data)
    entry.setdefault("id", giveaway_id)
    return entry


def _get_giveaway_or_404(giveaway_id: str) -> Dict[str, Any]:
    giveaways = _load_giveaways()
    giveaway = giveaways.get(giveaway_id)
    if not isinstance(giveaway, dict):
        raise ApiError(status=404, code="giveaway_not_found", message="Sorteio nao encontrado.")
    return _normalize_giveaway_entry(giveaway_id, giveaway)


def _get_draft_or_404(draft_id: str) -> Dict[str, Any]:
    drafts = _load_drafts()
    draft = drafts.get(draft_id)
    if not isinstance(draft, dict):
        raise ApiError(status=404, code="draft_not_found", message="Rascunho nao encontrado.")
    return dict(draft)


@router.get("/config")
def giveaways_config_get() -> Dict[str, Any]:
    return ok(_load_config())


@router.put("/config")
def giveaways_config_put(
    payload: Dict[str, Any] = Body(...),
    merge: bool = Query(True),
) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ApiError(status=400, code="invalid_payload", message="Payload precisa ser objeto JSON.")
    actor = _normalize_actor(payload)
    current = _load_config()
    defaults = current.get("defaults", {})
    if not isinstance(defaults, dict):
        defaults = {}
    defaults = deep_merge(_default_config()["defaults"], defaults)

    updated_defaults = _apply_config_updates(dict(defaults), payload)
    new_cfg = {"defaults": updated_defaults}
    if merge:
        new_cfg = deep_merge(current, new_cfg)

    saved = _save_config(new_cfg, actor=actor)
    return ok(saved)


@router.get("/summary")
def giveaways_summary() -> Dict[str, Any]:
    giveaways = _load_giveaways()
    counts = {"total": 0, "running": 0, "ended": 0, "cancelled": 0, "ending": 0, "other": 0}
    for item in giveaways.values():
        if not isinstance(item, dict):
            continue
        counts["total"] += 1
        status = str(item.get("status") or "").lower()
        if status in counts:
            counts[status] += 1
        else:
            counts["other"] += 1
    drafts = _load_drafts()
    return ok({"giveaways": counts, "drafts": {"total": len(drafts)}})


@router.get("/")
def giveaways_list(
    status: str = Query("all", description="all|running|ended|cancelled|ending"),
    search: Optional[str] = Query(None),
    sort: str = Query("created_desc", description="created_desc|created_asc|end_desc|end_asc"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> Dict[str, Any]:
    allowed_status = {"all", "running", "ended", "cancelled", "ending"}
    if status not in allowed_status:
        raise ApiError(status=400, code="invalid_status", message=f"status invalido. Use: {sorted(allowed_status)}")

    giveaways = _load_giveaways()
    items: List[Dict[str, Any]] = []
    search_text = str(search or "").strip().lower()
    for gid, data in giveaways.items():
        if not isinstance(data, dict):
            continue
        if status != "all" and str(data.get("status") or "").lower() != status:
            continue
        if search_text:
            haystack = " ".join(
                str(x or "").lower()
                for x in [gid, data.get("title"), data.get("prize"), data.get("channel_id"), data.get("status")]
            )
            if search_text not in haystack:
                continue
        items.append(_normalize_giveaway_entry(gid, data))

    def _sort_key(entry: Dict[str, Any]) -> int:
        if sort.startswith("end"):
            return _safe_int(entry.get("end_at"), 0)
        return _safe_int(entry.get("created_at"), 0)

    reverse = sort.endswith("desc")
    items.sort(key=_sort_key, reverse=reverse)

    total = len(items)
    sliced = items[offset : offset + limit]
    return ok({"items": sliced, "total": total, "limit": limit, "offset": offset})


@router.get("/drafts")
def giveaways_drafts_list(
    search: Optional[str] = Query(None),
    sort: str = Query("created_desc", description="created_desc|created_asc|updated_desc|updated_asc|title"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> Dict[str, Any]:
    drafts = _load_drafts()
    items: List[Dict[str, Any]] = []
    search_text = str(search or "").strip().lower()
    for draft_id, data in drafts.items():
        if not isinstance(data, dict):
            continue
        if search_text:
            haystack = " ".join(
                str(x or "").lower()
                for x in [draft_id, data.get("title"), data.get("prize"), data.get("channel_id")]
            )
            if search_text not in haystack:
                continue
        entry = dict(data)
        entry.setdefault("id", draft_id)
        items.append(entry)

    if sort == "created_asc":
        items.sort(key=lambda x: _safe_int(x.get("created_at"), 0))
    elif sort == "updated_desc":
        items.sort(key=lambda x: _safe_int(x.get("updated_at"), 0), reverse=True)
    elif sort == "updated_asc":
        items.sort(key=lambda x: _safe_int(x.get("updated_at"), 0))
    elif sort == "title":
        items.sort(key=lambda x: str(x.get("title") or "").lower())
    else:
        items.sort(key=lambda x: _safe_int(x.get("created_at"), 0), reverse=True)

    total = len(items)
    sliced = items[offset : offset + limit]
    return ok({"items": sliced, "total": total, "limit": limit, "offset": offset})


@router.post("/drafts")
def giveaways_drafts_create(payload: Optional[Dict[str, Any]] = Body(None)) -> Dict[str, Any]:
    actor = _normalize_actor(payload)
    config = _load_config()
    defaults = config.get("defaults", {})
    if not isinstance(defaults, dict):
        defaults = _default_config()["defaults"]
    draft = _draft_from_defaults(defaults, actor=actor)
    if isinstance(payload, dict):
        _apply_draft_updates(draft, payload)
    drafts = _load_drafts()
    drafts[draft["id"]] = draft
    _save_drafts(
        drafts,
        actor=actor,
        action="giveaway.draft.create",
        target={"type": "draft", "id": draft["id"], "name": draft.get("title")},
    )
    return ok(draft)


@router.get("/drafts/{draft_id}")
def giveaways_drafts_get(draft_id: str) -> Dict[str, Any]:
    draft = _get_draft_or_404(draft_id)
    draft.setdefault("id", draft_id)
    return ok(draft)


@router.put("/drafts/{draft_id}")
def giveaways_drafts_update(
    draft_id: str,
    payload: Dict[str, Any] = Body(...),
) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ApiError(status=400, code="invalid_payload", message="Payload precisa ser objeto JSON.")
    actor = _normalize_actor(payload)
    drafts = _load_drafts()
    draft = drafts.get(draft_id)
    if not isinstance(draft, dict):
        raise ApiError(status=404, code="draft_not_found", message="Rascunho nao encontrado.")
    _apply_draft_updates(draft, payload)
    drafts[draft_id] = draft
    _save_drafts(
        drafts,
        actor=actor,
        action="giveaway.draft.update",
        target={"type": "draft", "id": draft_id, "name": draft.get("title")},
    )
    return ok(draft)


@router.delete("/drafts/{draft_id}")
def giveaways_drafts_delete(draft_id: str, payload: Optional[Dict[str, Any]] = Body(None)) -> Dict[str, Any]:
    actor = _normalize_actor(payload)
    drafts = _load_drafts()
    draft = drafts.get(draft_id)
    if not isinstance(draft, dict):
        raise ApiError(status=404, code="draft_not_found", message="Rascunho nao encontrado.")
    try:
        del drafts[draft_id]
    except Exception:
        pass
    _save_drafts(
        drafts,
        actor=actor,
        action="giveaway.draft.delete",
        target={"type": "draft", "id": draft_id, "name": draft.get("title")},
    )
    return ok({"deleted": True, "id": draft_id})


@router.post("/drafts/{draft_id}/start")
def giveaways_drafts_start(
    draft_id: str,
    payload: Optional[Dict[str, Any]] = Body(None),
) -> Dict[str, Any]:
    actor = _normalize_actor(payload)
    drafts = _load_drafts()
    draft = drafts.get(draft_id)
    if not isinstance(draft, dict):
        raise ApiError(status=404, code="draft_not_found", message="Rascunho nao encontrado.")

    channel_id = str(draft.get("channel_id") or "").strip()
    if not channel_id:
        raise ApiError(status=400, code="invalid_channel", message="Defina um canal para o sorteio.")

    duration_seconds = _parse_duration(draft.get("duration"))
    if not duration_seconds:
        raise ApiError(status=400, code="invalid_duration", message="Duracao invalida. Use ex: 1h, 30m.")

    winners = _safe_int(draft.get("winners", 1), 1, 1)
    entries_per_user = _safe_int(draft.get("entries_per_user", 1), 1, 1)
    max_entries = _safe_int(draft.get("max_entries_per_user", entries_per_user), entries_per_user, entries_per_user)

    reserve_stock = bool(draft.get("reserve_stock", True))
    product_id = str(draft.get("product_id") or "")
    campo_id = str(draft.get("campo_id") or "")
    reserved_items: List[str] = []

    if reserve_stock and product_id:
        if not campo_id:
            raise ApiError(status=400, code="invalid_item", message="Selecione um item do produto.")
        reserved_items, err = _reserve_stock(product_id, campo_id, winners, actor=actor)
        if err:
            raise ApiError(status=409, code="stock_error", message=err)

    now = _now_ts()
    giveaway_id = _generate_id(12)
    template = str(draft.get("message_template") or "").strip()
    if not template:
        template = _load_config().get("defaults", {}).get("message_template", "")

    bonus_roles = draft.get("bonus_roles", {})
    if not isinstance(bonus_roles, dict):
        bonus_roles = {}

    card = _normalize_card(draft.get("card"))

    host_id = None
    if isinstance(payload, dict) and payload.get("host_id"):
        host_id = payload.get("host_id")
    elif draft.get("created_by"):
        host_id = draft.get("created_by")

    giveaway: Dict[str, Any] = {
        "id": giveaway_id,
        "title": draft.get("title", "Giveaway"),
        "description": draft.get("description", ""),
        "prize": draft.get("prize", "Premio"),
        "rules": draft.get("rules", ""),
        "channel_id": channel_id,
        "guild_id": payload.get("guild_id") if isinstance(payload, dict) else None,
        "message_id": payload.get("message_id") if isinstance(payload, dict) else None,
        "host_id": host_id,
        "winners": winners,
        "entries_per_user": entries_per_user,
        "max_entries_per_user": max_entries,
        "cap_entries_to_max": bool(draft.get("cap_entries_to_max", False)),
        "bonus_roles": bonus_roles,
        "participants": {},
        "status": "running",
        "created_at": now,
        "start_at": now,
        "end_at": now + duration_seconds,
        "message_template": template,
        "reserve": {
            "enabled": reserve_stock,
            "product_id": product_id,
            "campo_id": campo_id,
            "items": reserved_items,
            "unclaimed": [],
            "deliveries": [],
        },
        "update_message": bool(draft.get("update_message", True)),
        "card": card,
    }

    giveaways = _load_giveaways()
    giveaways[giveaway_id] = giveaway
    _save_giveaways(
        giveaways,
        actor=actor,
        action="giveaway.create",
        target={"type": "giveaway", "id": giveaway_id, "name": giveaway.get("title")},
        extra={"draft_id": draft_id},
    )

    try:
        del drafts[draft_id]
    except Exception:
        pass
    _save_drafts(drafts, actor=actor, action="giveaway.draft.start", target={"type": "draft", "id": draft_id})

    # TODO: Integrar com o bot para enviar a mensagem publica do giveaway quando message_id estiver ausente.
    return ok({"giveaway": giveaway, "draft_removed": True})

@router.get("/{giveaway_id}")
def giveaways_get(giveaway_id: str) -> Dict[str, Any]:
    giveaway = _get_giveaway_or_404(giveaway_id)
    return ok(giveaway)


@router.get("/{giveaway_id}/participants")
def giveaways_participants(
    giveaway_id: str,
    sort: str = Query("entries_desc", description="entries_desc|entries_asc|joined_desc|joined_asc|user_id"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
) -> Dict[str, Any]:
    giveaway = _get_giveaway_or_404(giveaway_id)
    participants = giveaway.get("participants", {})
    if not isinstance(participants, dict):
        participants = {}

    items: List[Dict[str, Any]] = []
    for user_id, pdata in participants.items():
        if not isinstance(pdata, dict):
            continue
        items.append(
            {
                "user_id": str(user_id),
                "entries": _safe_int(pdata.get("entries", 0), 0, 0),
                "joined_at": pdata.get("joined_at"),
            }
        )

    if sort == "entries_asc":
        items.sort(key=lambda x: x.get("entries", 0))
    elif sort == "joined_desc":
        items.sort(key=lambda x: _safe_int(x.get("joined_at"), 0), reverse=True)
    elif sort == "joined_asc":
        items.sort(key=lambda x: _safe_int(x.get("joined_at"), 0))
    elif sort == "user_id":
        items.sort(key=lambda x: x.get("user_id") or "")
    else:
        items.sort(key=lambda x: x.get("entries", 0), reverse=True)

    total = len(items)
    sliced = items[offset : offset + limit]
    return ok({"items": sliced, "total": total, "limit": limit, "offset": offset})


@router.get("/{giveaway_id}/participants/export")
def giveaways_participants_export(giveaway_id: str) -> Dict[str, Any]:
    giveaway = _get_giveaway_or_404(giveaway_id)
    text = _participants_text(giveaway_id, giveaway)
    return ok({"id": giveaway_id, "text": text})


@router.post("/{giveaway_id}/end")
def giveaways_end(
    giveaway_id: str,
    payload: Optional[Dict[str, Any]] = Body(None),
) -> Dict[str, Any]:
    actor = _normalize_actor(payload)
    reason = str(payload.get("reason") or "manual") if isinstance(payload, dict) else "manual"
    force = bool(payload.get("force")) if isinstance(payload, dict) else False

    with _GIVEAWAYS_LOCK:
        giveaways = _load_giveaways()
        giveaway = giveaways.get(giveaway_id)
        if not isinstance(giveaway, dict):
            raise ApiError(status=404, code="giveaway_not_found", message="Sorteio nao encontrado.")
        status = str(giveaway.get("status") or "")
        if status not in {"running", "ending"} and not force:
            raise ApiError(status=409, code="invalid_status", message="Sorteio nao esta ativo.")

        participants = giveaway.get("participants", {})
        if not isinstance(participants, dict):
            participants = {}
        desired = _safe_int(giveaway.get("winners", 1), 1, 1)
        desired = min(desired, len(participants))
        winners = _choose_winners(participants, desired)

        reserve = giveaway.get("reserve", {}) if isinstance(giveaway.get("reserve"), dict) else {}
        items = reserve.get("items", [])
        if not isinstance(items, list):
            items = []

        deliveries: List[Dict[str, Any]] = []
        unclaimed: List[str] = []
        if items and winners:
            for winner in winners:
                if not items:
                    break
                item = items.pop(0)
                deliveries.append({"user_id": winner, "items": [item], "sent": False, "assigned_at": _now_iso()})
                unclaimed.append(item)

        product_id = str(reserve.get("product_id") or "")
        campo_id = str(reserve.get("campo_id") or "")
        if product_id and campo_id and items:
            _return_stock(product_id, campo_id, items, actor=actor, giveaway_id=giveaway_id)

        reserve["items"] = []
        reserve["deliveries"] = deliveries
        if unclaimed:
            reserve["unclaimed"] = unclaimed

        giveaway["reserve"] = reserve
        giveaway["winners_list"] = winners
        giveaway["ended_at"] = _now_ts()
        giveaway["ended_reason"] = reason
        giveaway["status"] = "ended"

        giveaways[giveaway_id] = giveaway
        _save_giveaways(
            giveaways,
            lock=None,
            actor=actor,
            action="giveaway.end",
            target={"type": "giveaway", "id": giveaway_id, "name": giveaway.get("title")},
            extra={"reason": reason},
        )

    # TODO: Integrar com o bot para atualizar a mensagem publica e notificar vencedores.
    return ok({"giveaway": _normalize_giveaway_entry(giveaway_id, giveaway)})


@router.post("/{giveaway_id}/cancel")
def giveaways_cancel(
    giveaway_id: str,
    payload: Optional[Dict[str, Any]] = Body(None),
) -> Dict[str, Any]:
    actor = _normalize_actor(payload)
    reason = str(payload.get("reason") or "admin_cancel") if isinstance(payload, dict) else "admin_cancel"

    with _GIVEAWAYS_LOCK:
        giveaways = _load_giveaways()
        giveaway = giveaways.get(giveaway_id)
        if not isinstance(giveaway, dict):
            raise ApiError(status=404, code="giveaway_not_found", message="Sorteio nao encontrado.")
        if str(giveaway.get("status")) != "running":
            raise ApiError(status=409, code="invalid_status", message="Apenas sorteios ativos podem ser cancelados.")

        reserve = giveaway.get("reserve", {}) if isinstance(giveaway.get("reserve"), dict) else {}
        items: List[str] = []
        if isinstance(reserve.get("items"), list):
            items.extend(reserve.get("items"))
        if isinstance(reserve.get("unclaimed"), list):
            items.extend(reserve.get("unclaimed"))
        product_id = str(reserve.get("product_id") or "")
        campo_id = str(reserve.get("campo_id") or "")
        if product_id and campo_id and items:
            _return_stock(product_id, campo_id, items, actor=actor, giveaway_id=giveaway_id)
        reserve["items"] = []
        reserve["unclaimed"] = []
        giveaway["reserve"] = reserve

        giveaway["status"] = "cancelled"
        giveaway["cancelled_at"] = _now_ts()
        giveaway["cancel_reason"] = reason

        giveaways[giveaway_id] = giveaway
        _save_giveaways(
            giveaways,
            lock=None,
            actor=actor,
            action="giveaway.cancel",
            target={"type": "giveaway", "id": giveaway_id, "name": giveaway.get("title")},
            extra={"reason": reason},
        )

    # TODO: Integrar com o bot para atualizar a mensagem publica.
    return ok({"giveaway": _normalize_giveaway_entry(giveaway_id, giveaway)})


@router.post("/{giveaway_id}/reroll")
def giveaways_reroll(
    giveaway_id: str,
    payload: Optional[Dict[str, Any]] = Body(None),
) -> Dict[str, Any]:
    actor = _normalize_actor(payload)
    assign_unclaimed = bool(payload.get("assign_unclaimed")) if isinstance(payload, dict) else False

    with _GIVEAWAYS_LOCK:
        giveaways = _load_giveaways()
        giveaway = giveaways.get(giveaway_id)
        if not isinstance(giveaway, dict):
            raise ApiError(status=404, code="giveaway_not_found", message="Sorteio nao encontrado.")
        if str(giveaway.get("status")) != "ended":
            raise ApiError(status=409, code="invalid_status", message="Sorteio ainda ativo.")

        participants = giveaway.get("participants", {})
        if not isinstance(participants, dict) or not participants:
            raise ApiError(status=400, code="no_participants", message="Sem participantes.")

        blocked = set(str(x) for x in giveaway.get("winners_list", []) if x)
        rerolls = giveaway.get("rerolls", [])
        if isinstance(rerolls, list):
            for item in rerolls:
                if isinstance(item, dict):
                    for w in item.get("winners", []):
                        blocked.add(str(w))

        eligible = {uid: pdata for uid, pdata in participants.items() if str(uid) not in blocked}
        if not eligible:
            raise ApiError(status=400, code="no_eligible", message="Nao ha participantes elegiveis.")

        desired = _safe_int(giveaway.get("winners", 1), 1, 1)
        desired = min(desired, len(eligible))
        winners = _choose_winners(eligible, desired)
        if not winners:
            raise ApiError(status=400, code="no_winners", message="Nao foi possivel selecionar vencedores.")

        giveaway.setdefault("rerolls", []).append({"at": _now_ts(), "winners": winners})

        reserve = giveaway.get("reserve", {}) if isinstance(giveaway.get("reserve"), dict) else {}
        unclaimed = reserve.get("unclaimed", [])
        if not isinstance(unclaimed, list):
            unclaimed = []
        deliveries = reserve.get("deliveries", [])
        if not isinstance(deliveries, list):
            deliveries = []

        if assign_unclaimed and unclaimed:
            for winner in winners:
                if not unclaimed:
                    break
                item = unclaimed.pop(0)
                deliveries.append(
                    {"user_id": winner, "items": [item], "sent": False, "assigned_at": _now_iso(), "reroll": True}
                )

        reserve["unclaimed"] = unclaimed
        reserve["deliveries"] = deliveries
        giveaway["reserve"] = reserve

        giveaways[giveaway_id] = giveaway
        _save_giveaways(
            giveaways,
            lock=None,
            actor=actor,
            action="giveaway.reroll",
            target={"type": "giveaway", "id": giveaway_id, "name": giveaway.get("title")},
            extra={"assign_unclaimed": assign_unclaimed},
        )

    # TODO: Integrar com o bot para notificar vencedores do reroll.
    return ok({"winners": winners, "giveaway": _normalize_giveaway_entry(giveaway_id, giveaway)})


@router.post("/{giveaway_id}/refresh")
def giveaways_refresh(giveaway_id: str, payload: Optional[Dict[str, Any]] = Body(None)) -> Dict[str, Any]:
    _ = payload
    giveaway = _get_giveaway_or_404(giveaway_id)
    # TODO: Integrar com o bot para atualizar a mensagem do sorteio no Discord.
    return ok({"giveaway": giveaway, "queued": False})


