"""Configure the two environments, check the actual inference imports and launch the UI."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
STATE = Path(os.environ.get("UTAWEAVE_RUNTIME", ROOT / ".runtime")).expanduser().resolve()
sys.path.insert(0, str(ROOT / "src"))
from verify_models import digest
from song2voice.selection import atomic_json
from song2voice.web.workflow import config, read


def configure():
    models = STATE / "models"
    vendor = STATE / "vendor"
    py = STATE / "web/bin/python"
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        link = STATE / "web/bin/ffmpeg"
        if not link.exists():
            link.symlink_to(ffmpeg)
    ref = read(ROOT / "configs/reference_runtime.example.json")
    ref.update(python=str(py), ffmpeg=ffmpeg, msst_root=str(vendor / "SingCrawl/MSST-WebUI"),
               singmos_repo=str(vendor / "SingMOS"), separator_config=str(models / "beta7/big_beta7.yaml"),
               separator_weights=str(models / "beta7/big_beta7.ckpt"),
               dereverb_config=str(models / "mel20/dereverb_mel_band_roformer_anvuew.yaml"),
               dereverb_weights=str(models / "mel20/dereverb_mel_band_roformer_mono_anvuew_sdr_20.4029.ckpt"),
               singmos_weights=str(models / "singmos/ft_wav2vec2_large_ll60k_mdf_p1_200epochs_all_192epochs.pth"),
               singmos_ssl=str(models / "singmos-ssl/wav2vec_vox_new.pt"))
    atomic_json(STATE / "reference.json", ref)
    web = dict(workspace=str(ROOT / "runs/direct"), render_python=str(STATE / "render/bin/python"),
               audit_python=str(py), ffmpeg=ffmpeg, vocalrender_repo=str(vendor / "VocalRender"),
               checkpoint=str(ROOT / "weights/v134-step2427"), base_model=str(models / "VocalRender-Pro"),
               reference_runtime=str(STATE / "reference.json"), asr_model=str(models / "Qwen3-ASR-1.7B"),
               ctc_model=str(models / "RomajiASR-v1.0.0/model.onnx"),
               ctc_vocab=str(models / "RomajiASR-v1.0.0/phoneme_vocab.json"))
    atomic_json(STATE / "web.json", web)
    return STATE / "web.json"


def environment(paths=()):
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT / "src"), *map(str, paths), env.get("PYTHONPATH", "")])
    return env


def check(config_path, web_python):
    web = config(config_path)
    ref = read(web["reference_runtime"])
    model_dirs = {
        "vocalrender-pro": Path(web["base_model"]),
        "v134-step2427": Path(web["checkpoint"]),
        "qwen3-asr": Path(web["asr_model"]),
    }
    configured_files = {
        "model.onnx": web["ctc_model"],
        "phoneme_vocab.json": web["ctc_vocab"],
        "big_beta7.yaml": ref["separator_config"],
        "big_beta7.ckpt": ref["separator_weights"],
        "dereverb_mel_band_roformer_anvuew.yaml": ref["dereverb_config"],
        "dereverb_mel_band_roformer_mono_anvuew_sdr_20.4029.ckpt": ref["dereverb_weights"],
        "ft_wav2vec2_large_ll60k_mdf_p1_200epochs_all_192epochs.pth": ref["singmos_weights"],
        "wav2vec_vox_new.pt": ref["singmos_ssl"],
    }
    for row in read(ROOT / "manifests/models.lock.json")["models"]:
        name = row["id"]
        for item in row["files"]:
            filename = item["path"]
            path = model_dirs[name] / filename if name in model_dirs else Path(configured_files[filename])
            if not path.is_file():
                raise ValueError(f"Missing model asset: {path}")
            if digest(path) not in [item["sha256"], *item.get("compatible_sha256", [])]:
                raise ValueError(f"Unexpected model SHA-256: {path}")
        print("Verified", name, flush=True)

    subprocess.run([web["ffmpeg"], "-version"], check=True, stdout=subprocess.DEVNULL)
    gpu = "import torch; assert torch.cuda.is_available(), 'CUDA unavailable'; torch.zeros(1, device='cuda'); "
    probes = [
        (web_python, (), "import aiohttp, mido, soundfile, librosa, pyopenjtalk; assert pyopenjtalk.g2p('歌')"),
        (ref["python"], [ref["msst_root"], ref["singmos_repo"]], gpu +
         "from inference.msst_infer import MSSeparator; from modules.bs_roformer import MelBandRoformer; "
         "import hubconf, s3prl.upstream.wav2vec2.hubconf"),
        (web.get("audit_python", web_python), (), gpu +
         "from qwen_asr import Qwen3ASRModel; import pyworld, soxr, onnxruntime, pyopenjtalk; "
         "from song2voice.rendering.take_score import acoustic; import json, sys, numpy as np; "
         "acoustic(json.loads(sys.argv[1]))(np.zeros(16000, dtype='float32'))"),
        (web["render_python"], [Path(web["vocalrender_repo"]) / "src", Path(web["vocalrender_repo"]) / "scripts"],
         gpu + "assert torch.cuda.is_bf16_supported(), 'GPU lacks BF16 support'; "
         "import torchaudio; from infer_vocalrender_svs_single import encode_prompt_audio; "
         "from vocalrender.preprocessing import create_lightweight_preprocessor; "
         "from vocalrender.model.voxcpm2 import VoxCPM2Model, LoRAConfig"),
    ]
    for interpreter, extra, code in probes:
        env = environment(extra)
        env["PATH"] = str(Path(web_python).parent) + os.pathsep + env.get("PATH", "")
        subprocess.run([interpreter, "-c", code, json.dumps(web)], env=env, check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("configure", "reuse", "start"))
    parser.add_argument("--config", type=Path)
    parser.add_argument("--port", type=int, default=8770)
    args = parser.parse_args()
    active = STATE / "active.json"
    if args.action == "start":
        settings = read(active)
        python, cfg = settings["python"], settings["config"]
        env = environment()
        env["PATH"] = str(Path(python).parent) + os.pathsep + env.get("PATH", "")
        os.execve(python, [python, "-m", "song2voice", "serve", "--config", cfg, "--port", str(args.port)], env)
    cfg = configure() if args.action == "configure" else args.config.resolve(strict=True)
    check(cfg, sys.executable)
    atomic_json(active, {"python": sys.executable, "config": str(cfg)})
    print("Ready. Run ./start.sh")


if __name__ == "__main__":
    main()
