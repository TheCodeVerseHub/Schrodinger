"""Tests for text-channel and legacy-thread ticket transcripts."""

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import discord
import pytest

from commands.thread import ThreadCloser
from commands.tickets import Tickets


def run(coro):
    return asyncio.run(coro)


class FakeAttachment:
    def __init__(self, url: str):
        self.url = url


class FakeAuthor:
    def __init__(self, name: str):
        self.display_name = name


class FakeMessage:
    def __init__(self, content: str, author: str = "user", attachments=None):
        self.created_at = datetime.now(timezone.utc)
        self.content = content
        self.author = FakeAuthor(author)
        self.attachments = attachments or []


class FakeThread:
    def __init__(self, messages):
        self.id = 55
        self.name = "ticket-thread"
        self.guild = None
        self._messages = messages

    async def history(self, limit=None, oldest_first=True):
        for message in self._messages:
            yield message


class FakeLogChannel:
    def __init__(self):
        self.sent = []

    async def send(self, **kwargs):
        self.sent.append(kwargs)


@pytest.fixture(params=["text-channel", "legacy-thread"])
def send_transcript(request):
    if request.param == "text-channel":
        cog = Tickets.__new__(Tickets)
        send = cog._generate_transcript
    else:
        cog = ThreadCloser(bot=SimpleNamespace())
        send = cog._generate_thread_transcript

    return cog, send


def test_transcript_is_visible_in_ticket_log_channel(send_transcript):
    thread = FakeThread(
        [
            FakeMessage("hello"),
            FakeMessage("with file", attachments=[FakeAttachment("https://example.com/file.txt")]),
        ]
    )
    log_channel = FakeLogChannel()
    guild = SimpleNamespace(
        id=123,
        get_channel=lambda cid: log_channel if cid == 999 else None,
        text_channels=[],
    )
    thread.guild = guild

    cog, send = send_transcript
    cog._get_ticket_log_channel = lambda g: log_channel

    transcript = run(send(thread, ticket_id=7))

    assert transcript is not None
    assert "Ticket #7 Transcript" in transcript
    assert "hello" in transcript
    assert "https://example.com/file.txt" in transcript
    assert log_channel.sent
    sent = log_channel.sent[0]
    view = sent["view"]
    text = "\n".join(
        child.content
        for child in view.walk_children()
        if isinstance(child, discord.ui.TextDisplay)
    )
    assert "Ticket #7 Transcript" in text
    assert sent["file"].filename == "ticket-7-transcript.txt"
    assert [
        child.media.url for child in view.walk_children() if isinstance(child, discord.ui.File)
    ] == [f"attachment://{sent['file'].filename}"]


@pytest.mark.parametrize("has_log_channel", [False, True])
def test_transcript_reports_failure_if_file_was_not_uploaded(send_transcript, has_log_channel):
    async def fail_upload(**kwargs):
        raise RuntimeError("Upload rejected")

    thread = FakeThread([FakeMessage("hello")])
    thread.guild = SimpleNamespace(id=123)
    cog, send = send_transcript
    cog._get_ticket_log_channel = lambda g: (
        SimpleNamespace(send=fail_upload) if has_log_channel else None
    )

    assert run(send(thread, ticket_id=7)) is None

