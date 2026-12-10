"""Browser tab collector using the Chromium/Chrome DevTools HTTP endpoint."""

from __future__ import annotations

import dataclasses
import json
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any

from wcg.errors import CaptureError
from wcg.models import BrowserState, BrowserTab, BrowserTabGroup

DEFAULT_DEVTOOLS_URL = "http://127.0.0.1:9222"


def _default_fetch_json(url: str, timeout_s: float) -> Any:
    with urllib.request.urlopen(url, timeout=timeout_s) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8"))


@dataclasses.dataclass(slots=True)
class BrowserCollector:
    """Collects open browser tabs from a running Chromium/Chrome DevTools debug port."""

    devtools_url: str = DEFAULT_DEVTOOLS_URL
    browser_name: str = "chrome"
    timeout_s: float = 0.5
    fetcher: Callable[[str, float], Any] = _default_fetch_json
    name: str = "browser"

    def collect(self) -> list[BrowserState]:
        """Query `/json/list` on the DevTools port; returns `[]` if port is closed."""
        endpoint = f"{self.devtools_url.rstrip('/')}/json/list"
        try:
            entries = self.fetcher(endpoint, self.timeout_s)
        except (urllib.error.URLError, TimeoutError, OSError):
            return []
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CaptureError(self.name, f"Invalid DevTools JSON response: {exc}") from exc

        if not isinstance(entries, list):
            raise CaptureError(self.name, "Expected list from DevTools /json/list")

        tabs: list[BrowserTab] = []
        for item in entries:
            if not isinstance(item, Mapping):
                continue
            if item.get("type") != "page":
                continue
            url = item.get("url")
            if not isinstance(url, str) or not url.startswith(("http://", "https://")):
                continue
            title = item.get("title")
            tabs.append(
                BrowserTab(
                    url=url,
                    title=str(title) if isinstance(title, str) else "",
                )
            )

        if not tabs:
            return []
        return [
            BrowserState(
                browser=self.browser_name,
                tab_groups=[BrowserTabGroup(group_id="default", title="Open Tabs", tabs=tabs)],
            )
        ]
