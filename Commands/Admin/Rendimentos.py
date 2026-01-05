import json
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import disnake
from disnake import ui
from disnake.ext import commands

from Functions.CarregarEmojis import *  # noqa: F403
from Functions.VerificarPerms import *  # noqa: F403

_DB_PATH = "Database/Vendas/historicos.json"
_TOPUPS_PATH = "Database/Saldo/topups.json"


def ObterDatabase() -> Dict[str, Any]:
    with open(_DB_PATH) as f:
        db = json.load(f)
        return db if isinstance(db, dict) else {}


def _load_topups() -> Dict[str, Any]:
    try:
        with open(_TOPUPS_PATH) as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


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


def _loading_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{carregarAnimado} **{text}**", inter_or_guild),  # noqa: F403
        )
    ]


async def _v2_edit_response(inter: Any, components: List[ui.UIComponent]) -> None:
    await inter.response.edit_message(embeds=[], components=components)


async def _v2_edit_original(inter: Any, components: List[ui.UIComponent]) -> None:
    await inter.edit_original_message(embeds=[], components=components)


def _format_currency(value: float) -> str:
    return f"R${value:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _period_title(periodo: str) -> str:
    titles = {
        "hoje": "Hoje",
        "ultimos_7_dias": "Ultimos 7 dias",
        "ultimo_mes": "Ultimo mes",
        "total": "Total",
    }
    return titles.get(periodo, "Total")


def _bar(value: float, max_value: float, width: int = 18) -> str:
    if max_value <= 0:
        return "-" * width
    filled = int(round((value / max_value) * width))
    filled = max(0, min(width, filled))
    return "#" * filled + "-" * (width - filled)


def _parse_timestamp(timestamp_str: Optional[str]) -> Optional[datetime]:
    if not timestamp_str:
        return None
    try:
        return datetime.strptime(timestamp_str, "%d/%m/%Y %H:%M")
    except Exception:
        return None


def _parse_iso_timestamp(timestamp_str: Optional[str]) -> Optional[datetime]:
    if not timestamp_str:
        return None
    try:
        return datetime.fromisoformat(timestamp_str)
    except Exception:
        return None


def _sale_value(dados_venda: Dict[str, Any]) -> Optional[float]:
    try:
        quantidade = float(dados_venda["info"].get("quantidade", 0))
        valor = float(dados_venda["info"].get("valorFinal", 0.0))
        return quantidade * valor
    except Exception:
        return None


def calcular_rendimentos(periodo: str = "total") -> Dict[str, Any]:
    vendasdb = ObterDatabase()

    total_vendas = 0
    total_ganho = 0.0
    total_produtos_entregues = 0
    saldo_recarregado = 0.0
    saldo_usado = 0.0

    hoje = datetime.now()
    if periodo == "hoje":
        data_inicial = hoje.replace(hour=0, minute=0, second=0, microsecond=0)
    elif periodo == "ultimos_7_dias":
        data_inicial = hoje - timedelta(days=7)
    elif periodo == "ultimo_mes":
        primeiro_dia_mes_atual = hoje.replace(day=1)
        ultimo_dia_mes_anterior = primeiro_dia_mes_atual - timedelta(days=1)
        data_inicial = ultimo_dia_mes_anterior.replace(day=1)
    else:
        data_inicial = None

    for venda_id, dados_venda in vendasdb.items():
        if not isinstance(dados_venda, dict):
            print(f"Formato invalido para a venda ID {venda_id}.")
            continue

        try:
            timestamp_str = dados_venda["info"].get("timestamp")
            horario_venda = datetime.strptime(timestamp_str, "%d/%m/%Y %H:%M")

            if data_inicial and horario_venda < data_inicial:
                continue

            quantidade = dados_venda["info"].get("quantidade", 0)
            valor = dados_venda["info"].get("valorFinal", 0.0)
            pagamento = dados_venda["info"].get("pagamento", {})

            total_vendas += 1
            total_ganho += float(quantidade) * float(valor)
            total_produtos_entregues += quantidade
            if isinstance(pagamento, dict):
                if pagamento.get("metodo") == "Saldo":
                    saldo_usado += float(quantidade) * float(valor)
                else:
                    try:
                        saldo_usado += float(pagamento.get("saldo_usado", 0.0))
                    except Exception:
                        pass
        except (KeyError, ValueError) as e:
            print(f"Erro ao processar a venda {venda_id}: {e}")
            continue

    topups = _load_topups()
    for entry in topups.values():
        if not isinstance(entry, dict):
            continue
        if entry.get("status") != "paid":
            continue
        ts = _parse_iso_timestamp(entry.get("paid_at") or entry.get("created_at"))
        if not ts:
            continue
        if data_inicial and ts < data_inicial:
            continue
        try:
            saldo_recarregado += float(entry.get("amount", 0.0))
        except Exception:
            continue

    return {
        "total_vendas": total_vendas,
        "total_ganho": total_ganho,
        "total_produtos_entregues": total_produtos_entregues,
        "saldo_recarregado": saldo_recarregado,
        "saldo_usado": saldo_usado,
    }


