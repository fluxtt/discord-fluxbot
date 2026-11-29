"""Shared helpers for fluxbot.

The cogs import from this file. Python caches it, so /reload does NOT reload
it. Restart the bot after you edit this file. Put code that changes often
inside the cog files instead.
"""
import os
import time
from datetime import timedelta
from pathlib import Path

import aiohttp
import discord
import psutil
from dotenv import load_dotenv

load_dotenv()

GUILD_ID = int(os.environ["GUILD_ID"])
KUMA_URL = os.environ["KUMA_URL"].rstrip("/")
KUMA_SLUG = os.environ["KUMA_SLUG"]
DISK_PATH = os.environ.get("DISK_PATH", "/")
OWNER_ID = int(os.environ["OWNER_ID"]) if os.environ.get("OWNER_ID") else None

GUILD = discord.Object(id=GUILD_ID)
COGS_DIR = Path(__file__).parent / "cogs"

# Uptime Kuma heartbeat status codes
KUMA_STATUS = {0: "🔴", 1: "🟢", 2: "🟡", 3: "🔧"}


# ----------------------------------------------------------------------------
# Checks and cog discovery
# ----------------------------------------------------------------------------
def owner_only(interaction: discord.Interaction) -> bool:
    """Allow everyone if OWNER_ID is not set (same as the old single-file bot)."""
    return OWNER_ID is None or interaction.user.id == OWNER_ID


def strict_owner_only(interaction: discord.Interaction) -> bool:
    """Admin commands: never allowed if OWNER_ID is not set."""
    return OWNER_ID is not None and interaction.user.id == OWNER_ID


def available_extensions() -> list[str]:
    """Names of the cog files in cogs/ (without .py)."""
    return sorted(p.stem for p in COGS_DIR.glob("*.py") if not p.name.startswith("_"))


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
