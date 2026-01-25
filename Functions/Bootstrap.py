import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, Tuple


ROOT = Path(__file__).resolve().parents[1]


DEFAULT_CONFIG: Dict[str, Any] = {
    "token": "",
    "owner": "",
    "owner_access": "tudo",
    "ecloud_access_code": "",
    "ecloud_url": "",
    "ecloud_app_id": "",
    "ecloud_admin_key": "",
    "ecloud_master_key": "",
    "bloqueios": {"vendas": False, "ticket": False, "ecloud": False},
    "versao": "2.0",
    "sistema": True,
    "status": {"name": "/panel", "type": "online"},
    "server": "0",
}

DEFAULT_PERMS_DB: Dict[str, Any] = {
    "version": 2,
    "defaults": {"allow": [], "deny": []},
    "users": {},
}

_EMOJI_KEY_RE = re.compile(r"emojis\[['\"]([^'\"]+)['\"]\]")


def _collect_emoji_keys() -> Iterable[str]:
    keys = set()

    emoji_dir = ROOT / "Emojis"
    if emoji_dir.exists():
        for path in emoji_dir.iterdir():
            if path.is_file():
                keys.add(path.stem)

    carregar_path = ROOT / "Functions" / "CarregarEmojis.py"
    try:
        content = carregar_path.read_text(encoding="utf-8")
    except Exception:
        content = ""
    for match in _EMOJI_KEY_RE.finditer(content):
        keys.add(match.group(1))

    return sorted(key for key in keys if key)


def _default_emojis() -> Dict[str, str]:
    return {key: "" for key in _collect_emoji_keys()}

DEFAULT_AUTH_OAUTH = {
    "appId": "",
    "clientId": "",
    "clientSecret": "",
    "url": "",
    "accessToken": "",
    "authorization": "",
    "adminKey": "",
    "masterKey": "",
    "mensagem": {
        "content": "",
        "embed": {
            "title": None,
            "desc": None,
            "color": None,
            "iconURL": None,
            "bannerURL": None,
            "image": None,
            "banner": None,
        },
    },
}

DEFAULT_GIVEAWAYS_CONFIG = {
    "defaults": {
        "title": "Giveaway",
        "description": "Clique no botao para participar.",
        "prize": "Premio",
        "rules": "",
        "duration": "1h",
        "winners": 1,
        "entries_per_user": 1,
        "max_entries_per_user": 1,
        "channel_id": "",
        "message_template": (
            "**{title}**\n"
            "{description}\n\n"
            "**Premio**\n"
            "{prize}\n\n"
            "- Fim: {ends_at}\n"
            "- Ganhadores: {winners}\n"
            "- Entradas por usuario: {entries}\n"
            "{rules_block}"
        ),
        "reserve_stock": True,
        "update_message": True,
        "bonus_roles": {},
    }
}

DEFAULT_SALDO_CONFIG = {
    "enabled": True,
    "max_balance": 1000.0,
    "payment_timeout": 600,
    "admin_live_interval": 5,
    "admin_live_duration": 120,
}

DEFAULT_SERVER_ACOES_AUTO = {
    "repostagem": {"sistema": False},
    "limpeza": {"sistema": False, "canal": [], "delay": ""},
    "mensagens": {
        "sistema": False,
        "canal": [],
        "delay": "",
        "content": "",
        "tipo": "simple",
        "embed": {
            "title": "",
            "description": "",
            "color": "",
            "thumbnail": "",
            "image": "",
            "footer": "",
        },
        "container": {"header": "", "body": "", "footer": ""},
        "por_canal": {},
        "botao_label": "Mensagem do sistema",
        "button": {
            "mode": "disabled",
            "label": "Mensagem do sistema",
            "style": "secondary",
            "response": {"type": "texto", "content": "", "url": ""},
        },
        "lastMSG": {},
    },
    "reacoes": {"sistema": False, "canal": [], "emoji": ""},
    "cont_membros": {
        "sistema": False,
        "contadores": [],
        "estilo": 0,
    },
    "fechamento_canais": {
        "sistema": False,
        "canais": [],
        "horario_fechar": "",
        "horario_abrir": "",
        "acao": "fechar",
        "botao_label": "Mensagem do sistema",
        "mensagens": {
            "fechar": "O canal {canal} foi fechado automaticamente as {hora}.",
            "abrir": "O canal {canal} foi reaberto automaticamente as {hora}.",
            "limpar": "O canal {canal} foi limpo e fechado automaticamente as {hora}.",
        },
        "notificar": {"fechar": True, "abrir": True, "limpar": True},
        "estado": {"ultimo": {}, "fechados": [], "perms": {}},
    },
}

