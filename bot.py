"""fluxbot - a small discord bot

commands:
  /server     CPU, RAM, disk and uptime of the machine the bot runs on
  /uptime     Uptime Kuma monitor status (from a public status page)
  /dashboard  Both of the above in one message
"""
import asyncio
import logging
import os
import time
from datetime import timedelta
import math

import aiohttp
import discord
import psutil
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.environ["DISCORD_TOKEN"]
GUILD_ID = int(os.environ["GUILD_ID"])
KUMA_URL = os.environ["KUMA_URL"].rstrip("/")
KUMA_SLUG = os.environ["KUMA_SLUG"]
DISK_PATH = os.environ.get("DISK_PATH", "/")
OWNER_ID = int(os.environ["OWNER_ID"]) if os.environ.get("OWNER_ID") else None

GUILD = discord.Object(id=GUILD_ID)
log = logging.getLogger("fluxbot")

# Uptime Kuma heartbeat status codes
KUMA_STATUS = {0: "🔴", 1: "🟢", 2: "🟡", 3: "🔧"}

# ----------------------------------------------------------------------------
# Data collection
# ----------------------------------------------------------------------------
def read_system_stats() -> dict:
    """Blocking (cpu_percent samples for 0.5s) - run it in a thread."""
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage(DISK_PATH)
    return {
        "cpu": psutil.cpu_percent(interval=0.5),
        "ram": mem.percent,
        "ram_used": mem.used,
        "ram_total": mem.total,
        "disk": disk.percent,
        "disk_used": disk.used,
        "disk_total": disk.total,
        "uptime": timedelta(seconds=int(time.time() - psutil.boot_time())),
    }

async def read_kuma(session: aiohttp.ClientSession) -> list[dict]:
    """Return [{name, status, ping, uptime24h}, ...] from a Kuma status page."""
    async with session.get(f"{KUMA_URL}/api/status-page/{KUMA_SLUG}") as r:
        r.raise_for_status()
        page = await r.json()
    async with session.get(f"{KUMA_URL}/api/status-page/heartbeat/{KUMA_SLUG}") as r:
        r.raise_for_status()
        hb = await r.json()

    beats = hb.get("heartbeatList", {})
    uptimes = hb.get("uptimeList", {})
    monitors = []
    for group in page.get("publicGroupList", []):
        for m in group.get("monitorList", []):
            history = beats.get(str(m["id"]), [])
            last = history[-1] if history else {}
            monitors.append(
                {
                    "name": m["name"],
                    "status": last.get("status"),
                    "ping": last.get("ping"),
                    "uptime24h": uptimes.get(f"{m['id']}_24"),
                }
            )
    return monitors

# ----------------------------------------------------------------------------
# Formatting
# ----------------------------------------------------------------------------
def bar(percent: float, width: int = 12) -> str:
    filled = round(percent / 100 * width)
    return "█" * filled + "░" * (width - filled)


def gib(n: int) -> str:
    return f"{n / 1024**3:.1f} GiB"


