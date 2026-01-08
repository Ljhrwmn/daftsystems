import datetime

import disnake
from disnake.ext import commands

from Functions.Tickets import ai as ai_client
from Functions.Tickets import helpers, meta

BASE_PROMPT = (
    "Voce e uma assistente de suporte chamada SyncAI. "
    "Responda de forma direta, util e educada. "
    "Se nao souber, diga para o usuario aguardar um atendente."
)


class TicketAIResponder(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message: disnake.Message) -> None:
        if message.author.bot or not message.guild:
            return

        open_id, record = await helpers.find_open_record(self.bot, message.channel.id)
        if not record:
            return
        ticket = helpers.get_ticket_data(record.get("ticketID")) or {}
        cfg = ticket.get("config", {}) if isinstance(ticket.get("config"), dict) else {}
        ai_cfg = cfg.get("ai", {}) if isinstance(cfg.get("ai"), dict) else {}
        if not ai_cfg.get("enabled", False):
            return

        if meta.is_ai_silenced(message.channel.id):
            return

        author_is_staff = isinstance(message.author, disnake.Member) and helpers.is_staff(message.author, ticket)
        if author_is_staff and ai_cfg.get("silence_on_staff", True):
            meta.set_ai_silenced(message.channel.id, True)
            try:
                content = "SyncAI pausada neste ticket. Um atendente respondeu."
                await message.channel.send(content)
            except Exception:
                pass
            return

        user_text = (message.content or "").strip()
        if not user_text:
            return

        prompt = ai_cfg.get("prompt") or BASE_PROMPT
        use_context = bool(ai_cfg.get("use_context", False))
        context = ""
        if use_context:
            cutoff = disnake.utils.utcnow() - datetime.timedelta(minutes=10)
            history = []
            async for old in message.channel.history(limit=20, after=cutoff, oldest_first=True):
                if old.id == message.id:
                    continue
                name = old.author.display_name
                role = "Assistente" if old.author.bot else name
                history.append(f"{role}: {old.content}")
            if history:
                context = "\n".join(history)

        full_prompt = f"{prompt}\n\n{context}\nUsuario: {user_text}\nAssistente:"
        response = ai_client.call_ai(full_prompt, system_label="Tickets")
        if not response:
            return

        sanitized = response.replace("@everyone", "@\u200beveryone").replace("@here", "@\u200bhere")
        try:
            await message.reply(sanitized[:1900], allowed_mentions=disnake.AllowedMentions.none())
        except Exception:
            try:
                await message.channel.send(sanitized[:1900], allowed_mentions=disnake.AllowedMentions.none())
            except Exception:
                pass


def setup(bot: commands.Bot) -> None:
    bot.add_cog(TicketAIResponder(bot))
