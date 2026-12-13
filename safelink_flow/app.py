"""Flow Launcher wiring: one query handler that renders RowSpecs into Results."""
from __future__ import annotations

import asyncio
from typing import List, Optional

from pyflowlauncher import Command, Plugin, Result

from safelink_flow.logic import (
    RowSpec,
    SafelinkError,
    TTLCache,
    build_specs,
    error_specs,
    fetch_alt,
    hint_specs,
    normalize_url,
    resolve_base,
)

ICON = "Images/icon.png"

cache = TTLCache()
plugin = Plugin()


def _base() -> str:
    """The user's API base: Settings first, then SAFELINK_API_BASE, then the default."""
    settings = getattr(plugin, "settings", None) or {}
    return resolve_base(settings.get("api_base"))


def _command_for(spec: RowSpec) -> Optional[Command]:
    api = plugin.launcher.api
    if spec.action == "copy":
        return api.copy_to_clipboard(spec.params[0], True, False)
    if spec.action == "open":
        return api.open_url(spec.params[0])
    return None


def _render(spec: RowSpec) -> Result:
    row = Result(
        title=spec.title,
        subtitle=spec.subtitle,
        icon=ICON,
        score=spec.score,
        context_data=[_render(child) for child in spec.context] or None,
    )
    command = _command_for(spec)
    if command is not None:
        row.add_action(command)
    return row


@plugin.on_method
async def query(query: str) -> List[Result]:
    base = _base()
    url = normalize_url(query)
    if url is None:
        return [_render(spec) for spec in hint_specs(query, base)]

    key = base + "\n" + url          # per-instance cache: switching base must not serve stale rows
    payload = cache.get(key)
    if payload is None:
        try:
            payload = await asyncio.to_thread(fetch_alt, url, base)
        except SafelinkError as exc:
            return [_render(spec) for spec in error_specs(str(exc), base)]
        except Exception as exc:  # a handler that raises disables the plugin for the session
            return [_render(spec) for spec in error_specs("unexpected error (%s)" % exc, base)]
        cache.put(key, payload)
    return [_render(spec) for spec in build_specs(payload, base)]


def main() -> None:
    plugin.run()
