"""Unit tests for editor/browser capture/restore adapters and WcgDaemon."""

from __future__ import annotations

import json
import pathlib
import socket
import tempfile

import pytest

from wcg.capture.browser import BrowserCollector
from wcg.capture.editor import EditorCollector
from wcg.config import WcgConfig
from wcg.daemon import WcgDaemon
from wcg.ipc.client import IpcClient
from wcg.models import BrowserTab, BrowserTabGroup, EditorFile
from wcg.restore.browser import BrowserRestorer
from wcg.restore.editor import EditorRestorer
from wcg.restore.planner import ACTION_OPEN_BROWSER, ACTION_OPEN_EDITOR, RestoreAction


def test_editor_collector_reads_state_file_fallback(tmp_path: pathlib.Path) -> None:
    state_file = tmp_path / "editor_state.json"
    state_file.write_text(
        json.dumps(
            {
                "editors": [
                    {
                        "editor": "vscode",
                        "workspace_folders": ["/home/dev/app"],
                        "open_files": [{"path": "/home/dev/app/main.py", "line": 12, "column": 4}],
                        "active_file": "/home/dev/app/main.py",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    collector = EditorCollector(
        socket_path=tmp_path / "missing.sock",
        state_file=state_file,
    )
    editors = collector.collect()
    assert len(editors) == 1
    assert editors[0].open_files == [
        EditorFile(path="/home/dev/app/main.py", line=12, column=4, is_dirty=False)
    ]


def test_browser_collector_filters_page_http_tabs() -> None:
    fake_devtools = [
        {"type": "page", "url": "https://docs.python.org/3.12/", "title": "Python Docs"},
        {"type": "page", "url": "chrome://settings/", "title": "Settings"},
        {"type": "service_worker", "url": "https://example.com/sw.js", "title": "SW"},
    ]
    collector = BrowserCollector(fetcher=lambda _url, _t: fake_devtools)
    browsers = collector.collect()
    assert len(browsers) == 1
    tabs = browsers[0].tab_groups[0].tabs
    assert tabs == [BrowserTab(url="https://docs.python.org/3.12/", title="Python Docs")]


def test_editor_and_browser_restorers_invoke_openers(tmp_path: pathlib.Path) -> None:
    opened_editor: list[tuple[list[str], list[dict[str, object]]]] = []
    ed_res = EditorRestorer(
        socket_path=tmp_path / "missing.sock",
        opener=lambda folders, files: opened_editor.append((folders, files)) or True,
    ).apply(
        [
            RestoreAction(
                kind=ACTION_OPEN_EDITOR,
                target="vscode",
                stage="editor",
                detail={
                    "workspace_folders": ["/tmp/ws"],
                    "open_files": [{"path": "/tmp/ws/a.py", "line": 5, "column": 2}],
                },
            )
        ]
    )
    assert ed_res.restored == ["vscode"]
    assert opened_editor[0][0] == ["/tmp/ws"]

    opened_urls: list[str] = []
    br_res = BrowserRestorer(opener=lambda urls: opened_urls.extend(urls) or True).apply(
        [
            RestoreAction(
                kind=ACTION_OPEN_BROWSER,
                target="chrome",
                stage="browser",
                detail={
                    "tab_groups": [
                        BrowserTabGroup(
                            group_id="g1",
                            tabs=[BrowserTab(url="http://localhost:8080")],
                        ).to_dict()
                    ]
                },
            )
        ]
    )
    assert br_res.opened_urls == ["http://localhost:8080"]
    assert opened_urls == ["http://localhost:8080"]


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="AF_UNIX unavailable")
def test_daemon_roundtrip_editor_push_and_restore() -> None:
    with tempfile.TemporaryDirectory(prefix="wcg-d-") as tmp_dir:
        sock = pathlib.Path(tmp_dir) / "wcg.sock"
        state_file = pathlib.Path(tmp_dir) / "editor_state.json"
        cfg = WcgConfig(db_path=pathlib.Path(tmp_dir) / "wcg.db", socket_path=sock)

        with WcgDaemon(cfg, editor_state_file=state_file):
            client = IpcClient(sock)
            resp = client.request(
                "editor.push_state",
                {
                    "editors": [
                        {
                            "editor": "vscode",
                            "workspace_folders": ["/work/demo"],
                            "open_files": [{"path": "/work/demo/app.py", "line": 3, "column": 1}],
                        }
                    ]
                },
            )
            assert resp.ok is True

            editors = EditorCollector(socket_path=sock, state_file=state_file).collect()
            assert len(editors) == 1
            assert editors[0].workspace_folders == ["/work/demo"]

            ed_res = EditorRestorer(socket_path=sock).apply(
                [
                    RestoreAction(
                        kind=ACTION_OPEN_EDITOR,
                        target="vscode",
                        stage="editor",
                        detail={
                            "workspace_folders": ["/work/demo"],
                            "open_files": [{"path": "/work/demo/app.py", "line": 3, "column": 1}],
                        },
                    )
                ]
            )
            assert ed_res.restored == ["vscode"]
            polled = client.request("editor.poll_restore")
            assert polled.ok is True
            assert polled.payload["open_files"][0]["path"] == "/work/demo/app.py"
