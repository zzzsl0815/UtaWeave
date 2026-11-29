"""V134 native voice conditioning, two independent takes per phrase."""

import random
from pathlib import Path
import sys

import numpy as np
import soundfile as sf
import torch

from ..score import sha
from ..selection import atomic_json

V134 = "cf01212ec49acb3e786d2c910de34abc1e85fbd3541c93bf1bb388d04bfd8037"


def generate(cfg, job, extra=False):
    from ..web.workflow import read, stage

    repo = Path(cfg["vocalrender_repo"])
    sys.path[:0] = [str(repo / "src"), str(repo / "scripts")]
    from infer_vocalrender_svs_single import build_svs_prompt_from_entry, encode_prompt_audio
    from vocalrender.model.voxcpm2 import VoxCPM2Model, LoRAConfig
    from vocalrender.model.utils import get_out_sample_rate

    ck = Path(cfg["checkpoint"])
    digest = sha(ck / "lora_weights.safetensors")
    if digest != V134:
        raise ValueError("当前配置的权重与 V134 第 2427 步不一致")
    torch.set_num_threads(2)
    model = VoxCPM2Model.from_local(
        cfg["base_model"],
        training=True,
        lora_config=LoRAConfig(**read(ck / "lora_config.json")["lora_config"]),
    )
    model.config.dtype = "bfloat16"
    model.device = "cuda:0"
    model = model.float().to(model.device).eval().requires_grad_(False)
    good, bad = model.load_lora_weights(str(ck), device=model.device)
    if bad or set(good) != {k for k, _ in model.named_parameters() if "lora_" in k}:
        raise ValueError("V134 LoRA 参数加载不完整")
    model.set_lora_enabled(True)
    sr = get_out_sample_rate(model)
    ref = encode_prompt_audio(str(job / "reference.wav"), model)
    if sr != 48000 or ref is None or not ref.numel():
        raise ValueError("音色参考编码失败，或生成采样率不匹配")
    atomic_json(
        job / "model.json",
        dict(checkpoint_sha256=digest, steps=10, cfg=2.0, lora_strength=1.0, sample_rate=sr),
    )
    rows = read(job / "phrases.json")
    indices = read(job / "retakes.json") if extra else list(range(len(rows)))
    indices.sort(key=lambda i: rows[i]["duration"])
    dest = job / "takes"
    dest.mkdir(exist_ok=True)
    seeds = (4151,) if extra else (3101, 3102)
    completed = 0
    for seed in seeds:
        for start in range(0, len(indices), 6):
            batch = indices[start : start + 6]
            for attempt in range(3):
                if not batch:
                    break
                key = seed + start * 11 + attempt * 1031
                random.seed(key)
                np.random.seed(key)
                torch.manual_seed(key)
                prompts = [build_svs_prompt_from_entry(rows[i]["score"], model) for i in batch]
                with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
                    waves = model.generate_batch(
                        target_texts=prompts,
                        prompt_audio_feats=[ref] * len(prompts),
                        cfg_value=2.0,
                        inference_timesteps=10,
                        max_len=220,
                        temperature=1.0,
                        fsq_temperature=0.0,
                        verbose=False,
                    )
                retry = []
                for i, w in zip(batch, waves, strict=True):
                    x = w.detach().float().cpu().numpy().reshape(-1)
                    if (
                        not len(x)
                        or len(x) / sr >= 34
                        or not np.isfinite(x).all()
                        or abs(x).max() < 0.008
                    ):
                        retry.append(i)
                        continue
                    sf.write(dest / f"{i:04}-{seed}.flac", x, sr, subtype="PCM_24")
                    completed += 1
                batch = retry
            if batch:
                raise ValueError(f"第 {batch[0] + 1} 句未能生成有效音频")
            stage(
                job,
                "retake" if extra else "sing",
                completed=completed,
                total=len(seeds) * len(indices),
            )


if __name__ == "__main__":
    from ..web.workflow import config

    generate(config(sys.argv[1]), Path(sys.argv[2]), "extra" in sys.argv[3:])
