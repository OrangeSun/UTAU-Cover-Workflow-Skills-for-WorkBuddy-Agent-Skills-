# UTAU Cover Workflow Skills (for WorkBuddy / Agent Skills)

一套面向 **UTAU 翻唱制作全流程** 的开箱即用 Agent Skills（兼容 WorkBuddy / Claude Code 风格的 `SKILL.md` 目录规范）。覆盖从声库排障、歌声扒带转工程、音量 dyn 调参、纯代码混音母带、代码美术双语 PV，到版权披露与 B 站投稿文案的完整链路。

## 包含的 6 个 Skill

| 目录 / 安装包名 | 作用 | 自带可运行脚本 |
|---|---|---|
| `openutau-singer-setup` | UTAU 声库乱码文件名修复（只改副本不动原库）、音素器匹配、MCP socket 配置、`OpenUtau.Cli` 标准化音素化与确定性渲染 | `check_singer.py`, `run_cli.py`（纯标准库） |
| `vocal-to-ustx` | GAME large 歌声转录 + RMVPE/pYIN 双参考投票修八度/偏音 + 写入连续音高 `pitd` 曲线生成精确 USTX，含双参考客观指标评估 | `game_transcribe.py`, `make_rmvpe_ref.py`, `make_pyin_ref.py`, `refine_melody.py`, `build_ustx_from_melody.py`, `evaluate_melody.py` |
| `utau-dyn-tuning` | 纯元音主体窗口锚定的字间响度补偿、可选乐句拱形 `dyn`，完全不触碰发声/overlap，带发声不变断言与自检 | `apply_dyn.py`（含 `--self-test`） |
| `cover-mix-master` | 小节对齐的多轨同步裁剪（自动避开截断尾奏）、EQ/压缩/侧链避让/卷积混响、线性 -14 LUFS 归一化与 4x 超采样真峰值限制 | `mix_master.py`（含 `--self-test`） |
| `codeart-pv-pipeline` | 单张曲绘 + 纯 numpy/scipy 代码美术（运镜/音频驱动光效/散景/雨丝可选）多进程并行 PV 渲染，同字号中日双语 ASS/SRT、封面图与限码率发布版 | `pv_engine.py`, `render_parallel.py`, `lyrics_to_ass.py`, `make_cover.py`（含自检） |
| `cover-release-compliance` | 区分传统 UTAU 歌声合成与 AI 歌声合成的准确披露文案、四层版权分析、CC BY 署名、B 站标题/简介/投稿清单模板 | 纯模板（`assets/`）与规则（`references/`） |

## 安装方式

- **WorkBuddy**：将某个 skill 文件夹放入用户级技能目录 `~/.workbuddy/skills/<skill-name>/`（或将 `zips/` 中对应的 zip 解压到该目录）。重启/新开会话即可被自动识别。
- 也可只解压需要的子集，各 skill 相互独立；跨 skill 协作的接口通过普通文件传递（如 `cuts_map.json`、`lyrics.json`、`wav`、`ustx`）。

## 快速自检（无需声库和模型权重即可验证核心代码）

```bash
python utau-dyn-tuning/scripts/apply_dyn.py --self-test
python cover-mix-master/scripts/mix_master.py --self-test      # 需要 PATH 中有 ffmpeg
python codeart-pv-pipeline/scripts/pv_engine.py --self-test
python codeart-pv-pipeline/scripts/render_parallel.py --self-test
```

## 隐私与版权约定（公开分享版已默认遵守）

- 本仓库**不包含**任何个人本机路径、用户名、私人联系方式、声库采样或 `.frq` 文件、第三方歌曲音频或完整歌词、用户曲绘、模型权重文件。
- **模型权重不随本仓库分发**：请自行从官方模型卡下载，并遵守其各自许可：
  - `openvpi/GAME` 模型权重通常为 **CC BY-NC-SA 4.0（仅限非商业用途）**，使用前请核对 Hugging Face 模型页的最新许可文本。
  - RMVPE、Demucs 等遵循其各自模型与代码许可证。
- 声库与伴奏音色的许可**以各自 readme 原文为准**：公开发布翻唱视频时，请在简介/文档中写明声库录音制作者、角色设计者、音色库 CC BY 署名及原曲词曲作者。
- 传统 UTAU（如 WORLDLINE-R）属于声码器/波形拼接歌声合成，**不等同于 AI 声音合成或 AI 换声**；披露 AI 使用时请准确区分歌声合成方式与制作流程中的 AI 辅助环节。

## 依赖环境

- Python 3.10+（脚本在 3.13 下测试通过）
- 常用包：`numpy`, `scipy`, `pyyaml`, `soundfile`；按需：`onnxruntime`, `pretty_midi`, `librosa`, `rmvpe-onnx`, `demucs`
- 外部程序：`ffmpeg`（含 `ffprobe`、`libass`、`libx264`）、`OpenUtau.Cli`（渲染/音素化时通过 `--cli` 或环境变量 `OPENUTAU_CLI` 指定）、中文字体 `Noto Sans SC` / 日文字体 `Noto Sans JP`（SIL OFL）。

## License

本仓库中所有原创脚本、文档与模板以 **MIT License** 发布（各子目录内附 `LICENSE`）。第三方依赖、模型权重与音源采样各自遵循其原有许可证。
