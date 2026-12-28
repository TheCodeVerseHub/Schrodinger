"""Honeypot channel cog.

The bot owner can mark a channel as a honeypot with /honeypot. The bot posts
a warning card in that channel. Any member who sends a message there is kicked,
except the server owner and members with Manage Server or Administrator.
Messages in a honeypot channel are deleted first.
"""
import logging
import sqlite3
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from config import BOT_OWNER_ID
from utils.database import DATABASE_NAME
from utils.v2_cards import card

from .logging.events.moderation import HONEYPOT_KICK_REASON

logger = logging.getLogger("codeverse.honeypot")

HONEYPOT_COLOR = 0xED4245
HONEYPOT_TITLE = "DONOT SEND MESSAGE HERE"
HONEYPOT_DESCRIPTION = (
    "Sending a message in this channel will result in an immediate kick from the server.\n\n"
    "This channel is a trap. It exists to catch automated spam bots before they can "
    "post in the real chat channels.\n\n"
    "If you sent a message here by accident, remember that no moderator will help you. "
    "You are fully responsible for that. Have some presence of mind and do not text here.\n\n"
    "If you are still unverified and you can see this channel, go to "
    "<#1516539384436883537> to verify and get access to the real chat channels.\n\n"
    "**THIS CHANNEL IS A TRAP.**"
)


def build_honeypot_card() -> discord.ui.LayoutView:
    """Build the warning card posted inside a honeypot channel."""
    return card(
        title=HONEYPOT_TITLE,
        description=HONEYPOT_DESCRIPTION,
        footer="Honeypot Channel",
        color=HONEYPOT_COLOR,
    )


class Honeypot(commands.Cog):
    """Honeypot channels that kick normal members who send messages."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._channels: set[int] = set()
        self._loaded = False

    def _ensure_table(self) -> None:
        conn = None
        try:
            conn = sqlite3.connect(DATABASE_NAME)
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS honeypot_channels (
                    guild_id INTEGER NOT NULL,
                    channel_id INTEGER NOT NULL,
                    created_by INTEGER,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (guild_id, channel_id)
                )
                """
            )
            conn.commit()
        except Exception as e:
            logger.error("Failed to create honeypot table: %s", e)
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass

    def _load_channels(self) -> set[int]:
        conn = None
        try:
            conn = sqlite3.connect(DATABASE_NAME)
            rows = conn.execute("SELECT channel_id FROM honeypot_channels").fetchall()
            return {int(row[0]) for row in rows}
        except Exception as e:
            logger.error("Failed to load honeypot channels: %s", e)
            return set()
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass

    def _save_channel(self, guild_id: int, channel_id: int, created_by: int) -> None:
        conn = None
        try:
            conn = sqlite3.connect(DATABASE_NAME)
            conn.execute(
                """
                INSERT OR REPLACE INTO honeypot_channels (guild_id, channel_id, created_by)
                VALUES (?, ?, ?)
                """,
                (guild_id, channel_id, created_by),
            )
            conn.commit()
        except Exception as e:
            logger.error("Failed to save honeypot channel: %s", e)
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass

    async def cog_load(self) -> None:
        self._ensure_table()
        self._channels = self._load_channels()
        self._loaded = True

    @staticmethod
    def _is_exempt(member: discord.Member, guild: discord.Guild) -> bool:
        """Return True for the server owner and members who can manage the server."""
        if member.id == guild.owner_id:
            return True
        perms = member.guild_permissions
        return bool(perms.administrator or perms.manage_guild)

    async def _kick_honeypot_message(self, message: discord.Message) -> None:
        guild = message.guild
        if guild is None:
            return

        author = message.author
        bot_user = self.bot.user
        if author.id == getattr(bot_user, "id", None):
            return

        # The author must be a guild member and must not be exempt.
        member: Optional[discord.Member]
        if isinstance(author, discord.Member):
            member = author
        else:
            member = guild.get_member(author.id)
        if member is not None and self._is_exempt(member, guild):
            return

        # Remove the message first so it never stays visible.
        try:
            await message.delete()
        except discord.Forbidden:
            logger.warning(
                "Missing Manage Messages permission to delete honeypot message %s in channel %s",
                message.id,
                message.channel.id,
            )
        except discord.HTTPException as e:
            logger.debug("Could not delete honeypot message %s: %s", message.id, e)

        if member is None:
            logger.info(
                "Honeypot message from non-member %s (%s) in channel %s; no kick possible",
                author,
                author.id,
                message.channel.id,
            )
            return

        try:
            await member.kick(reason=HONEYPOT_KICK_REASON)
            logger.info(
                "Kicked %s (%s) for messaging in honeypot channel %s (guild %s)",
                member,
                member.id,
                message.channel.id,
                guild.id,
            )
        except discord.Forbidden:
            logger.warning(
                "Missing permissions or role hierarchy blocked honeypot kick of %s (%s) in guild %s",
                member,
                member.id,
                guild.id,
            )
        except discord.HTTPException as e:
            logger.error("Failed to kick %s from honeypot: %s", member.id, e)
        else:
            logging_cog = self.bot.get_cog("LoggingCog")
            if logging_cog is not None and bot_user is not None:
                await logging_cog.log_mod_action(
                    "KICK",
                    user_id=member.id,
                    guild_id=guild.id,
                    moderator_id=bot_user.id,
                    reason=f"Sent a message in honeypot channel <#{message.channel.id}>",
                    channel_id=message.channel.id,
                )

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None:
            return
        if not self._loaded:
            self._ensure_table()
            self._channels = self._load_channels()
            self._loaded = True
        if message.channel.id not in self._channels:
            return
        await self._kick_honeypot_message(message)

    @commands.hybrid_command(
        name="honeypot",
        description="Post a honeypot trap card in a channel and kick normal members who talk there.",
    )
    @commands.guild_only()
    @app_commands.guild_only()
    @app_commands.describe(channel="Channel to turn into a honeypot")
    async def honeypot(self, ctx: commands.Context, channel: discord.TextChannel):
        """Set a channel as a honeypot and post the trap card there."""
        if ctx.author.id != BOT_OWNER_ID:
            await ctx.send(
                view=card(
                    title="Not Permitted",
                    description="Only the bot owner can use this command.",
                    color=HONEYPOT_COLOR,
                ),
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return

        if ctx.guild is None:
            await ctx.send(
                view=card(
                    title="Server Only",
                    description="This command can only be used in a server.",
                    color=HONEYPOT_COLOR,
                ),
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return

        view = build_honeypot_card()
        try:
            await channel.send(
                view=view,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.Forbidden:
            await ctx.send(
                view=card(
                    title="Missing Permissions",
                    description=f"I do not have permission to send messages in {channel.mention}.",
                    color=HONEYPOT_COLOR,
                ),
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return
        except discord.HTTPException as e:
            await ctx.send(
                view=card(
                    title="Failed to Create Honeypot",
                    description=f"Could not send the trap card: {e}",
                    color=HONEYPOT_COLOR,
                ),
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return

        self._ensure_table()
        self._save_channel(ctx.guild.id, channel.id, ctx.author.id)
        self._channels.add(channel.id)

        await ctx.send(
            view=card(
                title="Honeypot Active",
                description=(
                    f"{channel.mention} is now a honeypot channel. "
                    "Normal members who send a message there are kicked. "
                    "The server owner, administrators and members with Manage Server are exempt."
                ),
                footer="Honeypot Channel",
                color=0x57F287,
            ),
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(Honeypot(bot))
