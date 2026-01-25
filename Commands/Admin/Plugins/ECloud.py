import disnake
from disnake import ui
import re
import json
import requests
from disnake import *
from disnake.ext import commands
from datetime import *
from Functions.CarregarEmojis import *
from Functions.VerificarPerms import *
from Functions.GerenciarCargosCanais import ObterCargos, salvarCargosDatabase
from Functions.Auditoria import audit_write_json, audit_context, set_audit_context, reset_audit_context
import asyncio
from typing import Any, Dict, List, Optional, Tuple

_APP_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_DEFAULT_MASTER_KEY = "qwajdndie9w9l.sjn"
_DEFAULT_ECLOUD_URL = "https://auth.daftshore.shop/"
def _thumb_url(inter_or_guild: Any) -> str:
    if isinstance(inter_or_guild, disnake.Guild):
        guild = inter_or_guild
        if guild.icon:
            return guild.icon.url
        return ""
    guild = getattr(inter_or_guild, "guild", None)
    if guild and getattr(guild, "icon", None):
        return guild.icon.url
    bot = getattr(inter_or_guild, "bot", None) or getattr(inter_or_guild, "client", None)
    if bot and getattr(bot, "user", None):
        return bot.user.display_avatar.url
    user = getattr(inter_or_guild, "user", None)
    if user and getattr(user, "display_avatar", None):
        return user.display_avatar.url
    return "https://cdn.discordapp.com/embed/avatars/0.png"


def _section_with_thumb(text: str, inter_or_guild: Any) -> ui.UIComponent:
    url = _thumb_url(inter_or_guild)
    if url:
        return ui.Section(ui.TextDisplay(text), accessory=ui.Thumbnail(url))
    return ui.TextDisplay(text)


def _loading_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{carregarAnimado} **{text}**", inter_or_guild),  # noqa: F403
        )
    ]


def _success_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{positivo} **{text}**", inter_or_guild),  # noqa: F403
        )
    ]


def _error_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{negativo} **{text}**", inter_or_guild),  # noqa: F403
        )
    ]


async def _v2_edit_response(inter: Any, components: List[ui.UIComponent]) -> None:
    await inter.response.edit_message(embeds=[], components=components)


async def _v2_edit_original(inter: Any, components: List[ui.UIComponent]) -> None:
    await inter.edit_original_message(embeds=[], components=components)


_ECLOUD_CUSTOM_IDS = {
    "GerenciarPainelECloud",
    "ConfigurarSistemaOAuth2",
    "ECloudApiInfo",
    "CustomizarMensagemOAuth2",
    "ConfigurarOAuth2",
    "PersonalizarOAuth2_Mensagem",
    "PersonalizarOAuth2_Embed",
    "VerificarOAuth2",
    "EnviarMensagemOAuth2",
    "EnviarDropdownMensagemOAuth2",
    "RecuperarMembrosOAuth2",
    "ECloudRemoverCargoVerificado",
    "ECloudCriarCargoVerificado",
    "ECloudRoleSelect_Verificado",
}

def _is_ecloud_custom_id(cid: str) -> bool:
    return bool(cid and cid in _ECLOUD_CUSTOM_IDS)


def _ecloud_scope_for_custom_id(cid: str) -> Optional[str]:
    if not cid:
        return None
    if cid == "GerenciarPainelECloud":
        return "ecloud.panel"
    if cid in {"ConfigurarSistemaOAuth2", "ECloudRemoverCargoVerificado", "ECloudCriarCargoVerificado", "ECloudRoleSelect_Verificado"}:
        return "ecloud.permissoes"
    if cid == "ECloudApiInfo":
        return "ecloud.api"
    if cid in {"CustomizarMensagemOAuth2", "PersonalizarOAuth2_Mensagem", "PersonalizarOAuth2_Embed", "EnviarMensagemOAuth2"}:
        return "ecloud.mensagem"
    if cid == "ConfigurarOAuth2":
        return "ecloud.oauth"
    if cid == "VerificarOAuth2":
        return None
    if cid == "RecuperarMembrosOAuth2":
        return "ecloud.membros"
    return None
def _normalize_url(url: str) -> str:
    value = str(url or "").strip()
    if not value:
        return ""
    if not value.endswith("/"):
        value = value + "/"
    return value


def _mask_value(value: str, keep: int = 4) -> str:
    if not value:
        return ""
    if len(value) <= keep * 2:
        return "*" * len(value)
    return f"{value[:keep]}...{value[-keep:]}"


def _load_main_config() -> Dict[str, Any]:
    try:
        with open("config.json", "r", encoding="utf-8") as config_file:
            data = json.load(config_file)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_main_config(payload: Dict[str, Any]) -> None:
    try:
        audit_write_json("config.json", payload)
    except Exception:
        pass


def _load_oauth_db() -> Dict[str, Any]:
    try:
        with open("Database/Auth/oauth.json", "r", encoding="utf-8") as handle:
            data = json.load(handle)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_oauth_db(payload: Dict[str, Any]) -> None:
    try:
        audit_write_json("Database/Auth/oauth.json", payload)
    except Exception:
        pass


def _normalize_app_id(app_id: Any, fallback: str) -> str:
    value = str(app_id or "").strip()
    if value and _APP_ID_RE.fullmatch(value):
        return value
    return fallback


def _normalize_ecloud_app_id_config(config: Dict[str, Any]) -> bool:
    if not isinstance(config, dict):
        return False
    if "ecloud_appid" not in config:
        return False
    legacy = config.pop("ecloud_appid")
    legacy_value = str(legacy or "").strip()
    if legacy_value and not str(config.get("ecloud_app_id") or "").strip():
        config["ecloud_app_id"] = legacy_value
    return True


def _normalize_oauth_app_id(oauth_db: Dict[str, Any]) -> bool:
    if not isinstance(oauth_db, dict):
        return False
    if "app" not in oauth_db:
        return False
    legacy = oauth_db.pop("app")
    legacy_value = str(legacy or "").strip()
    if legacy_value and not str(oauth_db.get("appId") or "").strip():
        oauth_db["appId"] = legacy_value
    return True


def _get_ecloud_app_id(config: Optional[Dict[str, Any]] = None, oauth_db: Optional[Dict[str, Any]] = None, *, fallback: str = "default") -> str:
    cfg = config if isinstance(config, dict) else _load_main_config()
    db = oauth_db if isinstance(oauth_db, dict) else _load_oauth_db()
    if _normalize_ecloud_app_id_config(cfg):
        _save_main_config(cfg)
    if _normalize_oauth_app_id(db):
        _save_oauth_db(db)
    raw_db = str(db.get("appId") or "").strip()
    if raw_db and raw_db.lower() != "default":
        return _normalize_app_id(raw_db, "")
    return ""


def _get_ecloud_admin_key(config: Optional[Dict[str, Any]] = None, oauth_db: Optional[Dict[str, Any]] = None) -> str:
    cfg = config if isinstance(config, dict) else _load_main_config()
    db = oauth_db if isinstance(oauth_db, dict) else _load_oauth_db()
    value = str(cfg.get("ecloud_admin_key") or "").strip()
    if value:
        return value
    value = str(db.get("adminKey") or "").strip()
    if value:
        return value
    return ""


