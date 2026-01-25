import fnmatch
import json
from typing import Any, Dict, Iterable, List, Optional, Tuple

import disnake

from Functions.Auditoria import audit_write_json

PERMS_VERSION = 2
PERMS_PATH = "Database/perms.json"

_DEFAULT_PERMS_DB: Dict[str, Any] = {
    "version": PERMS_VERSION,
    "defaults": {"allow": [], "deny": []},
    "users": {},
}

_PANEL_ACCESS_SCOPES = [
    "panel",
    "vendas.panel",
    "ticket.panel",
    "boasvindas.panel",
    "acoes_auto.panel",
    "personalizacao.panel",
    "ecloud.panel",
    "rendimentos.panel",
    "definicoes.panel",
    "giveaways.panel",
    "protecao.panel",
    "estatisticas.panel",
]

_OWNER_ONLY_SCOPES = {"perms.manage"}
_ADMIN_SCOPE_PREFIXES = {
    "panel",
    "perms",
    "auditoria",
    "vendas",
    "ticket",
    "boasvindas",
    "acoes_auto",
    "personalizacao",
    "definicoes",
    "ecloud",
    "giveaways",
    "protecao",
    "rendimentos",
    "mod",
}

def _load_config():
    try:
        with open("config.json", "r", encoding="utf-8") as config_file:
            data = json.load(config_file)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _atomic_write_json(path: str, payload: Any) -> None:
    temp_path = f"{path}.tmp"
    with open(temp_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=4, ensure_ascii=True)
    try:
        import os

        os.replace(temp_path, path)
    except Exception:
        try:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=4, ensure_ascii=True)
        finally:
            try:
                import os

                if os.path.exists(temp_path):
                    os.remove(temp_path)
            except Exception:
                pass


def _normalize_scope_list(values: Any) -> List[str]:
    if not isinstance(values, list):
        values = []
    output: List[str] = []
    for item in values:
        text = str(item).strip()
        if text and text not in output:
            output.append(text)
    return output


def _normalize_user_entry(entry: Any) -> Dict[str, Any]:
    data = entry if isinstance(entry, dict) else {}
    normalized = {
        "allow": _normalize_scope_list(data.get("allow")),
        "deny": _normalize_scope_list(data.get("deny")),
    }
    label = data.get("label")
    if label is not None:
        normalized["label"] = str(label).strip()
    return normalized


def _normalize_perms_db(payload: Any) -> Dict[str, Any]:
    if isinstance(payload, dict) and "users" in payload:
        users = payload.get("users") if isinstance(payload.get("users"), dict) else {}
        defaults = payload.get("defaults") if isinstance(payload.get("defaults"), dict) else {}
        normalized = {
            "version": PERMS_VERSION,
            "defaults": {
                "allow": _normalize_scope_list(defaults.get("allow")),
                "deny": _normalize_scope_list(defaults.get("deny")),
            },
            "users": {str(uid): _normalize_user_entry(data) for uid, data in users.items()},
        }
        return normalized

    if isinstance(payload, dict) and payload:
        if any(isinstance(value, dict) for value in payload.values()):
            return _normalize_perms_db({"users": payload})
        users = {str(uid): {"allow": ["*"], "deny": []} for uid in payload.keys()}
        return _normalize_perms_db({"users": users})

    if isinstance(payload, list):
        users = {str(uid): {"allow": ["*"], "deny": []} for uid in payload}
        return _normalize_perms_db({"users": users})

    return dict(_DEFAULT_PERMS_DB)


