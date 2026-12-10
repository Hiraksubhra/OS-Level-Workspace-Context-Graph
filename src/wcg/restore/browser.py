"""Restore executor for browser tab groups."""

from __future__ import annotations

import dataclasses
import os
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence

from wcg.capture.browser import DEFAULT_DEVTOOLS_URL
from wcg.restore.planner import ACTION_OPEN_BROWSER, RestoreAction

TabOpener = Callable[[list[str]], bool]


def _default_tab_opener(urls: list[str], devtools_url: str) -> bool:
    if not urls:
        return True
    base = devtools_url.rstrip("/")
    opened_via_devtools = False
    for url in urls:
        encoded = urllib.parse.quote(url, safe=":/?&=#")
        req = urllib.request.Request(f"{base}/json/new?{encoded}", method="PUT")  # noqa: S310
        try:
            with urllib.request.urlopen(req, timeout=0.5):  # noqa: S310
                opened_via_devtools = True
        except (urllib.error.URLError, TimeoutError, OSError):
            break
    if opened_via_devtools:
        return True

    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False

    browser_bin = (
        shutil.which("google-chrome")
        or shutil.which("chromium")
        or shutil.which("chromium-browser")
        or shutil.which("xdg-open")
    )
    if browser_bin is None:
        return False
    for url in urls:
        subprocess.Popen(
            [browser_bin, url],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    return True


@dataclasses.dataclass(slots=True)
class BrowserRestoreResult:
    """Summary of browser tab restoration actions."""

    opened_urls: list[str] = dataclasses.field(default_factory=list)
    warnings: list[str] = dataclasses.field(default_factory=list)


class BrowserRestorer:
    """Reopens captured browser tab groups via DevTools or desktop browser."""

    def __init__(
        self,
        *,
        devtools_url: str = DEFAULT_DEVTOOLS_URL,
        opener: TabOpener | None = None,
    ) -> None:
        self._devtools_url = devtools_url
        self._opener = opener or (lambda urls: _default_tab_opener(urls, self._devtools_url))

    def apply(self, actions: Sequence[RestoreAction]) -> BrowserRestoreResult:
        """Execute `ACTION_OPEN_BROWSER` actions."""
        result = BrowserRestoreResult()
        for action in actions:
            if action.kind != ACTION_OPEN_BROWSER:
                continue
            urls: list[str] = []
            raw_groups = action.detail.get("tab_groups", [])
            if isinstance(raw_groups, list):
                for group in raw_groups:
                    if not isinstance(group, dict):
                        continue
                    tabs = group.get("tabs", [])
                    if isinstance(tabs, list):
                        for tab in tabs:
                            if isinstance(tab, dict) and isinstance(tab.get("url"), str):
                                urls.append(str(tab["url"]))
            if not urls:
                continue
            try:
                if self._opener(urls):
                    result.opened_urls.extend(urls)
                else:
                    result.warnings.append(
                        f"No browser launcher available to reopen {len(urls)} tab(s)"
                    )
            except OSError as exc:
                result.warnings.append(f"Failed to restore browser tabs: {exc}")
        return result