def _get_ecloud_master_key(config: Optional[Dict[str, Any]] = None, oauth_db: Optional[Dict[str, Any]] = None) -> str:
    cfg = config if isinstance(config, dict) else _load_main_config()
    db = oauth_db if isinstance(oauth_db, dict) else _load_oauth_db()
    value = str(cfg.get("ecloud_master_key") or "").strip()
    if value:
        return value
    return str(db.get("masterKey") or "").strip()


def _get_ecloud_access_code(config: Optional[Dict[str, Any]] = None, oauth_db: Optional[Dict[str, Any]] = None) -> str:
    cfg = config if isinstance(config, dict) else _load_main_config()
    db = oauth_db if isinstance(oauth_db, dict) else _load_oauth_db()
    token = str(db.get("accessToken") or db.get("authorization") or "").strip()
    if token:
        return token
    return str(cfg.get("ecloud_access_code") or cfg.get("ecloud_access_token") or "").strip()


def _get_ecloud_api_url(config: Optional[Dict[str, Any]] = None, oauth_db: Optional[Dict[str, Any]] = None) -> str:
    cfg = config if isinstance(config, dict) else _load_main_config()
    value = str(cfg.get("ecloud_url") or "").strip()
    if value:
        return value
    db = oauth_db if isinstance(oauth_db, dict) else _load_oauth_db()
    return str(db.get("url") or "").strip()


def _ensure_app_provisioned(url: str, app_id: str, master_key: str, oauth_db: Dict[str, Any]) -> Tuple[str, str, str]:
    if not url:
        return app_id, "", "URL nao configurada."
    if not master_key:
        return app_id, "", "Chave master nao configurada."
    params: Dict[str, Any] = {}
    if app_id:
        params["appId"] = app_id
    try:
        response = requests.post(
            url=f"{url}app/provision",
            headers={"x-api-key": master_key},
            params=params,
            timeout=8,
        )
    except Exception as exc:
        return app_id, "", f"Falha ao provisionar app ({exc})."
    if response.status_code != 200:
        return app_id, "", f"Falha ao provisionar app ({response.status_code})."
    try:
        data = response.json()
    except Exception:
        return app_id, "", "Resposta invalida ao provisionar app."
    new_app_id = str(data.get("appId") or app_id or "").strip()
    admin_key = str(data.get("adminKey") or "").strip()
    if new_app_id:
        oauth_db["appId"] = new_app_id
    if admin_key:
        oauth_db["adminKey"] = admin_key
    _save_oauth_db(oauth_db)
    if not new_app_id:
        return app_id, admin_key, "App ID nao retornado pela API."
    if not admin_key:
        return new_app_id, admin_key, "Admin key nao retornada pela API."
    return new_app_id, admin_key, ""


def _ecloud_module_active(config: Dict[str, Any]) -> bool:
    if not isinstance(config, dict):
        return False
    owner_id = config.get("owner")
    if owner_id is not None:
        ok, _ = verificar_acesso_sistema(owner_id, "ecloud")
        return ok
    bloqueios = config.get("bloqueios", {}) if isinstance(config.get("bloqueios"), dict) else {}
    return not bool(bloqueios.get("ecloud", False))


def _update_config_field(config: Dict[str, Any], key: str, value: Any) -> bool:
    if not value:
        return False
    if config.get(key) == value:
        return False
    config[key] = value
    return True


async def _auto_bootstrap_ecloud(bot: commands.Bot) -> None:
    if not bot or not getattr(bot, "user", None):
        return
    config = _load_main_config()
    if not _ecloud_module_active(config):
        return
    changed = False

    oauth_db = _load_oauth_db()
    fallback_app = str(bot.user.id)
    app_id = _get_ecloud_app_id(config, oauth_db, fallback=fallback_app)
    changed |= _update_config_field(config, "ecloud_app_id", app_id)
    if app_id and oauth_db.get("appId") != app_id:
        oauth_db["appId"] = app_id
        _save_oauth_db(oauth_db)

    url = _normalize_url(_get_ecloud_api_url(config, oauth_db))
    if not url:
        url = _DEFAULT_ECLOUD_URL
    changed |= _update_config_field(config, "ecloud_url", url)

    master_key = _get_ecloud_master_key(config, oauth_db)
    if not master_key:
        master_key = _DEFAULT_MASTER_KEY
    changed |= _update_config_field(config, "ecloud_master_key", master_key)

    admin_key = _get_ecloud_admin_key(config, oauth_db)
    if not admin_key and master_key:
        loop = asyncio.get_running_loop()
        app_id, admin_key, _ = await loop.run_in_executor(
            None,
            _ensure_app_provisioned,
            url,
            app_id,
            master_key,
            oauth_db,
        )
        if app_id:
            changed |= _update_config_field(config, "ecloud_app_id", app_id)
        if admin_key:
            changed |= _update_config_field(config, "ecloud_admin_key", admin_key)

    if changed:
        _save_main_config(config)

    access_code = _get_ecloud_access_code(config, oauth_db)
    if access_code:
        return

    if not url:
        return

    if not master_key:
        return

    loop = asyncio.get_running_loop()
    token, error = await loop.run_in_executor(None, _ensure_access_token, url, app_id, master_key, oauth_db)
    if error or not token:
        return

    config = _load_main_config()
    changed = False
    changed |= _update_config_field(config, "ecloud_access_code", token)
    changed |= _update_config_field(config, "ecloud_access_token", token)
    if changed:
        _save_main_config(config)


def _verify_website(url: str, authorization: str) -> bool:
    base = _normalize_url(url)
    if not base:
        return False

    headers = {"authorization": authorization} if authorization else {}

    def _check(target: str) -> bool:
        try:
            response = requests.get(url=target, headers=headers, timeout=6)
            if response.status_code != 200:
                return False
            data = response.json()
            message = data.get("message")
            return message in ("DaftShoreAPI_Website", "EaseAPI_Website")
        except Exception:
            return False

    if _check(f"{base}health"):
        return True
    return _check(base)


def _append_app_id(params: Dict[str, Any], app_id: str) -> Dict[str, Any]:
    if app_id:
        params["appId"] = app_id
    return params


def _verify_key(url: str, authorization: str, app_id: str) -> bool:
    if not url or not authorization:
        return False
    try:
        response = requests.get(
            url=f"{url}verifyKey",
            headers={"authorization": authorization},
            params=_append_app_id({}, app_id),
            timeout=6,
        )
        return response.status_code == 200
    except Exception:
        return False


def _fetch_members_count(url: str, authorization: str, app_id: str) -> Any:
    if not url or not authorization:
        return "-"
    try:
        response = requests.get(
            url=f"{url}members",
            headers={"authorization": authorization},
            params=_append_app_id({}, app_id),
            timeout=8,
        )
        if response.status_code != 200:
            return "-"
        payload = response.json().get("message", "-")
        return len(payload) if isinstance(payload, list) else payload
    except Exception:
        return "-"


