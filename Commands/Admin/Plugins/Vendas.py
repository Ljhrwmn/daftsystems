from __future__ import annotations

from disnake.ext import commands
from datetime import datetime
import disnake
from disnake import ui

import json
import os
import random
import re
import string
from typing import Any, Dict, List, Optional, Tuple

from Functions.CarregarEmojis import *  # noqa: F403
from Functions.VerificarPerms import *  # noqa: F403
from Functions.Auditoria import log_audit_event, audit_write_json, audit_context


# =============================================================================
# Helpers / Storage
# =============================================================================

_DB_PRODUTOS = os.path.join("Database", "Vendas", "produtos.json")
_DB_VENDAS = os.path.join("Database", "Vendas", "vendas.json")


def _audit_produto_snapshot(produto: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(produto, dict):
        return {}
    assets = produto.get("assets", {}) if isinstance(produto.get("assets", {}), dict) else {}
    campos = produto.get("campos", {}) if isinstance(produto.get("campos", {}), dict) else {}
    cupons = produto.get("cupons", {}) if isinstance(produto.get("cupons", {}), dict) else {}
    return {
        "nome": produto.get("nome"),
        "desc": produto.get("desc"),
        "entrega": produto.get("entrega"),
        "assets": {
            "icon": assets.get("icon"),
            "banner": assets.get("banner"),
            "hex": assets.get("hex"),
        },
        "campos": len(campos),
        "cupons": len(cupons),
    }


def _load_json(path: str, default: Any) -> Any:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.exists(path):
        _save_json(path, default)
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        # fallback: preserve file and recreate
        try:
            os.replace(path, path + ".corrompido.bak")
        except Exception:
            pass
        _save_json(path, default)
        return default


def _save_json(path: str, data: Any) -> None:
    def _writer(dest: str, payload: Any) -> None:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=4, ensure_ascii=False)

    audit_write_json(path, data, writer=_writer)


def ObterDatabase() -> Dict[str, Any]:
    return _load_json(_DB_PRODUTOS, {})


def ObterProduto(produtoID: str) -> Optional[Dict[str, Any]]:
    db = ObterDatabase()
    produto = db.get(produtoID)
    return produto if isinstance(produto, dict) else None


def ObterCampo(produtoID: str, campoID: str) -> Optional[Dict[str, Any]]:
    produto = ObterProduto(produtoID)
    if not produto:
        return None
    campos = produto.get("campos", {})
    if not isinstance(campos, dict):
        return None
    campo = campos.get(campoID)
    return campo if isinstance(campo, dict) else None


def ObterCupom(produtoID: str, cupom_nome: str) -> Optional[Dict[str, Any]]:
    produto = ObterProduto(produtoID)
    if not produto:
        return None
    cupons = produto.get("cupons", {})
    if not isinstance(cupons, dict):
        return None
    c = cupons.get(cupom_nome)
    return c if isinstance(c, dict) else None


def GerarString() -> str:
    return "".join(random.choices(string.ascii_letters + string.digits, k=13))


_HEX_RE = re.compile(r"^[0-9A-Fa-f]{6}$")
_COUPON_RE = re.compile(r"^[A-Za-z0-9_-]{1,50}$")


def _is_hex_color(s: Optional[str]) -> bool:
    return bool(s and _HEX_RE.fullmatch(s.strip()))


def _money_brl(value: Any) -> str:
    try:
        v = float(value)
    except Exception:
        v = 0.0
    return f"R${v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _get_vendas_config() -> Dict[str, Any]:
    return _load_json(
        _DB_VENDAS,
        {
            "instrucoes": "",
            "marca": {"url": "", "cores": {"principal": "00FFFF", "sec": "0A0F1A"}},
        },
    )


def _brand_accent(inter_or_guild: Any) -> disnake.Colour:
    cfg = _get_vendas_config()
    hex_color = str(cfg.get("marca", {}).get("cores", {}).get("principal", "00FFFF"))
    if not _is_hex_color(hex_color):
        hex_color = "00FFFF"
    return disnake.Colour(int(hex_color, 16))


def _brand_secondary(inter_or_guild: Any) -> disnake.Colour:
    cfg = _get_vendas_config()
    hex_color = str(cfg.get("marca", {}).get("cores", {}).get("sec", "0A0F1A"))
    if not _is_hex_color(hex_color):
        hex_color = "0A0F1A"
    return disnake.Colour(int(hex_color, 16))


def _guild_thumb_url(inter_or_guild: Any) -> str:
    if isinstance(inter_or_guild, disnake.Guild):
        g = inter_or_guild
        if g.icon:
            return g.icon.url
        return ""
    guild = getattr(inter_or_guild, "guild", None)
    if guild and getattr(guild, "icon", None):
        return guild.icon.url
    return ""


def _brand_thumb_url(inter_or_guild: Any) -> str:
    cfg = _get_vendas_config()
    url = str(cfg.get("marca", {}).get("url", "") or "").strip()
    if url:
        return url
    url = _guild_thumb_url(inter_or_guild)
    if url:
        return url
    bot = getattr(inter_or_guild, "bot", None) or getattr(inter_or_guild, "client", None)
    if bot and getattr(bot, "user", None):
        return bot.user.display_avatar.url
    user = getattr(inter_or_guild, "user", None)
    if user and getattr(user, "display_avatar", None):
        return user.display_avatar.url
    return "https://cdn.discordapp.com/embed/avatars/0.png"


def _safe_media_url(url: Any) -> str:
    text = str(url or "").strip()
    if not text:
        return ""
    if not re.match(r"^https?://", text, re.IGNORECASE):
        return ""
    if len(text) > 400:
        return ""
    return text


def _section_with_optional_thumb(
    text: str,
    inter_or_guild: Any,
    *,
    thumb_url: str = "",
) -> ui.UIComponent:
    url = _safe_media_url(thumb_url)
    if not url:
        url = _safe_media_url(_brand_thumb_url(inter_or_guild))
    if url:
        return ui.Section(ui.TextDisplay(text), accessory=ui.Thumbnail(url))
    return ui.TextDisplay(text)


def _product_colour(produto: Dict[str, Any], fallback: disnake.Colour) -> disnake.Colour:
    try:
        hx = str(produto.get("assets", {}).get("hex", "")).strip()
        if _is_hex_color(hx):
            return disnake.Colour(int(hx, 16))
    except Exception:
        pass
    return fallback


_TICKET_COMPRAS_CONFIG_PATH = os.path.join("Database", "Tickets", "compras_config.json")
_TICKET_COMPRAS_PANEL_ID = "VendasTicketCompras_Expand"
_ticketcompras_integrated = True


def _safe_int(value: Any, default: int, *, min_value: Optional[int] = None, max_value: Optional[int] = None) -> int:
    try:
        parsed = int(str(value).strip())
    except Exception:
        return default
    if min_value is not None:
        parsed = max(min_value, parsed)
    if max_value is not None:
        parsed = min(max_value, parsed)
    return parsed


def _safe_float(value: Any, default: float, *, min_value: Optional[float] = None, max_value: Optional[float] = None) -> float:
    try:
        parsed = float(str(value).strip().replace(",", "."))
    except Exception:
        return default
    if min_value is not None:
        parsed = max(min_value, parsed)
    if max_value is not None:
        parsed = min(max_value, parsed)
    return parsed


def _load_ticket_compras_config() -> Dict[str, Any]:
    cfg = _load_json(_TICKET_COMPRAS_CONFIG_PATH, {})
    return cfg if isinstance(cfg, dict) else {}


def _ticket_compras_status(flag: bool) -> str:
    return "Ativo" if flag else "Desativado"


def _build_ticket_compras_entry(inter: disnake.MessageInteraction) -> ui.UIComponent:
    cfg = _load_ticket_compras_config()
    enabled = bool(cfg.get("enabled", True))
    window_hours = _safe_float(cfg.get("window_hours", 24), 24.0, min_value=1.0, max_value=720.0)
    max_results = _safe_int(cfg.get("max_results", 5), 5, min_value=1, max_value=25)

    vendas_ok, vendas_reason = verificar_acesso_sistema(inter.user.id, "vendas")
    ticket_ok, ticket_reason = verificar_acesso_sistema(inter.user.id, "ticket")
    perms_ok, _ = avaliar_permissao(inter.user.id, "vendas.config")

    header = (
        "**Compras em Tickets**\n"
        "-# Detecta compras recentes e sugere o produto no ticket."
    )
    status_line = f"{ligado if enabled else desligado} **Status:** `{_ticket_compras_status(enabled)}`"  # noqa: F403
    detail_line = f"{clock} **Janela:** `{window_hours}h` - {caixa} **Max:** `{max_results}`"  # noqa: F403

    extra_lines: List[str] = []
    if not ticket_ok:
        extra_lines.append(f"{negativo} {ticket_reason or 'Sistema de ticket bloqueado.'}")  # noqa: F403
    if not vendas_ok:
        extra_lines.append(f"{negativo} {vendas_reason or 'Sistema de vendas bloqueado.'}")  # noqa: F403
    if ticket_ok and vendas_ok and not perms_ok:
        extra_lines.append(f"{negativo} Sem permissao em `vendas.config`.")  # noqa: F403

    details = "\n".join([status_line, detail_line] + extra_lines)
    disabled = not (ticket_ok and vendas_ok and perms_ok)

    return ui.Container(
        _section_with_optional_thumb(header, inter),
        ui.Separator(),
        ui.TextDisplay(details),
        ui.ActionRow(
            ui.Button(
                label="Configurar compras no ticket",
                emoji=recibo,  # noqa: F403
                style=disnake.ButtonStyle.primary,
                custom_id=_TICKET_COMPRAS_PANEL_ID,
                disabled=disabled,
            )
        ),
    )



_VENDAS_CUSTOM_ID_PREFIXES = (
    "AdicionarCupom_",
    "AdicionarEstoqueFantasma_",
    "AdicionarEstoque_",
    "ApagarCampo_",
    "ApagarCupom_",
    "ApagarProduto_",
    "AtivarDesativarEntregaAuto_",
    "Avancados_",
    "ColocarVenda_",
    "ConfirmarApagarCampo_",
    "ConfirmarApagarCupom_",
    "ConfirmarApagarProduto_",
    "ConfirmarLimparEstoque_",
    "CriarCampo_",
    "EditarCampo_",
    "EditarCupom_",
    "EditarProduto_",
    "EnviarArquivoEstoque_",
    "EnviarProduto_",
    "GerenciarCampo_",
    "GerenciarCampos_",
    "GerenciarCargos_",
    "GerenciarCondicoes_",
    "GerenciarCupons_",
    "GerenciarEstoque_",
    "GerenciarProduto_",
    "LimparEstoque_",
    "LojaAlertar_",
    "LojaComprar_",
    "LojaConfirmarCompra_",
    "LojaDetalhe_",
    "LojaInstrucoes_",
    "LojaSelecionarCampo_",
    "PegarItemEstoque_",
    "SincronizarProduto_",
    "VerEstoque_",
    "VoltarCupom_",
)
_VENDAS_CUSTOM_ID_EXACT = {
    "CriarProdutoVendas",
    "DefinirInstrucoesVendas",
    "GerenciarMarcaVendas",
    "GerenciarPainelVendas",
    "GerenciarPersonalizarLoja",
    "GerenciarProdutosVendas",
    "LojaFechar",
    "SelecionarCampoDropdownVendas",
    "SelecionarCupomDropdownVendas",
    "SelecionarProdutoDropdownVendas",
}

def _is_vendas_custom_id(cid: str) -> bool:
    if not cid:
        return False
    if cid in _VENDAS_CUSTOM_ID_EXACT:
        return True
    for prefix in _VENDAS_CUSTOM_ID_PREFIXES:
        if cid.startswith(prefix):
            return True
    return False


def _vendas_scope_for_custom_id(cid: str) -> Optional[str]:
    if not cid:
        return None
    if cid.startswith("Loja") or cid in {"LojaFechar"}:
        return None
    if cid == "GerenciarPainelVendas":
        return "vendas.panel"
    if cid in {"DefinirInstrucoesVendas", "GerenciarMarcaVendas"}:
        return "vendas.marca"
    if cid == "GerenciarPersonalizarLoja":
        return "vendas.loja"
    if cid in {"CriarProdutoVendas", "GerenciarProdutosVendas", "SelecionarProdutoDropdownVendas"}:
        return "vendas.produtos"
    if cid.startswith(("EditarProduto_", "GerenciarProduto_", "ApagarProduto_", "ConfirmarApagarProduto_", "SincronizarProduto_", "EnviarProduto_", "ColocarVenda_")):
        return "vendas.produtos"
    if cid.startswith(("GerenciarCampos_", "GerenciarCampo_", "CriarCampo_", "EditarCampo_", "ApagarCampo_", "ConfirmarApagarCampo_")) or cid == "SelecionarCampoDropdownVendas":
        return "vendas.campos"
    if cid.startswith(("GerenciarEstoque_", "AdicionarEstoque_", "AdicionarEstoqueFantasma_", "LimparEstoque_", "ConfirmarLimparEstoque_", "PegarItemEstoque_", "VerEstoque_", "EnviarArquivoEstoque_")):
        return "vendas.estoque"
    if cid.startswith(("GerenciarCupons_", "AdicionarCupom_", "EditarCupom_", "ApagarCupom_", "ConfirmarApagarCupom_", "VoltarCupom_")) or cid == "SelecionarCupomDropdownVendas":
        return "vendas.cupons"
    if cid.startswith(("GerenciarCondicoes_", "GerenciarCargos_", "AtivarDesativarEntregaAuto_", "Avancados_")):
        return "vendas.config"
    return None
# =============================================================================
# Components v2 Builders (NO EMBEDS)
# =============================================================================

def _loading_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_optional_thumb(
                f"{carregarAnimado} **{text}**",  # noqa: F403
                inter_or_guild,
            ),
        )
    ]


