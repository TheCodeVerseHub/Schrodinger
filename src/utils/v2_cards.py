"""Shared Components V2 card builders.

Every card is a :class:`discord.ui.LayoutView` that holds one accent-colored
container. The layout is always the same:

    heading -> separator -> description -> fields -> image -> separator -> footer

Use ``card(...)`` when you just need a ready-to-send view. Use
``build_container(...)`` when you need to add your own items (for example a
select menu or buttons) before wrapping the container in a LayoutView.

Components V2 messages cannot include ``content`` or classic ``embeds``, so
always send these views with ``view=`` and never with ``embed=``.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

import discord

BRAND_COLOR = 0x5865F2
SUCCESS_COLOR = 0x57F287
ERROR_COLOR = 0xED4245
WARN_COLOR = 0xFEE75C
INFO_COLOR = BRAND_COLOR


def resolve_color(value: Any) -> discord.Color | None:
    """Accept a hex int, a ``#rrggbb`` string, or a ``discord.Color``."""
    if value is None:
        return None
    if isinstance(value, discord.Color):
        return value
    if isinstance(value, int):
        return discord.Color(value)
    if isinstance(value, str):
        try:
            return discord.Color(int(value.strip().lstrip("#"), 16))
        except ValueError:
            return None
    return None


def _normalize_fields(
    fields: Mapping[str, Any] | Iterable[Sequence[Any]] | None,
) -> list[tuple[str, str]]:
    """Return ``(name, value)`` pairs from a mapping or an iterable of tuples.

    Three-item tuples ``(name, value, inline)`` are accepted for old embed
    call sites; ``inline`` has no meaning in Components V2 and is ignored.
    """
    if not fields:
        return []
    items = fields.items() if isinstance(fields, Mapping) else fields
    pairs: list[tuple[str, str]] = []
    for item in items:
        if isinstance(item, str):
            continue
        if len(item) >= 2:
            pairs.append((str(item[0]), str(item[1])))
    return pairs


# Discord allows at most 4000 display characters across all items in one
# Components V2 message. Keep a small margin and trim long cards to fit.
_MAX_CARD_CHARS = 3900


def _truncate(text: str, limit: int) -> str:
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    if limit == 1:
        return "…"
    return text[: limit - 1] + "…"


def build_container(
    *,
    title: str | None = None,
    description: str | None = None,
    fields: Mapping[str, Any] | Iterable[Sequence[Any]] | None = None,
    footer: str | None = None,
    color: Any = BRAND_COLOR,
    thumbnail_url: str | None = None,
    image_url: str | None = None,
    image_description: str | None = None,
) -> discord.ui.Container:
    """Build one accent-colored container with the shared card layout."""
    accent = resolve_color(color) or discord.Color(BRAND_COLOR)
    container = discord.ui.Container(accent_color=accent)

    title_text = f"## {title}" if title else ""
    footer_text = f"*{footer}*" if footer else ""

    pairs = _normalize_fields(fields)
    desc_text = description or ""
    fields_text = "\n".join(f"**{name}:** {value}" for name, value in pairs)

    available = max(0, _MAX_CARD_CHARS - len(title_text) - len(footer_text))
    desc_text = _truncate(desc_text, 3000)
    fields_text = _truncate(fields_text, 3000)
    if len(desc_text) + len(fields_text) > available:
        if desc_text and fields_text:
            desc_text = _truncate(desc_text, max(0, available // 2))
            fields_text = _truncate(fields_text, max(0, available - len(desc_text)))
        elif desc_text:
            desc_text = _truncate(desc_text, available)
        else:
            fields_text = _truncate(fields_text, available)

    if title_text:
        container.add_item(discord.ui.TextDisplay(title_text))

    body_items: list[discord.ui.Item] = []
    if desc_text:
        body_items.append(discord.ui.TextDisplay(desc_text))
    if fields_text:
        body_items.append(discord.ui.TextDisplay(fields_text))

    if body_items:
        container.add_item(discord.ui.Separator())
        if thumbnail_url and desc_text:
            first = body_items.pop(0)
            container.add_item(
                discord.ui.Section(
                    first,
                    accessory=discord.ui.Thumbnail(
                        thumbnail_url, description=title or "Thumbnail"
                    ),
                )
            )
        for item in body_items:
            container.add_item(item)

    if image_url:
        container.add_item(
            discord.ui.MediaGallery(
                discord.MediaGalleryItem(
                    image_url, description=image_description or title
                )
            )
        )

    if footer_text:
        container.add_item(discord.ui.Separator())
        container.add_item(discord.ui.TextDisplay(footer_text))

    return container


def card(
    *,
    title: str | None = None,
    description: str | None = None,
    fields: Mapping[str, Any] | Iterable[Sequence[Any]] | None = None,
    footer: str | None = None,
    color: Any = BRAND_COLOR,
    thumbnail_url: str | None = None,
    image_url: str | None = None,
    image_description: str | None = None,
    timeout: float | None = None,
) -> discord.ui.LayoutView:
    """Return a LayoutView with one card container ready to send via ``view=``."""
    view = discord.ui.LayoutView(timeout=timeout)
    view.add_item(
        build_container(
            title=title,
            description=description,
            fields=fields,
            footer=footer,
            color=color,
            thumbnail_url=thumbnail_url,
            image_url=image_url,
            image_description=image_description,
        )
    )
    return view


def error_card(
    title: str,
    description: str,
    *,
    footer: str | None = None,
    timeout: float | None = None,
) -> discord.ui.LayoutView:
    return card(
        title=title,
        description=description,
        footer=footer,
        color=ERROR_COLOR,
        timeout=timeout,
    )


def success_card(
    title: str,
    description: str,
    *,
    footer: str | None = None,
    timeout: float | None = None,
) -> discord.ui.LayoutView:
    return card(
        title=title,
        description=description,
        footer=footer,
        color=SUCCESS_COLOR,
        timeout=timeout,
    )


def info_card(
    title: str,
    description: str,
    *,
    footer: str | None = None,
    timeout: float | None = None,
) -> discord.ui.LayoutView:
    return card(
        title=title,
        description=description,
        footer=footer,
        color=INFO_COLOR,
        timeout=timeout,
    )