def _ensure_access_token(url: str, app_id: str, master_key: str, oauth_db: Dict[str, Any]) -> Tuple[str, str]:
    if not url:
        return "", "URL nao configurada."
    existing = str(oauth_db.get("accessToken") or oauth_db.get("authorization") or "").strip()
    if existing:
        return existing, ""
    if not master_key:
        return "", "Chave master nao configurada."
    try:
        response = requests.post(
            url=f"{url}app/token",
            headers={"authorization": f"Bearer {master_key}"},
            params=_append_app_id({}, app_id),
            timeout=8,
        )
    except Exception as exc:
        return "", f"Falha ao gerar access token ({exc})."
    if response.status_code != 200:
        return "", f"Falha ao gerar access token ({response.status_code})."
    try:
        data = response.json()
    except Exception:
        return "", "Resposta invalida ao gerar access token."
    access_token = str(data.get("accessToken") or "").strip()
    if not access_token:
        return "", "Access token nao retornado pela API."
    oauth_db["accessToken"] = access_token
    oauth_db["authorization"] = access_token
    oauth_db["appId"] = app_id
    _save_oauth_db(oauth_db)
    return access_token, ""


def _append_log_line(state: Dict[str, Any], line: str, max_lines: int = 200) -> None:
    lines = state.setdefault("lines", [])
    lines.append(line)
    if len(lines) > max_lines:
        state["lines"] = lines[-max_lines:]
        state["truncated"] = True


def _pullmembers_stream(url: str, authorization: str, app_id: str, guild_id: str) -> Dict[str, Any]:
    result: Dict[str, Any] = {"total": 0, "valid": 0, "invalid": 0, "lines": [], "truncated": False}
    if not url or not authorization or not guild_id:
        result["error"] = "Dados obrigatorios ausentes."
        return result

    headers = {"authorization": authorization}
    params = _append_app_id({"guildID": guild_id}, app_id)

    try:
        response = requests.get(
            url=f"{url}pullmembers/guild",
            headers=headers,
            params=params,
            timeout=10,
        )
        if response.status_code != 200:
            result["error"] = f"Falha ao validar servidor ({response.status_code})."
            return result
    except Exception as exc:
        result["error"] = f"Falha ao validar servidor ({exc})."
        return result

    try:
        response = requests.get(
            url=f"{url}pullmembers/2",
            headers=headers,
            params=params,
            stream=True,
            timeout=(8, 60),
        )
        if response.status_code != 200:
            result["error"] = f"Falha ao iniciar stream ({response.status_code})."
            return result
    except Exception as exc:
        result["error"] = f"Falha ao iniciar stream ({exc})."
        return result

    try:
        for raw in response.iter_lines(decode_unicode=True):
            if not raw:
                continue
            if not raw.startswith("data: "):
                continue
            payload = raw[6:].strip()
            if not payload:
                continue
            try:
                data = json.loads(payload)
            except Exception:
                continue

            if data.get("user"):
                status = str(data.get("status") or "unknown")
                user = data.get("user") or {}
                email = user.get("email") or "-"
                result["total"] += 1
                if status == "valid":
                    result["valid"] += 1
                else:
                    result["invalid"] += 1
                _append_log_line(result, f"{status} | {user.get('id')} | {email}")
            elif data.get("error"):
                result["invalid"] += 1
                _append_log_line(result, f"erro | {data.get('error')}")
            if data.get("message"):
                _append_log_line(result, f"info | {data.get('message')}")
    except Exception as exc:
        if result["lines"] or result["total"] or result["valid"] or result["invalid"]:
            result["warning"] = "Conexao com a API foi encerrada antes do fim."
            result["warning_detail"] = str(exc)
        else:
            result["error"] = f"Falha ao ler stream ({exc})."

    return result

def ObterDatabase(inter: Optional[disnake.MessageInteraction] = None) -> Dict[str, Any]:
    db = _load_oauth_db()
    config = _load_main_config()
    fallback_app = "default"
    if inter is not None:
        bot_user = getattr(inter, "bot", None)
        if bot_user and getattr(bot_user, "user", None):
            fallback_app = str(bot_user.user.id)
    app_id = _get_ecloud_app_id(config, db, fallback=fallback_app)
    access_code = _get_ecloud_access_code(config, db)
    admin_key = _get_ecloud_admin_key(config, db)
    master_key = _get_ecloud_master_key(config, db)
    api_url = _get_ecloud_api_url(config, db)
    if app_id:
        db["appId"] = app_id
    if access_code:
        db["accessToken"] = access_code
        db["authorization"] = access_code
    if admin_key:
        db["adminKey"] = admin_key
    if master_key:
        db["masterKey"] = master_key
    if api_url:
        db["url"] = api_url
    return db

def ObterPainelPrincipal(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    config = _load_main_config()
    db = ObterDatabase(inter)
    url_base = _normalize_url(db.get("url"))
    app_id = _get_ecloud_app_id(config, db, fallback=str(getattr(inter.bot.user, "id", "default")))
    master_key = _get_ecloud_master_key(config, db)
    admin_key = _get_ecloud_admin_key(config, db)
    auth = str(db.get("authorization") or "").strip()
    if not auth and url_base:
        oauth_db = _load_oauth_db()
        auth, _ = _ensure_access_token(url_base, app_id, master_key, oauth_db)
        if auth:
            db["authorization"] = auth
            db["accessToken"] = auth

    website_ok = _verify_website(url_base, auth) if url_base else False
    key_ok = _verify_key(url_base, auth, app_id) if url_base and auth else False
    if url_base and auth and not key_ok and master_key:
        oauth_db = _load_oauth_db()
        oauth_db.pop("accessToken", None)
        oauth_db.pop("authorization", None)
        refreshed, _ = _ensure_access_token(url_base, app_id, master_key, oauth_db)
        if refreshed:
            auth = refreshed
            db["authorization"] = refreshed
            db["accessToken"] = refreshed
            key_ok = _verify_key(url_base, auth, app_id)
    verificada = website_ok and key_ok
    members: Any = _fetch_members_count(url_base, auth, app_id) if key_ok else "-"

    display_url = url_base.rstrip("/")
    status_text = f"{positivo} `Configurado`" if verificada else f"{negativo} `Nao configurado`"
    url_text = f"{positivo} `Configurado`" if display_url else f"{negativo} `Nao configurado`"
    app_text = f"`{app_id}`" if app_id else f"{negativo} `Nao configurado`"
    keys_text = f"{positivo} `OK`" if master_key else f"{negativo} `Pendente`"

    try:
        with open("Database/Server/cargos.json") as f:
            cargos = json.load(f)
    except Exception:
        cargos = {}

    cargo_id = cargos.get("verificado") if isinstance(cargos, dict) else None
    cargo_text = f"<@&{cargo_id}>" if cargo_id else f"{negativo} `Nao configurado`"

    if isinstance(members, list):
        members = len(members)
    members_text = f"`{members}`"

    client_id = str(db.get("clientId") or db.get("clientid") or "").strip()
    config_ok = bool(client_id and db.get("clientSecret") and display_url and auth and cargo_id and app_id)
    config_text = f"{positivo} `Completo`" if config_ok else f"{negativo} `Incompleto`"

    header = "**Meu daftCloud Drive**\n-# Gerencie OAuth2 e sincronizacao de membros."
    details = (
        f"{cloud} **OAuth2:** {status_text}\n"  # noqa: F403
        f"{users} **Membros OAuth2:** {members_text}\n"  # noqa: F403
        f"{cargo} **Cargo verificado:** {cargo_text}\n"  # noqa: F403
        f"{rotas} **URL configurada:** {url_text}\n"  # noqa: F403
        f"{safety} **Chaves API:** {keys_text}\n"  # noqa: F403
        f"{config2} **App ID:** {app_text}\n"  # noqa: F403
        f"{config2} **Dados basicos:** {config_text}"  # noqa: F403
    )
    return [
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(details),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.primary, label="Personalizar mensagem", custom_id="CustomizarMensagemOAuth2", emoji=mensagem),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.primary, label="Configurar OAuth2", custom_id="ConfigurarOAuth2", emoji=editar),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.danger, label="Recuperar membros", custom_id="RecuperarMembrosOAuth2", emoji=reload),  # noqa: F403
            ),
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.primary, label="Enviar mensagem", custom_id="EnviarMensagemOAuth2", emoji=arrow),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.secondary, label="Configurar permissoes", custom_id="ConfigurarSistemaOAuth2", emoji=config3),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.secondary, label="Informacoes API", custom_id="ECloudApiInfo", emoji=procurar),  # noqa: F403
            ),
            ui.ActionRow(
                ui.Button(label="Voltar", emoji=voltar, custom_id="PainelInicial", style=disnake.ButtonStyle.secondary),  # noqa: F403
            ),
        )
    ]