def load_perms_db() -> Dict[str, Any]:
    try:
        with open(PERMS_PATH, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except Exception:
        raw = {}
    normalized = _normalize_perms_db(raw)
    if raw != normalized:
        _atomic_write_json(PERMS_PATH, normalized)
    return normalized


def save_perms_db(payload: Any) -> Dict[str, Any]:
    normalized = _normalize_perms_db(payload)
    audit_write_json(PERMS_PATH, normalized, writer=_atomic_write_json)
    return normalized


def _is_owner(user_id: Any, config: Optional[Dict[str, Any]] = None) -> bool:
    cfg = config or _load_config()
    owner_id = cfg.get("owner")
    if owner_id is None:
        return False
    return str(user_id) == str(owner_id)


def _scope_system(scope: str) -> str:
    if not scope:
        return ""
    text = str(scope).strip().lower()
    if text.startswith("panel."):
        text = text.split(".", 1)[1]
    base = text.split(".", 1)[0]
    if base in ("vendas", "saldo", "carrinho", "pedido", "order"):
        return "vendas"
    if base in ("ticket",):
        return "ticket"
    if base in ("ecloud", "daftcloud"):
        return "ecloud"
    return ""


def _scope_matches(pattern: str, scope: str) -> bool:
    if not pattern or not scope:
        return False
    return fnmatch.fnmatchcase(scope, pattern)


def _is_admin_scope(scope: str) -> bool:
    text = str(scope or "").strip().lower()
    if not text:
        return False
    if text == "*" or text in _OWNER_ONLY_SCOPES:
        return True
    root = text.split(".", 1)[0]
    return root in _ADMIN_SCOPE_PREFIXES


def verificar_permissao(user_id: Any, scope: Optional[str] = None) -> bool:
    config = _load_config()
    if _is_owner(user_id, config):
        return True

    perms = load_perms_db()
    users = perms.get("users", {}) if isinstance(perms.get("users", {}), dict) else {}
    user_entry = users.get(str(user_id))

    if scope is None:
        return user_entry is not None

    scope_value = str(scope).strip()
    scope_key = scope_value.lower()
    if scope_key in _OWNER_ONLY_SCOPES:
        return False

    is_admin = _is_admin_scope(scope_key)
    if not is_admin:
        return True
    if user_entry is None:
        return False

    defaults = perms.get("defaults") if isinstance(perms.get("defaults"), dict) else {}
    allow = _normalize_scope_list(defaults.get("allow"))
    deny = _normalize_scope_list(defaults.get("deny"))
    if isinstance(user_entry, dict):
        allow += _normalize_scope_list(user_entry.get("allow"))
        deny += _normalize_scope_list(user_entry.get("deny"))

    if any(_scope_matches(pattern, scope_value) for pattern in deny):
        return False
    return any(_scope_matches(pattern, scope_value) for pattern in allow)


def avaliar_permissao(user_id: Any, scope: Optional[str] = None, *, sistema: Optional[str] = None) -> Tuple[bool, str]:
    if scope:
        if not _is_admin_scope(scope):
            return True, ""
        system = sistema or _scope_system(scope)
        if system:
            ok, reason = verificar_acesso_sistema(user_id, system)
            if not ok:
                return False, reason
    if verificar_permissao(user_id, scope):
        return True, ""
    return False, "Faltam permissoes."


def tem_qualquer_permissao(user_id: Any, scopes: Iterable[str]) -> bool:
    for scope in scopes:
        if verificar_permissao(user_id, scope):
            return True
    return False


def tem_acesso_painel(user_id: Any) -> bool:
    return verificar_permissao(user_id, "panel") or tem_qualquer_permissao(user_id, _PANEL_ACCESS_SCOPES)

def _normalize_owner_access(value):
    text = str(value or "").strip().lower()
    if not text:
        return "tudo"
    simple = text.replace(" ", "").replace("-", "_")
    if simple in ("tudo", "all", "full"):
        return "tudo"
    if "vendas" in simple and "ticket" in simple:
        return "vendas_tickets"
    if "oauth" in simple or "ecloud" in simple:
        return "oauth"
    if "ticket" in simple:
        return "ticket"
    if "vendas" in simple:
        return "vendas"
    return "tudo"

def _owner_access_allows(access, sistema):
    if access == "tudo":
        return True
    if access == "vendas_tickets":
        return sistema in ("vendas", "ticket")
    if access == "oauth":
        return sistema == "ecloud"
    if access == "ticket":
        return sistema == "ticket"
    if access == "vendas":
        return sistema == "vendas"
    return True

def _normalize_system_name(value):
    text = str(value or "").strip().lower()
    if not text:
        return ""
    simple = text.replace(" ", "").replace("-", "_")
    for key, target in (
        ("vendas", "vendas"),
        ("venda", "vendas"),
        ("loja", "vendas"),
        ("store", "vendas"),
        ("pedido", "vendas"),
        ("order", "vendas"),
        ("carrinho", "vendas"),
        ("checkout", "vendas"),
        ("saldo", "vendas"),
        ("wallet", "vendas"),
        ("ticket", "ticket"),
        ("suporte", "ticket"),
        ("support", "ticket"),
        ("oauth2", "ecloud"),
        ("oauth", "ecloud"),
        ("ecloud", "ecloud"),
    ):
        if key in simple:
            return target
    return simple

def verificar_acesso_sistema(user_id, sistema):
    sistema_norm = _normalize_system_name(sistema)
    if sistema_norm not in ("vendas", "ticket", "ecloud"):
        return True, ""
    config = _load_config()
    bloqueios = config.get("bloqueios", {}) if isinstance(config.get("bloqueios"), dict) else {}
    if bool(bloqueios.get(sistema_norm, False)):
        return False, f"Sistema {sistema_norm} bloqueado no config."
    owner_id = config.get("owner")
    if owner_id is not None and str(user_id) == str(owner_id):
        access = _normalize_owner_access(config.get("owner_access"))
        if not _owner_access_allows(access, sistema_norm):
            return False, f"Owner sem acesso ao sistema {sistema_norm}."
    return True, ""

def VerificarDM(inter: disnake.MessageInteraction):
    try:
        nome = inter.guild.name
    except:
        return False
    
    if not nome: return False
    return True

def verificar_owner(user_id):
    config = _load_config()
    return str(user_id) == str(config.get("owner"))
