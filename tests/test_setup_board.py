import contextlib
import hashlib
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


BASE_CHANGED_MSG = "herdr 기본 Agents 목록이 바뀌었음 — here-agents 를 다시 맞춰야 함"


class OldKeyTests(unittest.TestCase):
    def test_add_missing_keys_drops_old_board_keys_and_sets_agents_next(self):
        # 예전 보드 단축키(⌘⌥W · ⌘⌥B · ⌘⌥A)를 먼저 걷고 새 ⌘⌥W 를 넣는다(다른 뜻으로 바꾼 키는 그대로)
        tmp = tempfile.mkdtemp(prefix="wwi-oldkey-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        keys = os.path.join(tmp, "keys.json")
        with open(keys, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "layout:main-progress": {
                        "cmd-alt-w": "where-was-i-board.next",
                        "cmd-alt-b": "layout.toggle:board",
                        "cmd-alt-a": "where-was-i-board.wide",
                    },
                    "layout:main": {
                        "cmd-alt-a": "something.else",
                    },
                },
                f,
            )
        with patch.object(herdr_setup, "KEYS", keys):
            self.assertTrue(herdr_setup._add_missing_keys())
        with open(keys, encoding="utf-8") as f:
            k = json.load(f)
        self.assertEqual(k["layout:main-progress"]["cmd-alt-w"], "here-agents.next")
        self.assertNotIn("cmd-alt-b", k["layout:main-progress"])
        self.assertNotIn("cmd-alt-a", k["layout:main-progress"])
        self.assertEqual(k["layout:main"]["cmd-alt-a"], "something.else")

    def test_add_missing_keys_preserves_custom_bindings(self):
        # 사용자가 다른 뜻으로 바꿔 둔 키는 걷거나 덮지 않는다
        tmp = tempfile.mkdtemp(prefix="wwi-customkey-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        keys = os.path.join(tmp, "keys.json")
        with open(keys, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "layout:main-progress": {
                        "cmd-alt-w": "user.custom.w",
                        "cmd-alt-b": "user.custom.b",
                        "cmd-alt-a": "user.custom.a",
                    }
                },
                f,
            )
        with patch.object(herdr_setup, "KEYS", keys):
            herdr_setup._add_missing_keys()
        with open(keys, encoding="utf-8") as f:
            k = json.load(f)
        self.assertEqual(k["layout:main-progress"]["cmd-alt-w"], "user.custom.w")
        self.assertEqual(k["layout:main-progress"]["cmd-alt-b"], "user.custom.b")
        self.assertEqual(k["layout:main-progress"]["cmd-alt-a"], "user.custom.a")


class SetupMergedAgentsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wwi-setup-agents-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _sidebar_layout(self, children):
        return {
            "id": "root",
            "children": [
                {"id": "sidebar-lists", "children": children},
                {"id": "work-body", "children": [{"id": "main", "type": "block", "content": {"mod": "terminal"}}]},
            ],
        }

    def test_use_merged_agents_removes_board_and_replaces_agents(self):
        layout = self._sidebar_layout([
            {"id": "spaces", "type": "block", "content": {"mod": "spaces"}, "size": {"weight": 1}, "min": 90},
            {"id": "board", "type": "block", "content": {"mod": "where-was-i-board"}, "size": {"weight": 1.4}, "min": 90},
            {"id": "agents-original", "type": "block", "content": {"mod": "agents"}, "size": {"weight": 1}, "min": 90},
        ])
        res = herdr_setup.use_merged_agents(layout)
        self.assertEqual(res, "changed")
        children = layout["children"][0]["children"]
        self.assertEqual([c["content"]["mod"] for c in children], ["spaces", "here-agents"])
        self.assertEqual(children[1]["id"], "agents-original")
        self.assertEqual(children[1]["size"], {"weight": 1.6})
        self.assertEqual(children[1]["min"], 90)

    def test_use_merged_agents_replaces_agents_only(self):
        layout = self._sidebar_layout([
            {"id": "spaces", "type": "block", "content": {"mod": "spaces"}},
            {"id": "agents", "type": "block", "content": {"mod": "agents"}, "size": {"weight": 1}, "min": 80},
        ])
        res = herdr_setup.use_merged_agents(layout)
        self.assertEqual(res, "changed")
        children = layout["children"][0]["children"]
        self.assertEqual([c["content"]["mod"] for c in children], ["spaces", "here-agents"])
        self.assertEqual(children[1]["id"], "agents")
        self.assertEqual(children[1]["size"], {"weight": 1.6})
        self.assertEqual(children[1]["min"], 80)

    def test_use_merged_agents_twice_returns_exists_and_unchanged(self):
        layout = self._sidebar_layout([
            {"id": "spaces", "type": "block", "content": {"mod": "spaces"}},
            {"id": "agents", "type": "block", "content": {"mod": "agents"}},
        ])
        first = herdr_setup.use_merged_agents(layout)
        self.assertEqual(first, "changed")
        after_first = json.dumps(layout, sort_keys=True, ensure_ascii=False)

        second = herdr_setup.use_merged_agents(layout)
        self.assertEqual(second, "exists")
        self.assertEqual(json.dumps(layout, sort_keys=True, ensure_ascii=False), after_first)

    def test_use_merged_agents_without_host_returns_no_host(self):
        layout = {
            "id": "root",
            "children": [
                {"id": "work-body", "children": [{"id": "main", "type": "block", "content": {"mod": "terminal"}}]},
            ],
        }
        before = json.dumps(layout, sort_keys=True, ensure_ascii=False)
        res = herdr_setup.use_merged_agents(layout)
        self.assertEqual(res, "no-host")
        self.assertEqual(json.dumps(layout, sort_keys=True, ensure_ascii=False), before)

    def test_use_merged_agents_replaces_sheet_side_agents_and_second_call_exists(self):
        # Herdr 0.1.21 기본 레이아웃: sheet-side(part=agents) 블록을 합친 목록으로 바꾼다
        layout = self._sidebar_layout([
            {
                "id": "spaces",
                "type": "block",
                "size": {"weight": 1},
                "min": 90,
                "content": {"mod": "sheet-side", "props": {"part": "spaces"}},
            },
            {
                "id": "agents",
                "type": "block",
                "size": {"weight": 1},
                "min": 90,
                "content": {"mod": "sheet-side", "props": {"part": "agents"}},
            },
        ])

        first = herdr_setup.use_merged_agents(layout)
        self.assertEqual(first, "changed")
        children = layout["children"][0]["children"]
        self.assertEqual(children[0]["content"], {"mod": "sheet-side", "props": {"part": "spaces"}})
        self.assertEqual(children[1]["id"], "agents")
        self.assertEqual(children[1]["content"], {"mod": "here-agents"})
        self.assertEqual(children[1]["size"], {"weight": 1.6})
        self.assertEqual(children[1]["min"], 90)
        after_first = json.dumps(layout, sort_keys=True, ensure_ascii=False)

        second = herdr_setup.use_merged_agents(layout)
        self.assertEqual(second, "exists")
        self.assertEqual(json.dumps(layout, sort_keys=True, ensure_ascii=False), after_first)

    def test_use_merged_agents_sheet_side_spaces_only_returns_no_host(self):
        layout = self._sidebar_layout([
            {
                "id": "spaces",
                "type": "block",
                "size": {"weight": 1},
                "min": 90,
                "content": {"mod": "sheet-side", "props": {"part": "spaces"}},
            },
        ])
        before = json.dumps(layout, sort_keys=True, ensure_ascii=False)

        res = herdr_setup.use_merged_agents(layout)
        self.assertEqual(res, "no-host")
        self.assertEqual(json.dumps(layout, sort_keys=True, ensure_ascii=False), before)

    def test_agents_base_changed(self):
        base = Path(self.tmp) / "BASE.sha256"
        js = Path(self.tmp) / "main.js"
        content = b"export default function agents() {}\n"
        digest = hashlib.sha256(content).hexdigest()

        # 파일이 없으면 False
        self.assertFalse(herdr_setup.agents_base_changed(base_path=str(base), herdr_js=str(js)))

        js.write_bytes(content)
        self.assertFalse(herdr_setup.agents_base_changed(base_path=str(base), herdr_js=str(js)))

        base.write_text(digest + "\n", encoding="utf-8")
        # 같은 내용이면 False
        self.assertFalse(herdr_setup.agents_base_changed(base_path=str(base), herdr_js=str(js)))

        # 다르면 True
        js.write_bytes(b"export default function agentsV2() {}\n")
        self.assertTrue(herdr_setup.agents_base_changed(base_path=str(base), herdr_js=str(js)))

        # herdr_js 가 없으면 False
        js.unlink()
        self.assertFalse(herdr_setup.agents_base_changed(base_path=str(base), herdr_js=str(js)))

    def test_copy_mod_replaces_pmap_and_skips_same(self):
        src = Path(self.tmp) / "src"
        dst = Path(self.tmp) / "dst"
        src.mkdir()
        (src / "mod.json").write_text('{ "place": "none", "title": "Agents" }', encoding="utf-8")
        (src / "main.js").write_text('const P = "__WWI_PMAP__";\n', encoding="utf-8")

        pmap_path = "/tmp/fake-repo/pmap.py"
        changed1 = herdr_setup.copy_mod(str(src), str(dst), pmap_path)
        self.assertEqual(changed1, ["mod.json", "main.js"])
        self.assertEqual((dst / "mod.json").read_text(encoding="utf-8"), '{ "place": "none", "title": "Agents" }')
        self.assertEqual((dst / "main.js").read_text(encoding="utf-8"), f'const P = "{pmap_path}";\n')

        past = time.time() - 100
        os.utime(dst / "mod.json", (past, past))
        os.utime(dst / "main.js", (past, past))

        changed2 = herdr_setup.copy_mod(str(src), str(dst), pmap_path)
        self.assertEqual(changed2, [])
        self.assertEqual(os.path.getmtime(dst / "mod.json"), past)
        self.assertEqual(os.path.getmtime(dst / "main.js"), past)

    def test_copy_mod_copies_all_js_skips_non_js_and_replaces_pmap_in_every_js(self):
        src = Path(self.tmp) / "src-multi"
        dst = Path(self.tmp) / "dst-multi"
        src.mkdir()
        (src / "mod.json").write_text('{ "place": "none", "title": "Agents" }', encoding="utf-8")
        (src / "main.js").write_text('const P = "__WWI_PMAP__";\n', encoding="utf-8")
        (src / "tabnames.js").write_text('export const KEEP = "__WWI_PMAP__";\n', encoding="utf-8")
        (src / "x.d.ts").write_text("export {};\n", encoding="utf-8")
        (src / "jsconfig.json").write_text('{"compilerOptions":{}}\n', encoding="utf-8")
        (src / "BASE.sha256").write_text("deadbeef\n", encoding="utf-8")

        pmap_path = "/tmp/fake-repo/pmap.py"
        changed1 = herdr_setup.copy_mod(str(src), str(dst), pmap_path)
        self.assertEqual(len(changed1), 3)
        self.assertEqual(set(changed1), {"mod.json", "main.js", "tabnames.js"})
        self.assertEqual((dst / "mod.json").read_text(encoding="utf-8"), '{ "place": "none", "title": "Agents" }')
        self.assertEqual((dst / "main.js").read_text(encoding="utf-8"), f'const P = "{pmap_path}";\n')
        self.assertEqual((dst / "tabnames.js").read_text(encoding="utf-8"), f'export const KEEP = "{pmap_path}";\n')  # 12-13: 모든 *.js 에서 바꾼다
        self.assertFalse((dst / "x.d.ts").exists())
        self.assertFalse((dst / "jsconfig.json").exists())
        self.assertFalse((dst / "BASE.sha256").exists())

        past = time.time() - 100
        for name in ("mod.json", "main.js", "tabnames.js"):
            os.utime(dst / name, (past, past))

        changed2 = herdr_setup.copy_mod(str(src), str(dst), pmap_path)
        self.assertEqual(changed2, [])
        for name in ("mod.json", "main.js", "tabnames.js"):
            self.assertEqual(os.path.getmtime(dst / name), past)

    def test_constants_and_keys_for_merged_agents(self):
        self.assertEqual(herdr_setup.AGENTS_SRC, os.path.join(herdr_setup.REPO, "herdr-mod", "here-agents"))
        self.assertEqual(herdr_setup.AGENTS_DST, os.path.join(herdr_setup.APP, "mods", "here-agents"))
        self.assertEqual(herdr_setup.AGENTS_BASE, os.path.join(herdr_setup.AGENTS_SRC, "BASE.sha256"))
        self.assertEqual(herdr_setup.HERDR_AGENTS_JS, os.path.join(herdr_setup.APP, "mods", "agents", "main.js"))
        self.assertEqual(herdr_setup.BOARD_DST, os.path.join(herdr_setup.APP, "mods", "where-was-i-board"))

        self.assertFalse(hasattr(herdr_setup, "BOARD_SRC"))
        self.assertFalse(hasattr(herdr_setup, "BOARD_BLOCK"))
        self.assertFalse(hasattr(herdr_setup, "add_board_block"))

        self.assertIn(("layout:main-progress", "cmd-alt-w", "here-agents.next"), herdr_setup.OURS)
        self.assertNotIn(("layout:main-progress", "cmd-alt-b", "layout.toggle:board"), herdr_setup.OURS)
        self.assertNotIn(("layout:main-progress", "cmd-alt-w", "where-was-i-board.next"), herdr_setup.OURS)

        self.assertIn(("layout:main-progress", "cmd-alt-w", "where-was-i-board.next"), herdr_setup.OLD_KEYS)
        self.assertIn(("layout:main-progress", "cmd-alt-b", "layout.toggle:board"), herdr_setup.OLD_KEYS)
        self.assertIn(("layout:main-progress", "cmd-alt-a", "where-was-i-board.wide"), herdr_setup.OLD_KEYS)

    def test_install_copies_agents_trashes_old_board_and_migrates_keys(self):
        home = Path(self.tmp) / "home"
        trash = home / ".Trash"
        trash.mkdir(parents=True)
        app_dir = home / ".config" / "herdr-app"
        layouts_dir = app_dir / "layouts"
        layouts_dir.mkdir(parents=True)
        layout_path = layouts_dir / "main-progress.json"
        layout_path.write_text(
            json.dumps(
                self._sidebar_layout([
                    {"id": "spaces", "type": "block", "content": {"mod": "spaces"}},
                    {"id": "board", "type": "block", "content": {"mod": "where-was-i-board"}, "size": {"weight": 1.4}},
                    {"id": "agents-original", "type": "block", "content": {"mod": "agents"}, "size": {"weight": 1}},
                ]),
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        panel_src = Path(self.tmp) / "panel-src"
        agents_src = Path(self.tmp) / "agents-src"
        usage_src = Path(self.tmp) / "usage-src"
        panel_src.mkdir()
        agents_src.mkdir()
        usage_src.mkdir()
        (panel_src / "mod.json").write_text('{"place":"none"}', encoding="utf-8")
        (panel_src / "main.js").write_text('const P = "__WWI_PMAP__";', encoding="utf-8")
        (agents_src / "mod.json").write_text('{ "place": "none", "title": "Agents" }', encoding="utf-8")
        (agents_src / "main.js").write_text('const P = "__WWI_PMAP__";', encoding="utf-8")
        (usage_src / "mod.json").write_text('{ "place": "none", "title": "CLI 사용량" }', encoding="utf-8")
        (usage_src / "main.js").write_text("export default class CliUsage {}\n", encoding="utf-8")

        panel_dst = app_dir / "mods" / "here"
        agents_dst = app_dir / "mods" / "here-agents"
        usage_dst = app_dir / "mods" / "here-usage"
        board_dst = app_dir / "mods" / "where-was-i-board"
        board_dst.mkdir(parents=True)
        (board_dst / "mod.json").write_text('{ "place": "none", "title": "세션 보드" }', encoding="utf-8")

        keys_path = app_dir / "keys.json"
        keys_path.write_text(
            json.dumps(
                {
                    "layout:main-progress": {
                        "cmd-alt-w": "where-was-i-board.next",
                        "cmd-alt-b": "layout.toggle:board",
                        "cmd-alt-a": "where-was-i-board.wide",
                    }
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        claude_dir = home / ".claude"
        claude_dir.mkdir(parents=True)
        settings_path = claude_dir / "settings.json"

        def fake_subproc(cmd, *args, **kwargs):
            if "--self-check" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="ok\n", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="[]\n", stderr="")

        buf = io.StringIO()
        with patch.object(herdr_setup, "HOME", str(home)), \
                patch.object(herdr_setup, "APP", str(app_dir)), \
                patch.object(herdr_setup, "MOD_SRC", str(panel_src)), \
                patch.object(herdr_setup, "MOD_DST", str(panel_dst)), \
                patch.object(herdr_setup, "AGENTS_SRC", str(agents_src), create=True), \
                patch.object(herdr_setup, "AGENTS_DST", str(agents_dst), create=True), \
                patch.object(herdr_setup, "USAGE_SRC", str(usage_src), create=True), \
                patch.object(herdr_setup, "USAGE_DST", str(usage_dst), create=True), \
                patch.object(herdr_setup, "BOARD_DST", str(board_dst)), \
                patch.object(herdr_setup, "LAYOUT", str(layout_path)), \
                patch.object(herdr_setup, "KEYS", str(keys_path)), \
                patch.object(herdr_setup, "CLAUDE_DIR", str(claude_dir)), \
                patch.object(herdr_setup, "CLAUDE_SETTINGS", str(settings_path)), \
                patch.object(herdr_setup, "check"), \
                patch.object(herdr_setup, "install_hooks", return_value=True), \
                patch.object(herdr_setup, "agents_base_changed", return_value=False, create=True), \
                patch.object(herdr_setup, "app", return_value=subprocess.CompletedProcess([], 0, stdout="", stderr="")) as mock_app, \
                patch.object(herdr_setup.subprocess, "run", side_effect=fake_subproc), \
                contextlib.redirect_stdout(buf):
            herdr_setup.install()

        # 예전 BOARD_DST 폴더는 없어지고 휴지통으로 이동한다
        self.assertFalse(board_dst.exists())
        trashed = [p.name for p in trash.iterdir()]
        self.assertTrue(any(name.startswith("where-was-i-board-") for name in trashed), msg=f"trashed={trashed}")

        # AGENTS_DST/main.js 에 __WWI_PMAP__ 대신 실제 경로가 들어간다
        installed_js = (agents_dst / "main.js").read_text(encoding="utf-8")
        expected_pmap = os.path.join(herdr_setup.REPO, "pmap.py")
        self.assertNotIn("__WWI_PMAP__", installed_js)
        self.assertIn(expected_pmap, installed_js)

        # 레이아웃에 합친 Agents 목록이 들어가고 예전 보드 블록은 빠진다
        saved_layout = json.loads(layout_path.read_text(encoding="utf-8"))
        sidebar_children = saved_layout["children"][0]["children"]
        self.assertEqual([c["content"]["mod"] for c in sidebar_children], ["spaces", "here-agents"])
        self.assertEqual(sidebar_children[1]["size"], {"weight": 1.6})

        # 예전 ⌘⌥W 가 지워지고 새 ⌘⌥W 가 들어가며 ⌘⌥B · ⌘⌥A 는 지워진다
        saved_keys = json.loads(keys_path.read_text(encoding="utf-8"))
        self.assertEqual(saved_keys["layout:main-progress"]["cmd-alt-w"], "here-agents.next")
        self.assertNotIn("cmd-alt-b", saved_keys["layout:main-progress"])
        self.assertNotIn("cmd-alt-a", saved_keys["layout:main-progress"])

        out = buf.getvalue()
        self.assertIn("목록 검사", out)
        self.assertIn("⌘⌥W", out)
        self.assertIn("가장 오래 기다린 칸으로", out)
        self.assertNotIn("⌘⌥B", out)
        self.assertNotIn(BASE_CHANGED_MSG, out)
        self.assertIn(("check", str(agents_dst)), [c.args for c in mock_app.call_args_list])

    def test_install_continues_when_agents_host_missing_and_warns_base_changed(self):
        home = Path(self.tmp) / "home"
        app_dir = home / ".config" / "herdr-app"
        layouts_dir = app_dir / "layouts"
        layouts_dir.mkdir(parents=True)
        layout_path = layouts_dir / "main-progress.json"
        layout_path.write_text(
            json.dumps(
                {
                    "id": "root",
                    "children": [
                        {"id": "work-body", "children": [{"id": "main", "type": "block", "content": {"mod": "terminal"}}]},
                    ],
                }
            ),
            encoding="utf-8",
        )

        panel_src = Path(self.tmp) / "panel-src"
        agents_src = Path(self.tmp) / "agents-src"
        usage_src = Path(self.tmp) / "usage-src"
        panel_src.mkdir()
        agents_src.mkdir()
        usage_src.mkdir()
        (panel_src / "mod.json").write_text('{"place":"none"}', encoding="utf-8")
        (panel_src / "main.js").write_text('const P = "__WWI_PMAP__";', encoding="utf-8")
        (agents_src / "mod.json").write_text('{ "place": "none", "title": "Agents" }', encoding="utf-8")
        (agents_src / "main.js").write_text('const P = "__WWI_PMAP__";', encoding="utf-8")
        (usage_src / "mod.json").write_text('{ "place": "none", "title": "CLI 사용량" }', encoding="utf-8")
        (usage_src / "main.js").write_text("export default class CliUsage {}\n", encoding="utf-8")

        panel_dst = app_dir / "mods" / "here"
        agents_dst = app_dir / "mods" / "here-agents"
        usage_dst = app_dir / "mods" / "here-usage"
        board_dst = app_dir / "mods" / "where-was-i-board"
        keys_path = app_dir / "keys.json"
        claude_dir = home / ".claude"
        claude_dir.mkdir(parents=True)
        settings_path = claude_dir / "settings.json"

        def fake_subproc(cmd, *args, **kwargs):
            if "--self-check" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="ok\n", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="[]\n", stderr="")

        buf = io.StringIO()
        with patch.object(herdr_setup, "HOME", str(home)), \
                patch.object(herdr_setup, "APP", str(app_dir)), \
                patch.object(herdr_setup, "MOD_SRC", str(panel_src)), \
                patch.object(herdr_setup, "MOD_DST", str(panel_dst)), \
                patch.object(herdr_setup, "AGENTS_SRC", str(agents_src), create=True), \
                patch.object(herdr_setup, "AGENTS_DST", str(agents_dst), create=True), \
                patch.object(herdr_setup, "USAGE_SRC", str(usage_src), create=True), \
                patch.object(herdr_setup, "USAGE_DST", str(usage_dst), create=True), \
                patch.object(herdr_setup, "BOARD_DST", str(board_dst)), \
                patch.object(herdr_setup, "LAYOUT", str(layout_path)), \
                patch.object(herdr_setup, "KEYS", str(keys_path)), \
                patch.object(herdr_setup, "CLAUDE_DIR", str(claude_dir)), \
                patch.object(herdr_setup, "CLAUDE_SETTINGS", str(settings_path)), \
                patch.object(herdr_setup, "check"), \
                patch.object(herdr_setup, "install_hooks", return_value=True), \
                patch.object(herdr_setup, "agents_base_changed", return_value=True, create=True), \
                patch.object(herdr_setup, "app", return_value=subprocess.CompletedProcess([], 0, stdout="", stderr="")) as mock_app, \
                patch.object(herdr_setup.subprocess, "run", side_effect=fake_subproc), \
                contextlib.redirect_stdout(buf):
            herdr_setup.install()

        out = buf.getvalue()
        self.assertIn("Agents 목록 자리를 못 찾아 건너뜀", out)
        self.assertIn(BASE_CHANGED_MSG, out)
        self.assertNotIn("⌘⌥A", out)
        self.assertNotIn("⌘⌥B", out)
        self.assertIn("⌘⌥W", out)
        # 오른쪽 패널은 정상적으로 들어간다
        saved_layout = json.loads(layout_path.read_text(encoding="utf-8"))
        self.assertIsNotNone(herdr_setup.find(saved_layout, "here"))
        # 목록 검사(herdr-app check AGENTS_DST)가 호출된다
        self.assertIn(("check", str(agents_dst)), [c.args for c in mock_app.call_args_list])

    def test_uninstall_trashes_agents_and_board_mods(self):
        home = Path(self.tmp) / "home"
        trash = home / ".Trash"
        trash.mkdir(parents=True)
        app_dir = home / ".config" / "herdr-app"
        panel_dst = app_dir / "mods" / "here"
        agents_dst = app_dir / "mods" / "here-agents"
        usage_dst = app_dir / "mods" / "here-usage"
        board_dst = app_dir / "mods" / "where-was-i-board"
        panel_dst.mkdir(parents=True)
        agents_dst.mkdir(parents=True)
        board_dst.mkdir(parents=True)
        (agents_dst / "mod.json").write_text('{ "place": "none", "title": "Agents" }', encoding="utf-8")
        (board_dst / "mod.json").write_text('{ "place": "none", "title": "세션 보드" }', encoding="utf-8")
        layout_path = app_dir / "layouts" / "main-progress.json"
        layout_path.parent.mkdir(parents=True)
        layout_path.write_text("{}", encoding="utf-8")
        keys_path = app_dir / "keys.json"
        cache_dir = home / ".cache" / "where-was-i"

        with patch.object(herdr_setup, "HOME", str(home)), \
                patch.object(herdr_setup, "APP", str(app_dir)), \
                patch.object(herdr_setup, "MOD_DST", str(panel_dst)), \
                patch.object(herdr_setup, "AGENTS_DST", str(agents_dst), create=True), \
                patch.object(herdr_setup, "USAGE_DST", str(usage_dst), create=True), \
                patch.object(herdr_setup, "BOARD_DST", str(board_dst)), \
                patch.object(herdr_setup, "LAYOUT", str(layout_path)), \
                patch.object(herdr_setup, "KEYS", str(keys_path)), \
                patch.object(herdr_setup, "CACHE", str(cache_dir)), \
                patch.object(herdr_setup, "app", return_value=subprocess.CompletedProcess([], 0, stdout="", stderr="")), \
                patch.object(herdr_setup, "uninstall_hooks", return_value=0), \
                contextlib.redirect_stdout(io.StringIO()):
            herdr_setup.uninstall()

        self.assertFalse(agents_dst.exists())
        self.assertFalse(board_dst.exists())
        trashed = [p.name for p in trash.iterdir()]
        self.assertTrue(any(name.startswith("here-agents-") for name in trashed), msg=f"trashed={trashed}")
        self.assertTrue(any(name.startswith("where-was-i-board-") for name in trashed), msg=f"trashed={trashed}")


if __name__ == "__main__":
    unittest.main()


class CopyModSvgTests(unittest.TestCase):
    def test_copy_mod_copies_subfolder_svgs(self):
        tmp = Path(tempfile.mkdtemp(prefix="wwi-svg-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        src, dst = tmp / "src", tmp / "dst"
        (src / "rings").mkdir(parents=True)
        (src / "mod.json").write_text("{}", encoding="utf-8")
        (src / "main.js").write_text("// x", encoding="utf-8")
        (src / "rings" / "50.svg").write_text("<svg/>", encoding="utf-8")
        (src / "rings" / "note.txt").write_text("no", encoding="utf-8")
        changed = herdr_setup.copy_mod(str(src), str(dst), "/p/pmap.py")
        self.assertIn(os.path.join("rings", "50.svg"), changed)
        self.assertTrue((dst / "rings" / "50.svg").exists())
        self.assertFalse((dst / "rings" / "note.txt").exists())
        self.assertEqual(herdr_setup.copy_mod(str(src), str(dst), "/p/pmap.py"), [])

    def test_usage_mod_installs_its_helpers_icons_and_no_tests(self):
        # 사용량 줄 v2(usage-limits 포크)는 도우미 스크립트 · awk · sql · 아이콘을 하위 폴더째 쓴다. 시험 폴더는 빠진다.
        tmp = Path(tempfile.mkdtemp(prefix="wwi-usage-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        dst = tmp / "here-usage"
        herdr_setup.copy_mod(str(REPO / "herdr-mod" / "here-usage"), str(dst), "/p/pmap.py", herdr_setup.SHARED_DIR)
        for rel in ("main.js", "features.js", "helpers/claude-usage.sh", "helpers/codex-limits.sh", "helpers/agy-usage.sh",
                    "helpers/opencode-go.sh", "helpers/session.sh", "helpers/accounts.py", "helpers/codex-session.py",
                    "helpers/awk/claude-session.awk", "helpers/opencode/go-key.sql", "icons/refresh.svg", "lib/pace.js"):
            self.assertTrue((dst / rel).exists(), rel)
        self.assertTrue(os.access(dst / "helpers" / "accounts.py", os.X_OK))
        self.assertFalse((dst / "test").exists())
        self.assertFalse((dst / "rings").exists())


# 12-13: 설치 · 지우기 시험이 진짜 ~/.zshrc 를 건드리지 않게 모듈 전체에서 임시 파일로 돌린다
_ZSHRC_TMP = tempfile.mkdtemp(prefix="here-zshrc-")
_zshrc_patch = patch.object(herdr_setup, "_zshrc", lambda: os.path.join(_ZSHRC_TMP, ".zshrc"))


def setUpModule():
    _zshrc_patch.start()


def tearDownModule():
    _zshrc_patch.stop()
