# UtaWeave

UtaWeave 是一款面向日语和英语歌曲的 AI 歌声合成工具，核心模型基于 VocalRender-Pro 微调而成。

上传带词 MIDI 和一段参考录音，UtaWeave 就能用参考音色唱出你的旋律，无需训练专属声库，也无需逐音调教。网页可试听成品与实际选中的音色参考，并下载 48 kHz、24 bit 单声道人声 WAV。当前发布模型是 VocalRender-Pro 加 V134 第 2,427 步 LoRA，适用于非商业研究。[模型卡](MODEL_CARD.md)

[在线试听 50 首歌曲片段，可切换东雪莲和泠鸢两种合成音色](https://zzzsl0815.github.io/UtaWeave/)

## 一键安装并启动

在 Linux x86_64 GPU 主机上运行以下命令。需要支持 BF16 和 PyTorch CUDA 12.8 的 NVIDIA GPU 与驱动、Python 3.11 或 3.12（含 `venv` 和开发头文件）、C/C++ 编译器、Git、Git LFS、curl 和 flock。模型文件合计约 17.1 GiB，首次安装还需容纳两套 Python/CUDA 环境、下载缓存和生成文件，建议预留至少 60 GiB。安装器从 GitHub、Hugging Face、PyPI 和 PyTorch 软件源下载依赖。

```bash
git clone --depth 1 https://github.com/zzzsl0815/UtaWeave.git
cd UtaWeave
./start.sh
```

首次启动会拉取固定版本的上游代码和模型、校验 SHA-256、安装依赖并检查 GPU 推理环境。看到服务地址后打开 [本机生成页](http://127.0.0.1:8770/)。以后仍用 `./start.sh`，按 Ctrl+C 停止网页服务。GPU 机器在远程时，在自己的电脑上执行以下命令，并在该电脑打开同一地址。

```bash
ssh -N -L 8770:127.0.0.1:8770 user@server
```

| 需要做什么 | 命令或位置 |
| --- | --- |
| 只安装、提前准备模型，或中断后重试 | `./install.sh` |
| 换服务端口 | `./start.sh --port 8771`，SSH 转发中的服务端端口也改为 8771 |
| 把依赖和模型装到数据盘 | 在首次运行前设 `export UTAWEAVE_RUNTIME=/data/utaweave-runtime`，后续启动沿用此值。默认目录是仓库下的 `.runtime/` |
| 指定解释器或软件源 | `PYTHON` 指定 Python，`HF_ENDPOINT`、`PIP_INDEX_URL`、`TORCH_INDEX_URL` 分别指定 Hugging Face、PyPI 和匹配 CUDA 12.8 的 PyTorch 软件源 |
| 已有完整的本机部署 | 用已有 Web 环境运行 `PYTHON=/path/to/web/bin/python ./install.sh --reuse /path/to/web.local.json`，通过检查后运行 `./start.sh`。字段可查 [Web 配置示例](configs/web.example.json) 和 [参考声音配置示例](configs/reference_runtime.example.json) |

安装器分别创建网页、参考处理与 ASR 共用的环境（Transformers 4.57.6）和 VocalRender 环境（Transformers 5.0.0）。优先使用系统 FFmpeg，也支持使用随 Python 依赖安装的 FFmpeg。模型来源、文件大小和散列可在[模型清单](manifests/models.lock.json)查看。

## 如何准备输入、取得成品

1. **上传带词 MIDI。** 支持标准 PPQ MIDI type 0/1，主唱旋律应是可唯一识别的单声部轨。每个歌词事件与对应音符起点同 tick，可以放在旋律轨或独立歌词轨，也兼容逐音对齐的卡拉 OK Text 事件。日语推荐写实际唱出的假名，汉字会转换读音，英文保留原拼写。延音写 `-` 或 `ー`，换气写 `br` 或 `AP`，显式休止写 `SP`，换行帮助确定句界。
2. **上传参考声音。** 支持 WAV、FLAC、MP3、M4A 等格式，可用歌曲或清唱，至少 3 秒。选主唱单一、连续且干净的录音；分离残留、叠唱和原录音的混响都会影响生成音色。
3. **点击「生成演唱」。** GPU 按任务排队。生成结束后可对照试听原速成品与选中的参考窗口，并下载 WAV。刷新页面后可从「最近生成」找回任务。默认任务目录为 `runs/direct/jobs/<任务 ID>/`，其中 `phrases.json` 记录分句谱面，`selection.json` 记录每句选中的演唱，`joins.json` 记录拼接位置。

## 技术路线

- **训练数据与权重。** 从 417.39 小时录音中识别演唱区间，结合叠唱、回声、音质与人工试听筛出 120 小时，以歌曲隔离训练、验证和测试。用真实谱校准的 VocalParse A-1500 给整句出谱，再用歌词文件和 ASR 核验。98.70 小时带谱及歌词监督数据用于训练 V129。从其第 4.5 轮起，用精选日语伪谱、真实日语谱、真实英文谱按 5∶2∶1 重复微调，得到 V134。[完整技术路线与验证结果](docs/TECHNICAL_ROUTE.zh-CN.md)
- **参考音色。** big_beta7 分离人声，Mel20 去混响，SingMOS Pro 为有效人声窗口评分，选出一个连续片段供各句共用。[第三方实现与模型](THIRD_PARTY_NOTICES.md)
- **读谱与生成。** 按 MIDI 速度变化计算音符时刻，优先在换行、呼吸和空隙处分句，目标约 10.5 秒，常规上限 15.6 秒。V134 每句先唱两遍，用 ASR、日语音素、音高和时长比较候选，必要时补唱。选好的演唱只裁首尾静音，按谱面句间休止原速拼接。纯日语和纯英语唱句更适合当前模型；日英混唱、密集拟声词和复杂休止仍可能出现错音或漏字。[切句](src/song2voice/direct_score.py) · [候选回听](src/song2voice/rendering/take_score.py) · [拼接](src/song2voice/rendering/direct_join.py)