DEFAULT_SERVER_CANAIS = {
    "logs": None,
    "vendas": None,
    "boasvindas": None,
    "sistema": None,
    "registroauditoria": None,
    "antifake": None,
    "tickets": None,
    "feedbacks": None,
    "verificacao": None,
}

DEFAULT_SERVER_CARGOS = {
    "administrador": None,
    "suporte": None,
    "cliente": None,
    "membro": None,
    "verificado": None,
}

DEFAULT_SERVER_BOASVINDAS = {
    "sistema": False,
    "mensagens": {
        "boas-vindas": {
            "mensagem": False,
            "estiloMensagem": {"content": ""},
            "canal": "",
            "tempoApagar": "",
        }
    },
    "funcoes": {"autoRole": {"membro": False}},
}

DEFAULT_SERVER_ANTIFAKE = {"quantidadeMinima": "", "nomesBloqueados": []}

DEFAULT_SERVER_PROTECTION = {
    "enabled": False,
    "immunity_roles": [],
    "punishment_default": "kick",
    "logs": {
        "roles": "",
        "channels": "",
        "server": "",
        "permissions": "",
        "mentions": "",
        "bots": "",
        "webhooks": "",
        "member_roles": "",
    },
    "modules": {
        "roles": {"enabled": False},
        "channels": {"enabled": False},
        "server": {"enabled": False},
        "permissions": {"enabled": False},
        "mentions": {"enabled": False},
        "bots": {"enabled": False, "whitelist": []},
        "webhooks": {"enabled": False, "whitelist": []},
        "member_roles": {"enabled": False, "allowed_roles": []},
    },
}

DEFAULT_SERVER_AI = {
    "enabled": False,
    "endpoint": "",
    "api_key": "",
    "model": "",
    "timeout": 15,
    "max_tokens": 512,
    "headers": {},
}

DEFAULT_AUDITORIA_CONFIG = {
    "enabled": True,
    "log_to_channel": True,
    "log_to_file": True,
    "channel_id": None,
    "max_entries": 2000,
    "retention_days": 30,
    "include_changes": True,
    "include_extra": True,
    "compact": True,
    "redact_fields": [
        "token",
        "secret",
        "access_key",
        "client_secret",
        "client_id",
        "clientsecret",
        "clientid",
        "authorization",
        "api_key",
        "adminkey",
        "masterkey",
        "pix",
    ],
    "categories": {
        "sistema": True,
        "permissoes": True,
        "auditoria": True,
        "definicoes": True,
        "ecloud": True,
        "boasvindas": True,
        "protecao": True,
        "acoes_auto": True,
        "vendas": True,
        "pagamentos": True,
        "produtos": True,
        "saldo": True,
        "giveaways": True,
        "tickets": True,
    },
    "event_overrides": {},
    "embed": {
        "title": "Registro de auditoria",
        "color": "F0B429",
    },
}

DEFAULT_TICKETS_META = {
    "version": 1,
    "tickets": {},
    "ai_silenced": {},
}

DEFAULT_VENDAS_BANCOS = {
    "bancosdisponiveis": [
        "Nu Pagamentos S.A.",
        "Mercadopago.com Representacoes Ltda.",
        "Banco do Brasil S.A.",
        "Picpay Servicos S.A.",
        "Caixa Economica Federal",
        "Banco Itaucard S.A.",
        "Itau Unibanco S.A.",
        "Banco Bradesco S.A.",
        "Banco Inter S.A.",
        "Neon Pagamentos S.A.",
        "Original S.A.",
        "Next",
        "Agibank",
        "Santander (Brasil) S.A.",
        "Banco C6 S.A.",
        "PagSeguro Internet S.A.",
        "NG CASH PAGAMENTOS LTDA.",
    ],
    "bancosbloqueados": [],
}

