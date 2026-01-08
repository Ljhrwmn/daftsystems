import disnake
from disnake.ext import commands

from Functions.VerificarPerms import verificar_acesso_sistema, verificar_permissao
from Functions.Tickets import actions, helpers, meta, panels, transcripts


class CloseTicketModal(disnake.ui.Modal):
    def __init__(self, system, open_id: str, require_reason: bool):
        self.system = system
        self.open_id = open_id
        components = [
            disnake.ui.TextInput(
                label="Motivo do fechamento",
                custom_id="reason",
                style=disnake.TextInputStyle.paragraph,
                max_length=400,
                required=require_reason,
            )
        ]
        super().__init__(title="Fechar Ticket", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        reason = (inter.text_values.get("reason") or "").strip()
        required = False
        for row in self.components:
            for child in getattr(row, "children", []):
                if getattr(child, "required", False):
                    required = True
                    break
            if required:
                break
        if not reason and required:
            return await inter.response.send_message("Informe um motivo.", ephemeral=True)
        await self.system.close_ticket_modal(inter, self.open_id, reason)


class TicketExtras(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        if getattr(self.bot, "_ticket_meta_bootstrap", False):
            return
        self.bot._ticket_meta_bootstrap = True
        await self._sync_open_meta()

    async def _sync_open_meta(self):
        system = helpers.get_ticket_system(self.bot)
        if system:
            async with system._open_lock:
                for record in system._open_tickets.values():
                    if isinstance(record, dict):
                        meta.ensure_ticket_meta(record)
            return
        data = helpers._read_json("Database/Tickets/ticketsAbertos.json", {})
        if isinstance(data, dict):
            for record in data.values():
                if isinstance(record, dict):
                    meta.ensure_ticket_meta(record)

    @commands.Cog.listener("on_button_click")
    async def on_button_click(self, inter: disnake.MessageInteraction):
        cid = actions.get_interaction_custom_id(inter) or ""
        if cid.startswith(f"{actions.CID_PREFIX}:"):
            # Deixa o handler v2 cuidar; fallback caso o cog não esteja carregado.
            if not self.bot.get_cog("TicketComponentsV2"):
                temp = actions.TicketComponentsV2(self.bot)
                await temp.on_button_click(inter)
            return
        if not cid.startswith("ticket_") and cid not in {"close_ticket"}:
            return

        ok, reason = verificar_acesso_sistema(inter.user.id, "ticket")
        if not ok:
            return await inter.response.send_message(reason or "Sistema de tickets bloqueado.", ephemeral=True)

        if cid == "ticket_attendant_setup":
            open_id, record = await helpers.find_open_record(inter.bot, inter.channel.id)
            if not record:
                return await inter.response.send_message("Ticket nao encontrado.", ephemeral=True)
            ticket = helpers.get_ticket_data(record.get("ticketID")) or {}
            disabled = ticket.get("config", {}).get("painel_atendente", {}).get("botoes_desativados", [])
            if not helpers.is_staff(inter.user, ticket):
                return await inter.response.send_message("Sem permissao para abrir este painel.", ephemeral=True)
            if not verificar_permissao(inter.user.id, actions.ACTION_SCOPES["panel_attendant"]):
                return await inter.response.send_message("Faltam permissoes.", ephemeral=True)
            view = panels.AttendantSetupView(disabled_buttons=disabled)
            if not view.children:
                return await inter.response.send_message("Painel desativado.", ephemeral=True)
            return await inter.response.send_message(view=view, ephemeral=True)

        if cid == "ticket_user_setup":
            open_id, record = await helpers.find_open_record(inter.bot, inter.channel.id)
            if not record:
                return await inter.response.send_message("Ticket nao encontrado.", ephemeral=True)
            ticket = helpers.get_ticket_data(record.get("ticketID")) or {}
            disabled = ticket.get("config", {}).get("painel_usuario", {}).get("botoes_desativados", [])
            is_owner = str(record.get("user_id")) == str(inter.user.id)
            if not is_owner:
                if not helpers.is_staff(inter.user, ticket):
                    return await inter.response.send_message("Sem permissao para abrir este painel.", ephemeral=True)
                if not verificar_permissao(inter.user.id, actions.ACTION_SCOPES["panel_user"]):
                    return await inter.response.send_message("Faltam permissoes.", ephemeral=True)
            view = panels.UserSetupView(disabled_buttons=disabled)
            if not view.children:
                return await inter.response.send_message("Painel desativado.", ephemeral=True)
            return await inter.response.send_message(view=view, ephemeral=True)

        if cid == "ticket_info":
            return await actions.ticket_info(inter)

        if cid in {"ticket_close_ticket", "ticket_close_ticket_user", "close_ticket"}:
            system = helpers.get_ticket_system(inter.bot)
            if not system:
                return await inter.response.send_message("Sistema de tickets indisponivel.", ephemeral=True)
            open_id, record = await helpers.find_open_record(inter.bot, inter.channel.id)
            if not open_id:
                return await inter.response.send_message("Ticket nao encontrado.", ephemeral=True)
            ticket = helpers.get_ticket_data(record.get("ticketID")) or {}
            cfg = ticket.get("config", {}) if isinstance(ticket.get("config"), dict) else {}
            perm_cfg = cfg.get("permissoes", {}) if isinstance(cfg.get("permissoes"), dict) else {}
            allow_user_close = bool(perm_cfg.get("permitir_usuario_fechar", True))
            is_owner = str(record.get("user_id")) == str(inter.user.id)
            if not (is_owner and allow_user_close):
                if not helpers.is_staff(inter.user, ticket):
                    return await inter.response.send_message("Sem permissao para fechar ticket.", ephemeral=True)
                if not verificar_permissao(inter.user.id, actions.ACTION_SCOPES["close"]):
                    return await inter.response.send_message("Faltam permissoes.", ephemeral=True)
            require_reason = bool(ticket.get("config", {}).get("fechamento", {}).get("motivo_obrigatorio", False))
            return await inter.response.send_modal(CloseTicketModal(system, open_id, require_reason))

        if cid == "ticket_claim":
            system = helpers.get_ticket_system(inter.bot)
            if not system:
                return await inter.response.send_message("Sistema de tickets indisponivel.", ephemeral=True)
            open_id, record = await helpers.find_open_record(inter.bot, inter.channel.id)
            if not open_id:
                return await inter.response.send_message("Ticket nao encontrado.", ephemeral=True)
            ticket = helpers.get_ticket_data(record.get("ticketID")) or {}
            if not helpers.is_staff(inter.user, ticket):
                return await inter.response.send_message("Sem permissao para assumir.", ephemeral=True)
            if not verificar_permissao(inter.user.id, actions.ACTION_SCOPES["claim"]):
                return await inter.response.send_message("Faltam permissoes.", ephemeral=True)
            return await system.claim_ticket(inter, open_id)

        if cid == "ticket_add_user":
            return await actions.add_user(inter, allow_owner=False)
        if cid == "ticket_add_user_user":
            return await actions.add_user(inter, allow_owner=True)

        if cid == "ticket_remove_user":
            return await actions.remove_user(inter, allow_owner=False)
        if cid == "ticket_remove_user_user":
            return await actions.remove_user(inter, allow_owner=True)

        if cid == "ticket_transfer":
            return await actions.transfer_ticket(inter, allow_owner=False)
        if cid == "ticket_transfer_user":
            return await actions.transfer_ticket(inter, allow_owner=True)

        if cid == "ticket_notify":
            return await actions.notify(inter)
        if cid == "ticket_notify_user":
            return await actions.notify(inter)

        if cid == "ticket_rename":
            return await actions.rename_ticket(inter)
        if cid == "ticket_set_priority":
            return await actions.set_priority(inter)
        if cid == "ticket_resolved":
            return await actions.resolved_ticket(inter)

        if cid == "ticket_archive":
            return await actions.archive_ticket(inter)
        if cid == "ticket_unarchive":
            return await actions.unarchive_ticket(inter)

        if cid == "ticket_history":
            return await actions.show_history(inter)
        if cid == "ticket_transcript":
            return await actions.transcript(inter)
        if cid == "ticket_transcript_user":
            return await actions.transcript(inter)

        if cid == "ticket_notes":
            return await actions.notes(inter)
        if cid == "ticket_review":
            return await actions.review(inter)

        if cid == "ticket_payment":
            return await actions.generate_pay(inter)
        if cid == "ticket_payment_user":
            return await actions.generate_pay(inter)

        if cid == "ticket_create_call":
            return await actions.create_call_manager(inter)
        if cid == "ticket_request_call_user":
            return await actions.request_call(inter)
        if cid == "ticket_approve_call_request":
            return await actions.approve_call_request(inter)

    @commands.Cog.listener("on_dropdown")
    async def on_dropdown(self, inter: disnake.MessageInteraction):
        cid = actions.get_interaction_custom_id(inter) or ""
        if cid.startswith(f"{actions.CID_PREFIX}:"):
            if not self.bot.get_cog("TicketComponentsV2"):
                temp = actions.TicketComponentsV2(self.bot)
                await temp.on_dropdown(inter)
            return

    @commands.slash_command(name="transcript", description="Envia o transcript do ticket para sua DM.")
    async def transcript(self, inter: disnake.ApplicationCommandInteraction, limit: int = None):
        await inter.response.defer(ephemeral=True)
        open_id, record = await helpers.find_open_record(inter.bot, inter.channel.id)
        if not record:
            return await inter.followup.send("Ticket nao encontrado.", ephemeral=True)
        ticket = helpers.get_ticket_data(record.get("ticketID")) or {}
        is_staff = isinstance(inter.user, disnake.Member) and helpers.is_staff(inter.user, ticket)
        is_owner = str(record.get("user_id")) == str(inter.user.id)
        if not is_owner:
            if not is_staff:
                return await inter.followup.send("Sem permissao para gerar transcript.", ephemeral=True)
            if not verificar_permissao(inter.user.id, actions.ACTION_SCOPES["transcript"]):
                return await inter.followup.send("Faltam permissoes.", ephemeral=True)
        file = await transcripts.generate_transcript(inter.channel, inter.bot, limit=limit)
        if not file:
            return await inter.followup.send("Nao foi possivel gerar o transcript.", ephemeral=True)
        msg = f"Transcript do ticket {inter.channel.name}."
        sent = await transcripts.send_transcript_to_dm(inter.user, file, message=msg)
        if not sent:
            file.fp.seek(0)
            return await inter.followup.send("Nao foi possivel enviar DM. Aqui esta o arquivo:", file=file, ephemeral=True)
        await inter.followup.send("Transcript enviado para sua DM.", ephemeral=True)


def setup(bot: commands.Bot) -> None:
    bot.add_cog(TicketExtras(bot))
    if not bot.get_cog("TicketComponentsV2"):
        bot.add_cog(actions.TicketComponentsV2(bot))
