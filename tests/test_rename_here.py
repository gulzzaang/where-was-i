"""12-13 where was i → Here 이름 바꾸기: 레이아웃 · 단축키 옮기기, 하위 폴더 · 공용 파일 복사, 기능 등록부."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
import herdr_setup  # noqa: E402


class MigrateLayoutTest(unittest.TestCase):
    def test_renames_old_mods_and_panel_id(self):
        layout = {"id": "root", "type": "row", "children": [
            {"id": "sidebar", "type": "column", "children": [
                {"id": "agents", "type": "block", "content": {"mod": "where-was-i-agents"}}]},
            {"id": "work-body", "type": "row", "children": [
                {"id": "main", "type": "block", "content": {"mod": "terminals-pane"}},
                {"id": "where-was-i", "type": "block", "content": {"mod": "where-was-i"}}]},
            {"id": "status-usage", "type": "block", "content": {"mod": "cli-usage"}},
        ]}
        self.assertTrue(herdr_setup.migrate_layout(layout))
        self.assertEqual(herdr_setup.find(layout, "agents")["content"], {"mod": "here-agents"})
        self.assertEqual(herdr_setup.find(layout, "here")["content"], {"mod": "here"})
        self.assertIsNone(herdr_setup.find(layout, "where-was-i"))
        self.assertEqual(herdr_setup.find(layout, "status-usage")["content"], {"mod": "here-usage"})
        # 두 번째는 바꿀 것이 없다
        self.assertFalse(herdr_setup.migrate_layout(layout))

    def test_leaves_other_mods(self):
        layout = {"id": "root", "children": [{"id": "x", "content": {"mod": "agents"}}]}
        self.assertFalse(herdr_setup.migrate_layout(layout))
        self.assertEqual(layout["children"][0]["content"], {"mod": "agents"})


class OldKeysTest(unittest.TestCase):
    def test_old_names_dropped_then_new_added(self):
        k = {"global": {"cmd-shift-i": "layout.toggle:where-was-i"},
             "layout:main-progress": {"cmd-alt-w": "where-was-i-agents.next"}}
        self.assertTrue(herdr_setup._drop_old_keys(k))
        self.assertNotIn("cmd-shift-i", k["global"])
        self.assertNotIn("cmd-alt-w", k["layout:main-progress"])

    def test_ours_has_settings_key_and_new_names(self):
        acts = {a for _s, _k, a in herdr_setup.OURS}
        self.assertIn("layout.toggle:here", acts)
        self.assertIn("here-agents.next", acts)
        self.assertIn("mod.open:here-settings", acts)

    def test_add_missing_keys_moves_old_bindings(self):
        tmp = Path(tempfile.mkdtemp(prefix="here-keys-"))
        keys = tmp / "keys.json"
        keys.write_text(json.dumps({"global": {"cmd-shift-i": "layout.toggle:where-was-i"},
                                    "layout:main-progress": {"cmd-alt-w": "where-was-i-agents.next"}}), encoding="utf-8")
        with patch.object(herdr_setup, "KEYS", str(keys)):
            self.assertTrue(herdr_setup._add_missing_keys())
        k = json.loads(keys.read_text(encoding="utf-8"))
        self.assertEqual(k["global"]["cmd-shift-i"], "layout.toggle:here")
        self.assertEqual(k["global"]["cmd-shift-,"], "mod.open:here-settings")
        self.assertEqual(k["layout:main-progress"]["cmd-alt-w"], "here-agents.next")


class CopyModTreeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="here-copy-"))
        self.src = self.tmp / "src"
        (self.src / "lib").mkdir(parents=True)
        (self.src / "helpers").mkdir()
        (self.src / "test").mkdir()
        (self.src / "mod.json").write_text("{}", encoding="utf-8")
        (self.src / "main.js").write_text('import "./lib/view.js"; const P = "__WWI_PMAP__";', encoding="utf-8")
        (self.src / "lib" / "view.js").write_text('export const P = "__WWI_PMAP__";', encoding="utf-8")
        (self.src / "helpers" / "run.sh").write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
        (self.src / "test" / "view.test.js").write_text("x", encoding="utf-8")
        (self.src / "gpui-kit.d.ts").write_text("x", encoding="utf-8")
        self.shared = self.tmp / "shared"
        self.shared.mkdir()
        (self.shared / "features.js").write_text("export const KEY = 'here.features';", encoding="utf-8")

    def test_copies_subfolders_scripts_and_shared(self):
        dst = self.tmp / "dst"
        changed = herdr_setup.copy_mod(str(self.src), str(dst), "/r/pmap.py", str(self.shared))
        self.assertIn(os.path.join("lib", "view.js"), changed)
        self.assertIn(os.path.join("helpers", "run.sh"), changed)
        self.assertIn("features.js", changed)
        self.assertFalse((dst / "test").exists())
        self.assertFalse((dst / "gpui-kit.d.ts").exists())
        self.assertIn("/r/pmap.py", (dst / "lib" / "view.js").read_text(encoding="utf-8"))
        self.assertTrue(os.access(dst / "helpers" / "run.sh", os.X_OK))
        self.assertEqual(herdr_setup.copy_mod(str(self.src), str(dst), "/r/pmap.py", str(self.shared)), [])

    def test_without_shared_keeps_old_behaviour(self):
        dst = self.tmp / "dst2"
        changed = herdr_setup.copy_mod(str(self.src), str(dst), "/r/pmap.py")
        self.assertNotIn("features.js", changed)
        self.assertEqual(changed[:2], ["mod.json", "main.js"])


class FeaturesRegistryTest(unittest.TestCase):
    """_shared/features.js 를 node 로 불러 기본값 · enum 검사 · 기본값과 같으면 지우기를 본다."""

    def run_node(self, body):
        script = f"""
