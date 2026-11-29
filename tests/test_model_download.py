import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from download_models import fetch, unpack_members


class ModelArchiveTests(unittest.TestCase):
    def test_completed_partial_is_published_without_download(self):
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory) / "weights"
            dest.with_suffix(".part").write_bytes(b"abc")
            fetch("unused", dest, hashlib.sha256(b"abc").hexdigest(), size=3)
            self.assertEqual(dest.read_bytes(), b"abc")
            self.assertFalse(dest.with_suffix(".part").exists())

    def test_extracts_only_locked_files_and_rejects_ambiguous_names(self):
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory) / "models"
            dest.mkdir()
            archive = dest / "release.zip"
            item = dict(path="model.onnx", bytes=3, sha256=hashlib.sha256(b"abc").hexdigest())
            with ZipFile(archive, "w") as z:
                z.writestr("../escaped", b"no")
                z.writestr("bundle/model.onnx", b"abc")
            unpack_members(archive, dest, [item])
            self.assertEqual((dest / "model.onnx").read_bytes(), b"abc")
            self.assertFalse((dest.parent / "escaped").exists())
            with ZipFile(archive, "a") as z:
                z.writestr("other/model.onnx", b"abc")
            with self.assertRaises(ValueError):
                unpack_members(archive, dest, [item])