def fmt_uptime(td: timedelta) -> str:
    d, rem = divmod(int(td.total_seconds()), 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    return f"{d}d {h}h {m}m" if d else f"{h}h {m}m"


def colour_for(percent: float) -> discord.Colour:
    if percent >= 90:
        return discord.Colour.red()
    if percent >= 75:
        return discord.Colour.orange()
    return discord.Colour.green()


def server_embed(s: dict) -> discord.Embed:
    worst = max(s["cpu"], s["ram"], s["disk"])
    e = discord.Embed(title="🖥️ fluxlab", colour=colour_for(worst))
    e.add_field(name="CPU", value=f"`{bar(s['cpu'])}` {s['cpu']:.0f}%", inline=False)
    e.add_field(
        name="RAM",
        value=f"`{bar(s['ram'])}` {s['ram']:.0f}%\n{gib(s['ram_used'])} / {gib(s['ram_total'])}",
        inline=False,
    )
    e.add_field(
        name="Disk",
        value=f"`{bar(s['disk'])}` {s['disk']:.0f}%\n{gib(s['disk_used'])} / {gib(s['disk_total'])}",
        inline=False,
    )
    e.set_footer(text=f"Uptime: {fmt_uptime(s['uptime'])}")
    return e


def kuma_embed(monitors: list[dict]) -> discord.Embed:
    down = [m for m in monitors if m["status"] != 1]
    colour = discord.Colour.green() if not down else discord.Colour.red()
    e = discord.Embed(title="📡 Uptime Kuma", colour=colour)
    if not monitors:
        e.description = "No monitors found on that status page."
        return e
    lines = []
    for m in monitors:
        icon = KUMA_STATUS.get(m["status"], "⚪")
        ping = f"{m['ping']}ms" if m["ping"] is not None else "—"
        up = f" · {m['uptime24h'] * 100:.1f}% 24h" if m["uptime24h"] is not None else ""
        lines.append(f"{icon} **{m['name']}** — {ping}{up}")
    e.description = "\n".join(lines)
    return e

class ConfirmPurge(discord.ui.View):
    """Confirm/cancel buttons, usable only by the person who ran the command."""

    def __init__(self, user_id: int) -> None:
        super().__init__(timeout=30)
        self.user_id = user_id
        self.confirmed = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.user_id

    @discord.ui.button(label="Delete everything", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.confirmed = True
        await interaction.response.edit_message(content="🧹 Purging…", view=None)
        self.stop()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.edit_message(content="Cancelled.", view=None)
        self.stop()

# ----------------------------------------------------------------------------
# Bot
# ----------------------------------------------------------------------------
class FluxBot(commands.Bot):
    def __init__(self) -> None:
        # Slash commands need no privileged intents.
        super().__init__(command_prefix=commands.when_mentioned, intents=discord.Intents.default())
        self.session: aiohttp.ClientSession | None = None

    async def setup_hook(self) -> None:
        self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10))
        # Guild-scoped sync shows up instantly (global sync can take a while).
        await self.tree.sync(guild=GUILD)

    async def close(self) -> None:
        if self.session:
            await self.session.close()
        await super().close()


bot = FluxBot()


def owner_only(interaction: discord.Interaction) -> bool:
    return OWNER_ID is None or interaction.user.id == OWNER_ID


@bot.event
async def on_ready() -> None:
    log.info("Logged in as %s (%s)", bot.user, bot.user.id)

@bot.tree.command(name="ping", description="Ping", guild=GUILD)
async def ping(interaction: discord.Interaction) -> None:
    latency = bot.latency
    if math.isfinite(latency):
        await interaction.response.send_message(f"Pong! {round(latency * 1000)} ms")
    else:
        await interaction.response.send_message("Pong! (latency not available yet)")
        
@bot.tree.command(name="server", description="CPU, RAM, disk and uptime", guild=GUILD)
@app_commands.check(owner_only)
async def server(interaction: discord.Interaction) -> None:
    await interaction.response.defer(thinking=True)
    stats = await asyncio.to_thread(read_system_stats)
    await interaction.followup.send(embed=server_embed(stats))

@bot.tree.command(name="uptime", description="Uptime Kuma monitor status", guild=GUILD)
@app_commands.check(owner_only)
async def uptime(interaction: discord.Interaction) -> None:
    await interaction.response.defer(thinking=True)
    try:
        monitors = await read_kuma(bot.session)
    except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
        await interaction.followup.send(f"❌ Couldn't reach Uptime Kuma: `{exc}`")
        return
    await interaction.followup.send(embed=kuma_embed(monitors))

@bot.tree.command(name="purge", description="Delete messages from this channel", guild=GUILD)
@app_commands.describe(amount='How many recent messages to delete, or "all" for the entire channel')
@app_commands.guild_only()
@app_commands.checks.bot_has_permissions(manage_messages=True, read_message_history=True)
@app_commands.check(owner_only)
async def purge(interaction: discord.Interaction, amount: str) -> None:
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
            'Use a positive number (e.g. `/purge 5`) or `all`.', ephemeral=True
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
            if not interaction.response.is_done() or view.is_finished():
                return
            await interaction.edit_original_response(content="Timed out, nothing deleted.", view=None)
            return
    else:
        await interaction.response.defer(ephemeral=True, thinking=True)

    deleted = await channel.purge(limit=limit, reason=f"/purge by {interaction.user}")
    await interaction.edit_original_response(
        content=f"🧹 Deleted {len(deleted)} message(s).", view=None
    )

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
