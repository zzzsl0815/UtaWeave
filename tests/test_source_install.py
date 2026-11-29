import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bootstrap_upstreams


class SourceInstall(unittest.TestCase):
    def test_sparse_checkout_keeps_root_hub_entrypoint_and_skips_demo_assets(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            subprocess.run(["git", "init", "-q", str(source)], check=True)
            git = ["git", "-C", str(source)]
            for filename in ("hubconf.py", "singmos/model.py", "assets/demo.wav"):
                file = source / filename
                file.parent.mkdir(exist_ok=True)
                file.write_text("fixture")
            subprocess.run([*git, "add", "."], check=True)
            subprocess.run([*git, "-c", "user.name=Test", "-c", "user.email=test@example.org",
                            "commit", "-qm", "fixture"], check=True)
            head = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
            row = dict(name="SingMOS", url=str(source), revision=head, directories=["singmos"])
            manifest = root / "manifests/upstreams.lock.json"
            manifest.parent.mkdir()
            manifest.write_text(json.dumps({"upstreams": [row]}))
            vendor = root / "vendor"
            with patch.object(bootstrap_upstreams, "ROOT", root):
                bootstrap_upstreams.bootstrap(vendor)
                bootstrap_upstreams.bootstrap(vendor)
            self.assertTrue((vendor / "SingMOS/hubconf.py").is_file())
            self.assertTrue((vendor / "SingMOS/singmos/model.py").is_file())
            self.assertFalse((vendor / "SingMOS/assets").exists())
