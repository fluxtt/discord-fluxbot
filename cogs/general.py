import math

import discord
from discord import app_commands
from discord.ext import commands

from utils import GUILD


class General(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="ping", description="Ping")
    @app_commands.guilds(GUILD)
    async def ping(self, interaction: discord.Interaction) -> None:
        latency = self.bot.latency
        if math.isfinite(latency):
            await interaction.response.send_message(f"Pong! {round(latency * 1000)} ms")
        else:
            await interaction.response.send_message("Pong! (latency not available yet)")


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(General(bot))
