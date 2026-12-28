"""Staff check-in cog.

Staff members check in with their first message of the day in a configured
channel. After the end-of-day hour (``CHECKIN_EOD_HOUR`` in the server
timezone ``CHECKIN_TIMEZONE``) their next message checks them out.

``/check-in <channel>`` (also ``?check-in``) saves the check-in channel for
the server. Only the bot owner and server administrators can use it.
``/check-in remove`` turns the feature off for the server.
"""
import logging
import sqlite3
from datetime import datetime
from typing import Optional
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import commands

from config import (
    AUTHORIZED_GUILD_IDS,
    BOT_OWNER_ID,
    CHECKIN_EOD_HOUR,
    CHECKIN_TIMEZONE,
    DATABASE_NAME,
    STAFF_ROLE_ID,
)

logger = logging.getLogger("codeverse.checkin")

CHECKIN_COLOR = 0x57F287
ERROR_COLOR = 0xED4245


class CheckIn(commands.Cog):
    """Daily staff check-in and check-out in configured channels."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._channels: dict[int, set[int]] = {}
        self._loaded = False

    # ------------------------------------------------------------------
    # Time helper
    # ------------------------------------------------------------------

    @staticmethod
    def _now() -> datetime:
        """Return the current time in the configured check-in timezone."""
        return datetime.now(ZoneInfo(CHECKIN_TIMEZONE))

    # ------------------------------------------------------------------
    # SQLite helpers
    # ------------------------------------------------------------------

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(DATABASE_NAME)

    def _ensure_table(self) -> None:
        conn = None
        try:
            conn = self._connect()
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS checkin_channels (
                    guild_id INTEGER NOT NULL,
                    channel_id INTEGER NOT NULL,
                    created_by INTEGER,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (guild_id, channel_id)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS staff_checkins (
                    guild_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    day TEXT NOT NULL,
                    checked_in_at DATETIME,
                    checked_out_at DATETIME,
                    UNIQUE (guild_id, user_id, day)
                )
                """
            )
            conn.commit()
        except Exception as e:
            logger.error("Failed to create check-in tables: %s", e)
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass

    def _load_channels(self) -> dict[int, set[int]]:
        channels: dict[int, set[int]] = {}
        conn = None
        try:
            conn = self._connect()
            rows = conn.execute(
                "SELECT guild_id, channel_id FROM checkin_channels"
            ).fetchall()
            for guild_id, channel_id in rows:
                channels.setdefault(int(guild_id), set()).add(int(channel_id))
        except Exception as e:
            logger.error("Failed to load check-in channels: %s", e)
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass
        return channels

    def _save_channel(self, guild_id: int, channel_id: int, created_by: int) -> None:
        conn = None
        try:
            conn = self._connect()
            conn.execute(
                """
                INSERT OR REPLACE INTO checkin_channels
                    (guild_id, channel_id, created_by, created_at)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (guild_id, channel_id, created_by),
            )
            conn.commit()
        except Exception as e:
            logger.error("Failed to save check-in channel: %s", e)
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass

    def _remove_channels(self, guild_id: int) -> None:
        conn = None
        try:
            conn = self._connect()
            conn.execute(
                "DELETE FROM checkin_channels WHERE guild_id = ?", (guild_id,)
            )
            conn.commit()
        except Exception as e:
            logger.error("Failed to remove check-in channels: %s", e)
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass

    def _get_record(
        self, guild_id: int, user_id: int, day: str
    ) -> Optional[tuple[Optional[str], Optional[str]]]:
        conn = None
        try:
            conn = self._connect()
            row = conn.execute(
                """
                SELECT checked_in_at, checked_out_at FROM staff_checkins
                WHERE guild_id = ? AND user_id = ? AND day = ?
                """,
                (guild_id, user_id, day),
            ).fetchone()
            if row is None:
                return None
            return (row[0], row[1])
        except Exception as e:
            logger.error("Failed to read check-in record: %s", e)
            return None
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass

    def _insert_checkin(
        self, guild_id: int, user_id: int, day: str, checked_in_at: str
    ) -> None:
        conn = None
        try:
            conn = self._connect()
            conn.execute(
                """
                INSERT OR IGNORE INTO staff_checkins
                    (guild_id, user_id, day, checked_in_at)
                VALUES (?, ?, ?, ?)
                """,
                (guild_id, user_id, day, checked_in_at),
            )
            conn.commit()
        except Exception as e:
            logger.error("Failed to save check-in: %s", e)
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass

    def _set_checkout(
        self, guild_id: int, user_id: int, day: str, checked_out_at: str
    ) -> None:
        conn = None
        try:
            conn = self._connect()
            conn.execute(
                """
                UPDATE staff_checkins SET checked_out_at = ?
                WHERE guild_id = ? AND user_id = ? AND day = ?
                """,
                (checked_out_at, guild_id, user_id, day),
            )
            conn.commit()
        except Exception as e:
            logger.error("Failed to save check-out: %s", e)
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

    # ------------------------------------------------------------------
    # Message listener
    # ------------------------------------------------------------------

    async def _send_card(self, message: discord.Message, title: str, description: str) -> None:
        from utils.v2_cards import card

        view = card(title=title, description=description, color=CHECKIN_COLOR)
        try:
            await message.channel.send(
                view=view, allowed_mentions=discord.AllowedMentions.none()
            )
        except discord.Forbidden:
            logger.error(
                "Missing Send Messages permission in check-in channel %s",
                message.channel.id,
            )
        except discord.HTTPException as e:
            logger.error("Failed to send check-in card: %s", e)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        guild = message.guild
        if guild is None or guild.id not in AUTHORIZED_GUILD_IDS:
            return
        if message.author.bot or message.webhook_id is not None:
            return

        author = message.author
        if isinstance(author, discord.Member):
            member = author
        else:
            member = guild.get_member(author.id)
        if member is None:
            return

        if not self._loaded:
            self._ensure_table()
            self._channels = self._load_channels()
            self._loaded = True

        if message.channel.id not in self._channels.get(guild.id, set()):
            return

        # Staff role must exist in the guild and the author must have it.
        if guild.get_role(STAFF_ROLE_ID) is None:
            return
        if not any(role.id == STAFF_ROLE_ID for role in member.roles):
            return

        now = self._now()
        day = now.date().isoformat()
        record = self._get_record(guild.id, member.id, day)

        if record is None:
            self._insert_checkin(guild.id, member.id, day, now.isoformat())
            await self._send_card(
                message, "Hello", f"Thank you for checking in, <@{member.id}>."
            )
            return

        checked_out_at = record[1]
        if checked_out_at is None and now.hour >= CHECKIN_EOD_HOUR:
            self._set_checkout(guild.id, member.id, day, now.isoformat())
            await self._send_card(
                message, "Goodbye", f"Thank you for checking out, <@{member.id}>."
            )

    # ------------------------------------------------------------------
    # Command
    # ------------------------------------------------------------------

    async def _send_ephemeral(
        self, ctx: commands.Context, title: str, description: str, color: int
    ) -> None:
        from utils.v2_cards import card

        await ctx.send(
            view=card(title=title, description=description, color=color),
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    async def _can_manage(self, ctx: commands.Context) -> bool:
        """Return True if the author is the bot owner or a server administrator."""
        if ctx.author.id == BOT_OWNER_ID:
            return True
        perms = getattr(ctx.author, "guild_permissions", None)
        return bool(perms and getattr(perms, "administrator", False))

    @commands.hybrid_command(
        name="check-in",
        description="Set the staff check-in channel for this server.",
    )
    @commands.guild_only()
    @app_commands.guild_only()
    @app_commands.describe(channel="Channel to use for staff check-in")
    async def check_in(
        self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None
    ):
        """Save the staff check-in channel for this server."""
        guild = ctx.guild
        if guild is None:
            await self._send_ephemeral(
                ctx,
                "Server Only",
                "This command can only be used in a server.",
                ERROR_COLOR,
            )
            return

        if not await self._can_manage(ctx):
            await self._send_ephemeral(
                ctx,
                "Not Permitted",
                "Only the bot owner and server administrators can use this command.",
                ERROR_COLOR,
            )
            return

        if channel is None:
            await self._send_ephemeral(
                ctx,
                "Missing Channel",
                "Provide a channel: `/check-in <channel>`.",
                ERROR_COLOR,
            )
            return

        target = channel
        if getattr(target, "guild", guild).id != guild.id:
            await self._send_ephemeral(
                ctx,
                "Invalid Channel",
                "That channel is not in this server.",
                ERROR_COLOR,
            )
            return

        self._ensure_table()
        self._save_channel(guild.id, target.id, ctx.author.id)
        self._channels.setdefault(guild.id, set()).add(target.id)

        await self._send_ephemeral(
            ctx,
            "Check-in Channel Saved",
            f"Staff messages in {target.mention} will now count as check-in and check-out.",
            CHECKIN_COLOR,
        )

    @commands.hybrid_command(
        name="check-in-remove",
        description="Turn off staff check-in for this server.",
    )
    @commands.guild_only()
    @app_commands.guild_only()
    async def check_in_remove(self, ctx: commands.Context):
        """Turn off staff check-in for this server."""
        guild = ctx.guild
        if guild is None:
            await self._send_ephemeral(
                ctx,
                "Server Only",
                "This command can only be used in a server.",
                ERROR_COLOR,
            )
            return

        if not await self._can_manage(ctx):
            await self._send_ephemeral(
                ctx,
                "Not Permitted",
                "Only the bot owner and server administrators can use this command.",
                ERROR_COLOR,
            )
            return

        self._ensure_table()
        self._remove_channels(guild.id)
        self._channels.pop(guild.id, None)
        await self._send_ephemeral(
            ctx,
            "Check-in Disabled",
            "Staff check-in is now turned off for this server.",
            CHECKIN_COLOR,
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(CheckIn(bot))
