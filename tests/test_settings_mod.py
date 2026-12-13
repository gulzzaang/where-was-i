"""herdr-mod/here-settings(Here 설정 판) 테스트 — 계산 부분(model.js)은 node --test 로, 설치 복사는 copy_mod 로 본다."""
import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MOD_DIR = REPO / "herdr-mod" / "here-settings"
TEST_DIR = MOD_DIR / "test"
SHARED_DIR = REPO / "herdr-mod" / "_shared"


def load_setup():
    spec = importlib.util.spec_from_file_location("herdr_setup_settings", REPO / "scripts" / "herdr_setup.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@unittest.skipUnless(shutil.which("node"), "node 없음")
class SettingsModelNodeTests(unittest.TestCase):
    def test_node_tests_pass(self):
        files = sorted(str(p) for p in TEST_DIR.glob("*.test.js"))
        self.assertTrue(files, f"시험 파일 없음: {TEST_DIR}")
        res = subprocess.run(["node", "--test", *files], cwd=REPO, capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, msg=f"node --test 실패:\nstdout={res.stdout[-4000:]}\nstderr={res.stderr[-2000:]}")


class SettingsModFilesTests(unittest.TestCase):
    def test_mod_json_is_dialog_overlay(self):
        import json

        manifest = json.loads((MOD_DIR / "mod.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["place"], "none")
        self.assertEqual(manifest["title"], "Here 설정")
        self.assertEqual(manifest["overlay"]["kind"], "dialog")
        self.assertTrue(manifest["overlay"].get("modal"))

    def test_main_imports_features_and_model_not_a_copy(self):
        main = (MOD_DIR / "main.js").read_text(encoding="utf-8")
        self.assertIn('from "./features.js"', main)
        self.assertIn('from "./model.js"', main)
        self.assertIn('"__WWI_PMAP__"', main)
        self.assertFalse((MOD_DIR / "features.js").exists(), "features.js 는 _shared 에만 둔다(설치가 복사)")

    def test_model_does_not_import_herdr(self):
        model = (MOD_DIR / "model.js").read_text(encoding="utf-8")
        self.assertNotIn('from "herdr"', model)
        self.assertNotIn('from "gpui', model)

    def test_copy_mod_installs_settings_with_features_and_without_tests(self):
        setup = load_setup()
        tmp = tempfile.mkdtemp(prefix="wwi-settings-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        dst = os.path.join(tmp, "here-settings")
        changed = setup.copy_mod(str(MOD_DIR), dst, "/repo/pmap.py", str(SHARED_DIR))
        for name in ("mod.json", "main.js", "model.js", "features.js", os.path.join("icons", "x.svg")):
            self.assertIn(name, changed)
            self.assertTrue(os.path.exists(os.path.join(dst, name)), name)
        self.assertFalse(os.path.exists(os.path.join(dst, "test")), "test/ 는 설치하지 않는다")
        main = Path(dst, "main.js").read_text(encoding="utf-8")
        self.assertIn('const PMAP = "/repo/pmap.py"', main)
        self.assertNotIn("__WWI_PMAP__", main)


if __name__ == "__main__":
    unittest.main()
