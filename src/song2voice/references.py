"""Separate and dereverberate uploaded reference audio."""
import json
import os
from pathlib import Path
import subprocess

from .score import save, sha


def prepare_stems(audio, out, runtime_path, dereverb=True):
    """Reuse the same separator for a target song without scoring references."""
    audio, out = Path(audio).resolve(), Path(out).resolve()
    runtime = json.loads(Path(runtime_path).read_text())
    config = dict(audio=str(audio),out=str(out),runtime=runtime,policy=dict(dereverb=dereverb))
    out.mkdir(parents=True,exist_ok=True)
    job = out/'separation_job.local.json'
    marker = out/'separation.json'
    if job.exists() and json.loads(job.read_text()) != config:
        raise ValueError('Separation configuration changed; use a new output directory')
    save(job,config)
    if marker.exists():
        record = json.loads(marker.read_text())
        if record['source_sha256'] != sha(audio):
            raise ValueError('Source audio changed')
        for name, asset in record['files'].items():
            if sha(out/name) != asset['sha256']:
                raise ValueError('Cached stem changed: '+name)
        return record
    env = dict(os.environ)
    env['PYTHONPATH'] = str(Path(__file__).resolve().parents[1])+os.pathsep+env.get('PYTHONPATH','')
    with (out/'separate.log').open('a') as stream:
        subprocess.run([runtime['python'],'-u','-m','song2voice.reference_audio','--config',str(job)],
            env=env,stdout=stream,stderr=subprocess.STDOUT,check=True)
    return json.loads(marker.read_text())
