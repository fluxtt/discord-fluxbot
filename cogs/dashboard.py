import asyncio
import logging

import discord
from discord import app_commands
from discord.ext import commands

from utils import GUILD, kuma_embed, owner_only, read_kuma, read_system_stats, server_embed

log = logging.getLogger("fluxbot.dashboard")


class Dashboard(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="dashboard", description="Server stats and Uptime Kuma together")
    @app_commands.guilds(GUILD)
    @app_commands.check(owner_only)
    async def dashboard(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        stats, monitors = await asyncio.gather(
            asyncio.to_thread(read_system_stats),
            read_kuma(self.bot.session),
            return_exceptions=True,
        )
        embeds: list[discord.Embed] = []
        notes: list[str] = []

        if isinstance(stats, BaseException):
            log.error("System stats failed", exc_info=stats)
            notes.append("❌ Couldn't read system stats.")
        else:
            embeds.append(server_embed(stats))

        if isinstance(monitors, BaseException):
            log.error("Uptime Kuma failed", exc_info=monitors)
            notes.append(f"❌ Couldn't reach Uptime Kuma: `{monitors}`")
        else:
            embeds.append(kuma_embed(monitors))

        await interaction.followup.send(content="\n".join(notes) or None, embeds=embeds)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Dashboard(bot))