def ObterPainelApiInfo(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    config = _load_main_config()
    db = ObterDatabase(inter)
    url_base = _normalize_url(db.get("url"))
    app_id = _get_ecloud_app_id(config, db, fallback=str(getattr(inter.bot.user, "id", "default")))
    master_key = _get_ecloud_master_key(config, db)
    admin_key = _get_ecloud_admin_key(config, db)
    auth = str(db.get("authorization") or "").strip()
    if not auth and url_base:
        oauth_db = _load_oauth_db()
        auth, _ = _ensure_access_token(url_base, app_id, master_key, oauth_db)
        if auth:
            db["authorization"] = auth
            db["accessToken"] = auth

    website_ok = _verify_website(url_base, auth) if url_base else False
    key_ok = _verify_key(url_base, auth, app_id) if url_base and auth else False
    if url_base and auth and not key_ok and master_key:
        oauth_db = _load_oauth_db()
        oauth_db.pop("accessToken", None)
        oauth_db.pop("authorization", None)
        refreshed, _ = _ensure_access_token(url_base, app_id, master_key, oauth_db)
        if refreshed:
            auth = refreshed
            db["authorization"] = refreshed
            db["accessToken"] = refreshed
            key_ok = _verify_key(url_base, auth, app_id)
    members = _fetch_members_count(url_base, auth, app_id) if key_ok else "-"

    display_url = url_base.rstrip("/")
    website_text = f"{positivo} `OK`" if website_ok else f"{negativo} `Falhou`"
    key_text = f"{positivo} `Valida`" if key_ok else f"{negativo} `Invalida`"
    url_text = f"{positivo} `OK`" if display_url else f"{negativo} `Nao configurado`"
    auth_text = f"{positivo} `OK`" if auth else f"{negativo} `Nao configurado`"
    app_text = f"`{app_id}`" if app_id else f"{negativo} `Nao configurado`"
    keys_text = f"{positivo} `OK`" if master_key else f"{negativo} `Nao configurado`"
    members_text = f"`{members}`"

    header = "**Meu daftCloud API**\n-# Informacoes e verificacoes da API."
    details = (
        f"{cloud} **Website:** {website_text}\n"  # noqa: F403
        f"{safety} **Chave:** {key_text}\n"  # noqa: F403
        f"{rotas} **URL:** {url_text}\n"  # noqa: F403
        f"{bot} **Access token:** {auth_text}\n"  # noqa: F403
        f"{config2} **App ID:** {app_text}\n"  # noqa: F403
        f"{safety} **Chaves API:** {keys_text}\n"  # noqa: F403
        f"{users} **Membros:** {members_text}\n"  # noqa: F403
    )
    notes = "-# Use o botao Puxar membros para sincronizar os usuarios."

    return [
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(details),
            ui.Separator(),
            ui.TextDisplay(notes),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.primary, label="Configurar OAuth2", custom_id="ConfigurarOAuth2", emoji=editar),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.primary, label="Puxar membros", custom_id="RecuperarMembrosOAuth2", emoji=users),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.secondary, label="Atualizar", custom_id="ECloudApiInfo", emoji=atualizado),  # noqa: F403
            ),
            ui.ActionRow(
                ui.Button(label="Voltar", emoji=voltar, custom_id="GerenciarPainelECloud", style=disnake.ButtonStyle.secondary),  # noqa: F403
            ),
        )
    ]


def ObterPainelPermissoes(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    cargos = ObterCargos()
    cargo_id = cargos.get("verificado") if isinstance(cargos, dict) else None
    cargo_text = f"<@&{cargo_id}>" if cargo_id else f"{negativo} `Nao definido`"

    header = "**Permissoes daftCloud**\n-# Defina o cargo de verificado usado no OAuth2."
    details = (
        f"{cargo} **Cargo verificado:** {cargo_text}\n"  # noqa: F403
        "-# Selecione um cargo abaixo para alterar."
    )

    role_select = ui.RoleSelect(
        placeholder="Selecione o cargo verificado",
        custom_id="ECloudRoleSelect_Verificado",
        min_values=1,
        max_values=1,
    )

    return [
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(details),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(
                    label="Remover",
                    emoji=apagar,  # noqa: F403
                    custom_id="ECloudRemoverCargoVerificado",
                    style=disnake.ButtonStyle.danger,
                    disabled=not bool(cargo_id),
                ),
                ui.Button(
                    label="Criar cargo",
                    emoji=wand,  # noqa: F403
                    custom_id="ECloudCriarCargoVerificado",
                    style=disnake.ButtonStyle.primary,
                ),
                ui.Button(
                    label="Voltar",
                    emoji=voltar,  # noqa: F403
                    custom_id="GerenciarPainelECloud",
                    style=disnake.ButtonStyle.secondary,
                ),
            ),
            ui.ActionRow(role_select),
        )
    ]


def ObterPainelEnviarMensagem(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    select = ui.ChannelSelect(
        placeholder="Selecione o canal desejado",
        custom_id="EnviarDropdownMensagemOAuth2",
        channel_types=[disnake.ChannelType.text],
        min_values=1,
        max_values=1,
    )

    header = "**Enviar mensagem OAuth2**\n-# Selecione o canal onde a mensagem sera enviada."
    return [
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.ActionRow(select),
            ui.ActionRow(
                ui.Button(label="Voltar", emoji=voltar, custom_id="GerenciarPainelECloud", style=disnake.ButtonStyle.secondary),  # noqa: F403
            ),
        )
    ]

