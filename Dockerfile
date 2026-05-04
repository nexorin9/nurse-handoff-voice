# -*- coding: utf-8 -*-
"""护理交班语音记录器 Dockerfile

构建镜像:
  docker build -t nurse-handoff-voice:latest .

运行容器 (CLI 模式):
  docker run --rm -it \
    --device /dev/snd:/dev/snd \
    -e ASR_ENGINE=whisper \
    -e ASR_MODEL_NAME=base \
    nurse-handoff-voice:latest \
    python -m src.main --mode cli

运行容器 (Web 模式):
  docker run --rm -it \
    -p 8080:8080 \
    -e ASR_ENGINE=whisper \
    -e ASR_MODEL_NAME=base \
    -e WECHAT_WEBHOOK_URL=https://qyapi.weixin.qq.com/... \
    nurse-handoff-voice:latest \
    python -m src.main --mode web --host 0.0.0.0

使用 Docker Compose:
  docker-compose up -d
  docker-compose logs -f
"""

FROM python:3.10-slim

# 防止 Python 缓冲区问题
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# 安装系统依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    # 音频处理
    libasound2-dev \
    portaudio19-dev \
    libportaudio2 \
    # Whisper 依赖
    ffmpeg \
    # 工具
    curl \
    git \
    && rm -rf /var/lib/apt/lists/*

# 设置工作目录
WORKDIR /app

# 复制依赖文件
COPY requirements.txt .

# 安装 Python 依赖
# 先安装 torch (CPU 版本) 以加速构建
RUN pip install --no-cache-dir torch torchaudio --index-url https://download.pytorch.org/whl/cpu

# 安装其他依赖
RUN pip install --no-cache-dir \
    openai-whisper>=20231117 \
    pyaudio>=0.2.14 \
    soundfile>=0.12.1 \
    pygame>=2.5.0 \
    flask>=3.0.0 \
    flask-socketio>=5.3.0 \
    fastapi>=0.109.0 \
    uvicorn>=0.27.0 \
    requests>=2.31.0 \
    python-dotenv>=1.0.0 \
    loguru>=0.7.2 \
    pytest>=8.0.0 \
    pytest-asyncio>=0.23.0 \
    python-dateutil>=2.8.2

# 复制项目文件
COPY . .

# 创建必要目录
RUN mkdir -p /app/data/recordings /app/logs

# 设置环境变量默认值
ENV APP_MODE=cli
ENV APP_HOST=0.0.0.0
ENV APP_PORT=8080
ENV ASR_ENGINE=mock
ENV ASR_MODEL_NAME=base
ENV ASR_LANGUAGE=zh
ENV AUDIO_FORMAT=wav
ENV AUDIO_SAMPLE_RATE=16000
ENV DATA_DIR=/app/data
ENV LOG_DIR=/app/logs

# 暴露端口 (Web 模式)
EXPOSE 8080

# 默认入口点
ENTRYPOINT ["python", "-m", "src.main"]

# 默认参数 (CLI 模式)
CMD ["--mode", "cli"]

# 注释说明:
# - 使用 --device /dev/snd:/dev/snd 映射音频设备 (Linux)
# - Windows Docker Desktop 不支持直接音频设备映射，需使用麦克风模拟或远程 ASR
# - 生产环境建议使用 --read-only 和非 root 用户
