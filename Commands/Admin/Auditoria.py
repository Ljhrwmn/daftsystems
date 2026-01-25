import io
import json
from typing import Any, Dict, List, Optional

import disnake
from disnake.ext import commands

from Functions.Auditoria import clear_audit_logs, list_audit_logs, load_audit_config, save_audit_config
from Functions.CarregarEmojis import *  # noqa: F403
from Functions.VerificarPerms import VerificarDM, avaliar_permissao


_CATEGORY_LABELS = {
    "produtos": "Produtos",
    "pagamentos": "Pagamentos",
    "giveaways": "Giveaways",
    "tickets": "Tickets",
    "sistema": "Sistema",
}


def _channel_label(channel_id: Optional[int]) -> str:
    if channel_id:
        return f"<#{channel_id}>"
    return f"{negativo} `Nao definido`"  # noqa: F403


def _bool_label(value: bool, *, on: str, off: str) -> str:
    return f"{positivo} {on}" if value else f"{negativo} {off}"  # noqa: F403


def _format_category_status(categories: Dict[str, Any]) -> str:
    lines = []
    for key, label in _CATEGORY_LABELS.items():
        enabled = bool(categories.get(key, True)) if isinstance(categories, dict) else True
        lines.append(f"- {label}: {_bool_label(enabled, on='Ativo', off='Off')}")
    return "\n".join(lines) if lines else "`-`"


def _resolve_default_channel(cfg: Dict[str, Any]) -> Optional[int]:
    channel_id = cfg.get("channel_id")
    try:
        if channel_id:
            return int(channel_id)
    except Exception:
        pass
    try:
        import json

        with open("Database/Server/canais.json", "r", encoding="utf-8") as handle:
            canais = json.load(handle)
        if isinstance(canais, dict):
            value = canais.get("registroauditoria")
            return int(value) if value else None
    except Exception:
        return None
    return None


