# Nursing Handoff Voice Recorder — Confirmation Strip Interaction

Voice recording for nurse station handoff reports with confirmation strip interaction (noise-resistant, short sentences, reversible). After confirmation, generates structured handoff text that can be exported or sent via Enterprise WeChat bot. Does not replace order systems; solely assists with nursing handoff record-keeping.

## Features

- **Voice Recognition**: Supports Whisper local model (offline-first) with cloud ASR switching
- **Confirmation Strip Interaction**: Shows recognition result after recording; supports confirm, undo, re-record
- **Short Sentence Noise Resistance**: Default 10-second short sentence recording with noise detection and alerts
- **Structured Output**: Auto-extracts patient bed number, nursing priorities, precautions, handoff time
- **Multi-Shift Support**: Independent management for morning/afternoon/night shifts
- **Export Capability**: Supports TXT, JSON, CSV format export
- **Enterprise WeChat Bot**: Webhook sends handoff records to head nurse group
- **Lightweight Embedded Web**: Single-page HTML can be embedded in Enterprise WeChat or hospital portal
- **History Query**: Supports querying historical handoff records by date and shift
- **Audio Playback**: Can replay recording before confirmation

## Tech Stack

- **Language**: Python 3.10+
- **Voice Recognition**: Whisper (local-first, supports cloud ASR extension)
- **CLI Interface**: Curses text interface
- **Web Interface**: Flask/FastAPI + WebSocket
- **Enterprise WeChat**: Webhook bot

## Project Structure

```
nurse-handoff-voice/
├── src/
│   ├── __init__.py
│   ├── config.py          # Configuration management
│   ├── state_machine.py   # Confirmation strip state machine
│   ├── asr_engine.py      # ASR engine abstraction
│   ├── audio_input.py     # Audio input module
│   ├── text_structurer.py # Text structuring
│   ├── wechat_bot.py      # Enterprise WeChat bot
│   ├── cli.py             # CLI main interface
│   ├── audio_storage.py   # Audio file management
│   ├── logger.py          # Logging module
│   ├── exporter.py        # Export module
│   ├── web_server.py      # Web server
│   ├── health.py          # Health check
│   └── main.py            # CLI entry point
├── templates/
│   └── handoff_web.html   # Embedded web page
├── data/
│   ├── samples/           # Sample handoff data
│   └── recordings/        # Audio storage (by shift/date)
├── tests/                 # Unit tests and integration tests
├── scripts/
│   ├── init.sh            # Linux/Mac init script
│   └── init.bat           # Windows init script
├── screenshots/           # Screenshots (to be added)
├── k8s/                   # Kubernetes manifests
├── .env.example           # Environment variable template
├── requirements.txt       # Python dependencies
├── Dockerfile             # Containerized deployment
└── README.md
```

## Installation

```bash
# Clone repository
git clone <repo-url>
cd nurse-handoff-voice

# Create virtual environment
python -m venv venv
source venv/bin/activate  # Linux/Mac
# or venv\Scripts\activate  # Windows

# Install dependencies
pip install -r requirements.txt

# Initialize configuration
cp .env.example .env
# Edit .env and fill in Enterprise WeChat Webhook URL, etc.
```

## Usage

### Quick Start

```bash
# 1. Install dependencies (recommended to run init script first)
# Linux/Mac:
bash scripts/init.sh
# Windows:
scripts\init.bat

# Or manual installation:
python -m venv venv
source venv/bin/activate  # Linux/Mac
# venv\Scripts\activate   # Windows
pip install -r requirements.txt

# 2. Configure environment variables
cp .env.example .env
# Edit .env, fill in Enterprise WeChat Webhook URL:
# WECHAT_WEBHOOK_URL=https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxxxx

# 3. Launch
python -m src.main --mode cli    # CLI mode (terminal interface)
python -m src.main --mode web    # Web mode (browser access)
```

### CLI Mode Interaction Flow

```
1. After startup, select shift (morning/afternoon/night)
2. Press Space or Enter to start recording (default 10s timeout)
3. After recording, recognition result is shown (confirmation strip)
4. Choose: confirm / undo and re-record / re-record
5. After confirmation, auto-send to Enterprise WeChat group (or export locally)
```

### Web Mode

```bash
python -m src.main --mode web --port 5000
# Browser access http://localhost:5000
```

Web mode supports embedding in Enterprise WeChat or hospital portal via iframe.

### Command Line Arguments

| Argument | Description |
|----------|-------------|
| `--mode cli/web` | Switch CLI or Web mode (default: cli) |
| `--debug` | Debug mode, outputs detailed logs |
| `--config <path>` | Specify config file path |
| `--offline` | Pure offline mode, uses local Whisper model |
| `--port <port>` | Web mode port (default: 5000) |

### Export Function

```bash
# Export the most recent handoff record
python -m src.main --export --format json

# Export records for a specified date
python -m src.main --export --date 2026-04-27 --format csv
```

Supported formats: `txt`, `json`, `csv`

## Screenshots

> Screenshots to be added. After capturing, place them in the `screenshots/` directory and reference below.

### CLI Mode Recording Interface
![CLI Recording Interface](screenshots/cli-recording-placeholder.png)

### CLI Mode Confirmation Strip
![CLI Confirmation Strip](screenshots/cli-confirm-placeholder.png)

### Web Mode Main Interface
![Web Main Interface](screenshots/web-main-placeholder.png)

### Web Mode Confirm and Send
![Web Confirm Send](screenshots/web-confirm-placeholder.png)

*To add screenshots: name them with the placeholder filenames above and place them in the `screenshots/` directory.*

## Project Background

This tool aims to reduce the workload of handoff record-keeping at nurse stations. The traditional method requires nurses to manually write or type handoff content, while this tool allows voice input followed by confirmation strip interaction to ensure recognition accuracy, supporting reversible operations to prevent misinput.

**Does not replace order systems**; solely serves as an auxiliary tool for nursing handoff record-keeping.

## FAQ

**Q: Does it need microphone permission?**
A: Yes, microphone access is requested on first use. Permission popup will appear on Windows/macOS.

**Q: Does it support offline use?**
A: Yes, using the local Whisper model allows fully offline operation. Add `--offline` flag.

**Q: How to configure Enterprise WeChat bot?**
A: Add a bot in the Enterprise WeChat group, copy the Webhook URL into `WECHAT_WEBHOOK_URL` in `.env`.

**Q: Is there a recording duration limit?**
A: Default is 10-second short sentence recording, suitable for handoff narration. To adjust, modify `MAX_RECORDING_SECONDS` in `.env`.

**Q: How long are historical records kept?**
A: Default is 7 days; modify `RETENTION_DAYS` in `config.py` to adjust.

**Q: Does Web mode support mobile access?**
A: Yes, recommended for use within LAN. For embedding in Enterprise WeChat, ensure network connectivity.

**Q: How to view logs for troubleshooting?**
A: Log files are located at `logs/handoff.log`; using `--debug` provides more detailed debug info.

---

## Metadata

| Item | Value |
|------|-------|
| Version | v0.1.0 |
| Last Updated | 2026-04-27 |
| Build Status | ![Build](https://img.shields.io/badge/build-none-yellow) |
| License | ![License](https://img.shields.io/badge/license-MIT-green) |
