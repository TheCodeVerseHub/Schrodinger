"""Tests for the staff check-in cog."""

import asyncio
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import discord

import commands.checkin as checkin_mod
from commands.checkin import CheckIn

GUILD_ID = 1410939321812258928  # default authorized guild
CHANNEL_ID = 555
STAFF_ROLE_ID = checkin_mod.STAFF_ROLE_ID
TZ = ZoneInfo("Asia/Kolkata")


def run(coro):
    return asyncio.run(coro)


def card_text(view) -> str:
    return "\n".join(
        child.content
        for child in view.walk_children()
        if isinstance(child, discord.ui.TextDisplay)
    )


class FakeRole:
    def __init__(self, role_id):
        self.id = role_id


class FakeMember:
    def __init__(self, member_id=1, *, staff=True, bot=False, administrator=False):
        self.id = member_id
        self.bot = bot
        self.roles = [FakeRole(STAFF_ROLE_ID)] if staff else []
        self.guild_permissions = SimpleNamespace(administrator=administrator)


class FakeChannel:
    def __init__(self, channel_id=CHANNEL_ID):
        self.id = channel_id
        self.mention = f"<#{channel_id}>"
        self.sent = []
        self.send = AsyncMock(side_effect=self._send)

    async def _send(self, *args, **kwargs):
        self.sent.append(kwargs)


class FakeGuild:
    def __init__(self, guild_id=GUILD_ID, *, has_staff_role=True, members=()):
        self.id = guild_id
        self._role = FakeRole(STAFF_ROLE_ID) if has_staff_role else None
        self._members = list(members)

    def get_role(self, role_id):
        if self._role is not None and role_id == STAFF_ROLE_ID:
            return self._role
        return None

    def get_member(self, user_id):
        return next((m for m in self._members if m.id == user_id), None)


class FakeMessage:
    def __init__(self, author, guild, channel, *, webhook_id=None):
        self.author = author
        self.guild = guild
        self.channel = channel
        self.webhook_id = webhook_id
        self.id = 42


def make_cog(tmp_path, monkeypatch, *, channels=None):
    monkeypatch.setattr(checkin_mod, "DATABASE_NAME", str(tmp_path / "test.db"))
    bot = SimpleNamespace(user=SimpleNamespace(id=999))
    cog = CheckIn(bot=bot)
    cog._ensure_table()
    selected = list(channels or [CHANNEL_ID])
    for channel_id in selected:
        cog._save_channel(GUILD_ID, channel_id, 1)
    cog._channels = {GUILD_ID: set(selected)}
    cog._loaded = True
    return cog


def set_time(cog, hour, minute=0, day=5):
    cog._now = lambda: datetime(2026, 1, day, hour, minute, tzinfo=TZ)


def test_first_message_sends_checkin_card_and_saves_row(tmp_path, monkeypatch):
    cog = make_cog(tmp_path, monkeypatch)
    set_time(cog, 10)
    member = FakeMember(1)
    channel = FakeChannel()

    run(cog.on_message(FakeMessage(member, FakeGuild(members=[member]), channel)))

    assert len(channel.sent) == 1
    text = card_text(channel.sent[0]["view"])
    assert "Hello" in text
    assert "Thank you for checking in, <@1>." in text
    mentions = channel.sent[0]["allowed_mentions"]
    assert not (mentions.everyone or mentions.users or mentions.roles)

    record = cog._get_record(GUILD_ID, 1, "2026-01-05")
    assert record is not None
    assert record[0] is not None
    assert record[1] is None


def test_second_message_before_eod_sends_nothing(tmp_path, monkeypatch):
    cog = make_cog(tmp_path, monkeypatch)
    set_time(cog, 10)
    member = FakeMember(1)
    channel = FakeChannel()

    run(cog.on_message(FakeMessage(member, FakeGuild(members=[member]), channel)))
    set_time(cog, 15)
    run(cog.on_message(FakeMessage(member, FakeGuild(members=[member]), channel)))

    assert len(channel.sent) == 1


def test_message_after_eod_sends_checkout_once(tmp_path, monkeypatch):
    cog = make_cog(tmp_path, monkeypatch)
    set_time(cog, 10)
    member = FakeMember(1)
    channel = FakeChannel()

    run(cog.on_message(FakeMessage(member, FakeGuild(members=[member]), channel)))
    set_time(cog, 18, 30)
    run(cog.on_message(FakeMessage(member, FakeGuild(members=[member]), channel)))

    assert len(channel.sent) == 2
    text = card_text(channel.sent[1]["view"])
    assert "Goodbye" in text
    assert "Thank you for checking out, <@1>." in text
    assert cog._get_record(GUILD_ID, 1, "2026-01-05")[1] is not None

    run(cog.on_message(FakeMessage(member, FakeGuild(members=[member]), channel)))
    assert len(channel.sent) == 2


def test_non_staff_bot_and_webhook_get_no_reply(tmp_path, monkeypatch):
    cog = make_cog(tmp_path, monkeypatch)
    set_time(cog, 10)
    channel = FakeChannel()

    run(cog.on_message(FakeMessage(FakeMember(1, staff=False), FakeGuild(), channel)))
    run(cog.on_message(FakeMessage(FakeMember(2, bot=True), FakeGuild(), channel)))
    run(
        cog.on_message(
            FakeMessage(FakeMember(3), FakeGuild(), channel, webhook_id=123)
        )
    )

    assert channel.sent == []
    assert cog._get_record(GUILD_ID, 1, "2026-01-05") is None


def test_message_in_other_channel_gets_no_reply(tmp_path, monkeypatch):
    cog = make_cog(tmp_path, monkeypatch)
    set_time(cog, 10)
    channel = FakeChannel(channel_id=999)

    run(cog.on_message(FakeMessage(FakeMember(1), FakeGuild(), channel)))

    assert channel.sent == []


def test_missing_staff_role_in_guild_ignored(tmp_path, monkeypatch):
    cog = make_cog(tmp_path, monkeypatch)
    set_time(cog, 10)
    channel = FakeChannel()

    run(
        cog.on_message(
            FakeMessage(FakeMember(1), FakeGuild(has_staff_role=False), channel)
        )
    )

    assert channel.sent == []


def test_checkout_works_after_restart(tmp_path, monkeypatch):
    cog = make_cog(tmp_path, monkeypatch)
    set_time(cog, 10)
    member = FakeMember(1)
    channel = FakeChannel()
    guild = FakeGuild(members=[member])
    run(cog.on_message(FakeMessage(member, guild, channel)))

    # New cog instance loads state from the database.
    monkeypatch.setattr(checkin_mod, "DATABASE_NAME", str(tmp_path / "test.db"))
    restarted = CheckIn(bot=SimpleNamespace(user=SimpleNamespace(id=999)))
    run(restarted.cog_load())
    set_time(restarted, 19)

    channel2 = FakeChannel()
    run(restarted.on_message(FakeMessage(member, guild, channel2)))

    assert len(channel2.sent) == 1
    assert "Goodbye" in card_text(channel2.sent[0]["view"])


def test_staff_role_lost_after_checkin_ignored(tmp_path, monkeypatch):
    cog = make_cog(tmp_path, monkeypatch)
    set_time(cog, 10)
    channel = FakeChannel()
    member = FakeMember(1)
    guild = FakeGuild(members=[member])
    run(cog.on_message(FakeMessage(member, guild, channel)))
    set_time(cog, 19)
    member.roles = []
    run(cog.on_message(FakeMessage(member, guild, channel)))

    assert len(channel.sent) == 1
