import io
from typing import List, Optional

import disnake
from disnake.ext import commands

try:
    import chat_exporter
except Exception:  # pragma: no cover - optional dependency
    chat_exporter = None


V2_COMPONENT_TYPES = (
    disnake.ui.TextDisplay,
    disnake.ui.Container,
    disnake.ui.Section,
    disnake.ui.Separator,
    disnake.ui.Thumbnail,
)


def _contains_v2_components(components: List[object]) -> bool:
    stack = list(components or [])
    while stack:
        comp = stack.pop()
        if isinstance(comp, V2_COMPONENT_TYPES):
            return True
        children = getattr(comp, "children", None)
        if isinstance(children, list):
            stack.extend(children)
    return False


def _extract_v2_text(components: List[object]) -> str:
    lines: List[str] = []

    def add_line(text: str) -> None:
        value = str(text).strip()
        if value:
            lines.append(value)

    def walk(component: object) -> None:
        if isinstance(component, disnake.ui.TextDisplay):
            add_line(component.content)
            return
        if isinstance(component, disnake.ui.Section):
            for child in component.children:
                if isinstance(child, disnake.ui.TextDisplay):
                    add_line(child.content)
                else:
                    walk(child)
            return

        children = getattr(component, "children", None)
        if isinstance(children, list):
            for child in children:
                walk(child)

    for comp in components or []:
        walk(comp)

    return "\n".join(lines)


async def _collect_messages(
    channel: disnake.abc.Messageable,
    *,
    limit: Optional[int],
) -> Optional[List[disnake.Message]]:
    if not hasattr(channel, "history"):
        return None

    messages: List[disnake.Message] = []
    async for message in channel.history(limit=limit, oldest_first=True):
        has_v2 = False
        if getattr(message, "flags", None) and message.flags.is_components_v2:
            has_v2 = True
        elif _contains_v2_components(getattr(message, "components", [])):
            has_v2 = True

        if has_v2:
            extracted = _extract_v2_text(getattr(message, "components", []))
            if extracted:
                if message.content:
                    message.content = f"{message.content}\n{extracted}"
                else:
                    message.content = extracted
            message.components = []
        messages.append(message)

    return messages


async def generate_transcript(
    channel: disnake.abc.Messageable,
    bot: commands.Bot,
    *,
    limit: Optional[int] = None,
) -> Optional[disnake.File]:
    if chat_exporter is None:
        return None

    transcript_html = None
    try:
        messages = await _collect_messages(channel, limit=limit)
        if messages is not None:
            transcript_html = await chat_exporter.raw_export(
                channel,
                messages,
                guild=getattr(channel, "guild", None),
                bot=bot,
            )
        else:
            transcript_html = await chat_exporter.export(channel, limit=limit, bot=bot)
    except Exception:
        return None

    if not transcript_html:
        return None
    filename = f"transcript-{getattr(channel, 'name', 'ticket')}.html"
    return disnake.File(io.BytesIO(transcript_html.encode("utf-8")), filename=filename)


async def send_transcript_to_dm(
    user: disnake.User,
    transcript_file: disnake.File,
    *,
    message: str,
) -> bool:
    try:
        await user.send(content=message, file=transcript_file)
        return True
    except disnake.Forbidden:
        return False
    except disnake.HTTPException:
        return False


async def log_transcript(
    bot: commands.Bot,
    transcript_file: disnake.File,
    *,
    log_channel_id: Optional[int] = None,
    message_to_reply: Optional[disnake.Message] = None,
    content: Optional[str] = None,
) -> bool:
    if message_to_reply:
        channel = message_to_reply.channel
    elif log_channel_id:
        channel = bot.get_channel(int(log_channel_id))
    else:
        return False
    if not channel:
        return False
    try:
        if message_to_reply:
            await message_to_reply.reply(content=content, file=transcript_file)
        else:
            await channel.send(content=content, file=transcript_file)
        return True
    except disnake.HTTPException:
        return False
