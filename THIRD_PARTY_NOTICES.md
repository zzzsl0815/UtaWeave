# 第三方代码与模型

UtaWeave 自有代码采用 Apache-2.0。安装器从上游取得以下组件，上游代码、模型与数据各自的许可证和署名条款继续适用。

| 组件 | 在当前流程中的用途 | 上游 |
| --- | --- | --- |
| VocalRender / VocalRender-Pro | 参考音色条件下的歌唱合成 | [代码](https://github.com/pymaster17/VocalRender) · [基础模型](https://huggingface.co/pymaster/VocalRender) |
| SingCrawl / MSST-WebUI | 运行 MelBand RoFormer 分离和去混响 | [代码与许可证](https://github.com/pymaster17/SingCrawl) · [big_beta7](https://huggingface.co/pcunwa/Mel-Band-Roformer-big) · [Mel20](https://huggingface.co/anvuew/dereverb_mel_band_roformer) |
| SingMOS Pro / S3PRL | 给参考片段打分，使用转换后的 wav2vec2 权重 | [SingMOS](https://github.com/South-Twilight/SingMOS) · [S3PRL](https://huggingface.co/s3prl/converted_ckpts) |
| Qwen3-ASR、RomajiASR | 比较生成候选与输入歌词的发音 | [Qwen3-ASR](https://huggingface.co/Qwen/Qwen3-ASR-1.7B) · [RomajiASR](https://github.com/Xiantaidu/RomajiASR) |

日语读音转换使用 pyopenjtalk-plus，MIDI 使用 mido，音频解码与试听编码使用 FFmpeg。上游源码版本、模型文件 SHA-256 和项目适配器的研究用途可查阅[源码清单](manifests/upstreams.lock.json)、[模型清单](manifests/models.lock.json)和[模型卡](MODEL_CARD.md)。
