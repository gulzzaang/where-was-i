import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = str(REPO / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import herdr_setup  # noqa: E402


SKIP_STATUS_MSG = "상태줄 자리를 못 찾아 사용량 칸은 건너뜀"


def _git(cwd, *args):
    res = subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout.strip()


def _expected_status_row(orig_id="status", orig_size=None):
    return {
        "id": orig_id,
        "type": "row",
        "size": {"px": 28} if orig_size is None else orig_size,
        "children": [
            {"id": "status-main", "type": "block", "content": {"mod": "workspace-status"}, "size": {"px": 470}},
            {"id": "status-usage", "type": "block", "content": {"mod": "here-usage"}, "size": {"weight": 1}},
        ],
    }


def _layout_with_status(status_block=None, with_panel=False, merged_agents=False):
    agents_mod = "here-agents" if merged_agents else "agents"
    work_children = [{"id": "main", "type": "block", "content": {"mod": "terminal"}}]
    if with_panel:
        work_children.append({"id": "here", "type": "block", "content": {"mod": "here"}})
    children = [
        {
            "id": "sidebar-lists",
            "children": [
                {"id": "spaces", "type": "block", "content": {"mod": "spaces"}},
                {"id": "agents", "type": "block", "content": {"mod": agents_mod}, "size": {"weight": 1}},
            ],
        },
        {"id": "work-body", "children": work_children},
    ]
    if status_block is not None:
        children.append(status_block)
    return {"id": "root", "children": children}


class UsageConstantsTests(unittest.TestCase):
    def test_usage_constants_defined(self):
        self.assertEqual(herdr_setup.USAGE_SRC, os.path.join(herdr_setup.REPO, "herdr-mod", "here-usage"))
        self.assertEqual(herdr_setup.USAGE_DST, os.path.join(herdr_setup.APP, "mods", "here-usage"))


class UseUsageStatusTests(unittest.TestCase):
    def test_replaces_workspace_status_with_row_and_keeps_id_and_size(self):
        status = {
            "id": "status",
            "type": "block",
            "size": {"px": 28},
            "content": {"mod": "workspace-status"},
        }
        layout = _layout_with_status(status_block=status)

        res = herdr_setup.use_usage_status(layout)

        self.assertEqual(res, "changed")
        self.assertEqual(layout["children"][-1], _expected_status_row("status", {"px": 28}))
        # 다른 형제 노드는 건드리지 않는다
        self.assertEqual(layout["children"][0]["id"], "sidebar-lists")
        self.assertEqual(layout["children"][1]["id"], "work-body")

    def test_preserves_custom_id_and_size_on_workspace_status(self):
        status = {
            "id": "bottom-status-bar",
            "type": "block",
            "size": {"px": 32},
            "content": {"mod": "workspace-status"},
        }
        layout = {
            "id": "root",
            "children": [
                {"id": "work-body", "children": [{"id": "main", "type": "block", "content": {"mod": "terminal"}}]},
                {"id": "footer-wrap", "type": "column", "children": [status]},
            ],
        }

        res = herdr_setup.use_usage_status(layout)

        self.assertEqual(res, "changed")
        self.assertEqual(
            layout["children"][1]["children"][0],
            _expected_status_row("bottom-status-bar", {"px": 32}),
        )

    def test_second_call_returns_exists_and_leaves_layout_unchanged(self):
        status = {
            "id": "status",
            "type": "block",
            "size": {"px": 28},
            "content": {"mod": "workspace-status"},
        }
        layout = _layout_with_status(status_block=status)

        first = herdr_setup.use_usage_status(layout)
        self.assertEqual(first, "changed")
        after_first = json.dumps(layout, sort_keys=True, ensure_ascii=False)

        second = herdr_setup.use_usage_status(layout)
        self.assertEqual(second, "exists")
        self.assertEqual(json.dumps(layout, sort_keys=True, ensure_ascii=False), after_first)

    def test_existing_cli_usage_block_returns_exists_without_modifying_layout(self):
        layout = _layout_with_status(
            status_block={
                "id": "status",
                "type": "block",
                "size": {"px": 28},
                "content": {"mod": "workspace-status"},
            }
        )
        layout["children"].append(
            {"id": "custom-usage", "type": "block", "content": {"mod": "here-usage"}, "size": {"px": 200}}
        )
        before = json.dumps(layout, sort_keys=True, ensure_ascii=False)

        res = herdr_setup.use_usage_status(layout)

        self.assertEqual(res, "exists")
        self.assertEqual(json.dumps(layout, sort_keys=True, ensure_ascii=False), before)

    def test_without_workspace_status_or_cli_usage_returns_no_host_and_unchanged(self):
        layout = _layout_with_status(status_block=None)
        before = json.dumps(layout, sort_keys=True, ensure_ascii=False)

        res = herdr_setup.use_usage_status(layout)

        self.assertEqual(res, "no-host")
        self.assertEqual(json.dumps(layout, sort_keys=True, ensure_ascii=False), before)

    def test_appends_usage_block_to_work_column_when_workspace_status_missing(self):
        # Herdr 0.1.21 기본 레이아웃: workspace-status 가 없으면 work column 맨 끝에 here-usage 블록을 붙인다
        layout = {
            "id": "root",
            "type": "row",
            "children": [
                {"id": "sidebar", "type": "column", "children": []},
                {
                    "id": "work",
                    "type": "column",
                    "children": [
                        {"id": "tabs", "type": "block", "size": {"px": 46}, "content": {"mod": "sheet-tabs"}},
                        {"id": "work-body", "type": "row", "children": [{"id": "main", "type": "block"}]},
                        {"id": "work-bottom", "type": "row", "size": {"px": 8}, "children": []},
                    ],
                },
            ],
        }
        expected_block = {
            "id": "status-usage",
            "type": "block",
            "size": {"px": 26},
            "content": {"mod": "here-usage"},
        }

        first = herdr_setup.use_usage_status(layout)
        self.assertEqual(first, "changed")
        work_children = layout["children"][1]["children"]
        self.assertEqual(len(work_children), 4)
        self.assertEqual([c["id"] for c in work_children], ["tabs", "work-body", "work-bottom", "status-usage"])
        self.assertEqual(work_children[-1], expected_block)
        after_first = json.dumps(layout, sort_keys=True, ensure_ascii=False)

        second = herdr_setup.use_usage_status(layout)
        self.assertEqual(second, "exists")
        self.assertEqual(len(layout["children"][1]["children"]), 4)
        self.assertEqual(json.dumps(layout, sort_keys=True, ensure_ascii=False), after_first)


class InstallUsageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wwi-install-usage-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

        self.home = Path(self.tmp) / "home"
        self.trash = self.home / ".Trash"
        self.app_dir = self.home / ".config" / "herdr-app"
        self.layouts_dir = self.app_dir / "layouts"
        self.claude_dir = self.home / ".claude"
        self.trash.mkdir(parents=True)
        self.layouts_dir.mkdir(parents=True)
        self.claude_dir.mkdir(parents=True)

        self.panel_src = Path(self.tmp) / "panel-src"
        self.agents_src = Path(self.tmp) / "agents-src"
        self.usage_src = Path(self.tmp) / "usage-src"
        for d in (self.panel_src, self.agents_src, self.usage_src):
            d.mkdir()
        (self.panel_src / "mod.json").write_text('{"place":"none"}', encoding="utf-8")
        (self.panel_src / "main.js").write_text('const P = "__WWI_PMAP__";', encoding="utf-8")
        (self.agents_src / "mod.json").write_text('{ "place": "none", "title": "Agents" }', encoding="utf-8")
        (self.agents_src / "main.js").write_text('const P = "__WWI_PMAP__";', encoding="utf-8")
        (self.usage_src / "mod.json").write_text('{ "place": "none", "title": "CLI 사용량" }', encoding="utf-8")
        (self.usage_src / "main.js").write_text("export default class CliUsage {}\n", encoding="utf-8")

        self.panel_dst = self.app_dir / "mods" / "here"
        self.agents_dst = self.app_dir / "mods" / "here-agents"
        self.usage_dst = self.app_dir / "mods" / "here-usage"
        self.board_dst = self.app_dir / "mods" / "where-was-i-board"
        self.layout_path = self.layouts_dir / "main-progress.json"
        self.keys_path = self.app_dir / "keys.json"
        self.settings_path = self.claude_dir / "settings.json"

    def _run_install(self, layout_data):
        self.layout_path.write_text(json.dumps(layout_data, ensure_ascii=False), encoding="utf-8")

        def fake_subproc(cmd, *args, **kwargs):
            if "--self-check" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="ok\n", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="[]\n", stderr="")

        buf = io.StringIO()
        with patch.object(herdr_setup, "HOME", str(self.home)), \
                patch.object(herdr_setup, "APP", str(self.app_dir)), \
                patch.object(herdr_setup, "MOD_SRC", str(self.panel_src)), \
                patch.object(herdr_setup, "MOD_DST", str(self.panel_dst)), \
                patch.object(herdr_setup, "AGENTS_SRC", str(self.agents_src)), \
                patch.object(herdr_setup, "AGENTS_DST", str(self.agents_dst)), \
                patch.object(herdr_setup, "USAGE_SRC", str(self.usage_src), create=True), \
                patch.object(herdr_setup, "USAGE_DST", str(self.usage_dst), create=True), \
                patch.object(herdr_setup, "BOARD_DST", str(self.board_dst)), \
                patch.object(herdr_setup, "LAYOUT", str(self.layout_path)), \
                patch.object(herdr_setup, "KEYS", str(self.keys_path)), \
                patch.object(herdr_setup, "CLAUDE_DIR", str(self.claude_dir)), \
                patch.object(herdr_setup, "CLAUDE_SETTINGS", str(self.settings_path)), \
                patch.object(herdr_setup, "check"), \
                patch.object(herdr_setup, "install_hooks", return_value=True), \
                patch.object(herdr_setup, "agents_base_changed", return_value=False), \
                patch.object(herdr_setup, "app", return_value=subprocess.CompletedProcess([], 0, stdout="", stderr="")), \
                patch.object(herdr_setup.subprocess, "run", side_effect=fake_subproc), \
                contextlib.redirect_stdout(buf):
            herdr_setup.install()
        return buf.getvalue()

    def test_install_copies_cli_usage_and_updates_status_row(self):
        status = {
            "id": "status",
            "type": "block",
            "size": {"px": 28},
            "content": {"mod": "workspace-status"},
        }
        out = self._run_install(_layout_with_status(status_block=status))

        self.assertTrue((self.usage_dst / "mod.json").exists())
        self.assertTrue((self.usage_dst / "main.js").exists())
        self.assertEqual(
            (self.usage_dst / "mod.json").read_text(encoding="utf-8"),
            '{ "place": "none", "title": "CLI 사용량" }',
        )
        self.assertEqual(
            (self.usage_dst / "main.js").read_text(encoding="utf-8"),
            "export default class CliUsage {}\n",
        )
        self.assertIn(f"사용량 복사: {self.usage_dst}", out)

        saved_layout = json.loads(self.layout_path.read_text(encoding="utf-8"))
        self.assertEqual(saved_layout["children"][-1], _expected_status_row("status", {"px": 28}))

    def test_install_saves_layout_when_only_usage_status_changes(self):
        # 패널과 합친 Agents 목록은 이미 들어가 있고 상태줄만 바뀔 때도 layout_changed = True 로 저장해야 한다
        status = {
            "id": "status",
            "type": "block",
            "size": {"px": 28},
            "content": {"mod": "workspace-status"},
        }
        self._run_install(_layout_with_status(status_block=status, with_panel=True, merged_agents=True))

        saved_layout = json.loads(self.layout_path.read_text(encoding="utf-8"))
        self.assertEqual(saved_layout["children"][-1], _expected_status_row("status", {"px": 28}))

    def test_install_prints_skip_message_when_status_host_missing(self):
        out = self._run_install(_layout_with_status(status_block=None))

        self.assertTrue((self.usage_dst / "mod.json").exists())
        self.assertTrue((self.usage_dst / "main.js").exists())
        self.assertIn(f"사용량 복사: {self.usage_dst}", out)
        self.assertIn(SKIP_STATUS_MSG, out)


class RunUpdateUsageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wwi-update-usage-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

        self.home = Path(self.tmp) / "home"
        self.trash = self.home / ".Trash"
        self.app_dir = self.home / ".config" / "herdr-app"
        self.cache_dir = self.home / ".cache" / "where-was-i"
        self.claude_dir = self.home / ".claude"
        for d in (self.trash, self.app_dir, self.cache_dir, self.claude_dir):
            d.mkdir(parents=True)

        # 임시 git 원격(bare) + 푸시용 클론 + 작업본 클론 구성
        self.bare = Path(self.tmp) / "remote.git"
        self.pusher = Path(self.tmp) / "pusher"
        self.work = Path(self.tmp) / "work"
        subprocess.run(["git", "init", "--bare", str(self.bare)], capture_output=True, text=True, check=True)
        _git(self.bare, "symbolic-ref", "HEAD", "refs/heads/main")
        subprocess.run(["git", "clone", str(self.bare), str(self.pusher)], capture_output=True, text=True, check=True)
        self._config_git(self.pusher)

        (self.pusher / "pmap.py").write_text("# stub pmap\n", encoding="utf-8")
        (self.pusher / "wwi_hook.py").write_text("# stub hook\n", encoding="utf-8")
        panel_src = self.pusher / "herdr-mod" / "here"
        agents_src = self.pusher / "herdr-mod" / "here-agents"
        usage_src = self.pusher / "herdr-mod" / "here-usage"
        for d in (panel_src, agents_src, usage_src):
            d.mkdir(parents=True)
        (panel_src / "mod.json").write_text('{"place": "none", "title": "Here"}\n', encoding="utf-8")
        (panel_src / "main.js").write_text('const P = "__WWI_PMAP__"; // panel v1\n', encoding="utf-8")
        (agents_src / "mod.json").write_text('{ "place": "none", "title": "Agents" }\n', encoding="utf-8")
        (agents_src / "main.js").write_text('const P = "__WWI_PMAP__"; // agents v1\n', encoding="utf-8")
        (usage_src / "mod.json").write_text('{ "place": "none", "title": "CLI 사용량" }\n', encoding="utf-8")
        (usage_src / "main.js").write_text("export default class CliUsage {} // v1\n", encoding="utf-8")
        _git(self.pusher, "add", ".")
        _git(self.pusher, "commit", "-m", "init")
        _git(self.pusher, "push", "-u", "origin", "main")

        subprocess.run(["git", "clone", str(self.bare), str(self.work)], capture_output=True, text=True, check=True)
        self._config_git(self.work)

        # 임시 설치 상태: panel · agents 는 이미 설치되어 있고, usage 는 아직 설치되지 않은 상태
        self.panel_dst = self.app_dir / "mods" / "here"
        self.agents_dst = self.app_dir / "mods" / "here-agents"
        self.usage_dst = self.app_dir / "mods" / "here-usage"
        self.board_dst = self.app_dir / "mods" / "where-was-i-board"
        self.panel_dst.mkdir(parents=True)
        self.agents_dst.mkdir(parents=True)
        pmap_str = str(self.work / "pmap.py")
        (self.panel_dst / "mod.json").write_text('{"place": "none", "title": "Here"}\n', encoding="utf-8")
        (self.panel_dst / "main.js").write_text(f'const P = "{pmap_str}"; // panel v1\n', encoding="utf-8")
        (self.agents_dst / "mod.json").write_text('{ "place": "none", "title": "Agents" }\n', encoding="utf-8")
        (self.agents_dst / "main.js").write_text(f'const P = "{pmap_str}"; // agents v1\n', encoding="utf-8")

        self.layout_path = self.app_dir / "layouts" / "main-progress.json"
        self.layout_path.parent.mkdir(parents=True)
        self._write_layout(
            _layout_with_status(
                status_block={
                    "id": "status",
                    "type": "block",
                    "size": {"px": 28},
                    "content": {"mod": "workspace-status"},
                },
                with_panel=True,
                merged_agents=True,
            )
        )

        self.keys_path = self.app_dir / "keys.json"
        self.keys_path.write_text(
            json.dumps(
                {
                    "global": {"cmd-shift-i": "layout.toggle:here"},
                    "layout:main": {"cmd-alt-i": "layout.switch:main-progress"},
                    "layout:main-progress": {
                        "cmd-alt-i": "layout.switch:main",
                        "cmd-alt-w": "here-agents.next",
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        self.settings_path = self.claude_dir / "settings.json"
        self.settings_path.write_text(
            json.dumps(
                {
                    "hooks": {
                        "SessionStart": [
                            {
                                "hooks": [
                                    {
                                        "type": "command",
                                        "command": f'python3 "{self.work / "wwi_hook.py"}"',
                                        "timeout": 3,
                                    }
                                ]
                            }
                        ]
                    }
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        patches = [
            patch.object(herdr_setup, "HOME", str(self.home)),
            patch.object(herdr_setup, "APP", str(self.app_dir)),
            patch.object(herdr_setup, "REPO", str(self.work)),
            patch.object(herdr_setup, "HOOK_SCRIPT", str(self.work / "wwi_hook.py")),
            patch.object(herdr_setup, "MOD_SRC", str(self.work / "herdr-mod" / "here")),
            patch.object(herdr_setup, "MOD_DST", str(self.panel_dst)),
            patch.object(herdr_setup, "AGENTS_SRC", str(self.work / "herdr-mod" / "here-agents")),
            patch.object(herdr_setup, "AGENTS_DST", str(self.agents_dst)),
            patch.object(herdr_setup, "USAGE_SRC", str(self.work / "herdr-mod" / "here-usage"), create=True),
            patch.object(herdr_setup, "USAGE_DST", str(self.usage_dst), create=True),
            patch.object(herdr_setup, "AGENTS_BASE", str(self.work / "herdr-mod" / "here-agents" / "BASE.sha256")),
            patch.object(herdr_setup, "HERDR_AGENTS_JS", str(self.app_dir / "mods" / "agents" / "main.js")),
            patch.object(herdr_setup, "BOARD_DST", str(self.board_dst)),
            patch.object(herdr_setup, "LAYOUT", str(self.layout_path)),
            patch.object(herdr_setup, "KEYS", str(self.keys_path)),
            patch.object(herdr_setup, "CACHE", str(self.cache_dir)),
            patch.object(herdr_setup, "CLAUDE_DIR", str(self.claude_dir)),
            patch.object(herdr_setup, "CLAUDE_SETTINGS", str(self.settings_path)),
            patch.object(herdr_setup, "UPDATE_WARN", str(self.cache_dir / "update.warn")),
            patch.object(herdr_setup, "install"),
            patch.object(herdr_setup, "install_hooks", return_value=True),
            patch.object(herdr_setup, "check"),
            patch.object(herdr_setup, "agents_base_changed", return_value=False),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def _config_git(self, repo):
        _git(repo, "config", "user.name", "Test User")
        _git(repo, "config", "user.email", "test@example.com")

    def _write_layout(self, data):
        self.layout_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def test_run_update_copies_cli_usage_and_adds_status_row(self):
        messages = []
        rc = herdr_setup._run_update(str(self.work), messages.append)

        self.assertEqual(rc, 0)
        self.assertTrue((self.usage_dst / "mod.json").exists())
        self.assertTrue((self.usage_dst / "main.js").exists())
        self.assertEqual(
            (self.usage_dst / "mod.json").read_text(encoding="utf-8"),
            '{ "place": "none", "title": "CLI 사용량" }\n',
        )
        self.assertEqual(
            (self.usage_dst / "main.js").read_text(encoding="utf-8"),
            "export default class CliUsage {} // v1\n",
        )
        self.assertTrue(
            any("바뀐 mod 파일:" in m and "mod.json" in m and "main.js" in m for m in messages),
            msg=f"messages={messages}",
        )

        saved_layout = json.loads(self.layout_path.read_text(encoding="utf-8"))
        self.assertEqual(saved_layout["children"][-1], _expected_status_row("status", {"px": 28}))

    def test_run_update_saves_layout_once_when_both_agents_and_usage_change(self):
        self._write_layout(
            _layout_with_status(
                status_block={
                    "id": "status",
                    "type": "block",
                    "size": {"px": 28},
                    "content": {"mod": "workspace-status"},
                },
                with_panel=True,
                merged_agents=False,
            )
        )
        messages = []
        real_dump = herdr_setup.atomic_json_dump
        layout_writes = []

        def tracking_dump(path, data, indent=2):
            if path == str(self.layout_path):
                layout_writes.append(path)
            return real_dump(path, data, indent=indent)

        with patch.object(herdr_setup, "atomic_json_dump", side_effect=tracking_dump):
            rc = herdr_setup._run_update(str(self.work), messages.append)

        self.assertEqual(rc, 0)
        self.assertEqual(len(layout_writes), 1, msg=f"LAYOUT 은 한 번만 저장해야 함: {layout_writes}")
        saved_layout = json.loads(self.layout_path.read_text(encoding="utf-8"))
        sidebar_children = saved_layout["children"][0]["children"]
        self.assertEqual(sidebar_children[1]["content"], {"mod": "here-agents"})
        self.assertEqual(saved_layout["children"][-1], _expected_status_row("status", {"px": 28}))

    def test_run_update_says_skip_message_when_status_host_missing(self):
        self._write_layout(_layout_with_status(status_block=None, with_panel=True, merged_agents=True))
        messages = []

        rc = herdr_setup._run_update(str(self.work), messages.append)

        self.assertEqual(rc, 0)
        self.assertTrue((self.usage_dst / "mod.json").exists())
        self.assertTrue((self.usage_dst / "main.js").exists())
        self.assertIn(SKIP_STATUS_MSG, messages)

    def test_run_update_twice_does_not_rewrite_usage_or_layout(self):
        rc1 = herdr_setup._run_update(str(self.work), lambda _m: None)
        self.assertEqual(rc1, 0)
        self.assertTrue((self.usage_dst / "mod.json").exists())
        self.assertTrue((self.usage_dst / "main.js").exists())

        watched = [
            self.usage_dst / "mod.json",
            self.usage_dst / "main.js",
            self.layout_path,
        ]
        past = time.time() - 50
        for p in watched:
            os.utime(p, (past, past))

        rc2 = herdr_setup._run_update(str(self.work), lambda _m: None)
        self.assertEqual(rc2, 0)
        for p in watched:
            self.assertEqual(os.path.getmtime(p), past, msg=f"{p.name} 은 두 번째 update 에서 다시 쓰면 안 됨")


class UninstallUsageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wwi-uninstall-usage-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_uninstall_trashes_usage_dst(self):
        home = Path(self.tmp) / "home"
        trash = home / ".Trash"
        trash.mkdir(parents=True)
        app_dir = home / ".config" / "herdr-app"
        panel_dst = app_dir / "mods" / "here"
        agents_dst = app_dir / "mods" / "here-agents"
        usage_dst = app_dir / "mods" / "here-usage"
        board_dst = app_dir / "mods" / "where-was-i-board"
        for d in (panel_dst, agents_dst, usage_dst):
            d.mkdir(parents=True)
        (usage_dst / "mod.json").write_text('{ "place": "none", "title": "CLI 사용량" }', encoding="utf-8")
        (usage_dst / "main.js").write_text("export default class CliUsage {}\n", encoding="utf-8")
        layout_path = app_dir / "layouts" / "main-progress.json"
        layout_path.parent.mkdir(parents=True)
        layout_path.write_text("{}", encoding="utf-8")
        keys_path = app_dir / "keys.json"
        cache_dir = home / ".cache" / "where-was-i"

        buf = io.StringIO()
        with patch.object(herdr_setup, "HOME", str(home)), \
                patch.object(herdr_setup, "APP", str(app_dir)), \
                patch.object(herdr_setup, "MOD_DST", str(panel_dst)), \
                patch.object(herdr_setup, "AGENTS_DST", str(agents_dst)), \
                patch.object(herdr_setup, "USAGE_DST", str(usage_dst), create=True), \
                patch.object(herdr_setup, "BOARD_DST", str(board_dst)), \
                patch.object(herdr_setup, "LAYOUT", str(layout_path)), \
                patch.object(herdr_setup, "KEYS", str(keys_path)), \
                patch.object(herdr_setup, "CACHE", str(cache_dir)), \
                patch.object(herdr_setup, "app", return_value=subprocess.CompletedProcess([], 0, stdout="", stderr="")), \
                patch.object(herdr_setup, "uninstall_hooks", return_value=0), \
                contextlib.redirect_stdout(buf):
            herdr_setup.uninstall()

        self.assertFalse(usage_dst.exists())
        trashed = [p.name for p in trash.iterdir()]
        self.assertTrue(any(name.startswith("here-usage-") for name in trashed), msg=f"trashed={trashed}")
        self.assertIn(f"휴지통으로: {usage_dst}", buf.getvalue())


if __name__ == "__main__":
    unittest.main()


# 12-13: 설치 · 지우기 시험이 진짜 ~/.zshrc 를 건드리지 않게 모듈 전체에서 임시 파일로 돌린다
_ZSHRC_TMP = tempfile.mkdtemp(prefix="here-zshrc-")
_zshrc_patch = patch.object(herdr_setup, "_zshrc", lambda: os.path.join(_ZSHRC_TMP, ".zshrc"))


def setUpModule():
    _zshrc_patch.start()


def tearDownModule():
    _zshrc_patch.stop()