def _error_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_optional_thumb(
                f"{negativo} **{text}**",  # noqa: F403
                inter_or_guild,
            ),
        )
    ]


def _success_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_optional_thumb(
                f"{positivo} **{text}**",  # noqa: F403
                inter_or_guild,
            ),
        )
    ]


def _info_components(
    inter_or_guild: Any,
    text: str,
    *,
    accent: Optional[disnake.Colour] = None,
) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_optional_thumb(text, inter_or_guild),
        )
    ]


def _confirm_components(
    inter_or_guild: Any,
    title: str,
    body: str,
    confirm_custom_id: str,
    cancel_custom_id: str,
    *,
    confirm_emoji: Any = None,
    cancel_emoji: Any = None,
) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_optional_thumb(
                f"**{title}**\n-# {body}",
                inter_or_guild,
            ),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.danger,
                    label="Confirmar",
                    custom_id=confirm_custom_id,
                    emoji=confirm_emoji or apagar,  # noqa: F403
                ),
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Cancelar",
                    custom_id=cancel_custom_id,
                    emoji=cancel_emoji or voltar,  # noqa: F403
                ),
            ),
        )
    ]


def ObterPainelPrincipal(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    db = ObterDatabase()
    accent = _brand_accent(inter)

    header = (
        f"**Gerenciar Painel de Vendas**\n"
        f"-# Olá, **{inter.user.name}**.\n"
        f"-# Use este painel para configurar e gerenciar o sistema de vendas com padrão profissional."
    )

    stats = (
        f"{caixa} **Produtos cadastrados:** `{len(db)}`\n"  # noqa: F403
        f"{config3} **Status:** `Online`"  # noqa: F403
    )

    vendas_ok, _ = verificar_acesso_sistema(inter.user.id, "vendas")
    ticket_ok, _ = verificar_acesso_sistema(inter.user.id, "ticket")
    perms_ok, _ = avaliar_permissao(inter.user.id, "vendas.config")
    ticket_button_disabled = not (vendas_ok and ticket_ok and perms_ok)

    components = [
        ui.Container(
            _section_with_optional_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(stats),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.success,
                    label="Criar Produto",
                    emoji=mais2,  # noqa: F403
                    custom_id="CriarProdutoVendas",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Gerenciar Produtos",
                    emoji=config3,  # noqa: F403
                    custom_id="GerenciarProdutosVendas",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Personalizar Loja",
                    emoji=wand,  # noqa: F403
                    custom_id="GerenciarPersonalizarLoja",
                    disabled=True,
                ),
            ),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.success,
                    label="Sistema de Saldo",
                    emoji=dollar,  # noqa: F403
                    custom_id="GerenciarSistemaDeSaldo",
                    disabled=False,
                ),
                ui.Button(
                    style=disnake.ButtonStyle.success,
                    label="Sistema de Assinaturas",
                    emoji="<:assinatura:1358866200138092656>",
                    custom_id="GerenciarAssinaturas",
                    disabled=True,
                ),
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Compras no Ticket",
                    emoji=recibo,  # noqa: F403
                    custom_id=_TICKET_COMPRAS_PANEL_ID,
                    disabled=ticket_button_disabled,
                ),
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Voltar",
                    emoji=voltar,  # noqa: F403
                    custom_id="PainelInicial",
                ),
            ),
        )
    ]
    return components


def _format_optional_text(text: str, empty_label: str) -> str:
    if not text or not str(text).strip():
        return f"{negativo} `{empty_label}`"  # noqa: F403
    return str(text).strip()


def _format_optional_money(value: Any, empty_label: str) -> str:
    if value is None or value == "":
        return f"{negativo} `{empty_label}`"  # noqa: F403
    try:
        return f"`{_money_brl(value)}`"
    except Exception:
        return f"{negativo} `{empty_label}`"  # noqa: F403


def _build_produto_painel_components(
    inter_or_guild: Any, produtoID: str, *, admin_view: bool
) -> List[ui.UIComponent]:
    db = ObterDatabase()
    produto = db.get(produtoID)
    if not isinstance(produto, dict):
        return _error_components(inter_or_guild, "Produto não encontrado.")

    nome = str(produto.get("nome", "Produto"))
    desc = _format_optional_text(produto.get("desc", ""), "Descrição não definida")
    entrega = bool(produto.get("entrega", False))
    criado = int(produto.get("criadoEm", int(datetime.now().timestamp())))
    campos = produto.get("campos", {}) if isinstance(produto.get("campos", {}), dict) else {}
    cupons = produto.get("cupons", {}) if isinstance(produto.get("cupons", {}), dict) else {}
    icon_url = _safe_media_url(produto.get("assets", {}).get("icon", ""))
    banner_url = _safe_media_url(produto.get("assets", {}).get("banner", ""))

    accent = _product_colour(produto, _brand_accent(inter_or_guild))

    header = (
        f"**{nome}**\n"
        f"-# ID: `{produtoID}`\n"
        f"-# Criado em: <t:{criado}:f>"
    )

    detalhe = (
        f"**Descrição**\n{desc}\n\n"
        f"**Configurações**\n"
        f"{reload} **Entrega automática:** `{'Ativada' if entrega else 'Desativada'}`\n"  # noqa: F403
        f"{caixa} **Campos:** `{len(campos)}`\n"  # noqa: F403
        f"{cupom} **Cupons:** `{len(cupons)}`"  # noqa: F403
    )

    container_children: List[ui.UIComponent] = [
        _section_with_optional_thumb(header, inter_or_guild, thumb_url=icon_url)
    ]

    if banner_url:
        container_children += [
            ui.Separator(),
            ui.MediaGallery(disnake.MediaGalleryItem(banner_url)),
        ]

    container_children += [
        ui.Separator(),
        ui.TextDisplay(detalhe),
    ]

    if admin_view:
        container_children += [
            ui.Separator(),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Editar Produto",
                    emoji=editar,  # noqa: F403
                    custom_id=f"EditarProduto_{produtoID}",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Gerenciar Campos",
                    emoji=caixa,  # noqa: F403
                    custom_id=f"GerenciarCampos_{produtoID}",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Gerenciar Cupons",
                    emoji=cupom,  # noqa: F403
                    custom_id=f"GerenciarCupons_{produtoID}",
                ),
            ),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.success,
                    label="Colocar a venda",
                    emoji=arrow,  # noqa: F403
                    custom_id=f"ColocarVenda_{produtoID}",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.success if entrega else disnake.ButtonStyle.danger,
                    label="Entrega automática",
                    emoji=reload,  # noqa: F403
                    custom_id=f"AtivarDesativarEntregaAuto_{produtoID}",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.danger,
                    label="Excluir produto",
                    emoji=apagar,  # noqa: F403
                    custom_id=f"ApagarProduto_{produtoID}",
                ),
            ),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Sincronizar Mensagens",
                    emoji=reload,  # noqa: F403
                    custom_id=f"SincronizarProduto_{produtoID}",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Voltar",
                    emoji=voltar,  # noqa: F403
                    custom_id="GerenciarProdutosVendas",
                ),
            ),
        ]

    return [
        ui.Container(
            *container_children,
        )
    ]


def ObterPainelGerenciarProduto(inter: disnake.MessageInteraction, produtoID: str) -> List[ui.UIComponent]:
    return _build_produto_painel_components(inter, produtoID, admin_view=True)


def GerarPainelProduto(inter_or_guild: Any, produtoID: str) -> List[ui.UIComponent]:
    return _build_produto_painel_components(inter_or_guild, produtoID, admin_view=False)


def ObterPainelGerenciarProdutos(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    db = ObterDatabase()
    accent = _brand_accent(inter)

    options: List[disnake.SelectOption] = []
    for product_id, product_data in db.items():
        if not isinstance(product_data, dict):
            continue
        nome = str(product_data.get("nome", "Produto"))
        campos = product_data.get("campos", {}) if isinstance(product_data.get("campos", {}), dict) else {}
        cupons = product_data.get("cupons", {}) if isinstance(product_data.get("cupons", {}), dict) else {}
        options.append(
            disnake.SelectOption(
                label=nome[:100],
                description=f"Campos: {len(campos)} | Cupons: {len(cupons)}",
                value=product_id,
                emoji=caixa,  # noqa: F403
            )
        )

    if not options:
        options.append(
            disnake.SelectOption(
                label="Nenhum produto disponível",
                description="Crie um produto para começar.",
                value="__none__",
                emoji=caixa,  # noqa: F403
            )
        )

    select = ui.StringSelect(
        placeholder=f"[{len(db)}] Selecione um produto para gerenciar",
        custom_id="SelecionarProdutoDropdownVendas",
        options=options,
        disabled=len(db) == 0,
        min_values=1,
        max_values=1,
    )

    header = (
        "**Gerenciar Produtos**\n"
        "-# Selecione um produto no menu abaixo para abrir o painel de gerenciamento."
    )

    footer = (
        f"{caixa} **Total:** `{len(db)}` produto(s)\n"  # noqa: F403
        f"{mais2} **Dica:** mantenha nomes curtos e descrições objetivas para uma loja mais profissional."  # noqa: F403
    )

    return [
        ui.Container(
            _section_with_optional_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(footer),
            ui.Separator(),
            ui.ActionRow(select),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.success,
                    label="Criar Produto",
                    emoji=mais2,  # noqa: F403
                    custom_id="CriarProdutoVendas",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Voltar",
                    emoji=voltar,  # noqa: F403
                    custom_id="GerenciarPainelVendas",
                ),
            ),
        )
    ]


def ObterPainelGerenciarCampos(inter: disnake.MessageInteraction, produtoID: str) -> List[ui.UIComponent]:
    produto = ObterProduto(produtoID)
    if not produto:
        return _error_components(inter, "Produto não encontrado.")

    campos = produto.get("campos", {}) if isinstance(produto.get("campos", {}), dict) else {}
    accent = _product_colour(produto, _brand_accent(inter))

    options: List[disnake.SelectOption] = []
    for campoID, campodata in campos.items():
        if not isinstance(campodata, dict):
            continue
        label = str(campodata.get("nome", "Campo"))[:100]
        preco = campodata.get("preco", "0.00")
        options.append(
            disnake.SelectOption(
                label=label,
                description=f"Preço: R${preco}",
                value=f"{produtoID}:{campoID}",
                emoji=config3,  # noqa: F403
            )
        )

    if not options:
        options.append(
            disnake.SelectOption(
                label="Nenhum campo disponível",
                description="Crie um campo para vender itens.",
                value="__none__",
                emoji=config3,  # noqa: F403
            )
        )

    select = ui.StringSelect(
        placeholder=f"[{len(campos)}] Selecione um campo",
        custom_id="SelecionarCampoDropdownVendas",
        options=options,
        disabled=len(campos) == 0,
        min_values=1,
        max_values=1,
    )

    header = (
        f"**Gerenciar Campos**\n"
        f"-# Produto: **{produto.get('nome','Produto')}**\n"
        f"-# Selecione um campo para abrir o painel."
    )

    return [
        ui.Container(
            _section_with_optional_thumb(header, inter),
            ui.Separator(),
            ui.ActionRow(select),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.success,
                    label="Criar Campo",
                    emoji=mais2,  # noqa: F403
                    custom_id=f"CriarCampo_{produtoID}",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Voltar",
                    emoji=voltar,  # noqa: F403
                    custom_id=f"GerenciarProduto_{produtoID}",
                ),
            ),
        )
    ]


def ObterPainelGerenciarCampo(inter: disnake.MessageInteraction, produtoID: str, campoID: str) -> List[ui.UIComponent]:
    produto = ObterProduto(produtoID)
    campo = ObterCampo(produtoID, campoID)
    if not produto or not campo:
        return _error_components(inter, "Campo ou produto não encontrado.")

    accent = _product_colour(produto, _brand_accent(inter))
    nome_prod = str(produto.get("nome", "Produto"))
    nome_campo = str(campo.get("nome", "Campo"))
    desc = _format_optional_text(campo.get("desc", ""), "Descrição não informada")
    preco = str(campo.get("preco", "0.00"))

    cond = campo.get("condicoes", {}) if isinstance(campo.get("condicoes", {}), dict) else {}
    valorMin = cond.get("valorMin", None)
    valorMax = cond.get("valorMax", None)
    qMin = cond.get("quantidadeMin", None)
    qMax = cond.get("quantidadeMax", None)
    idCargo = cond.get("idCargo", []) if isinstance(cond.get("idCargo", []), list) else []

    estoque = campo.get("estoque", []) if isinstance(campo.get("estoque", []), list) else []
    estoqueinfo = campo.get("estoqueinfo", {}) if isinstance(campo.get("estoqueinfo", {}), dict) else {}
    last = estoqueinfo.get("last", None)

    cargos = campo.get("cargos", {}) if isinstance(campo.get("cargos", {}), dict) else {}
    add_roles = cargos.get("add", []) if isinstance(cargos.get("add", []), list) else []
    rem_roles = cargos.get("rem", []) if isinstance(cargos.get("rem", []), list) else []

    body = (
        f"**Produto:** `{nome_prod}`\n"
        f"**Campo:** `{nome_campo}`\n"
        f"**Preço:** `R${preco}`\n\n"
        f"**Descrição**\n{desc}\n\n"
        f"**Condições**\n"
        f"-# Valor mínimo: {_format_optional_money(valorMin, 'Não informado')}\n"
        f"-# Valor máximo: {_format_optional_money(valorMax, 'Não informado')}\n"
        f"-# Quantidade mínima: {f'`{qMin}`' if qMin is not None else f'{negativo} `Não informado`'}\n"  # noqa: F403
        f"-# Quantidade máxima: {f'`{qMax}`' if qMax is not None else f'{negativo} `Não informado`'}\n"  # noqa: F403
        f"-# Bloqueados (cargos): `{len(idCargo)}`\n\n"
        f"**Estoque**\n"
        f"{caixa} Disponível: `{len(estoque)}`\n"  # noqa: F403
        f"{reload} Última reposição: {f'<t:{int(last)}:f>' if last else f'{negativo} `Não disponível`'}\n\n"  # noqa: F403
        f"**Cargos**\n"
        f"-# Adicionar: `{len(add_roles)}`\n"
        f"-# Remover: `{len(rem_roles)}`"
    )

    return [
        ui.Container(
            _section_with_optional_thumb(f"**Gerenciar Campo**\n-# ID: `{campoID}`", inter),
            ui.Separator(),
            ui.TextDisplay(body),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Editar Campo",
                    emoji=editar,  # noqa: F403
                    custom_id=f"EditarCampo_{produtoID}_{campoID}",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Gerenciar Estoque",
                    emoji=caixa,  # noqa: F403
                    custom_id=f"GerenciarEstoque_{produtoID}_{campoID}",
                ),
            ),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Gerenciar Condições",
                    emoji=attach,  # noqa: F403
                    custom_id=f"GerenciarCondicoes_{produtoID}_{campoID}",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Gerenciar Cargos",
                    emoji=users,  # noqa: F403
                    custom_id=f"GerenciarCargos_{produtoID}_{campoID}",
                ),
            ),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.danger,
                    label="Excluir campo",
                    emoji=apagar,  # noqa: F403
                    custom_id=f"ApagarCampo_{produtoID}_{campoID}",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.danger,
                    label="Limpar Estoque",
                    emoji=wand,  # noqa: F403
                    custom_id=f"LimparEstoque_{produtoID}_{campoID}",
                ),
            ),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Sincronizar Mensagens",
                    emoji=reload,  # noqa: F403
                    custom_id=f"SincronizarProduto_{produtoID}",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Voltar",
                    emoji=voltar,  # noqa: F403
                    custom_id=f"GerenciarProduto_{produtoID}",
                ),
            ),
        )
    ]


