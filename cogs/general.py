"""/ping and /weather

/weather uses Open-Meteo (free, no API key). The default place comes from
the WEATHER_LOCATION variable in .env. Use a place name, optionally with a
region or country after a comma, for example "Exeter, England".
"""
import asyncio
import logging
import math
import os
import random
import re
from datetime import date

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from utils import GUILD

log = logging.getLogger("fluxbot.general")

DEFAULT_LOCATION = os.environ.get("WEATHER_LOCATION", "Exeter, England")
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
FORECAST_DAYS = 4  # today + 3 more days

# WMO weather interpretation codes -> (emoji, text)
WMO = {
    0: ("☀️", "Clear sky"),
    1: ("🌤️", "Mainly clear"),
    2: ("⛅", "Partly cloudy"),
    3: ("☁️", "Overcast"),
    45: ("🌫️", "Fog"),
    48: ("🌫️", "Freezing fog"),
    51: ("🌦️", "Light drizzle"),
    53: ("🌦️", "Drizzle"),
    55: ("🌦️", "Heavy drizzle"),
    56: ("🌧️", "Freezing drizzle"),
    57: ("🌧️", "Heavy freezing drizzle"),
    61: ("🌧️", "Light rain"),
    63: ("🌧️", "Rain"),
    65: ("🌧️", "Heavy rain"),
    66: ("🌧️", "Freezing rain"),
    67: ("🌧️", "Heavy freezing rain"),
    71: ("🌨️", "Light snow"),
    73: ("🌨️", "Snow"),
    75: ("❄️", "Heavy snow"),
    77: ("🌨️", "Snow grains"),
    80: ("🌦️", "Light showers"),
    81: ("🌧️", "Showers"),
    82: ("⛈️", "Heavy showers"),
    85: ("🌨️", "Snow showers"),
    86: ("❄️", "Heavy snow showers"),
    95: ("⛈️", "Thunderstorm"),
    96: ("⛈️", "Thunderstorm with hail"),
    99: ("⛈️", "Severe thunderstorm with hail"),
}

def parse_options(text: str) -> list[str]:
    """Split "a, b, c" or "a or b or c" into a list of options."""
    parts = text.split(",") if "," in text else re.split(r"\s+or\s+", text, flags=re.IGNORECASE)
    return [p.strip() for p in parts if p.strip()]


def wmo(code: int | None) -> tuple[str, str]:
    return WMO.get(code, ("❔", "Unknown"))


class WeatherError(Exception):
    """A problem we can show to the user."""


async def fetch_weather(session: aiohttp.ClientSession, query: str) -> tuple[str, dict]:
    """Return (place name, forecast json) for a place name."""
    async with session.get(
        GEOCODE_URL, params={"name": query, "count": 1, "language": "en", "format": "json"}
    ) as r:
        r.raise_for_status()
        geo = await r.json()

    results = geo.get("results")
    if not results:
        raise WeatherError(f"I could not find a place called `{query}`.")
    place = results[0]
    parts = [place["name"], place.get("admin1"), place.get("country")]
    label = ", ".join(dict.fromkeys(p for p in parts if p))  # remove blanks and repeats

    params = {
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,"
        "wind_speed_10m,wind_gusts_10m,weather_code",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "wind_speed_unit": "mph",
        "timezone": "auto",
        "forecast_days": FORECAST_DAYS,
    }
    async with session.get(FORECAST_URL, params=params) as r:
        r.raise_for_status()
        return label, await r.json()


def weather_embed(label: str, data: dict) -> discord.Embed:
    cur = data["current"]
    icon, text = wmo(cur.get("weather_code"))

    e = discord.Embed(title=f"{icon} Weather: {label}", colour=discord.Colour.blue())
    e.description = (
        f"**{text}**, {cur['temperature_2m']:.0f}°C "
        f"(feels like {cur['apparent_temperature']:.0f}°C)\n"
        f"💨 {cur['wind_speed_10m']:.0f} mph"
        f" (gusts {cur['wind_gusts_10m']:.0f})  ·  "
        f"💧 {cur['relative_humidity_2m']:.0f}% humidity"
    )

    daily = data["daily"]
    lines = []
    for i, day in enumerate(daily["time"]):
        d_icon, _ = wmo(daily["weather_code"][i])
        name = "Today" if i == 0 else date.fromisoformat(day).strftime("%a")
        hi = daily["temperature_2m_max"][i]
        lo = daily["temperature_2m_min"][i]
        rain = daily["precipitation_probability_max"][i]
        rain_text = f" · 🌧️ {rain:.0f}%" if rain is not None else ""
        lines.append(f"{d_icon} **{name}** {hi:.0f}° / {lo:.0f}°{rain_text}")
    e.add_field(name="Forecast", value="\n".join(lines), inline=False)
    e.set_footer(text="Data: Open-Meteo.com")
    return e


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

    @app_commands.command(name="weather", description="Current weather and a short forecast")
    @app_commands.describe(location=f"Place name (default: {DEFAULT_LOCATION})")
    @app_commands.guilds(GUILD)
    async def weather(self, interaction: discord.Interaction, location: str | None = None) -> None:
        await interaction.response.defer(thinking=True)
        try:
            label, data = await fetch_weather(self.bot.session, location or DEFAULT_LOCATION)
        except WeatherError as exc:
            await interaction.followup.send(f"❌ {exc}")
            return
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            log.warning("Weather request failed: %s", exc)
            await interaction.followup.send(f"❌ Couldn't reach the weather service: `{exc}`")
            return
        await interaction.followup.send(embed=weather_embed(label, data))

    @app_commands.command(name="choose", description="Pick one option at random")
    @app_commands.describe(options='Options split by commas, e.g. "pizza, curry, tacos" (or "a or b")')
    @app_commands.guilds(GUILD)
    async def choose(self, interaction: discord.Interaction, options: app_commands.Range[str, 1, 500]) -> None:
        choices = parse_options(options)
        if len(choices) < 2:
            await interaction.response.send_message(
                "Give me at least two options to choose from, separated by commas or the word 'or'.",
                ephemeral=True,
            )
            return

        pick = discord.utils.escape_markdown(random.choice(choices))
        listed = discord.utils.escape_markdown(", ".join(choices))
        await interaction.response.send_message(
            f"🎲 I choose: **{pick}**\n-# From: {listed}",
            allowed_mentions=discord.AllowedMentions.none(),  # no @everyone or role pings
        )

async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(General(bot))
