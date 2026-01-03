import disnake
from disnake.ext import commands
from datetime import datetime, timedelta, timezone
import time
from typing import Any, Dict, List, Optional

from Functions.ProtectionConfig import load_protection_db


def _module_enabled(db: Dict[str, Any], key: str) -> bool:
    if not db.get("enabled", True):
        return False
    return bool(db.get("modules", {}).get(key, {}).get("enabled"))


def _log_channel(guild: disnake.Guild, db: Dict[str, Any], module_key: str) -> Optional[disnake.TextChannel]:
    channel_id = db.get("logs", {}).get(module_key, "")
    if not channel_id:
        return None
    try:
        channel = guild.get_channel(int(channel_id))
    except Exception:
        channel = None
    if isinstance(channel, disnake.TextChannel):
        return channel
    return None


class ProtectionEvents(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._handled_audit: Dict[int, float] = {}
        self._recent_actions: Dict[str, float] = {}

    def _cleanup_cache(self) -> None:
        now = time.monotonic()
        for cache in (self._handled_audit, self._recent_actions):
            stale = [key for key, ts in cache.items() if now - ts > 180]
            for key in stale:
                cache.pop(key, None)

    def _mark_recent(self, key: str) -> None:
        self._recent_actions[key] = time.monotonic()

    def _is_recent(self, key: str, window: float = 3.0) -> bool:
        ts = self._recent_actions.get(key)
        if not ts:
            return False
        return (time.monotonic() - ts) < window

    def _is_immune(self, member: Optional[disnake.Member], db: Dict[str, Any]) -> bool:
        if not member:
            return False
        if not member.guild:
            return False
        if self.bot.user and member.id == self.bot.user.id:
            return True
        if member.guild.owner_id and member.id == member.guild.owner_id:
            return True
        immune_roles = set(int(x) for x in db.get("immunity_roles", []) if str(x).isdigit())
        return any(role.id in immune_roles for role in member.roles)

    async def _fetch_audit_entry(
        self,
        guild: disnake.Guild,
        action: disnake.AuditLogAction,
        target_id: Optional[int] = None,
        limit: int = 6,
    ) -> Optional[disnake.AuditLogEntry]:
        self._cleanup_cache()
        now = datetime.now(timezone.utc)
        async for entry in guild.audit_logs(limit=limit, action=action):
            if entry.id in self._handled_audit:
                continue
            if target_id is not None:
                target = getattr(entry.target, "id", None)
                if target != target_id:
                    continue
            if entry.created_at and (now - entry.created_at) > timedelta(seconds=12):
                continue
            self._handled_audit[entry.id] = time.monotonic()
            return entry
        return None

    async def _send_log(
        self,
        guild: disnake.Guild,
        db: Dict[str, Any],
        module_key: str,
        title: str,
        description: str,
        executor: Optional[disnake.abc.User] = None,
        target: Optional[Any] = None,
    ) -> None:
        channel = _log_channel(guild, db, module_key)
        if not channel:
            return
        embed = disnake.Embed(title=title, description=description, color=disnake.Color.red(), timestamp=datetime.now())
        if executor:
            embed.add_field(name="Executor", value=f"{executor} ({executor.id})", inline=False)
        if target:
            name = getattr(target, "name", None) or getattr(target, "id", "Unknown")
            target_id = getattr(target, "id", None)
            embed.add_field(name="Alvo", value=f"{name} ({target_id})", inline=False)
        await channel.send(embed=embed, allowed_mentions=disnake.AllowedMentions.none())

    async def _punish(self, member: Optional[disnake.Member], db: Dict[str, Any], reason: str) -> None:
        if not member or not member.guild:
            return
        if self._is_immune(member, db):
            return
        mode = db.get("punishment_default", "nenhuma")
        try:
            if mode == "ban":
                await member.guild.ban(member, reason=reason, delete_message_days=0)
            elif mode == "kick":
                await member.guild.kick(member, reason=reason)
            elif mode == "remover_cargos":
                roles = [role for role in member.roles if role.is_default() or role.managed]
                await member.edit(roles=roles, reason=reason)
        except Exception:
            return

    def _roles_changed(self, before: disnake.Role, after: disnake.Role) -> Dict[str, bool]:
        return {
            "name": before.name != after.name,
            "color": before.color != after.color,
            "hoist": before.hoist != after.hoist,
            "mentionable": before.mentionable != after.mentionable,
            "permissions": before.permissions != after.permissions,
            "position": before.position != after.position,
        }

    def _channel_payload(self, channel: disnake.abc.GuildChannel) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "name": channel.name,
            "position": channel.position,
            "overwrites": channel.overwrites,
        }
        if hasattr(channel, "category"):
            payload["category"] = channel.category
        if hasattr(channel, "topic"):
            payload["topic"] = channel.topic
        if hasattr(channel, "nsfw"):
            payload["nsfw"] = channel.nsfw
        if hasattr(channel, "slowmode_delay"):
            payload["slowmode_delay"] = channel.slowmode_delay
        if hasattr(channel, "bitrate"):
            payload["bitrate"] = channel.bitrate
        if hasattr(channel, "user_limit"):
            payload["user_limit"] = channel.user_limit
        if hasattr(channel, "rtc_region"):
            payload["rtc_region"] = channel.rtc_region
        if hasattr(channel, "video_quality_mode"):
            payload["video_quality_mode"] = channel.video_quality_mode
        return payload

    async def _revert_guild(self, before: disnake.Guild, after: disnake.Guild) -> None:
        payload: Dict[str, Any] = {
            "name": before.name,
            "verification_level": before.verification_level,
            "default_notifications": before.default_notifications,
            "explicit_content_filter": before.explicit_content_filter,
            "afk_channel": before.afk_channel,
            "afk_timeout": before.afk_timeout,
            "system_channel": before.system_channel,
            "rules_channel": before.rules_channel,
            "public_updates_channel": before.public_updates_channel,
            "preferred_locale": before.preferred_locale,
        }
        if before.icon:
            try:
                payload["icon"] = await before.icon.read()
            except Exception:
                pass
        try:
            await after.edit(**payload, reason="[Protecao] Reversao automatica")
        except Exception:
            return

    @commands.Cog.listener("on_guild_role_create")
    async def protect_role_create(self, role: disnake.Role):
        db = load_protection_db()
        if not _module_enabled(db, "roles"):
            return

        entry = await self._fetch_audit_entry(role.guild, disnake.AuditLogAction.role_create, role.id)
        if not entry:
            return
        executor = role.guild.get_member(entry.user.id) if entry.user else None
        if self._is_immune(executor, db):
            return

        key = f"roles:create:{role.id}"
        if self._is_recent(key):
            return
        self._mark_recent(key)

        try:
            await role.delete(reason="[Protecao] Role criada sem autorizacao")
        except Exception:
            pass
        await self._punish(executor, db, "[Protecao] Criacao de role nao autorizada")
        await self._send_log(
            role.guild,
            db,
            "roles",
            "Role removida",
            "Criacao nao autorizada detectada e revertida.",
            executor=entry.user,
            target=role,
        )

    @commands.Cog.listener("on_guild_role_delete")
    async def protect_role_delete(self, role: disnake.Role):
        db = load_protection_db()
        if not _module_enabled(db, "roles"):
            return

        entry = await self._fetch_audit_entry(role.guild, disnake.AuditLogAction.role_delete, role.id)
        if not entry:
            return
        executor = role.guild.get_member(entry.user.id) if entry.user else None
        if self._is_immune(executor, db):
            return

        key = f"roles:delete:{role.id}"
        if self._is_recent(key):
            return
        self._mark_recent(key)

        try:
            new_role = await role.guild.create_role(
                name=role.name,
                permissions=role.permissions,
                colour=role.colour,
                hoist=role.hoist,
                mentionable=role.mentionable,
                reason="[Protecao] Role deletada sem autorizacao",
            )
            try:
                await new_role.edit(position=role.position)
            except Exception:
                pass
        except Exception:
            pass

        await self._punish(executor, db, "[Protecao] Remocao de role nao autorizada")
        await self._send_log(
            role.guild,
            db,
            "roles",
            "Role restaurada",
            "Remocao nao autorizada detectada e revertida.",
            executor=entry.user,
            target=role,
        )

    @commands.Cog.listener("on_guild_role_update")
    async def protect_role_update(self, before: disnake.Role, after: disnake.Role):
        db = load_protection_db()
        changes = self._roles_changed(before, after)
        perms_changed = changes["permissions"]
        other_changed = any(value for key, value in changes.items() if key != "permissions")

        if perms_changed and not _module_enabled(db, "permissions"):
            perms_changed = False
        if other_changed and not _module_enabled(db, "roles"):
            other_changed = False
        if not perms_changed and not other_changed:
            return

        entry = await self._fetch_audit_entry(before.guild, disnake.AuditLogAction.role_update, before.id)
        if not entry:
            return
        executor = before.guild.get_member(entry.user.id) if entry.user else None
        if self._is_immune(executor, db):
            return

        key = f"roles:update:{before.id}"
        if self._is_recent(key):
            return
        self._mark_recent(key)

        payload: Dict[str, Any] = {}
        if perms_changed:
            payload["permissions"] = before.permissions
        if changes["name"]:
            payload["name"] = before.name
        if changes["color"]:
            payload["colour"] = before.color
        if changes["hoist"]:
            payload["hoist"] = before.hoist
        if changes["mentionable"]:
            payload["mentionable"] = before.mentionable
        if changes["position"]:
            payload["position"] = before.position

        try:
            await after.edit(**payload, reason="[Protecao] Role editada sem autorizacao")
        except Exception:
            pass

        await self._punish(executor, db, "[Protecao] Edicao de role nao autorizada")
        await self._send_log(
            before.guild,
            db,
            "roles" if other_changed else "permissions",
            "Role editada",
            "Edicao nao autorizada detectada e revertida.",
            executor=entry.user,
            target=before,
        )

    @commands.Cog.listener("on_guild_channel_create")
    async def protect_channel_create(self, channel: disnake.abc.GuildChannel):
        db = load_protection_db()
        if not _module_enabled(db, "channels"):
            return

        entry = await self._fetch_audit_entry(channel.guild, disnake.AuditLogAction.channel_create, channel.id)
        if not entry:
            return
        executor = channel.guild.get_member(entry.user.id) if entry.user else None
        if self._is_immune(executor, db):
            return

        key = f"channels:create:{channel.id}"
        if self._is_recent(key):
            return
        self._mark_recent(key)

        try:
            await channel.delete(reason="[Protecao] Canal criado sem autorizacao")
        except Exception:
            pass

        await self._punish(executor, db, "[Protecao] Criacao de canal nao autorizada")
        await self._send_log(
            channel.guild,
            db,
            "channels",
            "Canal removido",
            "Criacao nao autorizada detectada e revertida.",
            executor=entry.user,
            target=channel,
        )

    @commands.Cog.listener("on_guild_channel_delete")
    async def protect_channel_delete(self, channel: disnake.abc.GuildChannel):
        db = load_protection_db()
        if not _module_enabled(db, "channels"):
            return

        entry = await self._fetch_audit_entry(channel.guild, disnake.AuditLogAction.channel_delete, channel.id)
        if not entry:
            return
        executor = channel.guild.get_member(entry.user.id) if entry.user else None
        if self._is_immune(executor, db):
            return

        key = f"channels:delete:{channel.id}"
        if self._is_recent(key):
            return
        self._mark_recent(key)

        try:
            new_channel = await channel.clone(reason="[Protecao] Canal removido sem autorizacao")
            try:
                await new_channel.edit(position=channel.position, category=channel.category)
            except Exception:
                pass
        except Exception:
            pass

        await self._punish(executor, db, "[Protecao] Remocao de canal nao autorizada")
        await self._send_log(
            channel.guild,
            db,
            "channels",
            "Canal restaurado",
            "Remocao nao autorizada detectada e revertida.",
            executor=entry.user,
            target=channel,
        )

    @commands.Cog.listener("on_guild_channel_update")
    async def protect_channel_update(self, before: disnake.abc.GuildChannel, after: disnake.abc.GuildChannel):
        db = load_protection_db()
        if not _module_enabled(db, "channels"):
            return

        entry = await self._fetch_audit_entry(before.guild, disnake.AuditLogAction.channel_update, before.id)
        if not entry:
            return
        executor = before.guild.get_member(entry.user.id) if entry.user else None
        if self._is_immune(executor, db):
            return

        key = f"channels:update:{before.id}"
        if self._is_recent(key):
            return
        self._mark_recent(key)

        try:
            payload = self._channel_payload(before)
            await after.edit(**payload, reason="[Protecao] Canal editado sem autorizacao")
        except Exception:
            pass

        await self._punish(executor, db, "[Protecao] Edicao de canal nao autorizada")
        await self._send_log(
            before.guild,
            db,
            "channels",
            "Canal editado",
            "Edicao nao autorizada detectada e revertida.",
            executor=entry.user,
            target=before,
        )

    @commands.Cog.listener("on_guild_update")
    async def protect_guild_update(self, before: disnake.Guild, after: disnake.Guild):
        db = load_protection_db()
        if not _module_enabled(db, "server"):
            return

        entry = await self._fetch_audit_entry(before, disnake.AuditLogAction.guild_update)
        if not entry:
            return
        executor = before.get_member(entry.user.id) if entry.user else None
        if self._is_immune(executor, db):
            return

        key = f"server:update:{before.id}"
        if self._is_recent(key):
            return
        self._mark_recent(key)

        await self._revert_guild(before, after)
        await self._punish(executor, db, "[Protecao] Edicao do servidor nao autorizada")
        await self._send_log(
            before,
            db,
            "server",
            "Servidor editado",
            "Configuracao alterada sem autorizacao e revertida.",
            executor=entry.user,
            target=before,
        )

    @commands.Cog.listener("on_message")
    async def protect_mentions(self, message: disnake.Message):
        if not message.guild or message.author.bot:
            return
        db = load_protection_db()
        if not _module_enabled(db, "mentions"):
            return
        if "@everyone" not in message.content and "@here" not in message.content:
            return
        member = message.guild.get_member(message.author.id)
        if self._is_immune(member, db):
            return

        key = f"mentions:{message.id}"
        if self._is_recent(key):
            return
        self._mark_recent(key)

        try:
            await message.delete()
        except Exception:
            pass
        await self._punish(member, db, "[Protecao] Mencao proibida")
        await self._send_log(
            message.guild,
            db,
            "mentions",
            "Mencao bloqueada",
            "Mensagem com @everyone/@here removida.",
            executor=message.author,
            target=message.channel,
        )

    @commands.Cog.listener("on_member_join")
    async def protect_bot_add(self, member: disnake.Member):
        if not member.bot:
            return
        db = load_protection_db()
        if not _module_enabled(db, "bots"):
            return

        entry = await self._fetch_audit_entry(member.guild, disnake.AuditLogAction.bot_add, member.id)
        if not entry:
            return
        executor = member.guild.get_member(entry.user.id) if entry.user else None
        if self._is_immune(executor, db):
            return

        whitelist = db.get("modules", {}).get("bots", {}).get("whitelist", [])
        if member.id in whitelist:
            return

        key = f"bots:add:{member.id}"
        if self._is_recent(key):
            return
        self._mark_recent(key)

        try:
            await member.kick(reason="[Protecao] Bot nao autorizado")
        except Exception:
            pass

        await self._punish(executor, db, "[Protecao] Bot adicionado sem autorizacao")
        await self._send_log(
            member.guild,
            db,
            "bots",
            "Bot removido",
            "Bot nao autorizado detectado e removido.",
            executor=entry.user,
            target=member,
        )

    @commands.Cog.listener("on_webhooks_update")
    async def protect_webhook_create(self, channel: disnake.TextChannel):
        db = load_protection_db()
        if not _module_enabled(db, "webhooks"):
            return

        entry = await self._fetch_audit_entry(channel.guild, disnake.AuditLogAction.webhook_create)
        if not entry:
            return
        target_channel_id = getattr(entry.target, "channel_id", None)
        if target_channel_id and target_channel_id != channel.id:
            return
        executor = channel.guild.get_member(entry.user.id) if entry.user else None
        if self._is_immune(executor, db):
            return

        webhook_id = getattr(entry.target, "id", None)
        whitelist = db.get("modules", {}).get("webhooks", {}).get("whitelist", [])
        if webhook_id and webhook_id in whitelist:
            return

        key = f"webhooks:create:{webhook_id or channel.id}"
        if self._is_recent(key):
            return
        self._mark_recent(key)

        try:
            webhooks = await channel.webhooks()
            for webhook in webhooks:
                if webhook_id is None or webhook.id == webhook_id:
                    await webhook.delete(reason="[Protecao] Webhook nao autorizado")
        except Exception:
            pass

        await self._punish(executor, db, "[Protecao] Webhook criado sem autorizacao")
        await self._send_log(
            channel.guild,
            db,
            "webhooks",
            "Webhook removido",
            "Webhook nao autorizado detectado e removido.",
            executor=entry.user,
            target=channel,
        )

    @commands.Cog.listener("on_member_update")
    async def protect_role_assign(self, before: disnake.Member, after: disnake.Member):
        db = load_protection_db()
        if not _module_enabled(db, "member_roles"):
            return

        before_roles = set(before.roles)
        after_roles = set(after.roles)
        if before_roles == after_roles:
            return

        added = [role for role in after_roles - before_roles if not role.is_default()]
        removed = [role for role in before_roles - after_roles if not role.is_default()]
        if not added and not removed:
            return

        entry = await self._fetch_audit_entry(after.guild, disnake.AuditLogAction.member_role_update, after.id)
        if not entry:
            return
        executor = after.guild.get_member(entry.user.id) if entry.user else None
        if self._is_immune(executor, db):
            return

        allowed_roles = set(db.get("modules", {}).get("member_roles", {}).get("allowed_roles", []))
        if allowed_roles:
            if all(role.id in allowed_roles for role in added + removed):
                return

        key = f"member_roles:update:{after.id}"
        if self._is_recent(key):
            return
        self._mark_recent(key)

        try:
            await after.edit(roles=before.roles, reason="[Protecao] Roles alterados sem autorizacao")
        except Exception:
            pass

        await self._punish(executor, db, "[Protecao] Alteracao de roles nao autorizada")
        await self._send_log(
            after.guild,
            db,
            "member_roles",
            "Roles revertidos",
            "Atribuicao de cargos nao autorizada detectada e revertida.",
            executor=entry.user,
            target=after,
        )


def setup(bot: commands.Bot):
    bot.add_cog(ProtectionEvents(bot))
