"""Shared Components V2 notification cards.

The function names keep the legacy ``*_embed`` suffix so existing call sites
do not break, but every builder now returns a ``discord.ui.LayoutView`` that
must be sent with ``view=`` (Components V2 messages cannot carry classic
embeds).

The cards use the shared layout from :mod:`utils.v2_cards` and keep the old
accent colors (orange for warnings, red for bans/errors, green for success,
blurple for neutral info).
"""

from datetime import datetime, timezone

import discord

from config import MODERATION_POINT_CAP, MODERATION_POINT_RESET_DAYS
from utils.v2_cards import BRAND_COLOR, card

OK_COLOR = 0x00FF00
WARN_COLOR = 0xF39C12
ERROR_COLOR = 0xFF0000
INFO_COLOR = BRAND_COLOR


def _stamp_card(*, title: str, description: str, color: int) -> discord.ui.LayoutView:
    """Card with the bot footer used by the generic error/success/info helpers."""
    timestamp = int(datetime.now(timezone.utc).timestamp())
    footer = f"CodeVerse Bot • <t:{timestamp}:f>"
    return card(title=title, description=description, footer=footer, color=color)


def create_points_embed(guild_name: str, points: int, reason: str, total_points: int) -> discord.ui.LayoutView:
    """Create a moderation points notification card."""
    return card(
        title="Moderation Notice",
        description=f"You have received **{points}** moderation points in **{guild_name}**.",
        fields=[
            ("Reason", reason),
            ("Current Points", f"{total_points}/{MODERATION_POINT_CAP}"),
            ("Points Reset", f"In {MODERATION_POINT_RESET_DAYS} days"),
        ],
        footer="Professional Moderation System",
        color=WARN_COLOR,
    )


def create_ban_embed(guild_name: str, reason: str) -> discord.ui.LayoutView:
    """Create an auto-ban notification card."""
    return card(
        title="Account Suspended",
        description=(
            f"You have been banned from **{guild_name}** for reaching "
            f"{MODERATION_POINT_CAP} moderation points."
        ),
        fields=[("Final Violation", reason)],
        footer="Professional Moderation System",
        color=ERROR_COLOR,
    )


def create_warning_embed(user: discord.Member, moderator: discord.Member, reason: str, points: int, total_points: int) -> discord.ui.LayoutView:
    """Create a warning notification card."""
    return card(
        title="User Warning Issued",
        fields=[
            ("User", user.mention),
            ("Moderator", moderator.mention),
            ("Reason", reason),
            ("Points Added", str(points)),
            ("Current Points", f"{total_points}/{MODERATION_POINT_CAP}"),
        ],
        color=WARN_COLOR,
    )


def create_kick_embed(user: discord.Member, moderator: discord.Member, reason: str) -> discord.ui.LayoutView:
    """Create a kick notification card."""
    return card(
        title="User Kicked",
        fields=[
            ("User", user.mention),
            ("Moderator", moderator.mention),
            ("Reason", reason),
        ],
        color=ERROR_COLOR,
    )


def create_ban_action_embed(user: discord.Member, moderator: discord.Member, reason: str) -> discord.ui.LayoutView:
    """Create a ban action notification card."""
    return card(
        title="User Banned",
        fields=[
            ("User", user.mention),
            ("Moderator", moderator.mention),
            ("Reason", reason),
        ],
        color=ERROR_COLOR,
    )


def create_unban_embed(user: discord.User, moderator: discord.Member, reason: str) -> discord.ui.LayoutView:
    """Create an unban notification card."""
    return card(
        title="User Unbanned",
        fields=[
            ("User", user.mention),
            ("Moderator", moderator.mention),
            ("Reason", reason),
        ],
        color=OK_COLOR,
    )


def create_purge_embed(amount: int, moderator: discord.Member, target_user: discord.Member | None = None) -> discord.ui.LayoutView:
    """Create a purge notification card."""
    fields = [("Amount", str(amount)), ("Moderator", moderator.mention)]
    if target_user:
        fields.append(("Target User", target_user.mention))
    return card(title="Messages Purged", fields=fields, color=0x0000FF)


def create_lockdown_embed(channel: discord.TextChannel, moderator: discord.Member) -> discord.ui.LayoutView:
    """Create a lockdown notification card."""
    return card(
        title="Channel Locked",
        fields=[("Channel", channel.mention), ("Moderator", moderator.mention)],
        color=ERROR_COLOR,
    )


def create_unlock_embed(channel: discord.TextChannel, moderator: discord.Member) -> discord.ui.LayoutView:
    """Create an unlock notification card."""
    return card(
        title="Channel Unlocked",
        fields=[("Channel", channel.mention), ("Moderator", moderator.mention)],
        color=OK_COLOR,
    )


def create_slowmode_embed(channel: discord.TextChannel, moderator: discord.Member, seconds: int) -> discord.ui.LayoutView:
    """Create a slowmode notification card."""
    return card(
        title="Slowmode Updated",
        fields=[
            ("Channel", channel.mention),
            ("Delay", f"{seconds} seconds"),
            ("Moderator", moderator.mention),
        ],
        color=0x0000FF,
    )


def create_points_check_embed(user: discord.Member, points: int) -> discord.ui.LayoutView:
    """Create a points check card."""
    status = "Good Standing" if points < 50 else "Warning" if points < 80 else "Critical"
    return card(
        title="Moderation Points",
        fields=[
            ("User", user.mention),
            ("Current Points", f"{points}/{MODERATION_POINT_CAP}"),
            ("Status", status),
        ],
        color=0x0000FF,
    )


def create_points_cleared_embed(user: discord.Member, moderator: discord.Member, old_points: int, reason: str) -> discord.ui.LayoutView:
    """Create a points cleared notification card."""
    return card(
        title="Points Cleared",
        fields=[
            ("User", user.mention),
            ("Previous Points", str(old_points)),
            ("Moderator", moderator.mention),
            ("Reason", reason),
        ],
        color=OK_COLOR,
    )


def create_error_embed(title: str, description: str) -> discord.ui.LayoutView:
    """Create an error card."""
    return _stamp_card(title=title, description=description, color=ERROR_COLOR)


def create_success_embed(title: str, description: str) -> discord.ui.LayoutView:
    """Create a success card."""
    return _stamp_card(title=title, description=description, color=OK_COLOR)


def create_info_embed(title: str, description: str) -> discord.ui.LayoutView:
    """Create an info card."""
    return _stamp_card(title=title, description=description, color=INFO_COLOR)
