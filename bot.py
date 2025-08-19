from aiohttp import web
from pymongo import MongoClient
import os
import asyncio
import discord
from discord.ext import commands
from discord import app_commands

TOKEN = os.environ.get("DISCORD_TOKEN")

QUEUE_CHANNEL_ID = 1397618355413848168
QUEUE_STATUS_ROLE_ID = 1391704818526978090

STICKY_CHANNEL_ID = 1390525752671338496
STICKY_COLOR_HEX = "#000000"

MONGO_URI = os.environ.get("MONGO_URI")
client = MongoClient(MONGO_URI)
db = client["ruled"]
cards_col = db["ruled"]

STAMP_IMAGES = [
    "https://media.discordapp.net/attachments/1404430604098867260/1405558308948938772/Untitled252_20250814102521.png",
    "https://media.discordapp.net/attachments/1404430604098867260/1405558309318299668/Untitled252_20250814102535.png",
    "https://media.discordapp.net/attachments/1404430604098867260/1405558309594861659/Untitled252_20250814102548.png",
    "https://media.discordapp.net/attachments/1404430604098867260/1405558309892919367/Untitled252_20250814102601.png",
    "https://media.discordapp.net/attachments/1404430604098867260/1405558310287052950/Untitled252_20250814102615.png",
    "https://media.discordapp.net/attachments/1404430604098867260/1405558310584844288/Untitled252_20250814102624.png",
    "https://media.discordapp.net/attachments/1404430604098867260/1405558310916063344/Untitled252_20250814102632.png",
    "https://media.discordapp.net/attachments/1404430604098867260/1405558311243485214/Untitled252_20250814102639.png"
]

MAX_PUNCHES = len(STAMP_IMAGES) - 1

def get_user_punches(user_id: int) -> int:
    doc = cards_col.find_one({"_id": user_id})
    return doc["punches"] if doc else 0

def add_punch(user_id: int) -> int:
    result = cards_col.find_one_and_update(
        {"_id": user_id},
        {"$inc": {"punches": 1}},
        upsert=True,
        return_document=True
    )
    punches = min(result["punches"], MAX_PUNCHES)
    cards_col.update_one({"_id": user_id}, {"$set": {"punches": punches}})
    return punches

def set_punches(user_id: int, amount: int):
    punches = max(0, min(amount, MAX_PUNCHES))
    cards_col.update_one({"_id": user_id}, {"$set": {"punches": punches}}, upsert=True)
    return punches

intents = discord.Intents.default()
intents.message_content = True
intents.guilds = True
intents.members = True

bot = commands.Bot(command_prefix="!", intents=intents)

sticky_messages: dict[int, int] = {}

VOUCH_TEXT = (
    "<:black_cross:1400647432118992917>          **vouch format**\n\n"
    "<:emoji_103:1405340597224738916> vouch <@843238650703249419> (what you recieved and additional feedback)\n\n"
    "<:emoji_103:1405340597224738916> always credit /ruled when uploading"
)

PAYMENT_TEXT = (
    "<:black_cross:1400647432118992917> **payment** \n\n"
    "<:ruled_pp:1407406242690895882> **paypal:** https://www.paypal.me/ruledugc\n"
    "<:emoji_103:1405340597224738916> **__fnf only__**\n\n"
    "<:ruled_ca:1407406316028170381> **cashapp:** https://cash.app/$ruledugc\n\n"
    "<:emoji_103:1405340597224738916> send a screenshot after you send the money\n"
    "<:emoji_103:1405340597224738916> make sure to send the correct amount"
)

BREAK_LINE = "͝   ͝   ͝   ͝   ͝   ͝   ͝   ͝   ͝   ͝   ͝   ͝   ͝   ͝   ͝   ͝   ͝   ͝   ͝   ͝   ͝   ͝   ͝   ͝"

def build_queue_message(customer, ticket, payment, fastpass, status=""):
    return (
        "<:black_cross:1400647432118992917>  **ding ding new order**\n\n"
        f"꒰ <:emoji_103:1405340597224738916> customer : {customer.mention}\n"
        f"꒰ <:emoji_103:1405340597224738916> ticket : {ticket.mention}\n"
        f"꒰ <:emoji_103:1405340597224738916> payment : {payment}\n"
        f"꒰ <:emoji_103:1405340597224738916> fastpass : {'yes' if fastpass else 'no'}\n\n"
        f"{BREAK_LINE}\n\n"
        f"<a:black_bats:1400647430093148323>     status : {status}"
    )

class QueueStatusView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(QueueStatusSelect())


class QueueStatusSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="noted", value="noted"),
            discord.SelectOption(label="working on", value="working on"),
            discord.SelectOption(label="completed", value="completed"),
        ]
        super().__init__(
            placeholder="status…",
            min_values=1,
            max_values=1,
            options=options,
            custom_id="queue_status_select",
        )

    async def callback(self, interaction: discord.Interaction):
        if not any(r.id == QUEUE_STATUS_ROLE_ID for r in getattr(interaction.user, "roles", [])):
            await interaction.response.send_message("You don't have permission to change the status.", ephemeral=True)
            return

        new_status = self.values[0]

        lines = interaction.message.content.splitlines()
        for i, line in enumerate(lines):
            if "status :" in line:
                lines[i] = f"<a:black_bats:1400647430093148323>     status : **{new_status}**"
                break
        else:
            lines.append(f"<a:black_bats:1400647430093148323>     status : **{new_status}**")

        updated_content = "\n".join(lines)
        await interaction.message.edit(content=updated_content, view=self.view)

async def send_or_refresh_sticky(channel: discord.TextChannel):
    prev_id = sticky_messages.get(channel.id)
    if prev_id:
        try:
            msg = await channel.fetch_message(prev_id)
            await msg.delete()
        except:
            pass

    embed = discord.Embed(description=VOUCH_TEXT, color=discord.Color.from_str(STICKY_COLOR_HEX))
    new_msg = await channel.send(embed=embed)
    sticky_messages[channel.id] = new_msg.id


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    if message.channel.id == STICKY_CHANNEL_ID:
        try:
            await send_or_refresh_sticky(message.channel)
        except Exception:
            pass

    await bot.process_commands(message)

@bot.tree.command(name="queue", description="add an order to the queue")
@app_commands.describe(
    customer="select the customer",
    payment="payment method",
    fastpass="yes/no",
)
async def queue_cmd(
    interaction: discord.Interaction,
    customer: discord.Member,
    payment: str,
    fastpass: bool = False,
):
    await interaction.response.defer(ephemeral=True)

    queue_ch = interaction.guild.get_channel(QUEUE_CHANNEL_ID)
    if not isinstance(queue_ch, discord.TextChannel):
        await interaction.followup.send("Queue channel not found.", ephemeral=True)
        return

    ticket = interaction.channel

    content = build_queue_message(customer, ticket, payment, fastpass, status="")
    view = QueueStatusView()
    await queue_ch.send(content=content, view=view)

    await interaction.followup.send(
        f"order added to queue! {queue_ch.mention}.", ephemeral=False
    )

@bot.tree.command(name="pay", description="send payment information")
async def payment_cmd(interaction: discord.Interaction):
    embed = discord.Embed(description=PAYMENT_TEXT, color=discord.Color.from_str(STICKY_COLOR_HEX))
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="punch", description="add a punch to a user's loyalty card")
@app_commands.describe(user="user to give a punch to")
async def punch_cmd(interaction: discord.Interaction, user: discord.Member):
    punches = add_punch(user.id)
    await interaction.response.send_message(
        f"added a punch for {user.mention}, they now have **{punches}/{MAX_PUNCHES} punches**!",
        ephemeral=False
    )

@bot.tree.command(name="set", description="set a user's punches to a number")
@app_commands.describe(user="user to set punches for", amount="number of punches")
async def set_cmd(interaction: discord.Interaction, user: discord.Member, amount: int):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("you are not allowed to use this command.", ephemeral=True)
        return
    punches = set_punches(user.id, amount)
    await interaction.response.send_message(
        f"set punches for {user.mention} to **{punches}/{MAX_PUNCHES}**",
        ephemeral=True
    )

@bot.tree.command(name="card", description="view your loyalty card")
async def card_cmd(interaction: discord.Interaction, user: discord.Member | None = None):
    target = interaction.user
    punches = get_user_punches(target.id)

    if punches == 0:
        await interaction.response.send_message(f"you don't have a loyalty card yet.", ephemeral=True)
        return

    img_url = STAMP_IMAGES[punches - 1]
    embed = discord.Embed(title=f"{target.name}'s Loyalty Card <:01bat:1404806277896339516>", color=0x000000)
    embed.set_image(url=img_url)
    embed.set_footer(text=f"Punches: {punches}/{MAX_PUNCHES}")

    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.event
async def on_ready():
    bot.add_view(QueueStatusView())
    try:
        await bot.tree.sync()
    except Exception as e:
        print("Slash sync failed:", e)

    for guild in bot.guilds:
        ch = guild.get_channel(STICKY_CHANNEL_ID)
        if isinstance(ch, discord.TextChannel):
            try:
                await send_or_refresh_sticky(ch)
            except Exception as e:
                print("Sticky init error:", e)

    print(f"Logged in as {bot.user} ({bot.user.id})")

async def handle(request):
    return web.Response(text="Bot is running")

port = int(os.getenv("PORT", 8080))
app = web.Application()
app.add_routes([web.get('/', handle)])

async def main():
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, '0.0.0.0', port)
    await site.start()
    print(f"Web server running on port {port}")

    await bot.start(os.getenv("DISCORD_TOKEN"))

asyncio.run(main())