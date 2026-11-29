"""fluxbot - a small discord bot

All commands live in cogs/*.py. Each file is an extension. Use /reload to
load or update a cog while the bot stays online.

Restart the bot only when you change this file or utils.py.
"""
import logging
import os

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from utils import GUILD, available_extensions  # also loads the .env file

TOKEN = os.environ["DISCORD_TOKEN"]

log = logging.getLogger("fluxbot")
log.setLevel(logging.INFO)
log.addHandler(logging.StreamHandler())


class FluxBot(commands.Bot):
    def __init__(self) -> None:
        # Slash commands need no privileged intents.
        super().__init__(command_prefix=commands.when_mentioned, intents=discord.Intents.default())
        self.session: aiohttp.ClientSession | None = None

    async def setup_hook(self) -> None:
        self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10))
        for name in available_extensions():
            try:
                await self.load_extension(f"cogs.{name}")
            except commands.ExtensionError:
                # One broken cog must not stop the whole bot from starting.
                log.exception("Could not load cogs.%s", name)
            else:
                log.info("Loaded cogs.%s", name)
        # Guild-scoped sync shows up instantly (global sync can take a while).
        await self.tree.sync(guild=GUILD)

    async def close(self) -> None:
        if self.session:
            await self.session.close()
        await super().close()


bot = FluxBot()


@bot.event
async def on_ready() -> None:
    log.info("Logged in as %s (%s)", bot.user, bot.user.id)


@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.BotMissingPermissions):
        perms = ", ".join(p.replace("_", " ").title() for p in error.missing_permissions)
        msg = f"I'm missing permissions in this channel: {perms}."
    elif isinstance(error, app_commands.CheckFailure):
        msg = "You're not allowed to use this bot."
    else:
        log.exception("Command error", exc_info=error)
        msg = "Something went wrong."
    if interaction.response.is_done():
        await interaction.followup.send(msg, ephemeral=True)
    else:
        await interaction.response.send_message(msg, ephemeral=True)


if __name__ == "__main__":
    bot.run(TOKEN)