import {{ FEATURES, DEFAULTS, GROUPS, feature, withFeature }} from {json.dumps(str(REPO / 'herdr-mod' / '_shared' / 'features.js'))};
{body}
"""
        r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_ids_unique_groups_known_and_defaults(self):
        out = self.run_node("""
const ids = FEATURES.map((f) => f.id);
const groups = new Set(GROUPS.map((g) => g.id));
console.log(JSON.stringify({ dup: ids.length - new Set(ids).size, bad: FEATURES.filter((f) => !groups.has(f.group)).map((f) => f.id),
  enumsOk: FEATURES.filter((f) => f.type === "enum").every((f) => f.choices.some(([c]) => c === f.def)) }));
""")
        self.assertEqual(out["dup"], 0)
        self.assertEqual(out["bad"], [])
        self.assertTrue(out["enumsOk"])

    def test_feature_reads_shared_with_fallbacks(self):
        out = self.run_node("""
const store = { "here.features": { "list.wait_blink": false, "usage.pct": "bogus", "usage.refresh": "30" } };
const sh = (k) => store[k];
const boom = () => { throw new Error("no host"); };
console.log(JSON.stringify({
  off: feature(sh, "list.wait_blink"), badEnum: feature(sh, "usage.pct"), refresh: feature(sh, "usage.refresh"),
  dflt: feature(sh, "list.idle_dim"), noHost: feature(boom, "list.idle_dim"),
  cleared: withFeature({ "list.idle_dim": false }, "list.idle_dim", DEFAULTS["list.idle_dim"]),
  set: withFeature({}, "usage.pct", "left") }));
""")
        self.assertIs(out["off"], False)
        self.assertEqual(out["badEnum"], "used")
        self.assertEqual(out["refresh"], "30")
        self.assertIs(out["dflt"], True)
        self.assertIs(out["noHost"], True)
        self.assertEqual(out["cleared"], {})
        self.assertEqual(out["set"], {"usage.pct": "left"})


if __name__ == "__main__":
    unittest.main()


class ZshBlockTest(unittest.TestCase):
    def test_add_once_and_remove_only_ours(self):
        tmp = Path(tempfile.mkdtemp(prefix="here-zsh-"))
        rc = tmp / ".zshrc"
        rc.write_text("export A=1\n", encoding="utf-8")
        self.assertTrue(herdr_setup.ensure_zsh_block(str(rc)))
        self.assertFalse(herdr_setup.ensure_zsh_block(str(rc)))
        text = rc.read_text(encoding="utf-8")
        self.assertEqual(text.count(herdr_setup.ZSH_BEGIN), 1)
        self.assertIn("HC_TERMINAL_ID", text)
        self.assertTrue(herdr_setup.remove_zsh_block(str(rc)))
        self.assertEqual(rc.read_text(encoding="utf-8"), "export A=1\n")
        self.assertFalse(herdr_setup.ensure_zsh_block(str(tmp / "none")))


class DerivedPathsTest(unittest.TestCase):
    """새 자리(설정 판 · 옛 이름 · zshrc)는 MOD_DST · CLAUDE_SETTINGS 를 따라간다 — 시험이 실제 파일을 못 건드리게."""

    def test_paths_follow_patched_roots(self):
        tmp = tempfile.mkdtemp(prefix="here-derived-")
        with patch.object(herdr_setup, "MOD_DST", os.path.join(tmp, "mods", "here")), \
             patch.object(herdr_setup, "MOD_SRC", os.path.join(tmp, "src", "herdr-mod", "here")), \
             patch.object(herdr_setup, "CLAUDE_SETTINGS", os.path.join(tmp, "home", ".claude", "settings.json")):
            self.assertTrue(herdr_setup._settings_dst().startswith(tmp))
            self.assertTrue(herdr_setup._settings_src().startswith(tmp))
            self.assertTrue(herdr_setup._shared_dir().startswith(tmp))
            self.assertTrue(all(p.startswith(tmp) for p in herdr_setup._old_dsts()))
            self.assertEqual(herdr_setup._zshrc(), os.path.join(tmp, "home", ".zshrc"))