def ObterMensagemOAuth(inter: disnake.MessageInteraction):
    db = ObterDatabase()
    with open("Database/Server/cargos.json", "r", encoding="utf-8") as f:
        cargos = json.load(f)

    if not db.get("clientSecret") and not db.get("url") and not db.get("authorization") and not cargos.get("verificado"):
        return False

    content = db.get("mensagem", {}).get("content")
    if content == "":
        content = None

    embed_config = db.get("mensagem", {}).get("embed", {})

    title = embed_config.get("title") or None
    if not title:
        title = None

    description = embed_config.get("desc") if embed_config.get("desc") != "" else None

    color_str = embed_config.get("color")
    if color_str and color_str != "":
        try:
            if color_str.startswith("0x"):
                color_value = int(color_str, 16)
            elif color_str.startswith("#"):
                color_value = int(color_str[1:], 16)
            else:
                color_value = int(color_str)
        except Exception:
            color_value = 0x00FFFF
    else:
        color_value = 0x00FFFF

    if title and description and color_value:
        embed = disnake.Embed(
            title=title,
            description=description,
            color=color_value,
            timestamp=datetime.now()
        )

        iconURL = embed_config.get("iconURL")
        if iconURL == "":
            iconURL = None
        if iconURL:
            embed.set_thumbnail(url=iconURL)

        bannerURL = embed_config.get("bannerURL")
        if bannerURL == "":
            bannerURL = None
        if bannerURL:
            embed.set_image(url=bannerURL)
    else: embed = None
    return content, embed

def puxar_membros(id):
    db = ObterDatabase()
    url = _normalize_url(db.get("url"))
    auth = str(db.get("authorization") or "").strip()
    app_id = str(db.get("appId") or "default")
    return _pullmembers_stream(url, auth, app_id, str(id))