def ObterPainelGerenciarEstoque(inter: disnake.MessageInteraction, produtoID: str, campoID: str) -> List[ui.UIComponent]:
    produto = ObterProduto(produtoID)
    campo = ObterCampo(produtoID, campoID)
    if not produto or not campo:
        return _error_components(inter, "Campo ou produto não encontrado.")

    accent = _product_colour(produto, _brand_accent(inter))
    estoque = campo.get("estoque", []) if isinstance(campo.get("estoque", []), list) else []
    estoqueinfo = campo.get("estoqueinfo", {}) if isinstance(campo.get("estoqueinfo", {}), dict) else {}
    last = estoqueinfo.get("last", None)

    body = (
        f"**Gerenciar Estoque**\n"
        f"-# Produto: **{produto.get('nome','Produto')}**\n"
        f"-# Campo: **{campo.get('nome','Campo')}**\n\n"
        f"{caixa} Disponível: `{len(estoque)}`\n"  # noqa: F403
        f"{reload} Última reposição: {f'<t:{int(last)}:f>' if last else f'{negativo} `Não disponível`'}"  # noqa: F403
    )

    return [
        ui.Container(
            _section_with_optional_thumb(body, inter),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.success,
                    label="Adicionar",
                    emoji=mais2,  # noqa: F403
                    custom_id=f"AdicionarEstoque_{produtoID}_{campoID}",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Adicionar Estoque Fantasma",
                    emoji=fantasma,  # noqa: F403
                    custom_id=f"AdicionarEstoqueFantasma_{produtoID}_{campoID}",
                ),
            ),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.success,
                    label="Enviar Arquivo",
                    emoji=diretorio,  # noqa: F403
                    custom_id=f"EnviarArquivoEstoque_{produtoID}_{campoID}",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Pegar item do estoque",
                    emoji=arrow,  # noqa: F403
                    custom_id=f"PegarItemEstoque_{produtoID}_{campoID}",
                ),
            ),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Ver estoque",
                    emoji=lupa,  # noqa: F403
                    custom_id=f"VerEstoque_{produtoID}_{campoID}",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Voltar",
                    emoji=voltar,  # noqa: F403
                    custom_id=f"GerenciarCampo_{produtoID}_{campoID}",
                ),
            ),
        )
    ]


def ObterPainelGerenciarCupons(inter: disnake.MessageInteraction, produtoID: str) -> List[ui.UIComponent]:
    produto = ObterProduto(produtoID)
    if not produto:
        return _error_components(inter, "Produto não encontrado.")

    cupons = produto.get("cupons", {}) if isinstance(produto.get("cupons", {}), dict) else {}
    accent = _product_colour(produto, _brand_accent(inter))

    options: List[disnake.SelectOption] = []
    for cupom_id, cupom_data in cupons.items():
        if not isinstance(cupom_data, dict):
            continue
        desconto = cupom_data.get("porcentagem", 0)
        options.append(
            disnake.SelectOption(
                label=str(cupom_id)[:100],
                description=f"Desconto: {desconto}%",
                value=f"{produtoID}:{cupom_id}",
                emoji=cupom,  # noqa: F403
            )
        )

    if not options:
        options.append(
            disnake.SelectOption(
                label="Nenhum cupom disponível",
                description="Crie um cupom para descontos.",
                value="__none__",
                emoji=cupom,  # noqa: F403
            )
        )

    select = ui.StringSelect(
        placeholder=f"[{len(cupons)}] Selecione um cupom",
        custom_id="SelecionarCupomDropdownVendas",
        options=options,
        disabled=len(cupons) == 0,
        min_values=1,
        max_values=1,
    )

    header = (
        f"**Gerenciar Cupons**\n"
        f"-# Produto: **{produto.get('nome','Produto')}**\n"
        f"-# Selecione um cupom para editar."
    )

    return [
        ui.Container(
            _section_with_optional_thumb(header, inter),
            ui.Separator(),
            ui.ActionRow(select),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.success,
                    label="Adicionar Cupom",
                    emoji=mais2,  # noqa: F403
                    custom_id=f"AdicionarCupom_{produtoID}",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Voltar",
                    emoji=voltar,  # noqa: F403
                    custom_id=f"GerenciarProduto_{produtoID}",
                ),
            ),
        )
    ]


def ObterPainelCupom(inter: disnake.MessageInteraction, produtoID: str, nome: str) -> List[ui.UIComponent]:
    produto = ObterProduto(produtoID)
    if not produto:
        return _error_components(inter, "Produto não encontrado.")

    cupom_data = ObterCupom(produtoID, nome)
    if not cupom_data:
        return _error_components(inter, "Cupom não encontrado.")

    accent = _product_colour(produto, _brand_accent(inter))
    porcentagem = cupom_data.get("porcentagem", 0)

    usage = cupom_data.get("usage", {}) if isinstance(cupom_data.get("usage", {}), dict) else {}
    minvalue = usage.get("minvalue", "")
    maxuses = usage.get("maxuses", "")

    stats = cupom_data.get("estatistics", {}) if isinstance(cupom_data.get("estatistics", {}), dict) else {}
    uses = stats.get("uses", 0)
    economizado = stats.get("economizado", 0)

    body = (
        f"**Detalhes do Cupom**\n"
        f"**Código:** `{nome}`\n"
        f"**Desconto:** `{porcentagem}%`\n\n"
        f"**Avançado**\n"
        f"-# Valor mínimo: `{('R$'+str(minvalue)) if minvalue != '' else 'Não definido'}`\n"
        f"-# Usos máximos: `{maxuses if maxuses != '' else 'Não definido'}`\n\n"
        f"**Estatísticas**\n"
        f"-# Usos: `{uses}`\n"
        f"-# Economizado: `{_money_brl(economizado)}`"
    )

    return [
        ui.Container(
            _section_with_optional_thumb(
                f"**Gerenciando Cupom**\n-# Produto: **{produto.get('nome','Produto')}**",
                inter,
            ),
            ui.Separator(),
            ui.TextDisplay(body),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Editar",
                    emoji=editar,  # noqa: F403
                    custom_id=f"EditarCupom_{produtoID}:{nome}",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Avançados",
                    emoji=config2,  # noqa: F403
                    custom_id=f"Avancados_{produtoID}:{nome}",
                ),
            ),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.danger,
                    label="Excluir Cupom",
                    emoji=apagar,  # noqa: F403
                    custom_id=f"ApagarCupom_{produtoID}:{nome}",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Voltar",
                    emoji=voltar,  # noqa: F403
                    custom_id=f"GerenciarCupons_{produtoID}",
                ),
            ),
        )
    ]


# =============================================================================
# Modals (NO EMBEDS)
# =============================================================================

