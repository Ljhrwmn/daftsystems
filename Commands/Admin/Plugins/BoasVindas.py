import json
from datetime import datetime
from typing import Any, Dict, List, Optional

import disnake
from disnake import ui
from disnake.ext import commands

from Functions.CarregarEmojis import *  # noqa: F403
from Functions.VerificarPerms import avaliar_permissao
from Functions.Auditoria import audit_write_json, audit_context

_DB_BOASVINDAS = "Database/Server/boasvindas.json"
_DB_CANAIS = "Database/Server/canais.json"
_DB_CARGOS = "Database/Server/cargos.json"


def _load_json(path: str, default: Any) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save_json(path: str, payload: Any) -> None:
    def _writer(dest: str, data: Any) -> None:
        with open(dest, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)

    audit_write_json(path, payload, writer=_writer)


def _load_boasvindas() -> Dict[str, Any]:
    default = {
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
    data = _load_json(_DB_BOASVINDAS, default)
    return data if isinstance(data, dict) else default


def _load_canais() -> Dict[str, Any]:
    data = _load_json(_DB_CANAIS, {})
    return data if isinstance(data, dict) else {}


def _load_cargos() -> Dict[str, Any]:
    data = _load_json(_DB_CARGOS, {})
    return data if isinstance(data, dict) else {}


def _thumb_url(inter_or_guild: Any) -> str:
    if isinstance(inter_or_guild, disnake.Guild):
        guild = inter_or_guild
        if guild.icon:
            return guild.icon.url
        return ""
    guild = getattr(inter_or_guild, "guild", None)
    if guild and getattr(guild, "icon", None):
        return guild.icon.url
    bot_ref = getattr(inter_or_guild, "bot", None) or getattr(inter_or_guild, "client", None)
    if bot_ref and getattr(bot_ref, "user", None):
        return bot_ref.user.display_avatar.url
    user = getattr(inter_or_guild, "user", None)
    if user and getattr(user, "display_avatar", None):
        return user.display_avatar.url
    return "https://cdn.discordapp.com/embed/avatars/0.png"


def _section_with_thumb(text: str, inter_or_guild: Any) -> ui.UIComponent:
    url = _thumb_url(inter_or_guild)
    if url:
        return ui.Section(ui.TextDisplay(text), accessory=ui.Thumbnail(url))
    return ui.TextDisplay(text)


def _ui_header(inter: Any, title: str, subtitle: str = "") -> ui.UIComponent:
    if subtitle:
        return _section_with_thumb(f"**{title}**\n-# {subtitle}", inter)
    return _section_with_thumb(f"**{title}**", inter)


def _loading_components(inter: Any, text: str) -> List[ui.UIComponent]:
    return [ui.Container(_ui_header(inter, f"{carregarAnimado} {text}"))]  # noqa: F403


async def _v2_edit_response(inter: disnake.MessageInteraction, components: List[ui.UIComponent]) -> None:
    await inter.response.edit_message(embeds=[], components=components)


async def _v2_edit_original(inter: disnake.MessageInteraction, components: List[ui.UIComponent]) -> None:
    await inter.edit_original_message(embeds=[], components=components)


def _status_text(enabled: bool) -> str:
    return f"{ligado} `Ativado`" if enabled else f"{desligado} `Desativado`"  # noqa: F403


def _format_channel(inter: disnake.MessageInteraction, channel_id: Optional[Any]) -> str:
    try:
        channel_id = int(channel_id) if channel_id else None
    except Exception:
        channel_id = None
    if channel_id and inter.guild:
        channel = inter.guild.get_channel(channel_id)
        if channel:
            return f"{positivo} {channel.mention}"  # noqa: F403
        return f"{negativo} `Canal invalido`"  # noqa: F403
    return f"{negativo} `Nao configurado`"  # noqa: F403


def _format_role(inter: disnake.MessageInteraction, role_id: Optional[Any]) -> str:
    try:
        role_id = int(role_id) if role_id else None
    except Exception:
        role_id = None
    if role_id and inter.guild:
        role = inter.guild.get_role(role_id)
        if role:
            return f"{positivo} {role.mention}"  # noqa: F403
        return f"{negativo} `Cargo invalido`"  # noqa: F403
    return f"{negativo} `Nao configurado`"  # noqa: F403


def _format_seconds(value: Any) -> str:
    if value in (None, ""):
        return f"{negativo} `Nao configurado`"  # noqa: F403
    try:
        value = int(value)
    except Exception:
        return f"{negativo} `Invalido`"  # noqa: F403
    if value <= 0:
        return f"{negativo} `Nao configurado`"  # noqa: F403
    return f"{positivo} `{value} segundos`"  # noqa: F403


def _shorten_text(text: str, limit: int = 380) -> str:
    value = text.replace("`", "'").strip()
    if not value:
        return "Mensagem vazia."
    if len(value) <= limit:
        return value
    return value[: limit - 3] + "..."


def _boasvindas_scope(cid: str) -> Optional[str]:
    if not cid:
        return None
    if cid == "GerenciarPainelBoasVindas":
        return "boasvindas.panel"
    if cid in {"GerenciarMensagemBoasVindas", "AtivarDesativarMensagemBoasVindas", "EditarMensagemBoasVindas", "PreviewMensagemBoasVindas"}:
        return "boasvindas.mensagem"
    if cid in {"GerenciarAutoRoleBoasVindas", "AtivarDesativarAutoRole"}:
        return "boasvindas.autorole"
    return None


class BoasVindas:
    def obterPainelPrincipal(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = _load_boasvindas()
        canais = _load_canais()
        cargos = _load_cargos()

        msg_cfg = db.get("mensagens", {}).get("boas-vindas", {})
        msg_on = bool(msg_cfg.get("mensagem"))
        tempo_apagar = msg_cfg.get("tempoApagar")
        canal_id = canais.get("boasvindas")

        auto_on = bool(db.get("funcoes", {}).get("autoRole", {}).get("membro"))
        cargo_id = cargos.get("membro")

        mensagem_info = (
            f"{mensagem} **Mensagem:** {_status_text(msg_on)}\n"  # noqa: F403
            f"{canalText} **Canal:** {_format_channel(inter, canal_id)}\n"  # noqa: F403
            f"{clock} **Apagar em:** {_format_seconds(tempo_apagar)}"  # noqa: F403
        )
        autorole_info = (
            f"{cargo} **Auto role:** {_status_text(auto_on)}\n"  # noqa: F403
            f"{user} **Cargo:** {_format_role(inter, cargo_id)}"  # noqa: F403
        )
        notes = "-# Configure canais e cargos em Definicoes."

        return [
            ui.Container(
                _ui_header(inter, f"{sino} Boas-vindas", "Gerencie mensagem e auto role."),  # noqa: F403
                ui.Separator(),
                ui.TextDisplay(mensagem_info),
                ui.Separator(),
                ui.TextDisplay(autorole_info),
                ui.Separator(),
                ui.TextDisplay(notes),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(
                        style=disnake.ButtonStyle.primary,
                        label="Mensagem de boas-vindas",
                        custom_id="GerenciarMensagemBoasVindas",
                        emoji=mensagem,  # noqa: F403
                    ),
                    ui.Button(
                        style=disnake.ButtonStyle.primary,
                        label="Auto role",
                        custom_id="GerenciarAutoRoleBoasVindas",
                        emoji=cargo,  # noqa: F403
                    ),
                ),
                ui.ActionRow(
                    ui.Button(
                        label="Voltar",
                        emoji=voltar,  # noqa: F403
                        custom_id="PainelInicial",
                        style=disnake.ButtonStyle.secondary,
                    )
                ),
            )
        ]

    def obterPainelMensagemBoasVindas(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = _load_boasvindas()
        canais = _load_canais()

        msg_cfg = db.get("mensagens", {}).get("boas-vindas", {})
        tempo_apagar = msg_cfg.get("tempoApagar")
        sistema = bool(msg_cfg.get("mensagem"))
        content = msg_cfg.get("estiloMensagem", {}).get("content") or ""

        canal_id = canais.get("boasvindas")
        canal_text = _format_channel(inter, canal_id)
        tempo_text = _format_seconds(tempo_apagar)

        toggle_label = "Desativar mensagem" if sistema else "Habilitar mensagem"
        toggle_style = disnake.ButtonStyle.danger if sistema else disnake.ButtonStyle.success
        toggle_emoji = desligado if sistema else ligado

        details = (
            f"{sino} **Status:** {_status_text(sistema)}\n"  # noqa: F403
            f"{canalText} **Canal:** {canal_text}\n"  # noqa: F403
            f"{clock} **Apagar em:** {tempo_text}"  # noqa: F403
        )

        preview_text = _shorten_text(content)
        preview_block = f"```\n{preview_text}\n```"
        notes = (
            "-# Variaveis: {mencao}, {nome}, {servidor}.\n"
            "-# Configure o canal em Definicoes > Canais."
        )

        return [
            ui.Container(
                _ui_header(inter, f"{mensagem} Mensagem de boas-vindas", "Edite e visualize a mensagem."),  # noqa: F403
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.TextDisplay(f"{mensagem} **Conteudo atual**\n{preview_block}"),  # noqa: F403
                ui.Separator(),
                ui.TextDisplay(notes),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(
                        label=toggle_label,
                        emoji=toggle_emoji,  # noqa: F403
                        style=toggle_style,
                        custom_id="AtivarDesativarMensagemBoasVindas",
                    ),
                    ui.Button(
                        style=disnake.ButtonStyle.primary,
                        label="Editar mensagem",
                        custom_id="EditarMensagemBoasVindas",
                        emoji=editar,  # noqa: F403
                    ),
                    ui.Button(
                        style=disnake.ButtonStyle.secondary,
                        label="Pre-visualizacao",
                        custom_id="PreviewMensagemBoasVindas",
                        emoji=preview,  # noqa: F403
                    ),
                ),
                ui.ActionRow(
                    ui.Button(
                        label="Voltar",
                        emoji=voltar,  # noqa: F403
                        custom_id="GerenciarPainelBoasVindas",
                        style=disnake.ButtonStyle.secondary,
                    )
                ),
            )
        ]

    def obterPainelAutoRole(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = _load_boasvindas()
        cargos = _load_cargos()

        sistema = bool(db.get("funcoes", {}).get("autoRole", {}).get("membro"))
        cargo_id = cargos.get("membro")
        cargo_text = _format_role(inter, cargo_id)

        toggle_label = "Desativar auto role" if sistema else "Habilitar auto role"
        toggle_style = disnake.ButtonStyle.danger if sistema else disnake.ButtonStyle.success
        toggle_emoji = desligado if sistema else ligado

        details = (
            f"{sino} **Status:** {_status_text(sistema)}\n"  # noqa: F403
            f"{cargo} **Cargo:** {cargo_text}"  # noqa: F403
        )
        notes = "-# Configure o cargo em Definicoes > Cargos > Membro."

        return [
            ui.Container(
                _ui_header(inter, f"{cargo} Auto role", "Atribui cargo automaticamente."),  # noqa: F403
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.TextDisplay(notes),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(
                        label=toggle_label,
                        emoji=toggle_emoji,  # noqa: F403
                        style=toggle_style,
                        custom_id="AtivarDesativarAutoRole",
                    ),
                    ui.Button(
                        label="Voltar",
                        emoji=voltar,  # noqa: F403
                        style=disnake.ButtonStyle.secondary,
                        custom_id="GerenciarPainelBoasVindas",
                    ),
                ),
            )
        ]

    class ConfigurarMensagemBoasVindasModal(disnake.ui.Modal):
        def __init__(self):
            db = _load_boasvindas()
            msg_cfg = db.get("mensagens", {}).get("boas-vindas", {})
            tempo = msg_cfg.get("tempoApagar") or ""
            content = msg_cfg.get("estiloMensagem", {}).get("content") or ""

            components = [
                disnake.ui.TextInput(
                    label="Conteudo da mensagem",
                    placeholder="{mencao} - mencione o usuario\n{nome} - nome do usuario\n{servidor} - nome do servidor",
                    custom_id="content",
                    value=content,
                    style=disnake.TextInputStyle.paragraph,
                    required=False,
                ),
                disnake.ui.TextInput(
                    label="Tempo para apagar mensagem (segundos)",
                    placeholder="Deixe em branco para nao apagar",
                    custom_id="tempo",
                    value=str(tempo),
                    style=disnake.TextInputStyle.short,
                    required=False,
                ),
            ]
            super().__init__(title="Editar mensagem de boas-vindas", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.boasvindas", extra={"modal": "EditarMensagem"}):
                content = inter.text_values["content"]
                tempo = inter.text_values["tempo"].strip()

                if tempo:
                    try:
                        tempo = int(tempo)
                        if tempo < 0:
                            raise ValueError("tempo negativo")
                    except ValueError:
                        await inter.response.send_message(
                            content=f"{negativo} O tempo deve ser um numero inteiro positivo.",  # noqa: F403
                            ephemeral=True,
                        )
                        return
                else:
                    tempo = ""

                db = _load_boasvindas()
                db["mensagens"]["boas-vindas"]["estiloMensagem"]["content"] = content
                db["mensagens"]["boas-vindas"]["tempoApagar"] = tempo
                _save_json(_DB_BOASVINDAS, db)

                components = BoasVindas.obterPainelMensagemBoasVindas(inter)
                await _v2_edit_response(inter, components)

                await inter.followup.send(
                    content=f"{positivo} Mensagem configurada com sucesso!",  # noqa: F403
                    delete_after=3,
                    ephemeral=True,
                )

    async def PreviewMensagemBoasVindas(inter: disnake.MessageInteraction):
        db = _load_boasvindas()
        msg_cfg = db.get("mensagens", {}).get("boas-vindas", {})
        content = msg_cfg.get("estiloMensagem", {}).get("content") or ""
        deleteafter = msg_cfg.get("tempoApagar")

        if deleteafter in ("", None):
            deleteafter = None
        else:
            try:
                deleteafter = int(deleteafter)
            except Exception:
                deleteafter = None

        user_obj = getattr(inter, "user", None) or getattr(inter, "author", None)
        guild = inter.guild
        if not user_obj or not guild:
            return await inter.response.send_message(
                content=f"{negativo} Nao foi possivel gerar o preview.",  # noqa: F403
                ephemeral=True,
            )

        content_preview = (
            content.replace("{mencao}", user_obj.mention)
            .replace("{nome}", user_obj.name)
            .replace("{servidor}", guild.name)
        )
        if not content_preview.strip():
            content_preview = "Mensagem vazia."

        button = disnake.ui.Button(
            label="Mensagem do sistema",
            style=disnake.ButtonStyle.secondary,
            disabled=True,
        )

        if deleteafter:
            await inter.response.send_message(
                content=content_preview,
                components=[button],
                ephemeral=True,
                delete_after=deleteafter,
            )
        else:
            await inter.response.send_message(
                content=content_preview,
                components=[button],
                ephemeral=True,
            )


class BoasVindasCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener("on_button_click")
    async def BoasVindasButtunListener(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id
        with audit_context(inter=inter, source="panel.boasvindas", extra={"custom_id": cid}):
            scope = _boasvindas_scope(cid)
            if scope:
                ok, reason = avaliar_permissao(inter.user.id, scope)
                if not ok:
                    return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403
            if cid == "GerenciarPainelBoasVindas":
                await inter.response.edit_message(embeds=[], components=BoasVindas.obterPainelPrincipal(inter))

            elif cid == "GerenciarMensagemBoasVindas":
                await inter.response.edit_message(embeds=[], components=BoasVindas.obterPainelMensagemBoasVindas(inter))

            elif cid == "AtivarDesativarMensagemBoasVindas":
                db = _load_boasvindas()
                atual = bool(db.get("mensagens", {}).get("boas-vindas", {}).get("mensagem"))
                db["mensagens"]["boas-vindas"]["mensagem"] = not atual
                _save_json(_DB_BOASVINDAS, db)

                await inter.response.edit_message(embeds=[], components=BoasVindas.obterPainelMensagemBoasVindas(inter))
                msg = "Mensagem de boas-vindas habilitada." if not atual else "Mensagem de boas-vindas desabilitada."
                await inter.followup.send(f"{positivo} {msg}", ephemeral=True, delete_after=5)  # noqa: F403

            elif cid == "EditarMensagemBoasVindas":
                await inter.response.send_modal(BoasVindas.ConfigurarMensagemBoasVindasModal())

            elif cid == "PreviewMensagemBoasVindas":
                await BoasVindas.PreviewMensagemBoasVindas(inter)

            elif cid == "GerenciarAutoRoleBoasVindas":
                await inter.response.edit_message(embeds=[], components=BoasVindas.obterPainelAutoRole(inter))

            elif cid == "AtivarDesativarAutoRole":
                db = _load_boasvindas()
                atual = bool(db.get("funcoes", {}).get("autoRole", {}).get("membro"))
                db["funcoes"]["autoRole"]["membro"] = not atual
                _save_json(_DB_BOASVINDAS, db)

                await inter.response.edit_message(embeds=[], components=BoasVindas.obterPainelAutoRole(inter))
                msg = "Auto role habilitado." if not atual else "Auto role desabilitado."
                await inter.followup.send(f"{positivo} {msg}", ephemeral=True, delete_after=5)  # noqa: F403


def setup(bot: commands.Bot):
    bot.add_cog(BoasVindasCommand(bot))