DEFAULT_VENDAS_PAGAMENTOS = {
    "mercadopago": {"habilitado": False, "configurado": False, "access_key": ""},
    "efi": {
        "habilitado": False,
        "configurado": False,
        "clientID": "",
        "clientSecret": "",
        "chavePix": "",
    },
    "semiauto": {"habilitado": False, "configurado": False, "chavePix": "", "tipoPix": ""},
}

DEFAULT_VENDAS_CONFIG = {
    "posicoes": {"1": None, "2": None, "3": None},
    "instrucoes": "",
    "instructions MUDAR PARA instrucoes": {"text": "", "sistema": False},
    "marca": {"cores": {"principal": "000000", "sec": "000000"}, "url": ""},
}

DEFAULT_TICKET_COMPRAS_CONFIG = {
    "enabled": True,
    "window_hours": 24,
    "max_results": 5,
    "prompt_max_age_minutes": 30,
    "send_when_empty": True,
    "auto_rename": True,
    "categorias_apenas": [],
    "categorias_ignorar": [],
    "texts": {
        "title": "Compras encontradas",
        "subtitle": "Encontramos {count} compra(s) feita(s) por voce.",
        "helper": "Caso este ticket nao seja sobre um produto adquirido, clique em \"{skip_label}\".",
        "select_placeholder": "Selecione uma das suas ultimas compras",
        "skip_label": "Nao e sobre um produto adquirido",
        "empty": "Nenhuma compra recente encontrada neste periodo.",
        "selected_title": "Pedido selecionado",
        "selected_intro": "Ticket para tratar sobre o produto {produto}.",
        "selected_purchase_of": "Confira abaixo os detalhes da compra do {usuario}:",
        "selected_detail_title": "Detalhes",
        "selected_stats_title": "Estatisticas",
        "selected_footer": "Forneca as informacoes necessarias e aguarde a equipe.",
        "ignored_title": "Ticket sem produto adquirido",
        "ignored_body": "Voce indicou que este ticket nao e sobre uma compra recente.",
    },
    "rename": {
        "thread_template": "{produto} - {usuario}",
        "channel_template": "{produto}-{usuario}",
    },
    "auto_open": {
        "enabled": True,
        "ticket_id": "",
        "categoria_id": "",
        "allow_form_skip": False,
    },
    "log": {
        "enabled": False,
        "use_ticket_logs_channel": True,
    },
}


