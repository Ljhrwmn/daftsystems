import disnake

from Functions.CarregarEmojis import *  # noqa: F403
from Functions.Tickets.formatting import safe_emoji


TEAM_BUTTONS = {
    "close": {"label": "Fechar ticket", "emoji": apagar, "custom_id": "ticket_close_ticket"},  # noqa: F403
    "assume": {"label": "Assumir", "emoji": positivo, "custom_id": "ticket_claim"},  # noqa: F403
    "notify": {"label": "Notificar usuario", "emoji": sino, "custom_id": "ticket_notify"},  # noqa: F403
    "rename": {"label": "Renomear", "emoji": editar, "custom_id": "ticket_rename"},  # noqa: F403
    "priority": {"label": "Prioridade", "emoji": config2, "custom_id": "ticket_set_priority"},  # noqa: F403
    "resolved": {"label": "Resolvido", "emoji": atualizado, "custom_id": "ticket_resolved"},  # noqa: F403
    "archive": {"label": "Arquivar", "emoji": diretorio, "custom_id": "ticket_archive"},  # noqa: F403
    "add_user": {"label": "Adicionar usuario", "emoji": mais2, "custom_id": "ticket_add_user"},  # noqa: F403
    "remove_user": {"label": "Remover usuario", "emoji": menos2, "custom_id": "ticket_remove_user"},  # noqa: F403
    "transcript": {"label": "Transcript", "emoji": recibo, "custom_id": "ticket_transcript"},  # noqa: F403
    "history": {"label": "Historico", "emoji": clock, "custom_id": "ticket_history"},  # noqa: F403
    "manage_call": {"label": "Gerenciar call", "emoji": canal, "custom_id": "ticket_create_call"},  # noqa: F403
    "transfer": {"label": "Transferir", "emoji": arrow, "custom_id": "ticket_transfer"},  # noqa: F403
    "payment": {"label": "Pagamento", "emoji": carteira, "custom_id": "ticket_payment", "disabled": True},  # noqa: F403
}

MEMBER_BUTTONS = {
    "close": {"label": "Fechar ticket", "emoji": apagar, "custom_id": "ticket_close_ticket_user", "row": 0},  # noqa: F403
    "notify": {"label": "Notificar equipe", "emoji": sino, "custom_id": "ticket_notify_user", "row": 0},  # noqa: F403
    "add_user": {"label": "Adicionar usuario", "emoji": mais2, "custom_id": "ticket_add_user_user", "row": 0},  # noqa: F403
    "remove_user": {"label": "Remover usuario", "emoji": menos2, "custom_id": "ticket_remove_user_user", "row": 0},  # noqa: F403
    "transfer": {"label": "Transferir", "emoji": arrow, "custom_id": "ticket_transfer_user", "row": 0},  # noqa: F403
    "request_call": {"label": "Solicitar call", "emoji": canal, "custom_id": "ticket_request_call_user", "row": 1},  # noqa: F403
    "transcript": {"label": "Transcript", "emoji": recibo, "custom_id": "ticket_transcript_user", "row": 1},  # noqa: F403
    "review": {"label": "Avaliar", "emoji": brilhinho, "custom_id": "ticket_review", "row": 1, "disabled": True},  # noqa: F403
    "payment": {"label": "Pagamento", "emoji": carteira, "custom_id": "ticket_payment_user", "row": 1, "disabled": True},  # noqa: F403
}


class AttendantSetupView(disnake.ui.View):
    def __init__(self, disabled_buttons=None):
        super().__init__(timeout=None)
        disabled = set(disabled_buttons or [])
        for key, data in TEAM_BUTTONS.items():
            if key in disabled:
                continue
            self.add_item(
                disnake.ui.Button(
                    label=data["label"],
                    style=disnake.ButtonStyle.secondary,
                    emoji=safe_emoji(data.get("emoji")) or data.get("emoji"),
                    custom_id=data["custom_id"],
                    disabled=bool(data.get("disabled", False)),
                )
            )


class UserSetupView(disnake.ui.View):
    def __init__(self, disabled_buttons=None):
        super().__init__(timeout=None)
        disabled = set(disabled_buttons or [])
        for key, data in MEMBER_BUTTONS.items():
            if key in disabled:
                continue
            self.add_item(
                disnake.ui.Button(
                    label=data["label"],
                    style=disnake.ButtonStyle.secondary,
                    emoji=safe_emoji(data.get("emoji")) or data.get("emoji"),
                    custom_id=data["custom_id"],
                    row=int(data.get("row", 0)),
                    disabled=bool(data.get("disabled", False)),
                )
            )


def build_setup_panel_components() -> list[disnake.ui.UIComponent]:
    header = f"{ticket} Painel do ticket"  # noqa: F403
    body = "Use os botoes abaixo para acessar as funcoes do ticket."
    container = disnake.ui.Container(
        disnake.ui.TextDisplay(f"# {header}"),
        disnake.ui.Separator(),
        disnake.ui.TextDisplay(body),
    )
    row = disnake.ui.ActionRow(
        disnake.ui.Button(
            label="Painel do atendente",
            style=disnake.ButtonStyle.secondary,
            emoji=safe_emoji(users) or users,  # noqa: F403
            custom_id="ticket_attendant_setup",
        ),
        disnake.ui.Button(
            label="Painel do usuario",
            style=disnake.ButtonStyle.secondary,
            emoji=safe_emoji(user) or user,  # noqa: F403
            custom_id="ticket_user_setup",
        ),
        disnake.ui.Button(
            label="Info",
            style=disnake.ButtonStyle.secondary,
            emoji=safe_emoji(procurar) or procurar,  # noqa: F403
            custom_id="ticket_info",
        ),
    )
    return [container, row]
