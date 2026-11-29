import asyncio

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from utils import GUILD, kuma_embed, owner_only, read_kuma


class Kuma(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="uptime", description="Uptime Kuma monitor status")
    @app_commands.guilds(GUILD)
    @app_commands.check(owner_only)
    async def uptime(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        try:
            monitors = await read_kuma(self.bot.session)
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            await interaction.followup.send(f"❌ Couldn't reach Uptime Kuma: `{exc}`")
            return
        await interaction.followup.send(embed=kuma_embed(monitors))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Kuma(bot))
