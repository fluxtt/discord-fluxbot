import discord
from discord import app_commands
from discord.ext import commands

from utils import GUILD, owner_only


class ConfirmPurge(discord.ui.View):
    """Confirm/cancel buttons, usable only by the person who ran the command."""

    def __init__(self, user_id: int) -> None:
        super().__init__(timeout=30)
        self.user_id = user_id
        self.confirmed = False
        self.cancelled = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.user_id

    @discord.ui.button(label="Delete everything", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.confirmed = True
        await interaction.response.edit_message(content="🧹 Purging…", view=None)
        self.stop()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.cancelled = True
        await interaction.response.edit_message(content="Cancelled.", view=None)
        self.stop()


class Moderation(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="purge", description="Delete messages from this channel")
    @app_commands.describe(amount='How many recent messages to delete, or "all" for the entire channel')
    @app_commands.guilds(GUILD)
    @app_commands.guild_only()
    @app_commands.checks.bot_has_permissions(manage_messages=True, read_message_history=True)
    @app_commands.check(owner_only)
    async def purge(self, interaction: discord.Interaction, amount: str) -> None:
        channel = interaction.channel
        if not isinstance(channel, (discord.TextChannel, discord.Thread, discord.VoiceChannel)):
            await interaction.response.send_message("I can't purge this kind of channel.", ephemeral=True)
            return

        raw = amount.strip().lower()
        if raw == "all":
            limit = None
        elif raw.isdigit() and int(raw) > 0:
            limit = int(raw)
        else:
            await interaction.response.send_message(
                "Use a positive number (e.g. `/purge 5`) or `all`.", ephemeral=True
            )
            return

        if limit is None:
            view = ConfirmPurge(interaction.user.id)
            await interaction.response.send_message(
                f"⚠️ This will delete **every message** in {channel.mention}. "
                "Messages older than 14 days are deleted one at a time, so it can take a while.",
                view=view,
                ephemeral=True,
            )
            await view.wait()
            if not view.confirmed:
                if not view.cancelled:
                    await interaction.edit_original_response(
                        content="Timed out, nothing deleted.", view=None
                    )
                return
        else:
            await interaction.response.defer(ephemeral=True, thinking=True)

        deleted = await channel.purge(limit=limit, reason=f"/purge by {interaction.user}")
        await interaction.edit_original_response(
            content=f"🧹 Deleted {len(deleted)} message(s).", view=None
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Moderation(bot))
