"""Pure helpers: URL normalisation, row specs, TTL cache, API access."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_BASE = "https://safelink.mouadlotfi.com"
USER_AGENT = "SafelinkFlow/1.1 (Flow Launcher plugin)"


class SafelinkError(Exception):
    """Any failure talking to the Safelink API."""


def normalize_base(value: Optional[str]) -> str:
    """Turn the settings value into a usable base URL, falling back to the default.

    Accepts "safelink.example.com", "https://mirror.lan/safelink/" and rejects
    anything that is not an http(s) host.
    """
    candidate = (value or "").strip()
    if not candidate or any(ch.isspace() for ch in candidate):
        return DEFAULT_BASE
    if "://" not in candidate:
        candidate = "https://" + candidate
    parsed = urllib.parse.urlsplit(candidate)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return DEFAULT_BASE
    return candidate.rstrip("/")


def resolve_base(value: Optional[str] = None) -> str:
    """Settings value first, then the SAFELINK_API_BASE override, then the default."""
    if (value or "").strip():
        return normalize_base(value)
    return normalize_base(os.environ.get("SAFELINK_API_BASE", ""))


def site_link(base: str) -> str:
    """Base URL as a browser-openable link."""
    return base.rstrip("/") + "/"


def normalize_url(text: str) -> Optional[str]:
    """Return a fetchable http(s) URL, or None when the text is not URL-like.

    The API answers 400 for a URL without a scheme, so the scheme is added here.
    """
    candidate = (text or "").strip().strip("\"'")
    if not candidate or any(ch.isspace() for ch in candidate):
        return None
    if "://" not in candidate:
        candidate = "https://" + candidate
    parsed = urllib.parse.urlsplit(candidate)
    if parsed.scheme not in ("http", "https"):
        return None
    host = parsed.hostname or ""
    if "." not in host and host != "localhost":
        return None
    return candidate


def count_removed(original: str, cleaned: str) -> int:
    """How many query-parameter values the API dropped."""
    before = urllib.parse.parse_qs(urllib.parse.urlsplit(original).query, keep_blank_values=True)
    after = urllib.parse.parse_qs(urllib.parse.urlsplit(cleaned).query, keep_blank_values=True)
    return sum(len(values) for key, values in before.items() if key not in after)


@dataclass(frozen=True)
class RowSpec:
    """A Flow row before it is turned into a Result object."""

    title: str
    subtitle: str
    score: int
    action: Optional[str] = None          # "copy" | "open" | None
    params: Tuple[str, ...] = ()
    context: Tuple["RowSpec", ...] = ()


def hint_specs(text: str, base: str = DEFAULT_BASE) -> List[RowSpec]:
    link = site_link(base)
    return [
        RowSpec(
            title="Clean a URL with Safelink",
            subtitle="Type a URL after 'sl' - e.g. sl example.com/?utm_source=newsletter",
            score=100,
        ),
        RowSpec(title="Open Safelink", subtitle=link, score=10, action="open", params=(link,)),
    ]


def error_specs(message: str, base: str = DEFAULT_BASE) -> List[RowSpec]:
    link = site_link(base)
    return [
        RowSpec(
            title="Safelink: " + message,
            subtitle="Enter opens " + link,
            score=100,
            action="open",
            params=(link,),
        )
    ]


def build_specs(payload: Dict[str, Any], base: str = DEFAULT_BASE) -> List[RowSpec]:
    link = site_link(base)
    original = str(payload.get("original") or "")
    cleaned = str(payload.get("cleaned") or original)
    alternative = payload.get("alternative")
    service = payload.get("service")

    removed = count_removed(original, cleaned)
    if removed:
        note = "removed %d tracking parameter%s" % (removed, "" if removed == 1 else "s")
    else:
        note = "already clean"

    cleaned_row = RowSpec(
        title=cleaned,
        subtitle="Enter copies the cleaned URL - " + note,
        score=100,
        action="copy",
        params=(cleaned,),
        context=(
            RowSpec(title="Open cleaned URL", subtitle=cleaned, score=100,
                    action="open", params=(cleaned,)),
            RowSpec(title="Copy original URL", subtitle=original, score=90,
                    action="copy", params=(original,)),
            RowSpec(title="Open Safelink", subtitle=link, score=80,
                    action="open", params=(link,)),
        ),
    )

    specs = [cleaned_row]
    if alternative:
        alt = str(alternative)
        specs.append(
            RowSpec(
                title=alt,
                subtitle="Enter copies the %s alternative" % (service or "private"),
                score=95,
                action="copy",
                params=(alt,),
                context=(
                    RowSpec(title="Open alternative in browser", subtitle=alt, score=100,
                            action="open", params=(alt,)),
                    RowSpec(title="Open Safelink", subtitle=link, score=80,
                            action="open", params=(link,)),
                ),
            )
        )
    return specs


class TTLCache:
    """Small in-process cache so typing one URL costs one API call, not one per keystroke."""

    def __init__(self, ttl: float = 300.0, max_entries: int = 64, clock=time.monotonic):
        self._ttl = ttl
        self._max = max_entries
        self._clock = clock
        self._data: Dict[str, Tuple[float, Dict[str, Any]]] = {}

    def get(self, key: str) -> Optional[Dict[str, Any]]:
        item = self._data.get(key)
        if item is None:
            return None
        stored_at, value = item
        if self._clock() - stored_at > self._ttl:
            del self._data[key]
            return None
        return value

    def put(self, key: str, value: Dict[str, Any]) -> None:
        if key not in self._data and len(self._data) >= self._max:
            oldest = min(self._data, key=lambda k: self._data[k][0])
            del self._data[oldest]
        self._data[key] = (self._clock(), value)


def fetch_alt(url: str, base: Optional[str] = None, timeout: float = 4.0) -> Dict[str, Any]:
    """GET /api/alt - one call returns the cleaned URL *and* the alternative.

    urllib wraps a socket timeout in URLError, so both cases are handled in one
    except block and the reason decides the message.
    """
    request = urllib.request.Request(
        "%s/api/alt?%s" % (resolve_base(base), urllib.parse.urlencode({"url": url})),
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode("utf-8", "replace")).get("error", "")
        except Exception:
            detail = ""
        raise SafelinkError(detail or "HTTP %d" % exc.code) from exc
    except TimeoutError as exc:
        raise SafelinkError("timed out") from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise SafelinkError("timed out") from exc
        raise SafelinkError("service unreachable") from exc
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise SafelinkError("unreadable response") from exc
    if not isinstance(payload, dict):
        raise SafelinkError("unreadable response")
    return payload
