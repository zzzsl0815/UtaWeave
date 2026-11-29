from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import setup_runtime


class RuntimeInstallation(unittest.TestCase):
    def test_generated_configuration_references_the_locked_install(self):
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp)
            with patch.object(setup_runtime, "STATE", state), patch("shutil.which", return_value="/bin/ffmpeg"):
                web = setup_runtime.config(setup_runtime.configure())
            ref = setup_runtime.read(web["reference_runtime"])
            files = set()
            for row in setup_runtime.read(setup_runtime.ROOT / "manifests/models.lock.json")["models"]:
                base = setup_runtime.ROOT if row["id"] == "v134-step2427" else state / "models"
                files.update(base / row["root"] / item["path"] for item in row["files"])
            for key in ("ctc_model", "ctc_vocab"):
                self.assertIn(Path(web[key]), files)
            for key in ("separator_config", "separator_weights", "dereverb_config", "dereverb_weights",
                        "singmos_weights", "singmos_ssl"):
                self.assertIn(Path(ref[key]), files)
            for key in ("base_model", "checkpoint", "asr_model"):
                self.assertIn(Path(web[key]), {p.parent for p in files})
            self.assertEqual(web["audit_python"], ref["python"])
            self.assertNotEqual(web["render_python"], web["audit_python"])
            self.assertEqual(Path(web["vocalrender_repo"]), state / "vendor/VocalRender")
            self.assertEqual(Path(ref["msst_root"]), state / "vendor/SingCrawl/MSST-WebUI")
            self.assertEqual(Path(ref["singmos_repo"]), state / "vendor/SingMOS")
