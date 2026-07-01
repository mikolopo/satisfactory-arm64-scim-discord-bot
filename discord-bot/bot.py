import os, socket, struct, datetime, urllib.parse
import discord
from discord import app_commands
from discord.ext import tasks

TOKEN = os.environ["DISCORD_TOKEN"]
GUILD_ID = int(os.environ["GUILD_ID"])
SAVE_FILE = os.environ.get("SAVE_FILE", "/data/current.sav")
GAME_HOST = os.environ.get("GAME_HOST", "satisfactory-server")
GAME_PORT = int(os.environ.get("GAME_PORT", "7777"))
SAVE_URL = os.environ.get("SAVE_URL", "")
GAME_VERSION = os.environ.get("GAME_VERSION", "unknown")
REFRESH_SECONDS = int(os.environ.get("REFRESH_SECONDS", "30"))

SCIM_BASE = "https://satisfactory-calculator.com/en/interactive-map"

intents = discord.Intents.default()
client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)

status_message = None


def check_online(host, port, timeout=3):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def save_info(path):
    try:
        st = os.stat(path)
        return st.st_size / (1024 * 1024), datetime.datetime.fromtimestamp(st.st_mtime, tz=datetime.timezone.utc)
    except FileNotFoundError:
        return None, None


def _read_fstring(f):
    (length,) = struct.unpack("<i", f.read(4))
    if length == 0:
        return ""
    if length < 0:
        raw = f.read((-length) * 2)
        return raw[:-2].decode("utf-16-le", errors="replace")
    raw = f.read(length)
    return raw[:-1].decode("latin-1", errors="replace")


def parse_header(path):
    """Reads the uncompressed save header to pull play time and modded flag.
    Returns {} on any problem so the bot never breaks on a format change."""
    result = {}
    try:
        with open(path, "rb") as f:
            struct.unpack("<i", f.read(4))  # header version
            struct.unpack("<i", f.read(4))  # save version
            struct.unpack("<i", f.read(4))  # build version
            _read_fstring(f)                # map name
            _read_fstring(f)                # map options
            _read_fstring(f)                # session name
            (play_seconds,) = struct.unpack("<i", f.read(4))
            if 0 <= play_seconds <= 10_000_000:
                result["play_seconds"] = play_seconds

            # Best-effort deeper fields (layout can shift between versions).
            try:
                struct.unpack("<q", f.read(8))  # save datetime (ticks)
                f.read(1)                       # session visibility
                struct.unpack("<i", f.read(4))  # editor object version
                _read_fstring(f)                # mod metadata
                (is_modded,) = struct.unpack("<i", f.read(4))
                if is_modded in (0, 1):
                    result["modded"] = bool(is_modded)
            except Exception:
                pass
    except Exception:
        return {}
    return result


def human_playtime(seconds):
    if not seconds:
        return None
    h, rem = divmod(seconds, 3600)
    m = rem // 60
    if h:
        return f"{h}h {m}m"
    return f"{m}m"


def scim_link():
    if not SAVE_URL:
        return None
    return f"{SCIM_BASE}?url={urllib.parse.quote(SAVE_URL, safe='')}"


def build_embed():
    online = check_online(GAME_HOST, GAME_PORT)
    size_mb, mtime = save_info(SAVE_FILE)
    header = parse_header(SAVE_FILE)

    embed = discord.Embed(title="🏭 Satisfactory Server", color=0xE59500 if online else 0x808080)
    embed.add_field(name="Status", value="🟢 Online" if online else "🔴 Offline", inline=True)
    embed.add_field(name="Version", value=GAME_VERSION, inline=True)

    playtime = human_playtime(header.get("play_seconds"))
    if playtime:
        embed.add_field(name="Playtime", value=playtime, inline=True)
    if "modded" in header:
        embed.add_field(name="Modded", value="Yes" if header["modded"] else "No", inline=True)

    if mtime:
        embed.add_field(name="Last save", value=f"<t:{int(mtime.timestamp())}:R>", inline=True)
        embed.add_field(name="Size", value=f"{size_mb:.2f} MB", inline=True)
    else:
        embed.add_field(name="Save", value="no current.sav yet", inline=True)

    link = scim_link()
    if link:
        embed.add_field(name="🗺️ Live interactive map",
                        value=f"**[Open the interactive map]({link})**\nAlways loads the latest save.",
                        inline=False)

    embed.timestamp = datetime.datetime.now(tz=datetime.timezone.utc)
    return embed


@tasks.loop(seconds=REFRESH_SECONDS)
async def update_status():
    global status_message
    if status_message is None:
        return
    try:
        await status_message.edit(embed=build_embed())
    except discord.NotFound:
        print("Status message deleted externally; stopping updates.", flush=True)
        status_message = None
    except discord.HTTPException as e:
        print(f"Transient edit error: {e}", flush=True)


@update_status.before_loop
async def before_update():
    await client.wait_until_ready()


@client.event
async def on_ready():
    guild = discord.Object(id=GUILD_ID)
    tree.copy_global_to(guild=guild)
    await tree.sync(guild=guild)
    if not update_status.is_running():
        update_status.start()
    print(f"Logged in as {client.user}", flush=True)


@tree.command(name="satismapa", description="Live auto-updating Satisfactory server status and map", guild=discord.Object(id=GUILD_ID))
async def satismapa(interaction: discord.Interaction):
    global status_message

    if status_message is not None:
        try:
            await status_message.delete()
        except discord.HTTPException:
            pass
        status_message = None

    await interaction.response.send_message("✅ Live status panel created below.", ephemeral=True)
    status_message = await interaction.channel.send(embed=build_embed())


client.run(TOKEN)
