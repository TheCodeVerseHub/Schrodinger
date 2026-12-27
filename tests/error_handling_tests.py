"""Regression tests for the global error handlers.

These lock in the Phase 1 fix: the prefix-command error handler in
``events.message_handler`` used to be dead code (its ``hasattr(ctx.command,
'on_error')`` guard always returned early in discord.py 2.x), and app-command
errors were never surfaced at all (the tree's default ``on_error`` only logs).

The tests run without a Discord connection and without pytest-asyncio:
contexts/interactions are minimal stand-ins with the attributes the handlers
touch, and coroutines are driven with ``asyncio.run``.
"""

import asyncio
import logging
from types import SimpleNamespace

import discord
import bot as bot_module
from discord.ext import commands

from events.message_handler import MessageHandler, build_error_embed
from bot import CodeVerseTree


def run(coro):
    """Drive a coroutine synchronously (tests are sync by design)."""
    return asyncio.run(coro)


def make_command(has_error_handler: bool = False):
    cmd = SimpleNamespace(qualified_name="testcmd", name="testcmd")
    cmd.has_error_handler = lambda: has_error_handler
    return cmd


def view_text(view) -> str:
    """Collect all TextDisplay content from a Components V2 view."""
    return "\n".join(
        child.content
        for child in view.walk_children()
        if isinstance(child, discord.ui.TextDisplay)
    )


def make_ctx(interaction=None):
    sent = []

    async def send(view=None, embed=None, **kwargs):
        sent.append((view or embed, kwargs))

    ctx = SimpleNamespace(
        command=make_command(),
        cog=None,
        guild=SimpleNamespace(id=123456),
        interaction=interaction,
        send=send,
    )
    ctx.sent = sent
    return ctx


def make_interaction(done: bool = False, command=None):
    calls: dict = {"followup": [], "response": []}

    response = SimpleNamespace()
    response.is_done = lambda: done
    response.send_message = _record_async(calls["response"])

    followup = SimpleNamespace()
    followup.send = _record_async(calls["followup"])

    interaction = SimpleNamespace(
        command=command or make_command(),
        response=response,
        followup=followup,
    )
    interaction.calls = calls
    return interaction


def _record_async(store):
    async def record(view=None, embed=None, **kwargs):
        store.append((view or embed, kwargs))

    return record


def make_handler():
    return MessageHandler(bot=None)


def make_tree():
    """Build a CodeVerseTree without running its __init__ (which needs a real
    client with ``http`` and ``_connection`` attributes). ``on_error`` only
    touches the interaction, so a bare instance is enough."""
    tree = object.__new__(CodeVerseTree)
    return tree


# --------------------------------------------------------------------------
# Prefix-command error handler (events.message_handler.MessageHandler)
# --------------------------------------------------------------------------


def test_prefix_handler_does_not_short_circuit():
    """The old `hasattr(ctx.command, 'on_error')` guard made this dead code.

    A MissingPermissions error must actually reach the user.
    """
    ctx = make_ctx()
    run(make_handler().on_command_error(ctx, commands.MissingPermissions(["kick_members"])))

    assert ctx.sent, "expected an error card to be sent"
    view, _ = ctx.sent[0]
    assert "<:redtick:1529045360742502481> Missing Permissions" in view_text(view)


def test_prefix_handler_ignores_command_not_found():
    ctx = make_ctx()
    run(make_handler().on_command_error(ctx, commands.CommandNotFound("?nope")))

    assert ctx.sent == []


def test_prefix_handler_shows_cooldown_retry_time():
    ctx = make_ctx()
    run(make_handler().on_command_error(ctx, commands.CommandOnCooldown(1, 3.0, commands.BucketType.user)))

    assert ctx.sent
    view, _ = ctx.sent[0]
    text = view_text(view)
    assert "⏰ Command on Cooldown" in text
    assert "3.0" in text


def test_prefix_handler_logs_unexpected_errors(caplog):
    ctx = make_ctx()
    with caplog.at_level(logging.ERROR, logger="events.message_handler"):
        run(make_handler().on_command_error(ctx, RuntimeError("boom")))

    assert ctx.sent
    view, _ = ctx.sent[0]
    assert "<:redtick:1529045360742502481> An Error Occurred" in view_text(view)
    assert any("Unhandled error in testcmd" in r.message for r in caplog.records)


def test_prefix_handler_skips_commands_with_local_error_handler():
    ctx = make_ctx()
    ctx.command = make_command(has_error_handler=True)
    run(make_handler().on_command_error(ctx, commands.MissingPermissions(["kick_members"])))

    assert ctx.sent == []


