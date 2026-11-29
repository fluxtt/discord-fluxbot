import asyncio

import discord
from discord import app_commands
from discord.ext import commands

from utils import GUILD, owner_only, read_system_stats, server_embed


class System(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="server", description="CPU, RAM, disk and uptime")
    @app_commands.guilds(GUILD)
    @app_commands.check(owner_only)
    async def server(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        stats = await asyncio.to_thread(read_system_stats)
        await interaction.followup.send(embed=server_embed(stats))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(System(bot))