class AlterarInstrucoesModal(disnake.ui.Modal):
    def __init__(self):
        cfg = _get_vendas_config()
        components = [
            disnake.ui.TextInput(
                label="Instruções",
                custom_id="instructions",
                value=str(cfg.get("instrucoes", "")),
                style=disnake.TextInputStyle.paragraph,
                required=False,
            ),
        ]
        super().__init__(title="Configurar Instruções", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        with audit_context(inter=inter, source="panel.vendas", extra={"modal": "AlterarInstrucoes"}):
            instructions = inter.text_values.get("instructions", "")
            cfg = _get_vendas_config()
            cfg["instrucoes"] = instructions
            _save_json(_DB_VENDAS, cfg)
            await inter.response.send_message(components=_success_components(inter, "Alterações salvas com sucesso."), ephemeral=True)


class AlterarMarcaModal(disnake.ui.Modal):
    def __init__(self):
        cfg = _get_vendas_config()
        marca = cfg.get("marca", {})
        cores = marca.get("cores", {})
        components = [
            disnake.ui.TextInput(
                label="URL da sua imagem",
                custom_id="url",
                value=str(marca.get("url", "")),
                required=False,
                style=disnake.TextInputStyle.short,
            ),
            disnake.ui.TextInput(
                label="Cor primária (HEX)",
                custom_id="pri",
                max_length=6,
                min_length=6,
                required=False,
                value=str(cores.get("principal", "00FFFF")),
                style=disnake.TextInputStyle.short,
            ),
            disnake.ui.TextInput(
                label="Cor secundária (HEX)",
                custom_id="sec",
                max_length=6,
                min_length=6,
                required=False,
                value=str(cores.get("sec", "0A0F1A")),
                style=disnake.TextInputStyle.short,
            ),
        ]
        super().__init__(title="Configurar Marca", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        with audit_context(inter=inter, source="panel.vendas", extra={"modal": "AlterarMarca"}):
            url = (inter.text_values.get("url") or "").strip()
            cor_primaria = (inter.text_values.get("pri") or "").strip()
            cor_secundaria = (inter.text_values.get("sec") or "").strip()

            if cor_primaria and not _is_hex_color(cor_primaria):
                return await inter.response.send_message(
                    components=_error_components(inter, "Cor primária inválida. Use HEX (ex: FFFFFF, sem #)."),
                    ephemeral=True,
                )
            if cor_secundaria and not _is_hex_color(cor_secundaria):
                return await inter.response.send_message(
                    components=_error_components(inter, "Cor secundária inválida. Use HEX (ex: 0A0F1A, sem #)."),
                    ephemeral=True,
                )

            cfg = _get_vendas_config()
            cfg.setdefault("marca", {})
            cfg["marca"]["url"] = url
            cfg["marca"].setdefault("cores", {})
            if cor_primaria:
                cfg["marca"]["cores"]["principal"] = cor_primaria
            if cor_secundaria:
                cfg["marca"]["cores"]["sec"] = cor_secundaria
            _save_json(_DB_VENDAS, cfg)

            await inter.response.send_message(components=_success_components(inter, "Configurações atualizadas com sucesso!"), ephemeral=True)


# =============================================================================
# Produto / Campo / Cupom Logic + Modals
# =============================================================================

class Produto:
    class CriarProdutoModal(disnake.ui.Modal):
        def __init__(self):
            components = [
                disnake.ui.TextInput(
                    label="Nome",
                    custom_id="name",
                    placeholder="Insira o nome do seu produto",
                    style=disnake.TextInputStyle.short,
                    max_length=80,
                ),
                disnake.ui.TextInput(
                    label="Descrição",
                    custom_id="desc",
                    placeholder="Insira uma descrição para seu produto",
                    required=False,
                    style=disnake.TextInputStyle.paragraph,
                    max_length=800,
                ),
                disnake.ui.TextInput(
                    label="Ícone (Opcional)",
                    placeholder="Insira uma URL de uma imagem/gif",
                    custom_id="icon",
                    required=False,
                    style=disnake.TextInputStyle.short,
                    max_length=300,
                ),
                disnake.ui.TextInput(
                    label="Banner (Opcional)",
                    placeholder="Insira uma URL de uma imagem/gif",
                    custom_id="banner",
                    required=False,
                    style=disnake.TextInputStyle.short,
                    max_length=300,
                ),
            ]
            super().__init__(title="Criar Produto", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.vendas", extra={"modal": "CriarProdutoModal"}):
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Criando produto..."))
    
                db = ObterDatabase()
                produtoID = GerarString()
                nome = (inter.text_values.get("name") or "").strip()
                descricao = (inter.text_values.get("desc") or "").strip()
                icone = (inter.text_values.get("icon") or "").strip()
                banner = (inter.text_values.get("banner") or "").strip()
    
                if not nome:
                    await inter.edit_original_message(
                        content="",
                        embed=None,
                        components=_error_components(inter, "O nome do produto não pode ficar vazio."),
                    )
                    return
    
                db[produtoID] = {
                    "nome": nome,
                    "desc": descricao,
                    "entrega": True,  # padrão do plugin original
                    "assets": {"icon": icone, "banner": banner, "hex": "00FFFF"},
                    "campos": {},
                    "criadoEm": int(datetime.now().timestamp()),
                    "cupons": {},
                    "ids": [],
                }
                _save_json(_DB_PRODUTOS, db)
                await log_audit_event(
                    inter=inter,
                    action="produto.criar",
                    category="produtos",
                    label="Criar produto",
                    target={"type": "produto", "id": produtoID, "name": nome},
                    after=_audit_produto_snapshot(db.get(produtoID)),
                    extra={"produto_id": produtoID},
                )
    
                await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarProduto(inter, produtoID))
                await inter.followup.send(
                    components=_success_components(inter, f"Produto **{nome}** criado com sucesso."),
                    ephemeral=True,
                    delete_after=3,
                )
    
    class EditarProdutoModal(disnake.ui.Modal):
        def __init__(self, produtoID: str):
            self.produtoID = produtoID
            dbp = ObterProduto(produtoID) or {}
            assets = dbp.get("assets", {}) if isinstance(dbp.get("assets", {}), dict) else {}

            components = [
                disnake.ui.TextInput(
                    label="Nome",
                    custom_id="name",
                    placeholder="Insira o nome do seu produto",
                    style=disnake.TextInputStyle.short,
                    value=str(dbp.get("nome", "")),
                    max_length=80,
                ),
                disnake.ui.TextInput(
                    label="Descrição",
                    custom_id="desc",
                    placeholder="Insira uma descrição para seu produto",
                    required=False,
                    value=str(dbp.get("desc", "")),
                    style=disnake.TextInputStyle.paragraph,
                    max_length=800,
                ),
                disnake.ui.TextInput(
                    label="Ícone (Opcional)",
                    placeholder="Insira uma URL de uma imagem/gif",
                    custom_id="icon",
                    required=False,
                    value=str(assets.get("icon", "")),
                    style=disnake.TextInputStyle.short,
                    max_length=300,
                ),
                disnake.ui.TextInput(
                    label="Banner (Opcional)",
                    placeholder="Insira uma URL de uma imagem/gif",
                    custom_id="banner",
                    required=False,
                    value=str(assets.get("banner", "")),
                    style=disnake.TextInputStyle.short,
                    max_length=300,
                ),
                disnake.ui.TextInput(
                    label="Cor do Painel (HEX)",
                    custom_id="hex",
                    required=True,
                    placeholder="Exemplo: FFFFFF (sem #)",
                    style=disnake.TextInputStyle.short,
                    value=str(assets.get("hex", "00FFFF")),
                    min_length=6,
                    max_length=6,
                ),
            ]
            super().__init__(title=f"Editar Produto: {dbp.get('nome','')}", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.vendas", extra={"modal": "EditarProdutoModal"}):
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Salvando alterações..."))
    
                db = ObterDatabase()
                produto = db.get(self.produtoID)
                if not isinstance(produto, dict):
                    await inter.edit_original_message(
                        content="",
                        embed=None,
                        components=_error_components(inter, "Produto não encontrado."),
                    )
                    return
    
                before_snapshot = _audit_produto_snapshot(produto)
    
                nome = (inter.text_values.get("name") or "").strip()
                descricao = (inter.text_values.get("desc") or "").strip()
                icone = (inter.text_values.get("icon") or "").strip()
                banner = (inter.text_values.get("banner") or "").strip()
                hex_cor = (inter.text_values.get("hex") or "").strip()
    
                if not nome:
                    await inter.edit_original_message(
                        content="",
                        embed=None,
                        components=_error_components(inter, "O nome do produto não pode ficar vazio."),
                    )
                    return
    
                if not _is_hex_color(hex_cor):
                    await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarProduto(inter, self.produtoID))
                    return await inter.followup.send(
                        components=_error_components(inter, "HEX inválido. Exemplo: `FFFFFF` (sem #)."),
                        ephemeral=True,
                        delete_after=5,
                    )
    
                produto["nome"] = nome
                produto["desc"] = descricao
                produto.setdefault("assets", {})
                produto["assets"]["icon"] = icone
                produto["assets"]["banner"] = banner
                produto["assets"]["hex"] = hex_cor
                produto.setdefault("campos", {})
                produto.setdefault("cupons", {})
                produto.setdefault("ids", [])
                produto.setdefault("criadoEm", int(datetime.now().timestamp()))
                # entrega mantém o mesmo comportamento do plugin original
                produto.setdefault("entrega", True)
    
                db[self.produtoID] = produto
                _save_json(_DB_PRODUTOS, db)
    
                await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarProduto(inter, self.produtoID))
                await inter.followup.send(
                    components=_success_components(inter, f"Produto **{nome}** editado com sucesso."),
                    ephemeral=True,
                    delete_after=3,
                )
                await log_audit_event(
                    inter=inter,
                    action="produto.editar",
                    category="produtos",
                    label="Editar produto",
                    target={"type": "produto", "id": self.produtoID, "name": nome},
                    before=before_snapshot,
                    after=_audit_produto_snapshot(produto),
                    extra={"produto_id": self.produtoID},
                )
                await SincronizarMensagens(inter, self.produtoID)
    
    @staticmethod
    def Apagar(produtoID: str) -> None:
        db = ObterDatabase()
        if produtoID in db:
            del db[produtoID]
            _save_json(_DB_PRODUTOS, db)

    @staticmethod
    def ObterPainelGerenciarProduto(inter: disnake.MessageInteraction, produtoID: str) -> List[ui.UIComponent]:
        return ObterPainelGerenciarProduto(inter, produtoID)


class Campo:
    class Criar(disnake.ui.Modal):
        def __init__(self, produtoID: str):
            self.produtoID = produtoID
            components = [
                disnake.ui.TextInput(
                    label="Nome do campo",
                    placeholder="Insira o nome desejado",
                    custom_id="name",
                    style=disnake.TextInputStyle.short,
                    max_length=50,
                ),
                disnake.ui.TextInput(
                    label="Descrição do campo",
                    placeholder="Insira a descrição desejada",
                    custom_id="desc",
                    required=False,
                    style=disnake.TextInputStyle.paragraph,
                    max_length=800,
                ),
                disnake.ui.TextInput(
                    label="Preço do campo (BRL)",
                    placeholder="Ex: 10 ou 5.50",
                    custom_id="price",
                    style=disnake.TextInputStyle.short,
                    max_length=20,
                ),
            ]
            super().__init__(title="Criar Campo", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.vendas", extra={"modal": "Criar"}):
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Criando campo..."))
    
                db = ObterDatabase()
                produto = ObterProduto(self.produtoID)
                if not produto:
                    await inter.edit_original_message(content="", embed=None, components=_error_components(inter, "Produto não encontrado."))
                    return
    
                campoID = GerarString()
                nome = (inter.text_values.get("name") or "").strip()
                desc = (inter.text_values.get("desc") or "").strip()
                preco_raw = (inter.text_values.get("price") or "").strip()
    
                if not nome:
                    await inter.edit_original_message(content="", embed=None, components=_error_components(inter, "O nome do campo não pode ficar vazio."))
                    return
    
                try:
                    preco = float(preco_raw.replace(",", "."))
                    if preco < 0:
                        raise ValueError
                    preco_fmt = f"{preco:.2f}"
                except Exception:
                    await inter.edit_original_message(
                        content="",
                        embed=None,
                        components=_error_components(inter, "Preço inválido. Use números positivos (ex: 10, 5.50)."),
                    )
                    return
    
                db[self.produtoID].setdefault("campos", {})
                db[self.produtoID]["campos"][campoID] = {
                    "nome": nome,
                    "desc": desc,
                    "preco": preco_fmt,
                    "condicoes": {
                        "valorMin": None,
                        "valorMax": None,
                        "quantidadeMin": None,
                        "quantidadeMax": None,
                        "idCargo": [],
                    },
                    "estoque": [],
                    "estoqueinfo": {"last": None, "alertas": []},
                    "cargos": {"add": [], "rem": []},
                }
    
                _save_json(_DB_PRODUTOS, db)
    
                await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarCampo(inter, self.produtoID, campoID))
                await SincronizarMensagens(inter, self.produtoID)
    
    class Editar(disnake.ui.Modal):
        def __init__(self, produtoID: str, campoID: str):
            self.produtoID = produtoID
            self.campoID = campoID
            campo = ObterCampo(produtoID, campoID) or {}

            components = [
                disnake.ui.TextInput(
                    label="Nome do campo",
                    placeholder="Insira o nome desejado",
                    custom_id="name",
                    value=str(campo.get("nome", "")),
                    style=disnake.TextInputStyle.short,
                    max_length=50,
                ),
                disnake.ui.TextInput(
                    label="Descrição do campo",
                    placeholder="Insira a descrição desejada",
                    custom_id="desc",
                    required=False,
                    value=str(campo.get("desc", "")),
                    style=disnake.TextInputStyle.paragraph,
                    max_length=800,
                ),
                disnake.ui.TextInput(
                    label="Preço do campo (BRL)",
                    placeholder="Ex: 10 ou 5.50",
                    custom_id="price",
                    value=str(campo.get("preco", "0.00")),
                    style=disnake.TextInputStyle.short,
                    max_length=20,
                ),
            ]
            super().__init__(title="Editar Campo", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.vendas", extra={"modal": "Editar"}):
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Salvando alterações..."))
    
                db = ObterDatabase()
                produto = ObterProduto(self.produtoID)
                if not produto:
                    await inter.edit_original_message(content="", embed=None, components=_error_components(inter, "Produto não encontrado."))
                    return
    
                campo = ObterCampo(self.produtoID, self.campoID)
                if not campo:
                    await inter.edit_original_message(content="", embed=None, components=_error_components(inter, "Campo não encontrado."))
                    return
    
                nome = (inter.text_values.get("name") or "").strip()
                desc = (inter.text_values.get("desc") or "").strip()
                preco_raw = (inter.text_values.get("price") or "").strip()
    
                if not nome:
                    await inter.edit_original_message(content="", embed=None, components=_error_components(inter, "O nome do campo não pode ficar vazio."))
                    return
    
                try:
                    preco = float(preco_raw.replace(",", "."))
                    if preco < 0:
                        raise ValueError
                    preco_fmt = f"{preco:.2f}"
                except Exception:
                    await inter.edit_original_message(
                        content="",
                        embed=None,
                        components=_error_components(inter, "Preço inválido. Use números positivos (ex: 10, 5.50)."),
                    )
                    return
    
                db[self.produtoID]["campos"][self.campoID]["nome"] = nome
                db[self.produtoID]["campos"][self.campoID]["desc"] = desc
                db[self.produtoID]["campos"][self.campoID]["preco"] = preco_fmt
    
                _save_json(_DB_PRODUTOS, db)
    
                await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarCampo(inter, self.produtoID, self.campoID))
                await SincronizarMensagens(inter, self.produtoID)
    
    class Condicoes(disnake.ui.Modal):
        def __init__(self, produtoID: str, campoID: str):
            self.produtoID = produtoID
            self.campoID = campoID
            campo = ObterCampo(produtoID, campoID) or {}
            cond = campo.get("condicoes", {}) if isinstance(campo.get("condicoes", {}), dict) else {}

            valuemin = "" if cond.get("valorMin") is None else str(cond.get("valorMin"))
            valuemax = "" if cond.get("valorMax") is None else str(cond.get("valorMax"))
            qmin = "" if cond.get("quantidadeMin") is None else str(cond.get("quantidadeMin"))
            qmax = "" if cond.get("quantidadeMax") is None else str(cond.get("quantidadeMax"))

            components = [
                disnake.ui.TextInput(
                    label="Valor mínimo",
                    placeholder="Ex: 10",
                    custom_id="valuemin",
                    required=False,
                    value=valuemin,
                    style=disnake.TextInputStyle.short,
                    max_length=50,
                ),
                disnake.ui.TextInput(
                    label="Valor máximo",
                    placeholder="Ex: 200",
                    custom_id="valuemax",
                    required=False,
                    value=valuemax,
                    style=disnake.TextInputStyle.short,
                    max_length=50,
                ),
                disnake.ui.TextInput(
                    label="Quantidade mínima",
                    placeholder="Ex: 1",
                    custom_id="quantidademin",
                    required=False,
                    value=qmin,
                    style=disnake.TextInputStyle.short,
                    max_length=50,
                ),
                disnake.ui.TextInput(
                    label="Quantidade máxima",
                    placeholder="Ex: 10",
                    custom_id="quantidademax",
                    required=False,
                    value=qmax,
                    style=disnake.TextInputStyle.short,
                    max_length=50,
                ),
            ]
            super().__init__(title="Gerenciar Condições", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.vendas", extra={"modal": "Condicoes"}):
                try:
                    valuemin = float(inter.text_values.get("valuemin") or "") if (inter.text_values.get("valuemin") or "").strip() else None
                    valuemax = float(inter.text_values.get("valuemax") or "") if (inter.text_values.get("valuemax") or "").strip() else None
                    qmin = int(inter.text_values.get("quantidademin") or "") if (inter.text_values.get("quantidademin") or "").strip() else None
                    qmax = int(inter.text_values.get("quantidademax") or "") if (inter.text_values.get("quantidademax") or "").strip() else None
                except Exception:
                    return await inter.response.send_message(f"{negativo} Você informou algum valor inválido.", ephemeral=True)  # noqa: F403
    
                db = ObterDatabase()
                if self.produtoID not in db or self.campoID not in db[self.produtoID].get("campos", {}):
                    return await inter.response.send_message(f"{negativo} Campo não encontrado.", ephemeral=True)  # noqa: F403
    
                db[self.produtoID]["campos"][self.campoID].setdefault("condicoes", {})
                db[self.produtoID]["campos"][self.campoID]["condicoes"]["valorMin"] = valuemin
                db[self.produtoID]["campos"][self.campoID]["condicoes"]["valorMax"] = valuemax
                db[self.produtoID]["campos"][self.campoID]["condicoes"]["quantidadeMin"] = qmin
                db[self.produtoID]["campos"][self.campoID]["condicoes"]["quantidadeMax"] = qmax
    
                _save_json(_DB_PRODUTOS, db)
    
                await inter.response.edit_message(content="", embed=None, components=ObterPainelGerenciarCampo(inter, self.produtoID, self.campoID))
                await SincronizarMensagens(inter, self.produtoID)
    
    class Cargos:
        @staticmethod
        def ObterRoleSelects(inter: disnake.MessageInteraction, produtoID: str, campoID: str) -> Tuple[ui.RoleSelect, ui.RoleSelect]:
            campo = ObterCampo(produtoID, campoID) or {}
            cargos = campo.get("cargos", {}) if isinstance(campo.get("cargos", {}), dict) else {}

            roleAddDefaults: List[disnake.SelectDefaultValue] = []
            for roleID in cargos.get("add", []) if isinstance(cargos.get("add", []), list) else []:
                try:
                    role = inter.guild.get_role(int(roleID))
                    if role:
                        roleAddDefaults.append(
                            disnake.SelectDefaultValue(id=role.id, type=disnake.SelectDefaultValueType.role)
                        )
                except Exception:
                    pass

            roleRemDefaults: List[disnake.SelectDefaultValue] = []
            for roleID in cargos.get("rem", []) if isinstance(cargos.get("rem", []), list) else []:
                try:
                    role = inter.guild.get_role(int(roleID))
                    if role:
                        roleRemDefaults.append(
                            disnake.SelectDefaultValue(id=role.id, type=disnake.SelectDefaultValueType.role)
                        )
                except Exception:
                    pass

            add_select = ui.RoleSelect(
                placeholder="Selecione cargos para ADICIONAR",
                max_values=25,
                min_values=0,
                custom_id=f"GerenciarCargos_Adicionar_{produtoID}_{campoID}",
                default_values=roleAddDefaults if roleAddDefaults else None,
            )

            rem_select = ui.RoleSelect(
                placeholder="Selecione cargos para REMOVER",
                max_values=25,
                min_values=0,
                custom_id=f"GerenciarCargos_Remover_{produtoID}_{campoID}",
                default_values=roleRemDefaults if roleRemDefaults else None,
            )

            return add_select, rem_select

        @staticmethod
        def atualizarDB(produtoID: str, campoID: str, *, cargosAdd: Optional[List[int]] = None, cargosRem: Optional[List[int]] = None) -> None:
            db = ObterDatabase()
            if produtoID not in db or campoID not in db[produtoID].get("campos", {}):
                return
            db[produtoID]["campos"][campoID].setdefault("cargos", {"add": [], "rem": []})
            if cargosAdd is not None:
                db[produtoID]["campos"][campoID]["cargos"]["add"] = cargosAdd
            if cargosRem is not None:
                db[produtoID]["campos"][campoID]["cargos"]["rem"] = cargosRem
            _save_json(_DB_PRODUTOS, db)

    class Estoque:
        class AdicionarEstoqueFantasmaModal(disnake.ui.Modal):
            def __init__(self, produtoID: str, campoID: str):
                self.produtoID = produtoID
                self.campoID = campoID
                components = [
                    disnake.ui.TextInput(
                        label="Quantidade do Estoque Fantasma",
                        custom_id="quantidade_fantasma",
                        style=disnake.TextInputStyle.short,
                        placeholder="Digite a quantidade (número inteiro)",
                        max_length=6,
                    ),
                    disnake.ui.TextInput(
                        label="Valor/Informação Entregue",
                        custom_id="valor_fantasma",
                        style=disnake.TextInputStyle.paragraph,
                        placeholder="Ex: Abra um suporte para resolver o problema",
                        required=True,
                        max_length=1000,
                    ),
                ]
                super().__init__(title="Adicionar Estoque Fantasma", components=components)

            async def callback(self, inter: disnake.ModalInteraction):
                with audit_context(inter=inter, source="panel.vendas", extra={"modal": "AdicionarEstoqueFantasmaModal"}):
                    quantidade_texto = (inter.text_values.get("quantidade_fantasma") or "").strip()
                    valor_fantasma = (inter.text_values.get("valor_fantasma") or "").strip()
    
                    try:
                        quantidade = int(quantidade_texto)
                        if quantidade <= 0:
                            raise ValueError
                    except Exception:
                        return await inter.response.send_message(
                            f"{negativo} Quantidade inválida: insira um número inteiro maior que zero.",  # noqa: F403
                            ephemeral=True,
                        )
    
                    db = ObterDatabase()
                    if self.produtoID not in db or self.campoID not in db[self.produtoID].get("campos", {}):
                        return await inter.response.send_message(f"{negativo} Campo não encontrado.", ephemeral=True)  # noqa: F403
    
                    estoque_fantasma = [valor_fantasma] * quantidade
                    db[self.produtoID]["campos"][self.campoID].setdefault("estoque", [])
                    db[self.produtoID]["campos"][self.campoID]["estoque"].extend(estoque_fantasma)
                    db[self.produtoID]["campos"][self.campoID].setdefault("estoqueinfo", {"last": None, "alertas": []})
                    db[self.produtoID]["campos"][self.campoID]["estoqueinfo"]["last"] = int(datetime.now().timestamp())
    
                    _save_json(_DB_PRODUTOS, db)
    
                    await inter.response.edit_message(content="", embed=None, components=ObterPainelGerenciarCampo(inter, self.produtoID, self.campoID))
                    await inter.followup.send(
                        f"{positivo} Estoque adicionado com sucesso.\nInformações: `{quantidade_texto}x {valor_fantasma}`",  # noqa: F403
                        ephemeral=True,
                    )
                    await SincronizarMensagens(inter, self.produtoID)
                    await NotificarUserEstoque(inter, self.produtoID, self.campoID)
    
        class AdicionarEstoqueModal(disnake.ui.Modal):
            def __init__(self, produtoID: str, campoID: str):
                self.produtoID = produtoID
                self.campoID = campoID
                components = [
                    disnake.ui.TextInput(
                        label="Estoque (um por linha)",
                        custom_id="estoque",
                        style=disnake.TextInputStyle.paragraph,
                        placeholder="Cole cada item em uma linha.",
                        max_length=3500,
                    ),
                ]
                super().__init__(title="Adicionar Estoque", components=components)

            async def callback(self, inter: disnake.ModalInteraction):
                with audit_context(inter=inter, source="panel.vendas", extra={"modal": "AdicionarEstoqueModal"}):
                    await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Adicionando estoque..."))
    
                    estoque_texto = (inter.text_values.get("estoque") or "").strip()
                    estoque_itens = [item.strip() for item in estoque_texto.split("\n") if item.strip()]
    
                    if not estoque_itens:
                        await inter.edit_original_message(content="", embed=None, components=_error_components(inter, "Nenhum item válido detectado no estoque."))
                        return
    
                    db = ObterDatabase()
                    if self.produtoID not in db or self.campoID not in db[self.produtoID].get("campos", {}):
                        await inter.edit_original_message(content="", embed=None, components=_error_components(inter, "Campo não encontrado."))
                        return
    
                    db[self.produtoID]["campos"][self.campoID].setdefault("estoque", [])
                    db[self.produtoID]["campos"][self.campoID]["estoque"].extend(estoque_itens)
                    db[self.produtoID]["campos"][self.campoID].setdefault("estoqueinfo", {"last": None, "alertas": []})
                    db[self.produtoID]["campos"][self.campoID]["estoqueinfo"]["last"] = int(datetime.now().timestamp())
    
                    _save_json(_DB_PRODUTOS, db)
    
                    await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarCampo(inter, self.produtoID, self.campoID))
                    await inter.followup.send(f"{positivo} Estoque adicionado com sucesso.", ephemeral=True)  # noqa: F403
                    await SincronizarMensagens(inter, self.produtoID)
                    await NotificarUserEstoque(inter, self.produtoID, self.campoID)
    
        @staticmethod
        async def AdicionarEstoqueArquivo(inter: disnake.MessageInteraction, produtoID: str, campoID: str):
            db = ObterDatabase()
            await inter.response.send_message(
                components=_info_components(inter, f"{attach} Envie o arquivo `.txt` contendo o estoque."),  # noqa: F403
                ephemeral=True,
            )

            def check(message: disnake.Message) -> bool:
                return message.author == inter.author and message.attachments

            try:
                msg = await inter.bot.wait_for("message", check=check, timeout=60.0)
            except Exception:
                return await inter.followup.send(f"{negativo} Tempo esgotado. Operação cancelada.", ephemeral=True)  # noqa: F403

            added = 0
            for attachment in msg.attachments:
                if attachment.filename.endswith(".txt"):
                    content = await attachment.read()
                    try:
                        file_content = content.decode("utf-8")
                    except Exception:
                        try:
                            file_content = content.decode("latin-1")
                        except Exception:
                            file_content = ""
                    estoque_itens = [item.strip() for item in file_content.split("\n") if item.strip()]
                    if produtoID in db and campoID in db[produtoID].get("campos", {}):
                        db[produtoID]["campos"][campoID].setdefault("estoque", [])
                        db[produtoID]["campos"][campoID]["estoque"].extend(estoque_itens)
                        db[produtoID]["campos"][campoID].setdefault("estoqueinfo", {"last": None, "alertas": []})
                        db[produtoID]["campos"][campoID]["estoqueinfo"]["last"] = int(datetime.now().timestamp())
                        added += len(estoque_itens)

            _save_json(_DB_PRODUTOS, db)

            try:
                await msg.delete()
            except Exception:
                pass

            await inter.followup.send(
                f"{positivo} Estoque importado com sucesso. Itens adicionados: `{added}`",  # noqa: F403
                ephemeral=True,
            )
            await SincronizarMensagens(inter, produtoID)
            await NotificarUserEstoque(inter, produtoID, campoID)

        @staticmethod
        def ApagarEstoque(produtoID: str, campoID: str) -> None:
            db = ObterDatabase()
            if produtoID in db and campoID in db[produtoID].get("campos", {}):
                db[produtoID]["campos"][campoID]["estoque"] = []
                _save_json(_DB_PRODUTOS, db)

        @staticmethod
        def ObterEstoque(produtoID: str, campoID: str) -> Optional[str]:
            campo = ObterCampo(produtoID, campoID)
            if not campo:
                return None

            nome_arquivo = f"Estoque_{produtoID}_{campoID}.txt"
            caminho_pasta = os.path.join("Database", "Vendas", "temp")
            os.makedirs(caminho_pasta, exist_ok=True)
            caminho_completo = os.path.join(caminho_pasta, nome_arquivo)

            with open(caminho_completo, "w", encoding="utf-8") as f:
                for linha in campo.get("estoque", []) if isinstance(campo.get("estoque", []), list) else []:
                    f.write(str(linha) + "\n")

            return caminho_completo

        @staticmethod
        def ObterItemEstoque(produtoID: str, campoID: str) -> Optional[str]:
            db = ObterDatabase()
            try:
                estoque = db[produtoID]["campos"][campoID]["estoque"]
                if not estoque:
                    return None
                item = estoque.pop(0)
                _save_json(_DB_PRODUTOS, db)
                return item
            except Exception:
                return None

    @staticmethod
    async def Apagar(inter: disnake.MessageInteraction, produtoID: str, campoID: str):
        db = ObterDatabase()
        if produtoID in db and campoID in db[produtoID].get("campos", {}):
            del db[produtoID]["campos"][campoID]
            _save_json(_DB_PRODUTOS, db)
            await SincronizarMensagens(inter, produtoID)

    @staticmethod
    def ObterPainelGerenciarCampo(inter: disnake.MessageInteraction, produtoID: str, campoID: str) -> List[ui.UIComponent]:
        return ObterPainelGerenciarCampo(inter, produtoID, campoID)


class Cupom:
    class CriarModal(disnake.ui.Modal):
        def __init__(self, produtoID: str):
            self.produtoID = produtoID
            components = [
                disnake.ui.TextInput(
                    label="Código do cupom",
                    placeholder="Ex: DESCONTO10",
                    custom_id="code",
                    style=disnake.TextInputStyle.short,
                    max_length=50,
                ),
                disnake.ui.TextInput(
                    label="Porcentagem de desconto (%)",
                    placeholder="Ex: 10 ou 5.5",
                    custom_id="porcentagem",
                    style=disnake.TextInputStyle.short,
                    max_length=8,
                ),
            ]
            super().__init__(title="Criar Cupom", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.vendas", extra={"modal": "CriarModal"}):
                nome_cupom = (inter.text_values.get("code") or "").strip()
                porcentagem_texto = (inter.text_values.get("porcentagem") or "").strip()
    
                if not nome_cupom or not _COUPON_RE.fullmatch(nome_cupom):
                    return await inter.response.send_message(
                        f"{negativo} Código inválido. Use apenas letras, números, _ e - (até 50).",  # noqa: F403
                        ephemeral=True,
                    )
    
                try:
                    porcentagem = float(porcentagem_texto.replace(",", "."))
                    if porcentagem <= 0 or porcentagem > 100:
                        raise ValueError
                except Exception:
                    return await inter.response.send_message(
                        f"{negativo} Insira um valor numérico válido entre 0 e 100.",  # noqa: F403
                        ephemeral=True,
                    )
    
                Cupom.Criar(nome_cupom, porcentagem, self.produtoID)
                await inter.response.edit_message(content="", embed=None, components=ObterPainelCupom(inter, self.produtoID, nome_cupom))
    
    class EditarModal(disnake.ui.Modal):
        def __init__(self, produtoID: str, nome: str):
            self.produtoID = produtoID
            self.nome = nome
            cupom = ObterCupom(produtoID, nome) or {}

            components = [
                disnake.ui.TextInput(
                    label="Código do cupom",
                    placeholder="Ex: DESCONTO10",
                    custom_id="code",
                    style=disnake.TextInputStyle.short,
                    value=str(cupom.get("nome", nome)),
                    max_length=50,
                ),
                disnake.ui.TextInput(
                    label="Porcentagem de desconto (%)",
                    placeholder="Ex: 10 ou 5.5",
                    custom_id="porcentagem",
                    value=str(cupom.get("porcentagem", 0)),
                    style=disnake.TextInputStyle.short,
                    max_length=8,
                ),
            ]
            super().__init__(title="Editar Cupom", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.vendas", extra={"modal": "EditarModal"}):
                nome_cupom = (inter.text_values.get("code") or "").strip()
                porcentagem_texto = (inter.text_values.get("porcentagem") or "").strip()
    
                if not nome_cupom or not _COUPON_RE.fullmatch(nome_cupom):
                    return await inter.response.send_message(
                        f"{negativo} Código inválido. Use apenas letras, números, _ e - (até 50).",  # noqa: F403
                        ephemeral=True,
                    )
    
                try:
                    porcentagem = float(porcentagem_texto.replace(",", "."))
                    if porcentagem <= 0 or porcentagem > 100:
                        raise ValueError
                except Exception:
                    return await inter.response.send_message(
                        f"{negativo} Insira um valor numérico válido entre 0 e 100.",  # noqa: F403
                        ephemeral=True,
                    )
    
                Cupom.Editar(self.nome, nome_cupom, porcentagem, self.produtoID)
                await inter.response.edit_message(content="", embed=None, components=ObterPainelCupom(inter, self.produtoID, nome_cupom))
    
    class AvancadosModal(disnake.ui.Modal):
        def __init__(self, produtoID: str, nome: str):
            self.produtoID = produtoID
            self.nome = nome
            cupom = ObterCupom(produtoID, nome) or {}
            usage = cupom.get("usage", {}) if isinstance(cupom.get("usage", {}), dict) else {}

            components = [
                disnake.ui.TextInput(
                    label="Valor mínimo para usar",
                    placeholder="Ex: 10",
                    custom_id="value",
                    required=False,
                    style=disnake.TextInputStyle.short,
                    value=str(usage.get("minvalue", "")),
                    max_length=12,
                ),
                disnake.ui.TextInput(
                    label="Usos máximos (TOTAL)",
                    placeholder="Ex: 10",
                    custom_id="uses",
                    required=False,
                    value=str(usage.get("maxuses", "")),
                    style=disnake.TextInputStyle.short,
                    max_length=12,
                ),
            ]
            super().__init__(title="Editar Avançados", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.vendas", extra={"modal": "AvancadosModal"}):
                value_raw = (inter.text_values.get("value") or "").strip()
                uses_raw = (inter.text_values.get("uses") or "").strip()
    
                valormin: Any = ""
                usemax: Any = ""
                try:
                    if value_raw:
                        valormin = float(value_raw.replace(",", "."))
                        if valormin < 0:
                            raise ValueError
                    if uses_raw:
                        usemax = int(uses_raw)
                        if usemax < 0:
                            raise ValueError
                except Exception:
                    return await inter.response.send_message(f"{negativo} Forneça números válidos.", ephemeral=True)  # noqa: F403
    
                db = ObterDatabase()
                if self.produtoID not in db or self.nome not in db[self.produtoID].get("cupons", {}):
                    return await inter.response.send_message(f"{negativo} Cupom não encontrado.", ephemeral=True)  # noqa: F403
    
                cupom_atual = db[self.produtoID]["cupons"][self.nome]
                db[self.produtoID]["cupons"][self.nome] = {
                    "nome": cupom_atual.get("nome", self.nome),
                    "porcentagem": cupom_atual.get("porcentagem", 0),
                    "usage": {"minvalue": valormin, "maxuses": usemax},
                    "estatistics": cupom_atual.get("estatistics", {"uses": 0, "economizado": 0}),
                }
                _save_json(_DB_PRODUTOS, db)
    
                await inter.response.edit_message(content="", embed=None, components=ObterPainelCupom(inter, self.produtoID, self.nome))
    
    @staticmethod
    def Criar(nome: str, porcentagem: float, produtoID: str) -> None:
        db = ObterDatabase()
        if produtoID not in db:
            return
        db[produtoID].setdefault("cupons", {})
        db[produtoID]["cupons"][nome] = {
            "nome": nome,
            "porcentagem": float(porcentagem),
            "usage": {"minvalue": "", "maxuses": ""},
            "estatistics": {"uses": 0, "economizado": 0},
        }
        _save_json(_DB_PRODUTOS, db)

    @staticmethod
    def Editar(nome_antigo: str, nome_novo: str, porcentagem: float, produtoID: str) -> None:
        db = ObterDatabase()
        if produtoID not in db:
            return
        cupons = db[produtoID].get("cupons", {})
        if not isinstance(cupons, dict):
            cupons = {}
        antigo = cupons.get(nome_antigo, {})
        usage = antigo.get("usage", {"minvalue": "", "maxuses": ""})
        stats = antigo.get("estatistics", {"uses": 0, "economizado": 0})

        if nome_antigo != nome_novo and nome_antigo in cupons:
            del cupons[nome_antigo]

        cupons[nome_novo] = {
            "nome": nome_novo,
            "porcentagem": float(porcentagem),
            "usage": {
                "minvalue": usage.get("minvalue", ""),
                "maxuses": usage.get("maxuses", ""),
            },
            "estatistics": {
                "uses": stats.get("uses", 0),
                "economizado": stats.get("economizado", 0),
            },
        }

        db[produtoID]["cupons"] = cupons
        _save_json(_DB_PRODUTOS, db)

    @staticmethod
    def Apagar(produtoID: str, nome: str) -> None:
        db = ObterDatabase()
        if produtoID in db and nome in db[produtoID].get("cupons", {}):
            del db[produtoID]["cupons"][nome]
            _save_json(_DB_PRODUTOS, db)


# =============================================================================
# Sync + Stock Notification
# =============================================================================

async def SincronizarMensagens(inter_or_ctx: Any, produtoID: str) -> None:
    """
    Atualiza as mensagens de venda registradas em produto['ids'] com o painel da loja (components v2).
    Também remove qualquer embed antigo da mensagem (embed=None).
    """
    db = ObterDatabase()
    produto = db.get(produtoID)
    if not isinstance(produto, dict):
        return

    ids_list = produto.get("ids", [])
    if not isinstance(ids_list, list) or not ids_list:
        return

    bot = getattr(inter_or_ctx, "bot", None) or getattr(inter_or_ctx, "client", None)
    guild = getattr(inter_or_ctx, "guild", None)
    if not bot or not guild:
        return

    components = ObterPainelLojaProduto(inter_or_ctx, produtoID)

    changed = False
    for entry in list(ids_list):
        if not isinstance(entry, dict) or not entry:
            continue
        try:
            channel_id_str, msg_id_str = next(iter(entry.items()))
            channel_id = int(channel_id_str)
            msg_id = int(msg_id_str)
        except Exception:
            continue

        channel = guild.get_channel(channel_id)
        if not channel:
            continue

        try:
            msg = await channel.fetch_message(msg_id)
            await msg.edit(content="", embed=None, components=components)
            changed = True
        except Exception:
            # message may have been deleted or no perms
            continue

    if changed:
        _save_json(_DB_PRODUTOS, db)


async def NotificarUserEstoque(inter: disnake.MessageInteraction, produtoID: str, campoID: str) -> None:
    """
    Notifica usuários cadastrados em campo['estoqueinfo']['alertas'] quando houver reposição.
    """
    db = ObterDatabase()
    produto = db.get(produtoID)
    if not isinstance(produto, dict):
        return

    campos = produto.get("campos", {})
    if not isinstance(campos, dict):
        return

    campo = campos.get(campoID)
    if not isinstance(campo, dict):
        return

    estoque = campo.get("estoque", [])
    if not isinstance(estoque, list) or len(estoque) == 0:
        return

    estoqueinfo = campo.get("estoqueinfo", {})
    if not isinstance(estoqueinfo, dict):
        estoqueinfo = {"last": None, "alertas": []}

    alertas = estoqueinfo.get("alertas", [])
    if not isinstance(alertas, list) or not alertas:
        return

    # Best-effort jump_url: use the first registered store message
    jump_url = ""
    ids_list = produto.get("ids", [])
    if isinstance(ids_list, list) and ids_list:
        entry = ids_list[0]
        if isinstance(entry, dict) and entry:
            ch_id, msg_id = next(iter(entry.items()))
            try:
                jump_url = f"https://discord.com/channels/{inter.guild.id}/{int(ch_id)}/{int(msg_id)}"
            except Exception:
                jump_url = ""

    nome_prod = str(produto.get("nome", "Produto"))
    nome_campo = str(campo.get("nome", "Item"))
    estoque_qtd = len(estoque)

    remaining: List[str] = []
    for raw_id in alertas:
        try:
            uid = int(raw_id)
        except Exception:
            continue

        user = inter.bot.get_user(uid)
        if user is None:
            try:
                user = await inter.bot.fetch_user(uid)
            except Exception:
                remaining.append(str(uid))
                continue

        text = (
            f"{positivo} **Estoque disponível!**\n"  # noqa: F403
            f"-# Produto: **{nome_prod}**\n"
            f"-# Item: **{nome_campo}**\n"
            f"-# Estoque atual: `{estoque_qtd}`\n"
        )
        if jump_url:
            text += f"-# Acesse: {jump_url}"

        try:
            await user.send(components=_info_components(inter, text, accent=disnake.Colour(0x57F287)))
        except Exception:
            remaining.append(str(uid))
            continue

    estoqueinfo["alertas"] = remaining
    campo["estoqueinfo"] = estoqueinfo
    produto["campos"][campoID] = campo
    db[produtoID] = produto
    _save_json(_DB_PRODUTOS, db)


# =============================================================================
# Loja (Mensagem pública do produto) - components v2
# =============================================================================

def ObterPainelLojaProduto(inter: disnake.MessageInteraction, produtoID: str) -> List[ui.UIComponent]:
    """
    Painel público do produto (sem embed), com seletor de campos.
    """
    produto = ObterProduto(produtoID)
    if not produto:
        return _error_components(inter, "Produto não encontrado.")

    campos = produto.get("campos", {}) if isinstance(produto.get("campos", {}), dict) else {}
    accent = _product_colour(produto, _brand_accent(inter))

    header = (
        f"**{produto.get('nome','Produto')}**\n"
        f"-# Selecione um item para continuar."
    )

    desc = _format_optional_text(produto.get("desc", ""), "Sem descrição")
    info = (
        f"**Descrição**\n{desc}\n\n"
        f"{caixa} **Itens disponíveis:** `{len(campos)}`"  # noqa: F403
    )

    options: List[disnake.SelectOption] = []
    for campoID, campo in campos.items():
        if not isinstance(campo, dict):
            continue
        label = str(campo.get("nome", "Item"))[:100]
        preco = str(campo.get("preco", "0.00"))
        options.append(
            disnake.SelectOption(
                label=label,
                description=f"Preço: R${preco} | Estoque: {len(campo.get('estoque', []) if isinstance(campo.get('estoque', []), list) else [])}",
                value=f"{produtoID}:{campoID}",
                emoji=caixa,  # noqa: F403
            )
        )

    if not options:
        options.append(
            disnake.SelectOption(
                label="Nenhum item disponível",
                description="Este produto ainda não possui itens cadastrados.",
                value="__none__",
                emoji=caixa,  # noqa: F403
            )
        )

    select = ui.StringSelect(
        placeholder="Selecionar item",
        options=options,
        custom_id=f"LojaSelecionarCampo_{produtoID}",
        disabled=len(campos) == 0,
        min_values=1,
        max_values=1,
    )

    icon_url = _safe_media_url(produto.get("assets", {}).get("icon", ""))

    children: List[ui.UIComponent] = [
        _section_with_optional_thumb(header, inter, thumb_url=icon_url),
        ui.Separator(),
        ui.TextDisplay(info),
        ui.Separator(),
        ui.ActionRow(select),
    ]

    banner_url = _safe_media_url(produto.get("assets", {}).get("banner", ""))
    if banner_url:
        children.insert(1, ui.MediaGallery(disnake.MediaGalleryItem(banner_url)))
        children.insert(2, ui.Separator())

    return [
        ui.Container(
            *children,
        )
    ]


def _build_loja_item_panel(inter: disnake.MessageInteraction, produtoID: str, campoID: str) -> List[ui.UIComponent]:
    produto = ObterProduto(produtoID)
    campo = ObterCampo(produtoID, campoID)
    if not produto or not campo:
        return _error_components(inter, "Item não encontrado.")

    estoque = campo.get("estoque", []) if isinstance(campo.get("estoque", []), list) else []
    preco = str(campo.get("preco", "0.00"))
    nome = str(campo.get("nome", "Item"))

    body = (
        f"**{nome}**\n"
        f"-# Preço: `R${preco}`\n"
        f"-# Estoque: `{len(estoque)}`\n\n"
        f"**Descrição**\n{_format_optional_text(campo.get('desc',''), 'Sem descrição')}"
    )

    actions: List[ui.Button] = []
    if len(estoque) == 0:
        actions.append(
            ui.Button(
                style=disnake.ButtonStyle.secondary,
                label="Alertar reposição",
                emoji=sino,  # noqa: F403
                custom_id=f"LojaAlertar_{produtoID}_{campoID}",
            )
        )
    else:
        actions.append(
            ui.Button(
                style=disnake.ButtonStyle.success,
                label="Comprar",
                emoji=arrow,  # noqa: F403
                custom_id=f"LojaComprar_{produtoID}_{campoID}",
            )
        )

    actions.append(
        ui.Button(
            style=disnake.ButtonStyle.secondary,
            label="Instruções",
            emoji=attach,  # noqa: F403
            custom_id=f"LojaInstrucoes_{produtoID}",
        )
    )
    actions.append(
        ui.Button(
            style=disnake.ButtonStyle.secondary,
            label="Atualizar",
            emoji=reload,  # noqa: F403
            custom_id=f"LojaDetalhe_{produtoID}_{campoID}",
        )
    )
    return [
        ui.Container(
            _section_with_optional_thumb(body, inter),
            ui.Separator(),
            ui.ActionRow(*actions),
        )
    ]


def _build_loja_confirm_panel(inter: disnake.MessageInteraction, produtoID: str, campoID: str) -> List[ui.UIComponent]:
    produto = ObterProduto(produtoID)
    campo = ObterCampo(produtoID, campoID)
    if not produto or not campo:
        return _error_components(inter, "Item não encontrado.")

    estoque = campo.get("estoque", []) if isinstance(campo.get("estoque", []), list) else []
    preco = str(campo.get("preco", "0.00"))
    nome_prod = str(produto.get("nome", "Produto"))
    nome_campo = str(campo.get("nome", "Item"))

    body = (
        f"**Confirmar compra**\n"
        f"-# Produto: **{nome_prod}**\n"
        f"-# Item: **{nome_campo}**\n"
        f"-# Preço: `R${preco}`\n"
        f"-# Estoque atual: `{len(estoque)}`\n\n"
        f"{carregarAnimado} Ao confirmar, o carrinho será criado no seu privado."  # noqa: F403
    )

    return [
        ui.Container(
            _section_with_optional_thumb(body, inter),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.success,
                    label="Confirmar compra",
                    emoji=arrow,  # noqa: F403
                    custom_id=f"LojaConfirmarCompra_{produtoID}_{campoID}",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Voltar",
                    emoji=voltar,  # noqa: F403
                    custom_id=f"LojaDetalhe_{produtoID}_{campoID}",
                ),
            ),
        )
    ]


# =============================================================================
# Cog / Commands / Listeners
# =============================================================================

class VendasCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.slash_command(name="manage")
    async def manage(self, inter: disnake.ApplicationCommandInteraction):
        if not VerificarDM(inter):
            return await inter.response.send_message(f"{negativo} Use este comando apenas em servidores.", ephemeral=True)  # noqa: F403
        ok, reason = avaliar_permissao(inter.user.id, "vendas.panel")
        if not ok:
            return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)
        await inter.response.send_message(components=ObterPainelPrincipal(inter), ephemeral=True)

    @manage.sub_command(description="Use para gerenciar um produto específico")
    async def produto(
        self,
        inter: disnake.ApplicationCommandInteraction,
        produto: str = commands.Param(description="Selecione um produto", autocomplete=True),
    ):
        if not VerificarDM(inter):
            return await inter.response.send_message(f"{negativo} Use este comando apenas em servidores.", ephemeral=True)  # noqa: F403

        ok, reason = avaliar_permissao(inter.user.id, "vendas.produtos")
        if not ok:
            return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)
        if produto != "FaltamPermissoes":
            await inter.response.send_message(components=ObterPainelGerenciarProduto(inter, produto), ephemeral=True)
        else:
            await inter.response.send_message(f"{negativo} Faltam permissões.", ephemeral=True)  # noqa: F403

    @produto.autocomplete("produto")
    async def produto_autocomplete(self, inter: disnake.ApplicationCommandInteraction, string: str):
        produtos_db = ObterDatabase()

        ok, reason = verificar_acesso_sistema(inter.user.id, "vendas")
        if not ok:
            return [disnake.OptionChoice(name=f"{negativo} {reason}", value="SistemaBloqueado")]
        if verificar_permissao(inter.user.id, "vendas.produtos"):
            suggestions = [
                disnake.OptionChoice(
                    name=f"{caixa} {dados.get('nome','Produto')}"[:100],  # noqa: F403
                    value=produto_id,
                )
                for produto_id, dados in produtos_db.items()
                if isinstance(dados, dict) and string.lower() in str(dados.get("nome", "")).lower()
            ]
        else:
            suggestions = [disnake.OptionChoice(name=f"{negativo} Faltam permissões", value="FaltamPermissoes")]  # noqa: F403

        return suggestions[:25]

    @manage.sub_command(description="Use para gerenciar um item (campo) específico")
    async def item(
        self,
        inter: disnake.ApplicationCommandInteraction,
        opcao: str = commands.Param(description="Selecione um produto e campo", autocomplete=True),
    ):
        async def _safe_send(*, content: str = "", components=None) -> None:
            if inter.response.is_done():
                await inter.followup.send(content=content, components=components, ephemeral=True)
            else:
                await inter.response.send_message(content=content, components=components, ephemeral=True)

        if not VerificarDM(inter):
            return await _safe_send(content=f"{negativo} Use este comando apenas em servidores.")  # noqa: F403

        ok, reason = avaliar_permissao(inter.user.id, "vendas.campos")
        if not ok:
            return await _safe_send(content=f"{negativo} {reason}")
        if opcao != "FaltamPermissoes":
            produto_id, campo_id = opcao.split(":")
            await _safe_send(components=ObterPainelGerenciarCampo(inter, produto_id, campo_id))
        else:
            await _safe_send(content=f"{negativo} Faltam permissoes.")  # noqa: F403

    @item.autocomplete("opcao")
    async def campo_autocomplete(self, inter: disnake.ApplicationCommandInteraction, string: str):
        produtos_db = ObterDatabase()

        ok, reason = verificar_acesso_sistema(inter.user.id, "vendas")
        if not ok:
            return [disnake.OptionChoice(name=f"{negativo} {reason}", value="SistemaBloqueado")]
        if verificar_permissao(inter.user.id, "vendas.campos"):
            suggestions: List[disnake.OptionChoice] = []
            for produto_id, produto_data in produtos_db.items():
                if not isinstance(produto_data, dict):
                    continue
                nome_produto = str(produto_data.get("nome", "Produto"))
                campos = produto_data.get("campos", {}) if isinstance(produto_data.get("campos", {}), dict) else {}
                for campo_id, campo_data in campos.items():
                    if not isinstance(campo_data, dict):
                        continue
                    nome_campo = str(campo_data.get("nome", "Campo"))
                    display_name = f"{caixa} {nome_produto} -> {nome_campo}"  # noqa: F403
                    value = f"{produto_id}:{campo_id}"
                    if string.lower() in display_name.lower():
                        suggestions.append(disnake.OptionChoice(name=display_name[:100], value=value))
        else:
            suggestions = [disnake.OptionChoice(name=f"{negativo} Faltam permissões", value="FaltamPermissoes")]  # noqa: F403

        return suggestions[:25]

    # -------------------------------------------------------------------------
    # Buttons
    # -------------------------------------------------------------------------

    @commands.Cog.listener("on_button_click")
    async def VendasButtonListener(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id
        with audit_context(inter=inter, source="panel.vendas", extra={"custom_id": cid}):
    
            if _is_vendas_custom_id(cid):
                ok, reason = verificar_acesso_sistema(inter.user.id, "vendas")
                if not ok:
                    await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)
                    return
            scope = _vendas_scope_for_custom_id(cid)
            if scope:
                ok, reason = avaliar_permissao(inter.user.id, scope)
                if not ok:
                    await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)
                    return
            if cid == "GerenciarPainelVendas":
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Carregando painel..."))
                await inter.edit_original_message(content="", embed=None, components=ObterPainelPrincipal(inter))
    
            elif cid == "DefinirInstrucoesVendas":
                await inter.response.send_modal(AlterarInstrucoesModal())
    
            elif cid == "GerenciarMarcaVendas":
                await inter.response.send_modal(AlterarMarcaModal())
    
            elif cid == "CriarProdutoVendas":
                await inter.response.send_modal(Produto.CriarProdutoModal())
    
            elif cid == "GerenciarProdutosVendas":
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Carregando produtos..."))
                await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarProdutos(inter))
    
            elif cid.startswith("EditarProduto_"):
                produtoID = cid.replace("EditarProduto_", "")
                await inter.response.send_modal(Produto.EditarProdutoModal(produtoID))
    
            elif cid.startswith("GerenciarProduto_"):
                produtoID = cid.replace("GerenciarProduto_", "")
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Abrindo produto..."))
                await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarProduto(inter, produtoID))
    
            elif cid.startswith("ApagarProduto_"):
                produtoID = cid.replace("ApagarProduto_", "")
                await inter.response.edit_message(
                    content="",
                    embed=None,
                    components=_confirm_components(
                        inter,
                        "Excluir produto",
                        "Esta ação é permanente e removerá o produto do sistema.",
                        confirm_custom_id=f"ConfirmarApagarProduto_{produtoID}",
                        cancel_custom_id=f"GerenciarProduto_{produtoID}",
                        confirm_emoji=apagar,  # noqa: F403
                        cancel_emoji=voltar,  # noqa: F403
                    ),
                )
    
            elif cid.startswith("ConfirmarApagarProduto_"):
                produtoID = cid.replace("ConfirmarApagarProduto_", "")
                produto = ObterProduto(produtoID)
                before_snapshot = _audit_produto_snapshot(produto)
                produto_nome = str(produto.get("nome", "Produto")) if isinstance(produto, dict) else "Produto"
                Produto.Apagar(produtoID)
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Atualizando lista..."))
                await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarProdutos(inter))
                await SincronizarMensagens(inter, produtoID)
                await log_audit_event(
                    inter=inter,
                    action="produto.remover",
                    category="produtos",
                    label="Remover produto",
                    target={"type": "produto", "id": produtoID, "name": produto_nome},
                    before=before_snapshot,
                    extra={"produto_id": produtoID},
                )
    
            elif cid.startswith("GerenciarCupons_"):
                produtoID = cid.replace("GerenciarCupons_", "")
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Carregando cupons..."))
                await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarCupons(inter, produtoID))
    
            elif cid.startswith("AdicionarCupom_"):
                produtoID = cid.replace("AdicionarCupom_", "")
                await inter.response.send_modal(Cupom.CriarModal(produtoID))
    
            elif cid.startswith("EditarCupom_"):
                payload = cid.replace("EditarCupom_", "")
                produtoID, nome = payload.split(":", 1)
                await inter.response.send_modal(Cupom.EditarModal(produtoID=produtoID, nome=nome))
    
            elif cid.startswith("Avancados_"):
                payload = cid.replace("Avancados_", "")
                produtoID, nome = payload.split(":", 1)
                await inter.response.send_modal(Cupom.AvancadosModal(produtoID, nome))
    
            elif cid.startswith("ApagarCupom_"):
                payload = cid.replace("ApagarCupom_", "")
                produtoID, nome = payload.split(":", 1)
                await inter.response.edit_message(
                    content="",
                    embed=None,
                    components=_confirm_components(
                        inter,
                        "Excluir cupom",
                        f"O cupom `{nome}` será removido.",
                        confirm_custom_id=f"ConfirmarApagarCupom_{produtoID}:{nome}",
                        cancel_custom_id=f"VoltarCupom_{produtoID}:{nome}",
                        confirm_emoji=apagar,  # noqa: F403
                        cancel_emoji=voltar,  # noqa: F403
                    ),
                )
    
            elif cid.startswith("ConfirmarApagarCupom_"):
                payload = cid.replace("ConfirmarApagarCupom_", "")
                produtoID, nome = payload.split(":", 1)
                Cupom.Apagar(produtoID, nome)
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Atualizando cupons..."))
                await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarCupons(inter, produtoID))
    
            elif cid.startswith("VoltarCupom_"):
                payload = cid.replace("VoltarCupom_", "")
                produtoID, nome = payload.split(":", 1)
                await inter.response.edit_message(content="", embed=None, components=ObterPainelCupom(inter, produtoID, nome))
    
            elif cid.startswith("GerenciarCampos_"):
                produtoID = cid.replace("GerenciarCampos_", "")
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Carregando campos..."))
                await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarCampos(inter, produtoID))
    
            elif cid.startswith("CriarCampo_"):
                produtoID = cid.replace("CriarCampo_", "")
                await inter.response.send_modal(Campo.Criar(produtoID))
    
            elif cid.startswith("GerenciarCampo_"):
                _, produtoID, campoID = cid.split("_", 2)
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Abrindo campo..."))
                await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarCampo(inter, produtoID, campoID))
    
            elif cid.startswith("EditarCampo_"):
                _, produtoID, campoID = cid.split("_", 2)
                await inter.response.send_modal(Campo.Editar(produtoID=produtoID, campoID=campoID))
    
            elif cid.startswith("ApagarCampo_"):
                _, produtoID, campoID = cid.split("_", 2)
                await inter.response.edit_message(
                    content="",
                    embed=None,
                    components=_confirm_components(
                        inter,
                        "Excluir campo",
                        "Esta ação é permanente e removerá o campo do produto.",
                        confirm_custom_id=f"ConfirmarApagarCampo_{produtoID}_{campoID}",
                        cancel_custom_id=f"GerenciarCampo_{produtoID}_{campoID}",
                        confirm_emoji=apagar,  # noqa: F403
                        cancel_emoji=voltar,  # noqa: F403
                    ),
                )
    
            elif cid.startswith("ConfirmarApagarCampo_"):
                _, produtoID, campoID = cid.split("_", 2)
                await Campo.Apagar(inter, produtoID, campoID)
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Atualizando campos..."))
                await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarCampos(inter, produtoID))
    
            elif cid.startswith("GerenciarCondicoes_"):
                _, produtoID, campoID = cid.split("_", 2)
                await inter.response.send_modal(Campo.Condicoes(produtoID=produtoID, campoID=campoID))
    
            elif cid.startswith("GerenciarCargos_"):
                _, produtoID, campoID = cid.split("_", 2)
                produto = ObterProduto(produtoID)
                if not produto:
                    return await inter.response.edit_message(content="", embed=None, components=_error_components(inter, "Produto não encontrado."))
    
                add_select, rem_select = Campo.Cargos.ObterRoleSelects(inter, produtoID, campoID)
                accent = _product_colour(produto, _brand_accent(inter))
                text = (
                    f"**Gerenciar Cargos**\n"
                    f"-# Produto: **{produto.get('nome','Produto')}**\n"
                    f"-# Campo: **{(ObterCampo(produtoID, campoID) or {}).get('nome','Campo')}**\n\n"
                    f"{users} Selecione cargos para adicionar/remover automaticamente após a compra."  # noqa: F403
                )
    
                await inter.response.edit_message(
                    content="",
                    embed=None,
                    components=[
                        ui.Container(
                            _section_with_optional_thumb(text, inter),
                            ui.Separator(),
                            ui.TextDisplay("-# Cargos para **ADICIONAR**"),
                            ui.ActionRow(add_select),
                            ui.TextDisplay("-# Cargos para **REMOVER**"),
                            ui.ActionRow(rem_select),
                            ui.Separator(),
                            ui.ActionRow(
                                ui.Button(
                                    style=disnake.ButtonStyle.secondary,
                                    label="Voltar",
                                    emoji=voltar,  # noqa: F403
                                    custom_id=f"GerenciarCampo_{produtoID}_{campoID}",
                                )
                            ),
                        )
                    ],
                )
    
            elif cid.startswith("GerenciarEstoque_"):
                _, produtoID, campoID = cid.split("_", 2)
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Carregando estoque..."))
                await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarEstoque(inter, produtoID, campoID))
    
            elif cid.startswith("LimparEstoque_"):
                _, produtoID, campoID = cid.split("_", 2)
                await inter.response.edit_message(
                    content="",
                    embed=None,
                    components=_confirm_components(
                        inter,
                        "Limpar estoque",
                        "Todos os itens do estoque serão removidos.",
                        confirm_custom_id=f"ConfirmarLimparEstoque_{produtoID}_{campoID}",
                        cancel_custom_id=f"GerenciarCampo_{produtoID}_{campoID}",
                        confirm_emoji=apagar,  # noqa: F403
                        cancel_emoji=voltar,  # noqa: F403
                    ),
                )
    
            elif cid.startswith("ConfirmarLimparEstoque_"):
                _, produtoID, campoID = cid.split("_", 2)
                Campo.Estoque.ApagarEstoque(produtoID, campoID)
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Atualizando..."))
                await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarCampo(inter, produtoID, campoID))
                await SincronizarMensagens(inter, produtoID)
    
            elif cid.startswith("AdicionarEstoqueFantasma_"):
                _, produtoID, campoID = cid.split("_", 2)
                await inter.response.send_modal(Campo.Estoque.AdicionarEstoqueFantasmaModal(produtoID, campoID))
    
            elif cid.startswith("AdicionarEstoque_"):
                _, produtoID, campoID = cid.split("_", 2)
                await inter.response.send_modal(Campo.Estoque.AdicionarEstoqueModal(produtoID, campoID))
    
            elif cid.startswith("VerEstoque_"):
                _, produtoID, campoID = cid.split("_", 2)
                campo = ObterCampo(produtoID, campoID)
                if not campo or len(campo.get("estoque", [])) <= 0:
                    return await inter.response.send_message(f"{negativo} Não há estoque no item.", ephemeral=True, delete_after=3)  # noqa: F403
    
                path = Campo.Estoque.ObterEstoque(produtoID, campoID)
                if not path:
                    return await inter.response.send_message(f"{negativo} Falha ao gerar o arquivo de estoque.", ephemeral=True)  # noqa: F403
    
                await inter.response.send_message(files=[disnake.File(fp=path)], ephemeral=True)
                try:
                    os.remove(path)
                except Exception:
                    pass
    
            elif cid.startswith("PegarItemEstoque_"):
                _, produtoID, campoID = cid.split("_", 2)
                campo = ObterCampo(produtoID, campoID)
                if not campo or len(campo.get("estoque", [])) <= 0:
                    return await inter.response.send_message(f"{negativo} Não há estoque no item.", ephemeral=True, delete_after=3)  # noqa: F403
    
                item = Campo.Estoque.ObterItemEstoque(produtoID, campoID)
                if not item:
                    return await inter.response.send_message(f"{negativo} Não foi possível obter um item do estoque.", ephemeral=True)  # noqa: F403
    
                await inter.response.send_message(
                    components=_info_components(inter, f"{positivo} **Seu item está pronto:**\n```{item}```", accent=disnake.Colour(0x57F287)),  # noqa: F403
                    ephemeral=True,
                )
                await SincronizarMensagens(inter, produtoID)
    
            elif cid.startswith("EnviarArquivoEstoque_"):
                _, produtoID, campoID = cid.split("_", 2)
                await Campo.Estoque.AdicionarEstoqueArquivo(inter, produtoID, campoID)
    
            elif cid.startswith("ColocarVenda_"):
                produtoID = cid.replace("ColocarVenda_", "")
                select = ui.ChannelSelect(
                    placeholder="Selecione o canal onde o produto será enviado",
                    custom_id=f"EnviarProduto_{produtoID}",
                    channel_types=[disnake.ChannelType.text],
                    max_values=1,
                    min_values=1,
                )
                await inter.response.send_message(
                    components=[
                        ui.Container(
                            _section_with_optional_thumb(
                                "**Publicar produto**\n-# Selecione o canal de destino.",
                                inter,
                            ),
                            ui.Separator(),
                            ui.ActionRow(select),
                        )
                    ],
                    ephemeral=True,
                )
    
            elif cid.startswith("SincronizarProduto_"):
                produtoID = cid.replace("SincronizarProduto_", "")
                await inter.response.send_message(components=_loading_components(inter, "Sincronizando mensagens..."), ephemeral=True)
                await SincronizarMensagens(inter, produtoID)
                await inter.edit_original_message(content="", embed=None, components=_success_components(inter, "Mensagens sincronizadas com sucesso."))
    
            elif cid.startswith("AtivarDesativarEntregaAuto_"):
                produtoID = cid.replace("AtivarDesativarEntregaAuto_", "")
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Atualizando..."))
                db = ObterDatabase()
                produto = db.get(produtoID)
                if not isinstance(produto, dict):
                    return await inter.edit_original_message(content="", embed=None, components=_error_components(inter, "Produto não encontrado."))
    
                produto["entrega"] = not bool(produto.get("entrega", False))
                db[produtoID] = produto
                _save_json(_DB_PRODUTOS, db)
    
                await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarProduto(inter, produtoID))
                await SincronizarMensagens(inter, produtoID)
    
            elif cid == "GerenciarPersonalizarLoja":
                await inter.response.edit_message(
                    content="",
                    embed=None,
                    components=_info_components(
                        inter,
                        f"{wand} **Personalizar Loja**\n-# Em breve. Esta área está reservada para customizações avançadas da loja.",  # noqa: F403
                    ),
                )
    
            elif cid.startswith("LojaDetalhe_"):
                _, produtoID, campoID = cid.split("_", 2)
                await inter.response.edit_message(
                    content="",
                    embed=None,
                    components=_build_loja_item_panel(inter, produtoID, campoID),
                )
    
            elif cid.startswith("LojaComprar_"):
                _, produtoID, campoID = cid.split("_", 2)
                campo = ObterCampo(produtoID, campoID)
                estoque = campo.get("estoque", []) if campo and isinstance(campo.get("estoque", []), list) else []
                if not campo or len(estoque) == 0:
                    await inter.response.edit_message(
                        content="",
                        embed=None,
                        components=_build_loja_item_panel(inter, produtoID, campoID),
                    )
                    return
                from Commands.Admin.Plugins.Carrinho import Carrinho as CarrinhoFlow
                await CarrinhoFlow.CriarCarrinho(inter, produtoID, campoID)
    
            elif cid.startswith("LojaConfirmarCompra_"):
                _, produtoID, campoID = cid.split("_", 2)
                campo = ObterCampo(produtoID, campoID)
                estoque = campo.get("estoque", []) if campo and isinstance(campo.get("estoque", []), list) else []
                if not campo or len(estoque) == 0:
                    return await inter.response.send_message(
                        f"{negativo} Sem estoque disponivel no momento.", ephemeral=True  # noqa: F403
                    )
                from Commands.Admin.Plugins.Carrinho import Carrinho as CarrinhoFlow
                await CarrinhoFlow.CriarCarrinho(inter, produtoID, campoID)
    
            elif cid.startswith("LojaInstrucoes_"):
                produtoID = cid.replace("LojaInstrucoes_", "")
                cfg = _get_vendas_config()
                instr = (cfg.get("instrucoes") or "").strip()
                if not instr:
                    instr = f"{negativo} `Nenhuma instrução definida.`"  # noqa: F403
                await inter.response.send_message(
                    components=_info_components(inter, f"**Instruções**\n{instr}"),
                    ephemeral=True,
                )
    
            elif cid == "LojaFechar":
                await inter.response.edit_message(content="", embed=None, components=_success_components(inter, "Painel fechado."))
    
            elif cid.startswith("LojaAlertar_"):
                _, produtoID, campoID = cid.split("_", 2)
                db = ObterDatabase()
                produto = db.get(produtoID, {})
                if not isinstance(produto, dict):
                    return await inter.response.send_message(f"{negativo} Produto não encontrado.", ephemeral=True)  # noqa: F403
                campo = produto.get("campos", {}).get(campoID, {})
                if not isinstance(campo, dict):
                    return await inter.response.send_message(f"{negativo} Item não encontrado.", ephemeral=True)  # noqa: F403
    
                campo.setdefault("estoqueinfo", {"last": None, "alertas": []})
                alertas = campo["estoqueinfo"].get("alertas", [])
                if not isinstance(alertas, list):
                    alertas = []
                alert_set = set()
                for x in alertas:
                    try:
                        alert_set.add(int(x))
                    except Exception:
                        pass
                if inter.user.id not in alert_set:
                    alertas.append(str(inter.user.id))
                campo["estoqueinfo"]["alertas"] = alertas
                produto["campos"][campoID] = campo
                db[produtoID] = produto
                _save_json(_DB_PRODUTOS, db)
                await inter.response.send_message(
                    components=_success_components(inter, "Tudo certo! Você será notificado quando este item tiver reposição."),
                    ephemeral=True,
                )
    
        # -------------------------------------------------------------------------
        # Dropdowns / Selects
        # -------------------------------------------------------------------------
    
    @commands.Cog.listener("on_dropdown")
    async def VendasDropdownListener(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id
        with audit_context(inter=inter, source="panel.vendas", extra={"custom_id": cid}):
    
            if _is_vendas_custom_id(cid):
                ok, reason = verificar_acesso_sistema(inter.user.id, "vendas")
                if not ok:
                    await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)
                    return
            scope = _vendas_scope_for_custom_id(cid)
            if scope:
                ok, reason = avaliar_permissao(inter.user.id, scope)
                if not ok:
                    await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)
                    return
            if cid == "SelecionarProdutoDropdownVendas":
                value = inter.values[0]
                if value == "__none__":
                    return await inter.response.send_message(f"{negativo} Nenhum produto para selecionar.", ephemeral=True)  # noqa: F403
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Carregando produto..."))
                await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarProduto(inter, value))
    
            elif cid == "SelecionarCampoDropdownVendas":
                value = inter.values[0]
                if value == "__none__":
                    return await inter.response.send_message(f"{negativo} Nenhum campo para selecionar.", ephemeral=True)  # noqa: F403
                produtoID, campoID = value.split(":", 1)
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Carregando campo..."))
                await inter.edit_original_message(content="", embed=None, components=ObterPainelGerenciarCampo(inter, produtoID, campoID))
    
            elif cid == "SelecionarCupomDropdownVendas":
                value = inter.values[0]
                if value == "__none__":
                    return await inter.response.send_message(f"{negativo} Nenhum cupom para selecionar.", ephemeral=True)  # noqa: F403
                produtoID, cupomID = value.split(":", 1)
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Carregando cupom..."))
                await inter.edit_original_message(content="", embed=None, components=ObterPainelCupom(inter, produtoID, cupomID))
    
            elif cid.startswith("EnviarProduto_"):
                produtoID = cid.replace("EnviarProduto_", "")
                channel_id = int(inter.values[0])
                channel = inter.guild.get_channel(channel_id)
                if not channel:
                    return await inter.response.send_message(f"{negativo} Canal inválido.", ephemeral=True)  # noqa: F403
    
                components = ObterPainelLojaProduto(inter, produtoID)
                msg = await channel.send(content="", components=components)
    
                db = ObterDatabase()
                if produtoID in db:
                    ids = {str(msg.channel.id): str(msg.id)}
                    db[produtoID].setdefault("ids", [])
                    db[produtoID]["ids"].append(ids)
                    _save_json(_DB_PRODUTOS, db)
    
                await inter.response.edit_message(
                    content="",
                    embed=None,
                    components=_success_components(inter, f"Mensagem enviada com sucesso: {msg.jump_url}"),
                )
    
            elif cid.startswith("GerenciarCargos_"):
                # RoleSelect values are role ids as strings
                _, tipo, produtoID, campoID = cid.split("_", 3)
    
                if tipo == "Adicionar":
                    cargosAdd = [int(role_id) for role_id in inter.values] if inter.values else []
                    Campo.Cargos.atualizarDB(produtoID, campoID, cargosAdd=cargosAdd)
                elif tipo == "Remover":
                    cargosRem = [int(role_id) for role_id in inter.values] if inter.values else []
                    Campo.Cargos.atualizarDB(produtoID, campoID, cargosRem=cargosRem)
    
                await inter.response.edit_message(content="", embed=None, components=ObterPainelGerenciarCampo(inter, produtoID, campoID))
                await SincronizarMensagens(inter, produtoID)
    
            elif cid.startswith("LojaSelecionarCampo_"):
                produtoID = cid.replace("LojaSelecionarCampo_", "")
                value = inter.values[0]
                if value == "__none__":
                    return await inter.response.send_message(f"{negativo} Nenhum item disponível.", ephemeral=True)  # noqa: F403
    
                produtoID2, campoID = value.split(":", 1)
                components = _build_loja_item_panel(inter, produtoID2, campoID)
                await inter.response.send_message(components=components, ephemeral=True)
    
def setup(bot: commands.Bot):
    bot.add_cog(VendasCommand(bot))
