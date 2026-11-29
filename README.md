# UtaWeave

上传带歌词的 MIDI 和参考声音，生成单轨演唱。页面可试听生成结果和实际选中的音色片段，并下载 48 kHz、24 bit 单声道 WAV。任务在后台运行，刷新页面后可从「最近生成」找回。

## 启动

在 Linux GPU 主机上用 Web 环境运行：

```bash
pip install -e '.[ui]'
cp -n configs/web.example.json configs/web.local.json
cp -n configs/reference_runtime.example.json configs/reference_runtime.local.json
utaweave serve --config configs/web.local.json --port 8770
```

先将两个本地配置中的模型和 Python 路径指向实际安装位置。浏览器打开本机 8770 端口；远程主机可通过 SSH 转发。Web 进程读写 `workspace`，GPU 任务串行运行。音频和任务记录保存在该目录。

| 运行环境 | 配置位置 | 用途 |
| --- | --- | --- |
| Web / MIDI | 启动服务的 Python，安装 `.[ui]` | MIDI 读取、日语汉字读音、切句、参考筛选编排、拼接 |
| 参考声音 | `reference_runtime.python` | 使用 SingCrawl 的 MSST、big_beta7 和 MelBand RoFormer 去混响，再由 SingMOS Pro 对候选片段评分。模型和 SingMOS SSL 权重路径见参考配置 |
| VocalRender | `render_python` | 安装带 CUDA 的 Torch、匹配的 torchaudio 及 `requirements-render.txt`；配置 VocalRender-Pro、VocalRender 源码和本仓库的 V134 适配器 |
| 候选回听 | `audit_python` | 安装匹配 CUDA 的 Torch 和 `.[audit]`；配置本地 Qwen3-ASR-1.7B、RomajiASR ONNX 和词表 |

`ffmpeg` 用于解码上传的参考声音、编码快速试听。V134 第 2427 步的两个适配器文件位于 `weights/v134-step2427`，从 Git 克隆项目后用 Git LFS 获取权重。

## MIDI 和参考声音

- 使用标准 PPQ MIDI（type 0/1）。主唱轨必须是可唯一识别的单声部旋律。Lyrics 事件与音符起点同 tick，可以在旋律轨或独立歌词轨。也兼容逐音符对齐的卡拉 OK Text 事件。
- 推荐逐音符写实际唱出的假名。一个音符可写多个假名；日语汉字会转换成读音，拉丁字母按原文送入模型。延音用 `-` 或 `ー`，呼吸可标 `br` 或 `AP`，显式休止可标 `SP`。换行可标记句界。
- 参考声音可以是带伴奏的录音或清唱。系统在人声分离、去混响后寻找连续、清晰且有足够有效人声的片段；结果页显示该片段在上传文件中的位置。如果没有足够清晰的候选，会给出失败原因。

## 生成

切句目标约 10.5 秒，常规句上限 15.6 秒。用 MIDI 的速度图换算实际音符时刻，在唱句内保留音高、延音归属和休止；用累计时值误差量化 VocalRender 时值。分句优先使用换行、换气和音符空隙。

V134 以原生音色条件生成，LoRA 各部分强度为 1，CFG 为 2，采样 10 步。每句生成两遍，以输入谱面为目标比较候选的歌词、旋律和时长，必要时补唱一次。选中的片段仅裁去多余的首尾静音，按 MIDI 句间休止原速拼接，从第一句人声开始导出。快速试听为 MP3，下载为无损 WAV。

每个任务保留 `phrases.json`（实际模型输入）、`reference.json`（音色窗口）、`candidates.json`、`selection.json` 和 `joins.json`（逐句取样边界）。这些记录可用于复查某句的发音或连接。