def _default_json_files() -> Iterable[Tuple[Path, Dict[str, Any], bool]]:
    return (
        (ROOT / "config.json", DEFAULT_CONFIG, True),
        (ROOT / "Database" / "emojis.json", _default_emojis(), True),
        (ROOT / "Database" / "perms.json", DEFAULT_PERMS_DB, False),
        (ROOT / "Database" / "Auth" / "oauth.json", DEFAULT_AUTH_OAUTH, True),
        (ROOT / "Database" / "Giveaways" / "config.json", DEFAULT_GIVEAWAYS_CONFIG, True),
        (ROOT / "Database" / "Giveaways" / "drafts.json", {}, False),
        (ROOT / "Database" / "Giveaways" / "giveaways.json", {}, False),
        (ROOT / "Database" / "Saldo" / "config.json", DEFAULT_SALDO_CONFIG, True),
        (ROOT / "Database" / "Saldo" / "saldos.json", {}, False),
        (ROOT / "Database" / "Saldo" / "topups.json", {}, False),
        (ROOT / "Database" / "Server" / "acoesauto.json", DEFAULT_SERVER_ACOES_AUTO, True),
        (ROOT / "Database" / "Server" / "antifake.json", DEFAULT_SERVER_ANTIFAKE, True),
        (ROOT / "Database" / "Server" / "boasvindas.json", DEFAULT_SERVER_BOASVINDAS, True),
        (ROOT / "Database" / "Server" / "canais.json", DEFAULT_SERVER_CANAIS, True),
        (ROOT / "Database" / "Server" / "cargos.json", DEFAULT_SERVER_CARGOS, True),
        (ROOT / "Database" / "Server" / "protection.json", DEFAULT_SERVER_PROTECTION, True),
        (ROOT / "Database" / "Server" / "ai.json", DEFAULT_SERVER_AI, True),
        (ROOT / "Database" / "Server" / "auditoria.json", DEFAULT_AUDITORIA_CONFIG, True),
        (ROOT / "Database" / "Auditoria" / "logs.json", [], False),
        (ROOT / "Database" / "Tickets" / "ticket.json", {}, False),
        (ROOT / "Database" / "Tickets" / "ticketsAbertos.json", {}, False),
        (ROOT / "Database" / "Tickets" / "tickets_meta.json", DEFAULT_TICKETS_META, True),
        (ROOT / "Database" / "Tickets" / "compras_config.json", DEFAULT_TICKET_COMPRAS_CONFIG, True),
        (ROOT / "Database" / "Tickets" / "compras_state.json", {"version": 1, "entries": {}}, False),
        (ROOT / "Database" / "Vendas" / "bancosbloqueados.json", DEFAULT_VENDAS_BANCOS, True),
        (ROOT / "Database" / "Vendas" / "carrinhos.json", {}, False),
        (ROOT / "Database" / "Vendas" / "cupons.json", {}, False),
        (ROOT / "Database" / "Vendas" / "historicos.json", {}, False),
        (ROOT / "Database" / "Vendas" / "pagamentos.json", DEFAULT_VENDAS_PAGAMENTOS, True),
        (ROOT / "Database" / "Vendas" / "produtos.json", {}, False),
        (ROOT / "Database" / "Vendas" / "vendas.json", DEFAULT_VENDAS_CONFIG, True),
    )


def _timestamp() -> str:
    return datetime.utcnow().strftime("%Y%m%d%H%M%S")


def _backup_path(path: Path) -> Path:
    return path.with_name(f"{path.name}.bak.{_timestamp()}")


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=4, ensure_ascii=True)


def _merge_defaults(defaults: Dict[str, Any], current: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(defaults)
    for key, value in current.items():
        if isinstance(merged.get(key), dict):
            if isinstance(value, dict):
                merged[key] = _merge_defaults(merged[key], value)
            else:
                continue
        else:
            merged[key] = value
    return merged


def _ensure_json(path: Path, defaults: Dict[str, Any], merge: bool) -> None:
    if not path.exists():
        _write_json(path, defaults)
        return

    try:
        with path.open("r", encoding="utf-8") as handle:
            current = json.load(handle)
    except Exception:
        try:
            path.rename(_backup_path(path))
        except Exception:
            pass
        _write_json(path, defaults)
        return

    if not isinstance(current, dict):
        try:
            path.rename(_backup_path(path))
        except Exception:
            pass
        _write_json(path, defaults)
        return

    if not merge:
        return

    merged = _merge_defaults(defaults, current)
    if merged != current:
        _write_json(path, merged)


def ensure_initial_setup() -> None:
    directories = [
        ROOT / "connect",
        ROOT / "Emojis",
        ROOT / "Database",
        ROOT / "Database" / "Auth",
        ROOT / "Database" / "Auditoria",
        ROOT / "Database" / "Giveaways",
        ROOT / "Database" / "Saldo",
        ROOT / "Database" / "Server",
        ROOT / "Database" / "Tickets",
        ROOT / "Database" / "Vendas",
        ROOT / "Database" / "Vendas" / "entregas",
        ROOT / "Database" / "Vendas" / "temp",
    ]
    for directory in directories:
        directory.mkdir(parents=True, exist_ok=True)

    for path, defaults, merge in _default_json_files():
        _ensure_json(path, defaults, merge)