def _count_by_category(logs: List[Dict[str, Any]]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for entry in logs:
        category = str(entry.get("category") or "sistema")
        counts[category] = counts.get(category, 0) + 1
    return counts


def _build_status_embed(cfg: Dict[str, Any], logs: List[Dict[str, Any]]) -> disnake.Embed:
    channel_id = _resolve_default_channel(cfg)
    title = "Auditoria"
    embed = disnake.Embed(title=title, color=disnake.Colour(0xF0B429))

    enabled = bool(cfg.get("enabled", True))
    log_channel = bool(cfg.get("log_to_channel", True))
    log_file = bool(cfg.get("log_to_file", True))
    max_entries = int(cfg.get("max_entries") or 0)
    retention_days = int(cfg.get("retention_days") or 0)

    embed.add_field(name="Status", value=_bool_label(enabled, on="Ativo", off="Desativado"), inline=True)
    embed.add_field(name="Canal", value=_channel_label(channel_id), inline=True)
    embed.add_field(
        name="Destino",
        value=f"{_bool_label(log_channel, on='Canal', off='Canal off')} / {_bool_label(log_file, on='Arquivo', off='Arquivo off')}",
        inline=False,
    )

    totals = len(logs)
    embed.add_field(name="Eventos", value=f"`{totals}`", inline=True)
    embed.add_field(
        name="Retencao",
        value=f"`{retention_days}d` / max `{max_entries}`",
        inline=True,
    )

    categories = cfg.get("categories", {})
    embed.add_field(name="Categorias ativas", value=_format_category_status(categories), inline=False)

    counts = _count_by_category(logs)
    if counts:
        lines = []
        for key, count in sorted(counts.items(), key=lambda kv: kv[0]):
            label = _CATEGORY_LABELS.get(key, key)
            lines.append(f"- {label}: `{count}`")
        embed.add_field(name="Totais por categoria", value="\n".join(lines), inline=False)

    if logs:
        last = logs[-1]
        label = last.get("label") or last.get("action") or "Evento"
        ts = int(last.get("timestamp") or 0)
        embed.add_field(name="Ultimo evento", value=f"`{label}` • <t:{ts}:R>", inline=False)

    embed.set_footer(text="Use /auditoria categorias para customizar.")
    return embed


def _format_log_line(entry: Dict[str, Any]) -> str:
    ts = int(entry.get("timestamp") or 0)
    category = str(entry.get("category") or "sistema")
    label = entry.get("label") or entry.get("action") or "Evento"
    user_id = entry.get("user_id")
    user_text = f"<@{user_id}>" if user_id else "Sistema"
    return f"- <t:{ts}:R> [{category}] {label} por {user_text}"


class AuditoriaCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def _send_status(self, inter: disnake.ApplicationCommandInteraction) -> None:
        cfg = load_audit_config()
        logs = list_audit_logs()
        embed = _build_status_embed(cfg, logs)
        await inter.response.send_message(embed=embed, ephemeral=True)

    @commands.slash_command(name="auditoria")
    async def auditoria(self, inter: disnake.ApplicationCommandInteraction):
        if not VerificarDM(inter):
            return await inter.response.send_message(f"{negativo} Use este comando apenas em servidores.", ephemeral=True)  # noqa: F403
        ok, reason = avaliar_permissao(inter.user.id, "auditoria.view")
        if not ok:
            return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403

        await self._send_status(inter)

    @auditoria.sub_command(description="Resumo do sistema de auditoria")
    async def status(self, inter: disnake.ApplicationCommandInteraction):
        if not VerificarDM(inter):
            return await inter.response.send_message(f"{negativo} Use este comando apenas em servidores.", ephemeral=True)  # noqa: F403
        ok, reason = avaliar_permissao(inter.user.id, "auditoria.view")
        if not ok:
            return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403
        await self._send_status(inter)

    @auditoria.sub_command(description="Ativar auditoria")
    async def ativar(self, inter: disnake.ApplicationCommandInteraction):
        if not VerificarDM(inter):
            return await inter.response.send_message(f"{negativo} Use este comando apenas em servidores.", ephemeral=True)  # noqa: F403
        ok, reason = avaliar_permissao(inter.user.id, "auditoria.manage")
        if not ok:
            return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403
        cfg = load_audit_config()
        cfg["enabled"] = True
        save_audit_config(cfg)
        await inter.response.send_message(f"{positivo} Auditoria ativada.", ephemeral=True)  # noqa: F403

    @auditoria.sub_command(description="Desativar auditoria")
    async def desativar(self, inter: disnake.ApplicationCommandInteraction):
        if not VerificarDM(inter):
            return await inter.response.send_message(f"{negativo} Use este comando apenas em servidores.", ephemeral=True)  # noqa: F403
        ok, reason = avaliar_permissao(inter.user.id, "auditoria.manage")
        if not ok:
            return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403
        cfg = load_audit_config()
        cfg["enabled"] = False
        save_audit_config(cfg)
        await inter.response.send_message(f"{positivo} Auditoria desativada.", ephemeral=True)  # noqa: F403

    @auditoria.sub_command(description="Definir canal de auditoria")
    async def canal(
        self,
        inter: disnake.ApplicationCommandInteraction,
        canal: Optional[disnake.TextChannel] = commands.Param(default=None, description="Canal para logs de auditoria"),
        remover: bool = commands.Param(default=False, description="Remover canal configurado"),
    ):
        if not VerificarDM(inter):
            return await inter.response.send_message(f"{negativo} Use este comando apenas em servidores.", ephemeral=True)  # noqa: F403
        ok, reason = avaliar_permissao(inter.user.id, "auditoria.manage")
        if not ok:
            return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403
        cfg = load_audit_config()
        if remover:
            cfg["channel_id"] = None
            save_audit_config(cfg)
            return await inter.response.send_message(f"{positivo} Canal removido.", ephemeral=True)  # noqa: F403
        if canal is None:
            return await inter.response.send_message(f"{negativo} Informe um canal valido.", ephemeral=True)  # noqa: F403
        cfg["channel_id"] = canal.id
        save_audit_config(cfg)
        await inter.response.send_message(f"{positivo} Canal configurado: {canal.mention}", ephemeral=True)  # noqa: F403

    @auditoria.sub_command(description="Ativar/desativar categorias de auditoria")
    async def categorias(
        self,
        inter: disnake.ApplicationCommandInteraction,
        categoria: str = commands.Param(
            choices=[
                disnake.OptionChoice(name="Todas", value="todas"),
                disnake.OptionChoice(name="Produtos", value="produtos"),
                disnake.OptionChoice(name="Pagamentos", value="pagamentos"),
                disnake.OptionChoice(name="Giveaways", value="giveaways"),
                disnake.OptionChoice(name="Tickets", value="tickets"),
                disnake.OptionChoice(name="Sistema", value="sistema"),
            ]
        ),
        estado: str = commands.Param(
            choices=[
                disnake.OptionChoice(name="Ativar", value="on"),
                disnake.OptionChoice(name="Desativar", value="off"),
            ]
        ),
    ):
        if not VerificarDM(inter):
            return await inter.response.send_message(f"{negativo} Use este comando apenas em servidores.", ephemeral=True)  # noqa: F403
        ok, reason = avaliar_permissao(inter.user.id, "auditoria.manage")
        if not ok:
            return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403
        cfg = load_audit_config()
        categories = cfg.get("categories", {})
        if not isinstance(categories, dict):
            categories = {}
        enabled = estado == "on"
        if categoria == "todas":
            for key in _CATEGORY_LABELS.keys():
                categories[key] = enabled
        else:
            categories[categoria] = enabled
        cfg["categories"] = categories
        save_audit_config(cfg)
        await inter.response.send_message(f"{positivo} Categoria(s) atualizada(s).", ephemeral=True)  # noqa: F403

    @auditoria.sub_command(description="Configurar retencao e limite de eventos")
    async def retencao(
        self,
        inter: disnake.ApplicationCommandInteraction,
        dias: Optional[int] = commands.Param(default=None, description="Dias de retencao (0 para desativar)"),
        max_eventos: Optional[int] = commands.Param(default=None, description="Maximo de eventos no arquivo"),
    ):
        if not VerificarDM(inter):
            return await inter.response.send_message(f"{negativo} Use este comando apenas em servidores.", ephemeral=True)  # noqa: F403
        ok, reason = avaliar_permissao(inter.user.id, "auditoria.manage")
        if not ok:
            return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403
        cfg = load_audit_config()
        if dias is not None:
            cfg["retention_days"] = max(0, int(dias))
        if max_eventos is not None:
            cfg["max_entries"] = max(0, int(max_eventos))
        save_audit_config(cfg)
        await inter.response.send_message(f"{positivo} Retencao atualizada.", ephemeral=True)  # noqa: F403

    @auditoria.sub_command(description="Configurar destino dos logs")
    async def modo(
        self,
        inter: disnake.ApplicationCommandInteraction,
        canal: Optional[bool] = commands.Param(default=None, description="Enviar logs no canal"),
        arquivo: Optional[bool] = commands.Param(default=None, description="Salvar logs em arquivo"),
    ):
        if not VerificarDM(inter):
            return await inter.response.send_message(f"{negativo} Use este comando apenas em servidores.", ephemeral=True)  # noqa: F403
        ok, reason = avaliar_permissao(inter.user.id, "auditoria.manage")
        if not ok:
            return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403
        cfg = load_audit_config()
        if canal is not None:
            cfg["log_to_channel"] = bool(canal)
        if arquivo is not None:
            cfg["log_to_file"] = bool(arquivo)
        save_audit_config(cfg)
        await inter.response.send_message(f"{positivo} Modos atualizados.", ephemeral=True)  # noqa: F403

    @auditoria.sub_command(description="Ver ultimos eventos de auditoria")
    async def ultimos(
        self,
        inter: disnake.ApplicationCommandInteraction,
        limite: int = commands.Param(default=10, description="Quantidade de eventos"),
        usuario: Optional[disnake.User] = commands.Param(default=None, description="Filtrar por usuario"),
        acao: Optional[str] = commands.Param(default=None, description="Filtrar por acao"),
    ):
        if not VerificarDM(inter):
            return await inter.response.send_message(f"{negativo} Use este comando apenas em servidores.", ephemeral=True)  # noqa: F403
        ok, reason = avaliar_permissao(inter.user.id, "auditoria.view")
        if not ok:
            return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403

        limite = max(1, min(25, int(limite)))
        logs = list_audit_logs()
        if usuario:
            logs = [entry for entry in logs if str(entry.get("user_id")) == str(usuario.id)]
        if acao:
            needle = acao.lower().strip()
            logs = [
                entry
                for entry in logs
                if needle in str(entry.get("action", "")).lower()
                or needle in str(entry.get("label", "")).lower()
            ]

        logs = logs[-limite:]
        if not logs:
            return await inter.response.send_message(f"{negativo} Nenhum evento encontrado.", ephemeral=True)  # noqa: F403

        lines = [_format_log_line(entry) for entry in logs]
        embed = disnake.Embed(
            title="Ultimos eventos",
            description="\n".join(lines),
            color=disnake.Colour(0xF0B429),
        )
        await inter.response.send_message(embed=embed, ephemeral=True)

    @auditoria.sub_command(description="Exportar logs de auditoria")
    async def exportar(self, inter: disnake.ApplicationCommandInteraction):
        if not VerificarDM(inter):
            return await inter.response.send_message(f"{negativo} Use este comando apenas em servidores.", ephemeral=True)  # noqa: F403
        ok, reason = avaliar_permissao(inter.user.id, "auditoria.view")
        if not ok:
            return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403

        logs = list_audit_logs()
        data = io.BytesIO()
        data.write(json.dumps(logs, indent=2, ensure_ascii=True).encode("utf-8"))
        data.seek(0)
        file = disnake.File(fp=data, filename="auditoria_logs.json")
        await inter.response.send_message(content="Arquivo gerado.", file=file, ephemeral=True)

    @auditoria.sub_command(description="Limpar logs de auditoria")
    async def limpar(self, inter: disnake.ApplicationCommandInteraction):
        if not VerificarDM(inter):
            return await inter.response.send_message(f"{negativo} Use este comando apenas em servidores.", ephemeral=True)  # noqa: F403
        ok, reason = avaliar_permissao(inter.user.id, "auditoria.manage")
        if not ok:
            return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403
        clear_audit_logs()
        await inter.response.send_message(f"{positivo} Logs limpos.", ephemeral=True)  # noqa: F403


def setup(bot: commands.Bot):
    bot.add_cog(AuditoriaCommand(bot))