def _series_for_period(periodo: str, vendasdb: Dict[str, Any]) -> Tuple[List[str], List[float]]:
    now = datetime.now()
    labels: List[str] = []
    values: List[float] = []

    def add_value(index: int, amount: float) -> None:
        if 0 <= index < len(values):
            values[index] += amount

    if periodo == "hoje":
        labels = [f"{h:02d}-{(h+2):02d}" for h in range(0, 24, 3)]
        values = [0.0 for _ in labels]
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        for data in vendasdb.values():
            if not isinstance(data, dict):
                continue
            ts = _parse_timestamp(data.get("info", {}).get("timestamp"))
            if not ts or ts < start:
                continue
            amount = _sale_value(data)
            if amount is None:
                continue
            index = min(7, ts.hour // 3)
            add_value(index, amount)
        return labels, values

    if periodo == "ultimos_7_dias":
        days = [now.date() - timedelta(days=6 - i) for i in range(7)]
        labels = [d.strftime("%d/%m") for d in days]
        values = [0.0 for _ in days]
        index_map = {day: idx for idx, day in enumerate(days)}
        for data in vendasdb.values():
            if not isinstance(data, dict):
                continue
            ts = _parse_timestamp(data.get("info", {}).get("timestamp"))
            if not ts:
                continue
            day = ts.date()
            if day in index_map:
                amount = _sale_value(data)
                if amount is None:
                    continue
                add_value(index_map[day], amount)
        return labels, values

    if periodo == "ultimo_mes":
        start_date = (now.date() - timedelta(days=29))
        labels = ["S1", "S2", "S3", "S4", "S5"]
        values = [0.0 for _ in labels]
        for data in vendasdb.values():
            if not isinstance(data, dict):
                continue
            ts = _parse_timestamp(data.get("info", {}).get("timestamp"))
            if not ts or ts.date() < start_date:
                continue
            amount = _sale_value(data)
            if amount is None:
                continue
            delta = (ts.date() - start_date).days
            index = min(4, delta // 7)
            add_value(index, amount)
        return labels, values

    start_month = (now.replace(day=1) - timedelta(days=365)).replace(day=1)
    labels = []
    values = []
    months: List[Tuple[int, int]] = []
    current = start_month
    for _ in range(12):
        months.append((current.year, current.month))
        labels.append(current.strftime("%m/%y"))
        values.append(0.0)
        if current.month == 12:
            current = current.replace(year=current.year + 1, month=1)
        else:
            current = current.replace(month=current.month + 1)
    index_map = {key: idx for idx, key in enumerate(months)}
    for data in vendasdb.values():
        if not isinstance(data, dict):
            continue
        ts = _parse_timestamp(data.get("info", {}).get("timestamp"))
        if not ts:
            continue
        key = (ts.year, ts.month)
        if key in index_map:
            amount = _sale_value(data)
            if amount is None:
                continue
            add_value(index_map[key], amount)
    return labels, values


def _chart_url(title: str, labels: List[str], values: List[float]) -> str:
    config = {
        "type": "line",
        "data": {
            "labels": labels,
            "datasets": [
                {
                    "label": "Receita",
                    "data": [round(value, 2) for value in values],
                    "borderColor": "#22d3ee",
                    "backgroundColor": "rgba(34,211,238,0.15)",
                    "pointBackgroundColor": "#22d3ee",
                    "fill": True,
                    "tension": 0.35,
                }
            ],
        },
        "options": {
            "plugins": {
                "legend": {"display": False},
                "title": {"display": True, "text": title},
            },
            "scales": {
                "y": {"beginAtZero": True},
            },
        },
    }
    payload = quote(json.dumps(config, separators=(",", ":"), ensure_ascii=True))
    return f"https://quickchart.io/chart?c={payload}&w=900&h=260&bkg=transparent"


def _render_rendimentos_panel(
    inter: disnake.MessageInteraction,
    periodo: str,
    resultados: Dict[str, Any],
) -> List[ui.UIComponent]:
    total_vendas = resultados.get("total_vendas", 0)
    total_ganho = float(resultados.get("total_ganho", 0.0))
    total_produtos = resultados.get("total_produtos_entregues", 0)
    saldo_recarregado = float(resultados.get("saldo_recarregado", 0.0))
    saldo_usado = float(resultados.get("saldo_usado", 0.0))

    header = "**Rendimentos**\n-# Painel financeiro com visao geral."
    summary = (
        f"{caixa} **Vendas:** `{total_vendas}`\n"  # noqa: F403
        f"{dollar} **Receita:** `{_format_currency(total_ganho)}`\n"  # noqa: F403
        f"{carteira} **Saldo recarregado:** `{_format_currency(saldo_recarregado)}`\n"  # noqa: F403
        f"{carteira} **Pagos com saldo:** `{_format_currency(saldo_usado)}`\n"  # noqa: F403
        f"{produtoEntregue} **Itens entregues:** `{total_produtos}`"  # noqa: F403
    )

    max_value = max(
        float(total_vendas),
        float(total_ganho),
        float(total_produtos),
        float(saldo_recarregado),
        float(saldo_usado),
        1.0,
    )
    chart_lines = [
        f"Vendas       | {_bar(float(total_vendas), max_value)} {total_vendas}",
        f"Receita      | {_bar(float(total_ganho), max_value)} {_format_currency(total_ganho)}",
        f"Saldo +      | {_bar(float(saldo_recarregado), max_value)} {_format_currency(saldo_recarregado)}",
        f"Saldo usado  | {_bar(float(saldo_usado), max_value)} {_format_currency(saldo_usado)}",
        f"Itens        | {_bar(float(total_produtos), max_value)} {total_produtos}",
    ]
    chart_text = "```\n" + "\n".join(chart_lines) + "\n```"

    labels, values = _series_for_period(periodo, ObterDatabase())
    timeline_lines = []
    if labels and values:
        max_series = max(values) if max(values) > 0 else 1.0
        for label, value in zip(labels, values):
            timeline_lines.append(f"{label:>6} | {_bar(value, max_series, 12)} {_format_currency(value)}")
    timeline_text = "```\n" + "\n".join(timeline_lines) + "\n```" if timeline_lines else "```\nSem dados para o periodo.\n```"

    period_label = _period_title(periodo)
    updated_at = datetime.now().strftime("%d/%m %H:%M")
    footer = f"-# Periodo: {period_label} | Atualizado: {updated_at}"

    buttons = ui.ActionRow(
        ui.Button(
            label="Hoje",
            custom_id="VisualizarRendimentoHoje",
            style=disnake.ButtonStyle.success if periodo == "hoje" else disnake.ButtonStyle.secondary,
        ),
        ui.Button(
            label="Ultimos 7 dias",
            custom_id="VisualizarRendimentoUltimos7Dias",
            style=disnake.ButtonStyle.success if periodo == "ultimos_7_dias" else disnake.ButtonStyle.secondary,
        ),
        ui.Button(
            label="Ultimo mes",
            custom_id="VisualizarRendimentoUltimoMes",
            style=disnake.ButtonStyle.success if periodo == "ultimo_mes" else disnake.ButtonStyle.secondary,
        ),
        ui.Button(
            label="Total",
            custom_id="VisualizarRendimentoTotal",
            style=disnake.ButtonStyle.success if periodo == "total" else disnake.ButtonStyle.secondary,
        ),
    )
    back_row = ui.ActionRow(
        ui.Button(
            label="Voltar",
            emoji=voltar,  # noqa: F403
            custom_id="PainelInicial",
            style=disnake.ButtonStyle.secondary,
        ),
    )

    chart_title = f"Receita - {period_label}"
    chart_url = _chart_url(chart_title, labels, values) if labels else None
    gallery = [ui.MediaGallery(disnake.MediaGalleryItem(chart_url))] if chart_url else []

    components = [
        *gallery,
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(summary),
            ui.Separator(),
            ui.TextDisplay("**Indicadores**\n" + chart_text),
            ui.Separator(),
            ui.TextDisplay("**Linha do tempo**\n" + timeline_text),
            ui.Separator(),
            ui.TextDisplay(footer),
            ui.Separator(),
            buttons,
            back_row,
        ),
    ]

    return components


class RendimentosCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.slash_command()
    async def rendimentos(self, inter: disnake.MessageCommandInteraction):
        """
        Use to see all sells
        """

        if not VerificarDM(inter):
            return await inter.response.send_message(
                f"{negativo} Use este comando apenas em servidores", ephemeral=True  # noqa: F403
            )

        if verificar_permissao(inter.user.id, "rendimentos.panel"):
            resultados = calcular_rendimentos(periodo="total")
            components = _render_rendimentos_panel(inter, "total", resultados)
            await inter.response.send_message(components=components, ephemeral=True)
        else:
            await inter.response.send_message(
                f"{negativo} Faltam permissoes para executar essa acao.",  # noqa: F403
                ephemeral=True,
            )
            return

    @commands.Cog.listener("on_button_click")
    async def RendimentosListener(self, inter: disnake.MessageInteraction):
        if inter.component.custom_id == "GerenciarPainelRendimento" or inter.component.custom_id.startswith("VisualizarRendimento"):
            if not verificar_permissao(inter.user.id, "rendimentos.panel"):
                return await inter.response.send_message(f"{negativo} Faltam permissoes para executar essa acao.", ephemeral=True)  # noqa: F403
        if inter.component.custom_id == "GerenciarPainelRendimento":
            resultados = calcular_rendimentos(periodo="total")
            components = _render_rendimentos_panel(inter, "total", resultados)
            await _v2_edit_response(inter, _loading_components(inter, "Carregando painel..."))
            await _v2_edit_original(inter, components)

        elif inter.component.custom_id.startswith("VisualizarRendimento"):
            periodo_map = {
                "VisualizarRendimentoHoje": "hoje",
                "VisualizarRendimentoUltimos7Dias": "ultimos_7_dias",
                "VisualizarRendimentoUltimoMes": "ultimo_mes",
                "VisualizarRendimentoTotal": "total",
            }
            periodo = periodo_map.get(inter.component.custom_id, "total")
            resultados = calcular_rendimentos(periodo=periodo)
            components = _render_rendimentos_panel(inter, periodo, resultados)
            await _v2_edit_response(inter, components)


def setup(bot: commands.Bot):
    bot.add_cog(RendimentosCommand(bot))
