import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mido
from aiohttp import FormData
from aiohttp.test_utils import TestClient, TestServer

from song2voice.web.server import application


class DirectUploadTests(unittest.IsolatedAsyncioTestCase):
    async def test_uploaded_wav_and_selected_reference_have_distinct_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "web.json"
            example = Path(__file__).resolve().parents[1] / "configs/web.example.json"
            config.write_text(
                json.dumps({**json.loads(example.read_text()), "workspace": str(root)})
            )
            source = mido.MidiFile(charset="utf-8")
            track = source.add_track()
            track.append(mido.MetaMessage("lyrics", text="あ"))
            track.append(mido.Message("note_on", note=60))
            track.append(mido.Message("note_off", note=60, time=480))
            midi = io.BytesIO()
            source.save(file=midi)
            form = FormData()
            form.add_field("midi", midi.getvalue(), filename="score.mid")
            form.add_field("reference", b"original recording", filename="reference.wav")
            async with TestClient(TestServer(application(config))) as client:
                with patch("song2voice.web.server.subprocess.Popen") as worker:
                    worker.return_value.pid = 100
                    response = await client.post("/api/jobs", data=form)
                self.assertEqual(response.status, 202)
                job_id = (await response.json())["id"]
                job = root / "jobs" / job_id
                original = job / json.loads((job / "request.json").read_text())["audio"]
                (job / "reference.wav").write_bytes(b"selected recording")
                self.assertEqual(original.read_bytes(), b"original recording")
                response = await client.get(f"/media/{job_id}/{original.name}")
                self.assertEqual(response.status, 404)