def test_prefix_handler_replies_via_interaction_followup():
    interaction = make_interaction(done=True)
    ctx = make_ctx(interaction=interaction)
    run(make_handler().on_command_error(ctx, commands.MissingPermissions(["kick_members"])))

    assert interaction.calls["followup"], "expected an ephemeral followup"
    view, kwargs = interaction.calls["followup"][0]
    assert "<:redtick:1529045360742502481> Missing Permissions" in view_text(view)
    assert kwargs.get("ephemeral") is True


# --------------------------------------------------------------------------
# App-command error handler (CodeVerseTree.on_error)
# --------------------------------------------------------------------------


def test_tree_on_error_sends_ephemeral_cooldown_embed():
    import discord

    tree = make_tree()
    interaction = make_interaction(done=False)

    run(
        tree.on_error(
            interaction,
            discord.app_commands.CommandOnCooldown(
                discord.app_commands.Cooldown(1, 4.5), 4.5
            ),
        )
    )

    assert interaction.calls["response"], "expected a response send"
    view, kwargs = interaction.calls["response"][0]
    text = view_text(view)
    assert "⏰ Command on Cooldown" in text
    assert "4.5" in text
    assert kwargs.get("ephemeral") is True


def test_tree_on_error_does_nothing_when_already_responded():
    import discord

    tree = make_tree()
    interaction = make_interaction(done=True)

    run(
        tree.on_error(
            interaction,
            discord.app_commands.MissingPermissions(["manage_messages"]),
        )
    )

    assert interaction.calls["response"] == []
    assert interaction.calls["followup"] == []


def test_tree_on_error_sends_permission_embed():
    import discord

    tree = make_tree()
    interaction = make_interaction(done=False)

    run(
        tree.on_error(
            interaction,
            discord.app_commands.MissingPermissions(["manage_messages"]),
        )
    )

    assert interaction.calls["response"]
    view, kwargs = interaction.calls["response"][0]
    assert "<:redtick:1529045360742502481> Missing Permissions" in view_text(view)
    assert kwargs.get("ephemeral") is True


# --------------------------------------------------------------------------
# Shared embed builder
# --------------------------------------------------------------------------


def test_build_error_embed_prefix_and_app_permission_errors_share_title():
    import discord

    prefix = run(build_error_embed(SimpleNamespace(), commands.MissingPermissions(["x"]), make_command()))
    app = run(
        build_error_embed(
            SimpleNamespace(), discord.app_commands.MissingPermissions(["x"]), make_command()
        )
    )
    expected = "<:redtick:1529045360742502481> Missing Permissions"
    assert expected in view_text(prefix)
    assert expected in view_text(app)


def test_interaction_check_allows_public_ticket_and_verify_components(monkeypatch):
    class FakeMember:
        def __init__(self):
            self.id = 999
            self.roles = []

    calls = []

    async def fake_reply(interaction, **kwargs):
        calls.append(kwargs)

    monkeypatch.setattr(bot_module, "safe_interaction_reply", fake_reply)
    monkeypatch.setattr(bot_module.discord, "Member", FakeMember)

    bot = object.__new__(bot_module.CodeVerseBot)
    interaction = SimpleNamespace(
        guild=SimpleNamespace(id=bot_module.AUTHORIZED_SERVERS[0]),
        user=FakeMember(),
        type=bot_module.discord.InteractionType.component,
        data={"custom_id": "welcome_verify"},
    )

    assert run(bot.interaction_check(interaction)) is True
    assert calls == []


def test_interaction_check_blocks_non_public_unauthorized_components(monkeypatch):
    class FakeMember:
        def __init__(self):
            self.id = 999
            self.roles = []

    calls = []

    async def fake_reply(interaction, **kwargs):
        calls.append(kwargs)

    monkeypatch.setattr(bot_module, "safe_interaction_reply", fake_reply)
    monkeypatch.setattr(bot_module.discord, "Member", FakeMember)

    bot = object.__new__(bot_module.CodeVerseBot)
    interaction = SimpleNamespace(
        guild=SimpleNamespace(id=bot_module.AUTHORIZED_SERVERS[0]),
        user=FakeMember(),
        type=bot_module.discord.InteractionType.application_command,
        data={},
    )

    assert run(bot.interaction_check(interaction)) is False
    assert calls and calls[0].get("ephemeral") is True
