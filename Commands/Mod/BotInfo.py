import disnake
from disnake.ext import commands


class BotInfo(commands.Cog):
    def __init__(self, bot):
        self.bot = bot


def setup(bot):
    bot.add_cog(BotInfo(bot))
