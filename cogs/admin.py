"""/reload and /unload - manage the other cogs while the bot stays online

Only OWNER_ID can use these commands. If OWNER_ID is not set, nobody can.
"""
import logging

import discord
from discord import app_commands
from discord.ext import commands

from utils import GUILD, available_extensions, strict_owner_only

log = logging.getLogger("fluxbot.admin")


class Admin(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # --- /reload ------------------------------------------------------------
    @app_commands.command(
        name="reload", description="Load or reload a cog without restarting the bot"
    )
    @app_commands.describe(extension='Cog file name (without .py), or "all"')
    @app_commands.guilds(GUILD)
    @app_commands.check(strict_owner_only)
    async def reload(self, interaction: discord.Interaction, extension: str) -> None:
        await interaction.response.defer(ephemeral=True)

        files = available_extensions()
        if extension == "all":
            targets = files
        elif extension in files:
            targets = [extension]
        else:
            await interaction.followup.send(f"❌ No cog file named `{extension}` in cogs/.")
            return

        lines: list[str] = []
        for name in targets:
            full = f"cogs.{name}"
            try:
                if full in self.bot.extensions:
                    await self.bot.reload_extension(full)
                    lines.append(f"✅ Reloaded `{name}`")
                else:
                    await self.bot.load_extension(full)
                    lines.append(f"✅ Loaded `{name}`")
            except commands.ExtensionError as exc:
                # On a failed reload, discord.py keeps the old code running.
                log.exception("Could not reload %s", full)
                lines.append(f"❌ `{name}`: {exc}")

        try:
            synced = await self.bot.tree.sync(guild=GUILD)
            lines.append(f"🔄 Synced {len(synced)} command(s)")
        except discord.HTTPException as exc:
            lines.append(f"❌ Sync failed: {exc}")

        await interaction.followup.send("\n".join(lines)[:1900])

    @reload.autocomplete("extension")
    async def reload_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        names = ["all", *available_extensions()]
        return [
            app_commands.Choice(name=n, value=n) for n in names if current.lower() in n.lower()
        ][:25]

    # --- /unload ------------------------------------------------------------
    @app_commands.command(name="unload", description="Unload a cog (its commands go away)")
    @app_commands.describe(extension="Cog file name (without .py)")
    @app_commands.guilds(GUILD)
    @app_commands.check(strict_owner_only)
    async def unload(self, interaction: discord.Interaction, extension: str) -> None:
        await interaction.response.defer(ephemeral=True)

        if extension == "admin":
            await interaction.followup.send("❌ I will not unload `admin`. You would lose /reload.")
            return
        try:
            await self.bot.unload_extension(f"cogs.{extension}")
        except commands.ExtensionError as exc:
            await interaction.followup.send(f"❌ `{extension}`: {exc}")
            return

        try:
            synced = await self.bot.tree.sync(guild=GUILD)
        except discord.HTTPException as exc:
            await interaction.followup.send(f"✅ Unloaded `{extension}`. ❌ Sync failed: {exc}")
            return
        await interaction.followup.send(f"✅ Unloaded `{extension}`. 🔄 Synced {len(synced)} command(s)")

    @unload.autocomplete("extension")
    async def unload_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        loaded = [name.removeprefix("cogs.") for name in self.bot.extensions]
        return [
            app_commands.Choice(name=n, value=n)
            for n in sorted(loaded)
            if n != "admin" and current.lower() in n.lower()
        ][:25]


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Admin(bot))
