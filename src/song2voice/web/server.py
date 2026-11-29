"""Loopback MIDI + audio upload service, with persistent inference workers."""

import asyncio
import os
from pathlib import Path
import logging
import shutil
import subprocess
import sys
import threading
import uuid

from aiohttp import web
from .workflow import AUDIO, config, initialize, read

STATIC = Path(__file__).with_name("static")
MAX_AUDIO = 512 * 1024**2
MEDIA = {"reference.wav", "vocal.wav", "preview.mp3"}


def application(config_path):
    path = Path(config_path).resolve()
    jobs = Path(config(path)["workspace"]) / "jobs"
    jobs.mkdir(exist_ok=True, parents=True)

    async def home(request):
        return web.FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    async def static(request):
        return web.FileResponse(STATIC / request.match_info["name"])

    def status(job):
        record = read(job / "status.json")
        if record["stage"] not in ("complete", "failed"):
            pidfile = job / "pid"
            if pidfile.exists():
                try:
                    cmd = Path("/proc", pidfile.read_text(), "cmdline").read_bytes().split(b"\0")
                    running = os.fsencode(job) in cmd
                except OSError:
                    running = False
                if not running:
                    record = read(job / "status.json")
                    if record["stage"] not in ("complete", "failed"):
                        record.update(stage="failed", error="任务进程已退出，请重新提交文件。")
        return record

    async def get_job(request):
        job = jobs / request.match_info["id"]
        if not (job / "status.json").is_file():
            raise web.HTTPNotFound()
        return web.json_response(status(job), headers={"Cache-Control": "no-store"})

    async def recent(request):
        files = sorted(jobs.glob("*/status.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        return web.json_response(
            [status(p.parent) for p in files[:30]], headers={"Cache-Control": "no-store"}
        )

    async def media(request):
        job = jobs / request.match_info["id"]
        name = request.match_info["name"]
        if name not in MEDIA or not (job / name).is_file() or status(job)["stage"] != "complete":
            raise web.HTTPNotFound()
        return web.FileResponse(job / name)

    async def submit(request):
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            raise web.HTTPForbidden()
        job = jobs / uuid.uuid4().hex
        job.mkdir()
        accepted = False
        try:
            reader = await request.multipart()
            inputs = {}
            async for part in reader:
                key = part.name
                filename = Path(part.filename or "").name
                suffix = Path(filename).suffix.lower()
                allowed = {".mid", ".midi"} if key == "midi" else AUDIO
                if key not in ("midi", "reference") or key in inputs or suffix not in allowed:
                    raise ValueError("请各上传一个带歌词 MIDI 和一个参考音频文件")
                dest = job / ("input-" + key + suffix)
                cap = 8 * 1024**2 if key == "midi" else MAX_AUDIO
                size = 0
                with dest.open("xb") as stream:
                    while block := await part.read_chunk(256 * 1024):
                        size += len(block)
                        if size > cap:
                            raise ValueError(f"{filename} 超过 {cap // 1024**2} MB")
                        stream.write(block)
                if not size:
                    raise ValueError("上传文件为空")
                inputs[key] = dest
                if key == "midi":
                    title = Path(filename).stem
            if set(inputs) != {"midi", "reference"}:
                raise ValueError("请选择带歌词 MIDI 和参考音频")
            await asyncio.to_thread(initialize, job, inputs["midi"], inputs["reference"], title)
            env = dict(os.environ)
            env["PYTHONPATH"] = (
                str(Path(__file__).resolve().parents[2]) + os.pathsep + env.get("PYTHONPATH", "")
            )
            with (job / "worker.log").open("a") as log:
                proc = subprocess.Popen(
                    [sys.executable, "-u", "-m", "song2voice.web.workflow", str(path), str(job)],
                    env=env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            accepted = True
            (job / "pid").write_text(str(proc.pid))
            threading.Thread(target=proc.wait, daemon=True).start()
            return web.json_response({"id": job.name}, status=202)
        except (ValueError, KeyError, EOFError, OSError, AssertionError, TypeError) as exc:
            return web.json_response({"error": str(exc) or "文件格式无效"}, status=400)
        finally:
            if not accepted:
                shutil.rmtree(job)

    app = web.Application(client_max_size=MAX_AUDIO + 9 * 1024**2)
    app.router.add_get("/", home)
    app.router.add_get("/{name:app.js|style.css}", static)
    app.router.add_get("/api/jobs", recent)
    app.router.add_post("/api/jobs", submit)
    app.router.add_get("/api/jobs/{id:[0-9a-f]{32}}", get_job)
    app.router.add_get("/media/{id:[0-9a-f]{32}}/{name}", media)
    return app


def serve(path, port=8770):
    logging.basicConfig(level=logging.INFO)
    web.run_app(application(path), host="127.0.0.1", port=port)
