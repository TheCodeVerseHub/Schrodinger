"""Tests for the honeypot channel cog."""

import asyncio
from types import SimpleNamespace

import discord

from commands.honeypot import Honeypot, build_honeypot_card


def run(coro):
    return asyncio.run(coro)


def card_text(view) -> str:
    return "\n".join(
        child.content
        for child in view.walk_children()
        if isinstance(child, discord.ui.TextDisplay)
    )


class FakeMember:
    def __init__(self, member_id=1, *, administrator=False, manage_guild=False):
        self.id = member_id
        self.guild_permissions = SimpleNamespace(
            administrator=administrator, manage_guild=manage_guild
        )
        self.kicked = []

    async def kick(self, *, reason=None):
        self.kicked.append(reason)


class FakeMessage:
    def __init__(self, author, guild, channel_id=555):
        self.author = author
        self.guild = guild
        self.channel = SimpleNamespace(id=channel_id)
        self.id = 42
        self.deleted = False

    async def delete(self):
        self.deleted = True


def make_cog():
    cog = Honeypot(bot=SimpleNamespace(user=SimpleNamespace(id=999)))
    cog._channels = {555}
    cog._loaded = True
    return cog


def make_guild(owner_id=10, members=None):
    members = members or []
    return SimpleNamespace(
        id=777,
        owner_id=owner_id,
        get_member=lambda uid: next((m for m in members if m.id == uid), None),
    )


def test_honeypot_card_text_and_title():
    view = build_honeypot_card()
    text = card_text(view)
    assert "DONOT SEND MESSAGE HERE" in text
    assert "immediate kick" in text
    assert "automated spam bots" in text
    assert "no moderator will help you" in text
    assert "<#1516539384436883538>" not in text
    assert "<#1516539384436883537>" in text
    assert "THIS CHANNEL IS A TRAP." in text


def test_normal_member_is_kicked_and_message_deleted():
    member = FakeMember(1)
    guild = make_guild(members=[member])
    message = FakeMessage(member, guild)
    cog = make_cog()

    run(cog.on_message(message))

    assert message.deleted is True
    assert len(member.kicked) == 1


def test_exempt_members_are_not_kicked():
    for kwargs in (
        {"administrator": True},
        {"manage_guild": True},
    ):
        member = FakeMember(2, **kwargs)
        guild = make_guild(owner_id=10, members=[member])
        message = FakeMessage(member, guild)
        cog = make_cog()

        run(cog.on_message(message))

        assert member.kicked == []
        assert message.deleted is False


def test_server_owner_is_not_kicked():
    owner = FakeMember(10)
    guild = make_guild(owner_id=10, members=[owner])
    message = FakeMessage(owner, guild)
    cog = make_cog()

    run(cog.on_message(message))

    assert owner.kicked == []
    assert message.deleted is False


def test_message_outside_honeypot_is_ignored():
    member = FakeMember(3)
    guild = make_guild(members=[member])
    message = FakeMessage(member, guild, channel_id=888)
    cog = make_cog()

    run(cog.on_message(message))

    assert member.kicked == []
    assert message.deleted is False
