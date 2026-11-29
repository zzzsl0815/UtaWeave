"""Run one lyric MIDI and one reference recording through the direct singer."""

import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from ..direct_score import plan
from ..selection import atomic_json, require_reference

AUDIO = {".wav", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".aif", ".aiff"}


def read(path):
    return json.loads(Path(path).read_bytes())


def config(path):
    path = Path(path).resolve()
    cfg = read(path)
    for key in (
        "workspace",
        "render_python",
        "vocalrender_repo",
        "checkpoint",
        "base_model",
        "reference_runtime",
        "asr_model",
        "ctc_model",
        "ctc_vocab",
    ):
        cfg[key] = os.path.abspath(path.parent / Path(cfg[key]).expanduser())
    if cfg.get("audit_python"):
        cfg["audit_python"] = os.path.abspath(path.parent / Path(cfg["audit_python"]).expanduser())
    if "/" in cfg.get("ffmpeg", ""):
        cfg["ffmpeg"] = str((path.parent / cfg["ffmpeg"]).resolve())
    return cfg


def stage(job, state, **extra):
    value = read(job / "status.json")
    if value["stage"] != state:
        value.pop("completed", None)
        value.pop("total", None)
    value.update(stage=state, updated=time.time(), **extra)
    atomic_json(job / "status.json", value)


def command(args):
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        [str(Path(__file__).resolve().parents[2]), env.get("PYTHONPATH", "")]
    )
    subprocess.run(list(map(str, args)), env=env, check=True)


def reference(cfg, job, source):
    from ..references import prepare_stems
    from ..reference_auto import prepare

    with tempfile.TemporaryDirectory(dir=job, prefix="reference-") as tmp:
        root = Path(tmp)
        decoded = root / "input.wav"
        command(
            [
                cfg["ffmpeg"],
                "-nostdin",
                "-loglevel",
                "error",
                "-i",
                source,
                "-vn",
                "-map",
                "0:a:0",
                "-ar",
                "44100",
                "-ac",
                "2",
                "-c:a",
                "pcm_f32le",
                decoded,
            ]
        )
        import soundfile as sf

        if sf.info(decoded).duration < 3:
            raise ValueError("音色参考至少需要 3 秒有效音频")
        try:
            prepare_stems(decoded, root / "front", cfg["reference_runtime"], dereverb=True)
            stage(job, "select_reference")
            selected = require_reference(
                prepare(root / "front", root / "selection", {"processing": "dereverb"})
            )
        except subprocess.CalledProcessError as exc:
            logs = sorted(root.rglob("*.log"), key=lambda p: p.stat().st_mtime)
            detail = logs[-1].read_text(errors="replace")[-1200:] if logs else str(exc)
            raise ValueError("参考音频处理失败：" + detail) from exc
        shutil.copyfile(selected["audio"], job / "reference.wav")
        return dict(
            window=selected["source_window"], singmos=selected["score"], sha256=selected["sha256"]
        )


def run(path, job):
    cfg = config(path)
    try:
        with (Path(cfg["workspace"]) / "gpu.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            stage(job, "separate")
            request = read(job / "request.json")
            meta = reference(cfg, job, job / request["audio"])
            atomic_json(job / "reference.json", meta)
            rows = read(job / "phrases.json")
            stage(job, "sing", phrases=len(rows))
            command([cfg["render_python"], "-u", "-m", "song2voice.rendering.direct", path, job])
            stage(job, "select_take")
            command([sys.executable, "-u", "-m", "song2voice.rendering.take_score", path, job])
            if read(job / "retakes.json"):
                stage(job, "retake")
                command(
                    [
                        cfg["render_python"],
                        "-u",
                        "-m",
                        "song2voice.rendering.direct",
                        path,
                        job,
                        "extra",
                    ]
                )
                stage(job, "select_take")
                command([sys.executable, "-u", "-m", "song2voice.rendering.take_score", path, job])
            from ..rendering.direct_join import assemble

            stage(job, "join")
            seconds = assemble(job)
            command(
                [
                    cfg["ffmpeg"],
                    "-nostdin",
                    "-loglevel",
                    "error",
                    "-y",
                    "-i",
                    job / "vocal.wav",
                    "-c:a",
                    "libmp3lame",
                    "-b:a",
                    "128k",
                    job / "preview.mp3",
                ]
            )
            stage(job, "complete", seconds=seconds, reference=meta)
    except Exception as exc:
        stage(job, "failed", error=str(exc))
        raise


def initialize(folder, midi, audio, title):
    rows = plan(midi)
    atomic_json(folder / "phrases.json", rows)
    atomic_json(folder / "request.json", dict(audio=audio.name))
    atomic_json(
        folder / "status.json",
        dict(id=folder.name, title=title, stage="queued", phrases=len(rows), updated=time.time()),
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