class Personalizar():
    class PersonalizarEmbed(disnake.ui.Modal):
        def __init__(self):
            with open("Database/Auth/oauth.json") as f:
                oauth = json.load(f)
                name = oauth["mensagem"]["embed"]["title"]
                desc = oauth["mensagem"]["embed"]["desc"]
                color = oauth["mensagem"]["embed"]["color"]
                iconURL = oauth["mensagem"]["embed"]["iconURL"]
                bannerURL = oauth["mensagem"]["embed"]["bannerURL"]

            components = [
                disnake.ui.TextInput(
                    label="Título da Embed",
                    custom_id="title",
                    value=name,
                    style=TextInputStyle.short,
                    required=False
                ),
                disnake.ui.TextInput(
                    label="Descrição da Embed",
                    custom_id="desc",
                    required=False,
                    style=TextInputStyle.long,
                    value=desc
                ),
                disnake.ui.TextInput(
                    label="Cor da Embed (HEX COM #)",
                    custom_id="color",
                    required=False,
                    max_length=7,
                    style=TextInputStyle.short,
                    value=color
                ),
                disnake.ui.TextInput(
                    label="URL da Imagem",
                    custom_id="image",
                    required=False,
                    style=TextInputStyle.short,
                    value=iconURL
                ),
                disnake.ui.TextInput(
                    label="URL do Banner",
                    custom_id="banner",
                    required=False,
                    style=TextInputStyle.short,
                    value=bannerURL
                ),
            ]
            super().__init__(title="Personalizar OAuth2", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.ecloud", extra={"modal": "PersonalizarOAuth2Embed"}):
                db = ObterDatabase()
                hex = inter.text_values["color"] or None
                title = inter.text_values["title"] or None
                desc = inter.text_values["desc"] or None
                image = inter.text_values["image"] or None
                banner = inter.text_values["banner"] or None

                def verificar_hex(cor: str) -> str | None:
                    if not re.fullmatch(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$", cor):
                        return None
                    return "#" + cor[1:].upper()

                if hex:
                    hex_formatado = verificar_hex(hex)
                    if not hex_formatado:
                        await inter.response.send_message(
                            f"{negativo} O código hexadecimal fornecido é inválido. Use um formato como `#RRGGBB` ou `#RGB`.",
                            ephemeral=True
                        )
                        return
                    hex = hex_formatado
                
                db["mensagem"]["embed"]["title"] = title
                db["mensagem"]["embed"]["color"] = hex
                db["mensagem"]["embed"]["desc"] = desc
                db["mensagem"]["embed"]["image"] = image
                db["mensagem"]["embed"]["banner"] = banner

                audit_write_json("Database/Auth/oauth.json", db)

                await _v2_edit_response(inter, _success_components(inter, "Informacoes alteradas com sucesso!"))
    
    class PersonalizarMensagem(disnake.ui.Modal):
        def __init__(self):
            components = [
                disnake.ui.TextInput(
                    label="Conteúdo da mensagem",
                    custom_id="name",
                    style=TextInputStyle.long,
                    required=False
                ),
            ]
            super().__init__(title="Personalizar OAuth2", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.ecloud", extra={"modal": "PersonalizarOAuth2Mensagem"}):
                db = ObterDatabase()
                db["mensagem"]["content"] = inter.text_values["name"]

                audit_write_json("Database/Auth/oauth.json", db)
                
                await _v2_edit_response(inter, _success_components(inter, "Informacoes alteradas com sucesso!"))

    def ObterComponentsPersonalizar(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        header = "**Personalizar OAuth2**\n-# Ajuste o conteudo e o embed da mensagem."
        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(
                        style=disnake.ButtonStyle.primary,
                        label="Personalizar mensagem",
                        custom_id="PersonalizarOAuth2_Mensagem",
                        emoji=mensagem,  # noqa: F403
                    ),
                    ui.Button(
                        style=disnake.ButtonStyle.primary,
                        label="Personalizar embed",
                        custom_id="PersonalizarOAuth2_Embed",
                        emoji=embedE,  # noqa: F403
                    ),
                ),
            )
        ]

class Configurar():
    def VerificarWebsite(url: str, authorization: str, app_id: str):
        url = _normalize_url(url)
        if not url or not authorization:
            return False
        if not _verify_website(url, authorization):
            return False
        if not _verify_key(url, authorization, app_id):
            return False
        return True

    def RegistrarCallback(url: str, token: str):
            url = _normalize_url(url)
            token = str(token or "").strip()
            if not url or not token:
                return False

            headers = {"Authorization": f"Bot {token}"}
            callback_url = f"{url}auth/callback"

            app_id = ""
            redirect_urls: List[str] = []
            flags: Optional[int] = None
            rpc_origins: Optional[List[str]] = None

            try:
                response = requests.get(
                    "https://discord.com/api/v10/oauth2/applications/@me",
                    headers=headers,
                    timeout=8,
                )
                if response.status_code == 200:
                    data = response.json()
                    app_id = str(data.get("id") or "")
                    redirect_urls = data.get("redirect_uris") or []
                    if isinstance(data.get("flags"), int):
                        flags = data.get("flags")
                    if isinstance(data.get("rpc_origins"), list):
                        rpc_origins = data.get("rpc_origins")
                else:
                    response = requests.get("https://discord.com/api/v10/users/@me", headers=headers, timeout=8)
                    if response.status_code != 200:
                        return False
                    app_id = str(response.json().get("id") or "")
                    if not app_id:
                        return False

                    response2 = requests.get(
                        f"https://discord.com/api/v10/applications/{app_id}",
                        headers=headers,
                        timeout=8,
                    )
                    if response2.status_code != 200:
                        return False
                    data = response2.json()
                    redirect_urls = data.get("redirect_uris") or []
                    if isinstance(data.get("flags"), int):
                        flags = data.get("flags")
                    if isinstance(data.get("rpc_origins"), list):
                        rpc_origins = data.get("rpc_origins")
            except Exception:
                return False

            if not isinstance(redirect_urls, list):
                redirect_urls = []
            redirect_urls = [str(item).strip() for item in redirect_urls if str(item).strip()]
            if callback_url not in redirect_urls:
                redirect_urls.append(callback_url)

            deduped: List[str] = []
            seen = set()
            for item in redirect_urls:
                if item in seen:
                    continue
                seen.add(item)
                deduped.append(item)
            redirect_urls = deduped

            if len(redirect_urls) > 10:
                if callback_url in redirect_urls:
                    trimmed = [item for item in redirect_urls if item != callback_url]
                    redirect_urls = trimmed[-9:] + [callback_url]
                else:
                    redirect_urls = redirect_urls[-10:]

            payload: Dict[str, Any] = {"redirect_uris": redirect_urls}
            if flags is not None:
                payload["flags"] = flags
            if rpc_origins is not None:
                payload["rpc_origins"] = rpc_origins

            try:
                response3 = requests.patch(
                    "https://discord.com/api/v10/applications/@me",
                    headers=headers,
                    json=payload,
                    timeout=8,
                )
                if response3.status_code not in (200, 204) and app_id:
                    response3 = requests.patch(
                        f"https://discord.com/api/v10/applications/{app_id}",
                        headers=headers,
                        json=payload,
                        timeout=8,
                    )
            except Exception:
                return False

            return response3.status_code in (200, 204)

    class PuxarMembrosModal(disnake.ui.Modal):
        def __init__(self):
            components = [
                disnake.ui.TextInput(
                    label="ID do Servidor",
                    custom_id="id",
                    style=TextInputStyle.short,
                ),
            ]
            super().__init__(title="Personalizar OAuth2", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            id = inter.text_values["id"]
            bot_user = inter.bot.user
            bot_id = bot_user.id if bot_user else inter.bot.application_id
            if not bot_id:
                return await inter.response.send_message(
                    components=_error_components(inter, "Nao foi possivel obter o ID do bot."),
                    ephemeral=True,
                )
            add_url = f"https://discord.com/api/oauth2/authorize?client_id={bot_id}&permissions=8&scope=bot"
            add_components = [
                ui.Container(
                    _section_with_thumb(f"{negativo} O bot nao esta no servidor.", inter),  # noqa: F403
                    ui.Separator(),
                    ui.ActionRow(ui.Button(label="Adicionar", url=add_url)),
                )
            ]
            try:
              int(id)
            except:
                return await inter.response.send_message(components=add_components, ephemeral=True)
              
            if not inter.bot.get_guild(int(id)):
                return await inter.response.send_message(components=add_components, ephemeral=True)

            await inter.response.send_message(
                components=_loading_components(inter, "Aguarde um momento..."),
                ephemeral=True,
            )
            db = ObterDatabase(inter)
            config = _load_main_config()
            with open("Database/Server/cargos.json") as f:
                cargos = json.load(f)
            app_id = _get_ecloud_app_id(config, db, fallback=str(bot_id))
            master_key = _get_ecloud_master_key(config, db)
            if db.get("clientSecret") == "" or db.get("url") == "" or not app_id or cargos["verificado"] == "":
                return await _v2_edit_original(
                    inter,
                    _error_components(inter, "Voce precisa configurar seu eAuth primeiro."),
                )
            
            await _v2_edit_original(
                inter,
                _loading_components(inter, "Puxando membros. Isso pode levar algum tempo."),
            )

            url = _normalize_url(db.get("url"))
            auth = str(db.get("authorization") or "").strip()
            if not auth and url:
                oauth_db = _load_oauth_db()
                auth, _ = _ensure_access_token(url, app_id, master_key, oauth_db)
                if auth:
                    db["authorization"] = auth
                    db["accessToken"] = auth
            if not auth:
                return await _v2_edit_original(
                    inter,
                    _error_components(inter, "Access token nao configurado."),
                )
            if not Configurar.VerificarWebsite(url, auth, app_id):
                return await _v2_edit_original(
                    inter,
                    _error_components(inter, "As configuracoes da API estao invalidas."),
                )

            loop = asyncio.get_running_loop()
            result = await loop.run_in_executor(None, _pullmembers_stream, url, auth, app_id, str(id))
            if result.get("error"):
                return await _v2_edit_original(
                    inter,
                    _error_components(inter, f"Falha ao puxar membros: {result['error']}"),
                )

            total = result.get("total", 0)
            valid = result.get("valid", 0)
            invalid = result.get("invalid", 0)
            truncated = result.get("truncated", False)
            lines = result.get("lines") or []
            log_block = "```\nSem logs retornados.\n```" if not lines else "```\n" + "\n".join(lines[-30:]) + "\n```"
            warning = result.get("warning")
            warning_detail = result.get("warning_detail")
            note_lines = ["-# Log truncado para manter a tela leve." if truncated else "-# Log resumido da ultima execucao."]
            if warning:
                note_lines.append(f"-# {warning}")
                if warning_detail:
                    note_lines.append(f"-# Detalhe: {warning_detail}")
            note = "\n".join(note_lines)

            components = [
                ui.Container(
                    _section_with_thumb("**Puxar membros**\n-# Resultado da sincronizacao.", inter),
                    ui.Separator(),
                    ui.TextDisplay(
                        f"{users} **Processados:** `{total}`\n"  # noqa: F403
                        f"{positivo} **Validos:** `{valid}` | {negativo} **Invalidos:** `{invalid}`"  # noqa: F403
                    ),
                    ui.Separator(),
                    ui.TextDisplay(log_block),
                    ui.Separator(),
                    ui.TextDisplay(note),
                    ui.Separator(),
                    ui.ActionRow(
                        ui.Button(
                            label="Puxar novamente",
                            emoji=users,  # noqa: F403
                            custom_id="RecuperarMembrosOAuth2",
                            style=disnake.ButtonStyle.primary,
                        ),
                        ui.Button(
                            label="Info API",
                            emoji=procurar,  # noqa: F403
                            custom_id="ECloudApiInfo",
                            style=disnake.ButtonStyle.secondary,
                        ),
                        ui.Button(
                            label="Voltar",
                            emoji=voltar,  # noqa: F403
                            custom_id="GerenciarPainelECloud",
                            style=disnake.ButtonStyle.secondary,
                        ),
                    ),
                )
            ]

            await _v2_edit_original(inter, components)

    class ConfigurarAuthModal(disnake.ui.Modal):
        def __init__(self):
            oauth_db = _load_oauth_db()
            client_id = str(oauth_db.get("clientId") or oauth_db.get("clientid") or "").strip()
            secret = str(oauth_db.get("clientSecret") or "").strip()
            components = [
                disnake.ui.TextInput(
                    label="Client ID",
                    custom_id="client_id",
                    value=client_id,
                    style=TextInputStyle.short,
                ),
                disnake.ui.TextInput(
                    label="Client Secret",
                    custom_id="secret",
                    value=secret,
                    style=TextInputStyle.short,
                ),
            ]
            super().__init__(title="Configurar OAuth2", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            client_id = str(inter.text_values.get("client_id") or "").strip()
            secret = str(inter.text_values.get("secret") or "").strip()

            if not client_id:
                return await _v2_edit_original(
                    inter,
                    _error_components(inter, "Client ID nao configurado."),
                )
            if not client_id.isdigit():
                return await _v2_edit_original(
                    inter,
                    _error_components(inter, "Client ID invalido. Use apenas digitos."),
                )
            if not secret:
                return await _v2_edit_original(
                    inter,
                    _error_components(inter, "Client Secret nao configurado."),
                )
            if not inter.guild:
                return await _v2_edit_original(
                    inter,
                    _error_components(inter, "Servidor invalido."),
                )

            config = _load_main_config()
            oauth_db = _load_oauth_db()

            bot_id = None
            if inter.bot and getattr(inter.bot, "user", None):
                bot_id = inter.bot.user.id
            if not bot_id:
                bot_id = inter.bot.application_id
            if not bot_id:
                return await _v2_edit_original(
                    inter,
                    _error_components(inter, "Nao foi possivel obter o ID do bot."),
                )

            app_id = _get_ecloud_app_id(config, oauth_db, fallback=str(bot_id))
            url = _normalize_url(_get_ecloud_api_url(config, oauth_db))
            if not url:
                url = _DEFAULT_ECLOUD_URL
            master_key = _get_ecloud_master_key(config, oauth_db) or _DEFAULT_MASTER_KEY
            admin_key = _get_ecloud_admin_key(config, oauth_db)
            if not admin_key and master_key:
                new_app_id, new_admin_key, error = _ensure_app_provisioned(url, app_id, master_key, oauth_db)
                if error and not new_admin_key:
                    return await _v2_edit_original(inter, _error_components(inter, error))
                if new_app_id:
                    app_id = new_app_id
                if new_admin_key:
                    admin_key = new_admin_key

            changed = False
            changed |= _update_config_field(config, "ecloud_app_id", app_id)
            changed |= _update_config_field(config, "ecloud_url", url)
            if master_key:
                changed |= _update_config_field(config, "ecloud_master_key", master_key)
            if admin_key:
                changed |= _update_config_field(config, "ecloud_admin_key", admin_key)
            if changed:
                with audit_context(inter=inter, source="panel.ecloud", extra={"modal": "ConfigurarOAuth2"}):
                    _save_main_config(config)

            token = str(config.get("token") or "").strip()
            if not token:
                return await _v2_edit_original(
                    inter,
                    _error_components(inter, "Token do bot nao configurado no config.json."),
                )

            try:
                with open("Database/Server/cargos.json") as f:
                    cargos = json.load(f)
            except Exception:
                cargos = {}
            if not cargos.get("verificado"):
                return await _v2_edit_original(
                    inter,
                    _error_components(inter, "Configure o cargo de verificado primeiro."),
                )
            role_id = str(cargos.get("verificado") or "").strip()
            if not role_id.isdigit():
                return await _v2_edit_original(
                    inter,
                    _error_components(inter, "Cargo de verificado invalido. Use apenas digitos."),
                )
            guild_id = str(inter.guild.id).strip()
            if not guild_id.isdigit():
                return await _v2_edit_original(
                    inter,
                    _error_components(inter, "ID do servidor invalido. Use apenas digitos."),
                )

            oauth_db["clientId"] = client_id
            oauth_db["clientSecret"] = secret
            oauth_db["url"] = url
            oauth_db["appId"] = app_id
            if admin_key:
                oauth_db["adminKey"] = admin_key
            if master_key:
                oauth_db["masterKey"] = master_key
            with audit_context(inter=inter, source="panel.ecloud", extra={"modal": "ConfigurarOAuth2"}):
                _save_oauth_db(oauth_db)

            headers: Dict[str, str] = {}
            if admin_key:
                headers["authorization"] = admin_key
            elif master_key:
                headers["x-api-key"] = master_key
            payload = {
                "appId": app_id,
                "clientid": client_id,
                "secret": secret,
                "url": url.rstrip("/"),
                "guild_id": guild_id,
                "role": role_id,
                "token": token,
            }
            if not headers:
                return await _v2_edit_original(
                    inter,
                    _error_components(inter, "Chave master nao configurada."),
                )
            try:
                response = requests.post(url=f"{url}config", headers=headers, json=payload, timeout=8)
            except Exception as exc:
                return await _v2_edit_original(
                    inter,
                    _error_components(inter, f"Falha ao conectar na API ({exc})."),
                )
            if response.status_code != 200:
                detail = ""
                try:
                    detail = response.json().get("message") or response.json().get("error") or ""
                except Exception:
                    detail = ""
                message = f"Falha ao salvar configuracao na API ({response.status_code})."
                if detail:
                    message = f"{message} Detalhe: {detail}"
                return await _v2_edit_original(inter, _error_components(inter, message))

            access_token, error = _ensure_access_token(url, app_id, master_key, oauth_db)
            if error:
                if not admin_key:
                    error = "App nao configurado na API. Confirme se o appId existe."
                return await _v2_edit_original(inter, _error_components(inter, error))

            if not _verify_key(url, access_token, app_id):
                return await _v2_edit_original(
                    inter,
                    _error_components(inter, "Access token invalido. Verifique as chaves."),
                )

            oauth_db = _load_oauth_db()
            oauth_db["appId"] = app_id
            oauth_db["clientId"] = client_id
            oauth_db["clientSecret"] = secret
            oauth_db["url"] = url
            oauth_db["adminKey"] = admin_key
            oauth_db["masterKey"] = master_key
            oauth_db["accessToken"] = access_token
            oauth_db["authorization"] = access_token
            with audit_context(inter=inter, source="panel.ecloud", extra={"modal": "ConfigurarOAuth2"}):
                _save_oauth_db(oauth_db)

            Configurar.RegistrarCallback(url, token)

            components = ObterPainelPrincipal(inter)
            await _v2_edit_original(inter, components)

class ECloudCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        if getattr(self.bot, "_ecloud_bootstrap_done", False):
            return
        self.bot._ecloud_bootstrap_done = True
        asyncio.create_task(_auto_bootstrap_ecloud(self.bot))

    @commands.Cog.listener("on_button_click")
    async def ECloudButtonListener(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id
        with audit_context(inter=inter, source="panel.ecloud", extra={"custom_id": cid}):
            is_public = cid == "VerificarOAuth2"
            if _is_ecloud_custom_id(cid) and not is_public:
                ok, reason = verificar_acesso_sistema(inter.user.id, "ecloud")
                if not ok:
                    return await inter.response.send_message(components=_error_components(inter, reason), ephemeral=True)
            scope = _ecloud_scope_for_custom_id(cid)
            if scope:
                ok, reason = avaliar_permissao(inter.user.id, scope)
                if not ok:
                    return await inter.response.send_message(components=_error_components(inter, reason), ephemeral=True)
            if inter.component.custom_id == "GerenciarPainelECloud":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = ObterPainelPrincipal(inter)
                await _v2_edit_original(inter, components)

            elif inter.component.custom_id == "ConfigurarSistemaOAuth2":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = ObterPainelPermissoes(inter)
                await _v2_edit_original(inter, components)

            elif inter.component.custom_id == "ECloudApiInfo":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = ObterPainelApiInfo(inter)
                await _v2_edit_original(inter, components)

            elif inter.component.custom_id == "CustomizarMensagemOAuth2":
                await inter.response.send_message(components=Personalizar.ObterComponentsPersonalizar(inter), ephemeral=True)

            elif inter.component.custom_id == "ConfigurarOAuth2":
                await inter.response.send_modal(Configurar.ConfigurarAuthModal())
            
            elif inter.component.custom_id == "PersonalizarOAuth2_Mensagem":
                await inter.response.send_modal(Personalizar.PersonalizarMensagem())
            
            elif inter.component.custom_id == "PersonalizarOAuth2_Embed":
                await inter.response.send_modal(Personalizar.PersonalizarEmbed())

            elif inter.component.custom_id == "VerificarOAuth2":
                await inter.response.send_message(components=_loading_components(inter, "Carregando informacoes..."), ephemeral=True)
                config = _load_main_config()
                db = ObterDatabase(inter)
                url_base = _normalize_url(db.get("url"))
                app_id = _get_ecloud_app_id(config, db, fallback=str(getattr(inter.bot.user, "id", "default")))
                if not url_base:
                    return await _v2_edit_original(inter, _error_components(inter, "URL da API nao configurada."))
                try:
                    response = requests.get(
                        url=f"{url_base}login",
                        params=_append_app_id({}, app_id),
                        timeout=6,
                    )
                    auth_url = response.json().get("authUrl") if response.status_code == 200 else None
                    if not auth_url:
                        return await _v2_edit_original(inter, _error_components(inter, "O site nao esta configurado corretamente."))
                    components = [
                        ui.Container(
                            _section_with_thumb("**Verificacao OAuth2**\n-# Clique no botao para concluir a verificacao.", inter),
                            ui.Separator(),
                            ui.ActionRow(ui.Button(label="Verificar", url=auth_url)),
                        )
                    ]
                    await _v2_edit_original(inter, components)
                except Exception:
                    return await _v2_edit_original(inter, _error_components(inter, "O site nao esta configurado corretamente."))

            elif inter.component.custom_id == "EnviarMensagemOAuth2":
                components = ObterPainelEnviarMensagem(inter)
                await inter.response.send_message(components=components, ephemeral=True)

            elif inter.component.custom_id == "RecuperarMembrosOAuth2":
                await inter.response.send_modal(Configurar.PuxarMembrosModal())

            elif inter.component.custom_id == "ECloudRemoverCargoVerificado":
                cargos = ObterCargos()
                if isinstance(cargos, dict):
                    cargos["verificado"] = None
                    salvarCargosDatabase(cargos)
                await _v2_edit_response(inter, ObterPainelPermissoes(inter))

            elif inter.component.custom_id == "ECloudCriarCargoVerificado":
                if not inter.guild:
                    return await _v2_edit_response(inter, _error_components(inter, "Servidor invalido."))
                try:
                    novo_cargo = await inter.guild.create_role(
                        reason="[DaftShore] Criar cargo de verificado para OAuth2",
                        name="Verificado",
                        hoist=True,
                        colour=disnake.Colour(0x006400),
                    )
                except Exception as exc:
                    return await _v2_edit_response(
                        inter,
                        _error_components(inter, f"Erro ao criar cargo: {exc}"),
                    )

                cargos = ObterCargos()
                if isinstance(cargos, dict):
                    cargos["verificado"] = novo_cargo.id
                    salvarCargosDatabase(cargos)
                await _v2_edit_response(inter, ObterPainelPermissoes(inter))

    @commands.Cog.listener("on_dropdown")
    async def ECloudDropdownListener(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id
        with audit_context(inter=inter, source="panel.ecloud", extra={"custom_id": cid}):
            is_public = cid == "VerificarOAuth2"
            if _is_ecloud_custom_id(cid) and not is_public:
                ok, reason = verificar_acesso_sistema(inter.user.id, "ecloud")
                if not ok:
                    return await inter.response.send_message(components=_error_components(inter, reason), ephemeral=True)
            scope = _ecloud_scope_for_custom_id(cid)
            if scope:
                ok, reason = avaliar_permissao(inter.user.id, scope)
                if not ok:
                    return await inter.response.send_message(components=_error_components(inter, reason), ephemeral=True)
            if inter.component.custom_id == "EnviarDropdownMensagemOAuth2":
                await _v2_edit_response(inter, _loading_components(inter, "Aguarde um momento..."))
                db = ObterDatabase()
                try:
                    with open("Database/Server/cargos.json") as f:
                        cargos = json.load(f)
                except Exception:
                    cargos = {}
                if db.get("clientSecret") == "" or db.get("url") == "" or db.get("authorization") == "" or not cargos.get("verificado"):
                    return await _v2_edit_original(inter, _error_components(inter, "Voce precisa configurar seu eAuth primeiro."))

                try:
                    channel = inter.guild.get_channel(int(inter.values[0])) if inter.guild else None
                    if not channel:
                        return await _v2_edit_original(inter, _error_components(inter, "Canal invalido."))
                    resultado = ObterMensagemOAuth(inter)
                    if not resultado:
                        return await _v2_edit_original(inter, _error_components(inter, "Configuracoes invalidas para gerar a mensagem OAuth."))

                    content, embed = resultado
                    components = [
                        ui.ActionRow(
                            ui.Button(
                                label="Verificar",
                                emoji="<:check:1362202428174368938>",
                                custom_id="VerificarOAuth2",
                                style=disnake.ButtonStyle.primary,
                            )
                        )
                    ]

                    msg = await channel.send(content=content, embed=embed, components=components)
                    await _v2_edit_original(inter, _success_components(inter, f"Mensagem enviada: {msg.jump_url}"))
                except Exception as e:
                    return await _v2_edit_original(inter, _error_components(inter, f"Erro ao enviar: {e}"))

            elif inter.component.custom_id == "ECloudRoleSelect_Verificado":
                cargos = ObterCargos()
                role_id = inter.values[0] if inter.values else None
                try:
                    role_id = int(role_id) if role_id else None
                except Exception:
                    role_id = None

                if isinstance(cargos, dict):
                    cargos["verificado"] = role_id
                    salvarCargosDatabase(cargos)

                await _v2_edit_response(inter, ObterPainelPermissoes(inter))

def setup(bot: commands.Bot):
    bot.add_cog(ECloudCommand(bot))
