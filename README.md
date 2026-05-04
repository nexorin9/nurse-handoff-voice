# 护理交班语音记录器——确认条小交互

护士站口述交班记录，语音识别 + 确认条交互（抗噪、短句、可撤销），确认后生成结构化交班文本，可导出或通过企业微信机器人发送。不替代医嘱系统，仅做护理交班记录。

## 功能特性

- **语音识别**：支持 Whisper 本地模型（离线优先）和云端 ASR 切换
- **确认条交互**：录完语音后显示识别结果，支持确认、撤销、重录
- **短句抗噪**：默认 10 秒以内短句录制，噪声检测与提示
- **结构化输出**：自动提取患者床号、护理重点、注意事项、交接时间
- **多班次支持**：早班/中班/夜班记录独立管理
- **导出能力**：支持文本、JSON、CSV 格式导出
- **企业微信机器人**：Webhook 发送交班记录到护士长群
- **轻嵌入 Web**：单页 HTML 可嵌入企业微信或院内门户
- **历史查询**：支持按日期、班次查询历史交班记录
- **录音回放**：确认前可重新播放录音

## 技术栈

- **语言**：Python 3.10+
- **语音识别**：Whisper（本地优先，支持云端 ASR 扩展）
- **CLI 界面**：Curses 文本界面
- **Web 界面**：Flask/FastAPI + WebSocket
- **企业微信**：Webhook 机器人

## 目录结构

```
nurse-handoff-voice/
├── src/
│   ├── __init__.py
│   ├── config.py          # 配置管理
│   ├── state_machine.py   # 确认条状态机
│   ├── asr_engine.py      # ASR 引擎抽象
│   ├── audio_input.py     # 音频输入模块
│   ├── text_structurer.py # 文本结构化
│   ├── wechat_bot.py      # 企业微信机器人
│   ├── cli.py             # CLI 主界面
│   ├── audio_storage.py   # 录音文件管理
│   ├── logger.py          # 日志模块
│   ├── exporter.py        # 导出模块
│   ├── web_server.py      # Web 服务
│   ├── health.py          # 健康检查
│   └── main.py            # CLI 入口
├── templates/
│   └── handoff_web.html   # 嵌入 Web 页面
├── data/
│   ├── samples/           # 示例交班数据
│   └── recordings/        # 录音存储（按班次/日期）
├── tests/                 # 单元测试与集成测试
├── scripts/
│   ├── init.sh            # Linux/Mac 初始化脚本
│   └── init.bat           # Windows 初始化脚本
├── screenshots/           # 截图（待补充）
├── .env.example           # 环境变量示例
├── requirements.txt       # Python 依赖
├── Dockerfile             # 容器化部署
└── README.md
```

## 安装

```bash
# 克隆仓库
git clone <repo-url>
cd nurse-handoff-voice

# 创建虚拟环境
python -m venv venv
source venv/bin/activate  # Linux/Mac
# 或 venv\Scripts\activate  # Windows

# 安装依赖
pip install -r requirements.txt

# 初始化配置
cp .env.example .env
# 编辑 .env 填入企业微信 Webhook URL 等
```

## 使用

### 快速开始

```bash
# 1. 安装依赖（推荐先运行初始化脚本）
# Linux/Mac:
bash scripts/init.sh
# Windows:
scripts\init.bat

# 或手动安装:
python -m venv venv
source venv/bin/activate  # Linux/Mac
# venv\Scripts\activate   # Windows
pip install -r requirements.txt

# 2. 配置环境变量
cp .env.example .env
# 编辑 .env，填入企业微信 Webhook URL：
# WECHAT_WEBHOOK_URL=https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxxxx

# 3. 启动
python -m src.main --mode cli    # CLI 模式（终端界面）
python -m src.main --mode web    # Web 模式（浏览器访问）
```

### CLI 模式交互流程

```
1. 启动后显示主菜单，选择班次（早班/中班/夜班）
2. 按空格键或回车开始录音（默认10秒超时）
3. 录音结束显示识别结果（确认条）
4. 选择确认/撤销重录/重新录音
5. 确认后自动发送至企业微信群（或导出本地）
```

### Web 模式

```bash
python -m src.main --mode web --port 5000
# 浏览器访问 http://localhost:5000
```

Web 模式支持嵌入企业微信或院内门户，可通过 iframe 集成。

### 命令行参数

| 参数 | 说明 |
|------|------|
| `--mode cli/web` | 切换 CLI 或 Web 模式（默认 cli） |
| `--debug` | 调试模式，输出详细日志 |
| `--config <path>` | 指定配置文件路径 |
| `--offline` | 纯离线模式，使用本地 Whisper 模型 |
| `--port <port>` | Web 模式端口（默认 5000） |

### 导出功能

```bash
# 导出最近一次交班记录
python -m src.main --export --format json

# 导出指定日期的记录
python -m src.main --export --date 2026-04-27 --format csv
```

支持的格式：`txt`、`json`、`csv`

## 截图预览

> 以下截图待补充。截取后请放置于 `screenshots/` 目录，并在下方对应位置引用。

### CLI 模式录音界面
![CLI 录音界面](screenshots/cli-recording-placeholder.png)

### CLI 模式确认条交互
![CLI 确认条](screenshots/cli-confirm-placeholder.png)

### Web 模式主界面
![Web 主界面](screenshots/web-main-placeholder.png)

### Web 模式确认发送
![Web 确认发送](screenshots/web-confirm-placeholder.png)

*如需添加截图：请将截图命名为上述占位符文件名，放置于 `screenshots/` 目录即可。*

## 项目背景

本工具旨在减轻护士站交班记录的工作负担。传统方式需要护士手动书写或键入交班内容，而本工具允许口述后通过确认条交互确保识别准确度，支持可撤销操作防止误输入。

**不替代医嘱系统**，仅作为护理交班记录的辅助工具。

## 常见问题

**Q: 需要麦克风权限吗？**
A: 是的，首次使用时会请求麦克风访问权限。在 Windows/macOS 上首次运行时会弹出权限请求。

**Q: 支持离线使用吗？**
A: 是的，使用本地 Whisper 模型可以完全离线运行。添加 `--offline` 参数即可。

**Q: 如何配置企业微信机器人？**
A: 在企业微信群中添加机器人，将 Webhook URL 填入 `.env` 文件的 `WECHAT_WEBHOOK_URL`。

**Q: 录音时长有限制吗？**
A: 默认 10 秒短句录制，适合交班口述。如需调整，可在 `.env` 中修改 `MAX_RECORDING_SECONDS`。

**Q: 历史记录保存多久？**
A: 默认保留 7 天，可在 `config.py` 中修改 `RETENTION_DAYS` 调整。

**Q: Web 模式支持手机访问吗？**
A: 支持，建议在局域网内使用。嵌入企业微信时需确保网络互通。

**Q: 如何查看日志排查问题？**
A: 日志文件位于 `logs/handoff.log`，使用 `--debug` 参数可获取更详细的调试信息。

---

## 支持作者

如果您觉得这个项目对您有帮助，欢迎打赏支持！
Wechat:gdgdmp
![Buy Me a Coffee](buymeacoffee.png)

**Buy me a coffee (crypto)**

| 币种 | 地址 |
|------|------|
| BTC | `bc1qc0f5tv577z7yt59tw8sqaq3tey98xehy32frzd` |
| ETH / USDT | `0x3b7b6c47491e4778157f0756102f134d05070704` |
| SOL | `6Xuk373zc6x6XWcAAuqvbWW92zabJdCmN3CSwpsVM6sd` |