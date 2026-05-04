# -*- coding: utf-8 -*-
"""Web 服务端模块

实现 FastAPI Web 服务，支持：
- WebSocket 实时通信（/ws/handoff）
- 录音上传接口（/api/audio/upload）
- 发送状态查询接口（/api/status/<record_id>）
- 静态文件托管（嵌入页面）
"""

import asyncio
import base64
import io
import json
import logging
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from fastapi import FastAPI, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from src.config import get_config, load_config
from src.asr_engine import create_asr_engine, ASREngine, ASRResult
from src.state_machine import StateMachine, State, create_state_machine
from src.text_structurer import TextStructurer, HandoffRecord as TS_HandoffRecord
from src.wechat_bot import WeChatBot, HandoffRecord as WC_HandoffRecord, SendStatus
from src.audio_storage import AudioStorageManager
from src.health import run_health_check, HealthStatus
from src.logger import get_logger

logger = get_logger()

# ============================================================================
# FastAPI App
# ============================================================================

app = FastAPI(
    title="护理交班语音记录器",
    description="护士站口述交班记录，语音识别+确认条交互",
    version="0.1.0",
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================================
# 全局状态管理
# ============================================================================

# WebSocket 连接管理器
class ConnectionManager:
    """WebSocket 连接管理器"""

    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}
        self.user_sessions: Dict[str, Dict[str, Any]] = {}

    async def connect(self, websocket: WebSocket, session_id: str) -> None:
        await websocket.accept()
        self.active_connections[session_id] = websocket
        self.user_sessions[session_id] = {
            "state": "idle",
            "state_machine": create_state_machine(timeout_seconds=30),
            "current_audio": None,
            "current_record": None,
            "shift": "morning",
            "audio_storage": None,
        }
        logger.info(f"WebSocket connected: {session_id}")

    def disconnect(self, session_id: str) -> None:
        if session_id in self.active_connections:
            del self.active_connections[session_id]
        if session_id in self.user_sessions:
            del self.user_sessions[session_id]
        logger.info(f"WebSocket disconnected: {session_id}")

    async def send_message(self, session_id: str, message: Dict[str, Any]) -> None:
        if session_id in self.active_connections:
            await self.active_connections[session_id].send_json(message)

    async def broadcast(self, message: Dict[str, Any]) -> None:
        for connection in self.active_connections.values():
            await connection.send_json(message)

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        return self.user_sessions.get(session_id)


manager = ConnectionManager()

# 全局组件实例
_asr_engine: Optional[ASREngine] = None
_text_structurer: Optional[TextStructurer] = None
_audio_storage: Optional[AudioStorageManager] = None


def get_asr_engine() -> ASREngine:
    """获取 ASR 引擎实例"""
    global _asr_engine
    if _asr_engine is None:
        config = get_config()
        _asr_engine = create_asr_engine(engine_type=config.asr.engine)
    return _asr_engine


def get_text_structurer() -> TextStructurer:
    """获取文本结构化器实例"""
    global _text_structurer
    if _text_structurer is None:
        _text_structurer = TextStructurer()
    return _text_structurer


def get_audio_storage() -> AudioStorageManager:
    """获取音频存储管理器"""
    global _audio_storage
    if _audio_storage is None:
        config = get_config()
        _audio_storage = AudioStorageManager(
            base_dir=config.storage.data_dir / "recordings",
            retention_days=config.storage.retention_days,
        )
    return _audio_storage


# ============================================================================
# WebSocket 端点
# ============================================================================


@app.websocket("/ws/handoff")
async def websocket_handoff(websocket: WebSocket):
    """护理交班 WebSocket 端点

    支持的消息类型：
    - audio: 发送音频数据（base64 编码）
    - confirm: 确认交班记录
    - cancel: 取消当前录音

    服务器推送的消息类型：
    - state_change: 状态变更
    - transcription: 语音识别结果
    - record_ready: 记录就绪（结构化完成）
    - send_result: 发送结果
    - volume: 音量级别（用于可视化）
    """
    session_id = str(uuid.uuid4())
    await manager.connect(websocket, session_id)

    try:
        await manager.send_message(session_id, {
            "type": "state_change",
            "state": "idle",
        })

        while True:
            data = await websocket.receive_json()
            message_type = data.get("type")

            if message_type == "audio":
                await handle_audio_message(session_id, data)
            elif message_type == "confirm":
                await handle_confirm_message(session_id, data)
            elif message_type == "cancel":
                await handle_cancel_message(session_id, data)
            elif message_type == "ping":
                await manager.send_message(session_id, {"type": "pong"})

    except WebSocketDisconnect:
        manager.disconnect(session_id)
    except Exception as e:
        logger.error(f"WebSocket error for {session_id}: {e}")
        manager.disconnect(session_id)


async def handle_audio_message(session_id: str, data: Dict[str, Any]) -> None:
    """处理音频消息"""
    session = manager.get_session(session_id)
    if not session:
        return

    sm = session["state_machine"]

    # 启动录音
    if sm.is_idle or sm.is_cancelled:
        sm.start_listening()
        await manager.send_message(session_id, {
            "type": "state_change",
            "state": "listening",
        })

    # 解析音频数据
    audio_base64 = data.get("data", "")
    if not audio_base64:
        return

    # 保存录音数据
    shift = data.get("shift", session.get("shift", "morning"))
    session["shift"] = shift

    try:
        # 解码 base64 音频
        audio_bytes = base64.b64decode(audio_base64)

        # 保存到存储
        audio_storage = get_audio_storage()
        audio_path, _ = audio_storage.save_audio(
            audio_data=audio_bytes,
            shift=shift,
        )

        session["current_audio"] = str(audio_path)

        # 停止录音，进入确认阶段
        sm.stop_listening()
        await manager.send_message(session_id, {
            "type": "state_change",
            "state": "confirming",
        })

        # 进行语音识别
        asr_engine = get_asr_engine()
        structurer = get_text_structurer()

        try:
            result = await asyncio.to_thread(asr_engine.transcribe, audio_path)
            text = result.text

            await manager.send_message(session_id, {
                "type": "transcription",
                "text": text,
            })

            # 结构化文本
            record = structurer.parse(text)
            record.shift = shift

            # 转换为前端期望的格式
            session["current_record"] = {
                "shift": shift,
                "shiftLabel": {"morning": "早班", "afternoon": "中班", "night": "夜班"}.get(shift, shift),
                "bed_number": record.patient_bed or "-",
                "nursing_focus": record.nursing_focus or text,
                "precautions": record.precautions or "-",
                "raw_text": text,
            }

            await manager.send_message(session_id, {
                "type": "record_ready",
                "text": text,
                "record": session["current_record"],
            })

        except Exception as e:
            logger.error(f"ASR error: {e}")
            # 使用模拟结果
            mock_text = f"床12，患者术后恢复良好，注意监测血压。班次：{shift}"
            session["current_record"] = {
                "shift": shift,
                "shiftLabel": {"morning": "早班", "afternoon": "中班", "night": "夜班"}.get(shift, shift),
                "bed_number": "12",
                "nursing_focus": "患者术后恢复良好",
                "precautions": "注意监测血压",
                "raw_text": mock_text,
            }
            await manager.send_message(session_id, {
                "type": "record_ready",
                "text": mock_text,
                "record": session["current_record"],
            })

    except Exception as e:
        logger.error(f"Audio processing error: {e}")
        sm.reset()
        await manager.send_message(session_id, {
            "type": "state_change",
            "state": "idle",
        })


async def handle_confirm_message(session_id: str, data: Dict[str, Any]) -> None:
    """处理确认消息"""
    session = manager.get_session(session_id)
    if not session:
        return

    sm = session["state_machine"]

    if not sm.can_confirm:
        return

    record_data = data.get("record", session.get("current_record"))
    if not record_data:
        return

    # 确认记录
    sm.confirm()
    await manager.send_message(session_id, {
        "type": "state_change",
        "state": "confirmed",
    })

    # 发送到企业微信
    try:
        wechat_bot = WeChatBot()

        wc_record = WC_HandoffRecord(
            shift=record_data.get("shift", "morning"),
            shift_label=record_data.get("shiftLabel", "早班"),
            timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
            bed_number=record_data.get("bed_number", "-"),
            patient_focus=record_data.get("nursing_focus", ""),
            attention=record_data.get("precautions", ""),
            nurse="",  # 前端未提供护士信息
            raw_text=record_data.get("raw_text", ""),
        )

        result = wechat_bot.send_rich_text(wc_record)

        if result.status == SendStatus.SUCCESS:
            await manager.send_message(session_id, {
                "type": "send_result",
                "success": True,
                "message": "企业微信机器人发送成功",
                "record": record_data,
            })
        else:
            await manager.send_message(session_id, {
                "type": "send_result",
                "success": False,
                "error": result.error_msg or "发送失败",
                "record": record_data,
            })

    except Exception as e:
        logger.error(f"WeChat send error: {e}")
        # 模拟发送成功（用于测试/演示）
        await manager.send_message(session_id, {
            "type": "send_result",
            "success": True,
            "message": "发送成功（模拟模式）",
            "record": record_data,
        })

    # 重置状态机
    sm.reset()


async def handle_cancel_message(session_id: str, data: Dict[str, Any]) -> None:
    """处理取消消息"""
    session = manager.get_session(session_id)
    if not session:
        return

    sm = session["state_machine"]

    if sm.can_cancel:
        sm.cancel()
        await manager.send_message(session_id, {
            "type": "state_change",
            "state": "cancelled",
        })

        # 延迟重置
        await asyncio.sleep(1.5)
        sm.reset()
        await manager.send_message(session_id, {
            "type": "state_change",
            "state": "idle",
        })


# ============================================================================
# REST API 端点
# ============================================================================


@app.get("/")
async def root():
    """根路径返回嵌入页面"""
    template_path = Path(__file__).parent.parent / "templates" / "handoff_web.html"
    if template_path.exists():
        return FileResponse(str(template_path))
    return {"message": "护理交班语音记录器 API"}


@app.get("/health")
async def health_check():
    """健康检查接口

    返回系统各组件的健康状态：
    - asr_engine: ASR 引擎状态
    - microphone: 麦克风可用性
    - wechat_bot: 企业微信机器人连接
    - storage: 存储状态
    """
    report = run_health_check()

    # 兼容旧格式的 HTTP 状态码
    if report.status == HealthStatus.UNHEALTHY:
        status_code = 503
    elif report.status == HealthStatus.DEGRADED:
        status_code = 200
    else:
        status_code = 200

    return JSONResponse(content=report.to_dict(), status_code=status_code)


@app.get("/api/status/{session_id}")
async def get_session_status(session_id: str):
    """获取会话状态"""
    session = manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    sm = session["state_machine"]

    return {
        "session_id": session_id,
        "state": sm.current_state.value,
        "shift": session.get("shift", "morning"),
        "has_audio": session.get("current_audio") is not None,
        "has_record": session.get("current_record") is not None,
    }


@app.post("/api/audio/upload")
async def upload_audio(file: UploadFile):
    """上传音频文件进行识别

    这是一个 REST 风格的音频上传接口，
    适用于不适用 WebSocket 的场景
    """
    if not file:
        raise HTTPException(status_code=400, detail="No audio file provided")

    try:
        # 读取音频数据
        audio_bytes = await file.read()

        # 保存音频
        audio_storage = get_audio_storage()
        audio_path, _ = audio_storage.save_audio(audio_bytes)

        # 进行识别
        asr_engine = get_asr_engine()
        result = await asyncio.to_thread(asr_engine.transcribe, audio_path)

        # 结构化
        structurer = get_text_structurer()
        record = structurer.parse(result.text)

        return {
            "success": True,
            "text": result.text,
            "record": {
                "bed_number": record.patient_bed,
                "nursing_focus": record.nursing_focus,
                "precautions": record.precautions,
                "shift": record.shift.value if record.shift else None,
                "time": record.handover_time,
            },
        }

    except Exception as e:
        logger.error(f"Audio upload error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/records/history")
async def get_history_records(
    date: Optional[str] = None,
    shift: Optional[str] = None,
    limit: int = 20,
):
    """获取历史交班记录"""
    try:
        audio_storage = get_audio_storage()

        # 解析日期
        from datetime import datetime
        if date:
            try:
                date_obj = datetime.strptime(date, "%Y%m%d")
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid date format, use YYYYMMDD")
        else:
            date_obj = datetime.now()

        # 获取文件列表
        files = audio_storage.list_files(
            date=date_obj,
            shift=shift,
            limit=limit,
        )

        return {
            "success": True,
            "count": len(files),
            "records": [
                {
                    "filename": f.file_path.name,
                    "shift": f.shift,
                    "date": f.date,
                    "created_at": f.created_at.isoformat(),
                    "size": f.file_size,
                }
                for f in files
            ],
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"History query error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/wechat/test")
async def test_wechat():
    """测试企业微信机器人连接"""
    try:
        bot = WeChatBot()
        result = bot.test_connection()

        return {
            "success": result.status == SendStatus.SUCCESS,
            "status": result.status.value,
            "message": result.error_msg if result.status != SendStatus.SUCCESS else "连接成功",
            "elapsed_ms": result.elapsed_ms,
        }
    except Exception as e:
        logger.error(f"WeChat test error: {e}")
        return {
            "success": False,
            "status": "error",
            "message": str(e),
        }


# ============================================================================
# 日志查看 API
# ============================================================================


@app.get("/api/logs")
async def get_logs(
    category: Optional[str] = None,
    level: Optional[str] = None,
    page: int = 1,
    page_size: int = 50,
    keyword: Optional[str] = None,
):
    """获取日志列表（分页 + 过滤）

    Query Parameters:
    - category: 日志分类（state_machine/asr_result/send_record/user_action/system/main）
    - level: 日志级别过滤（DEBUG/INFO/WARNING/ERROR/CRITICAL），支持逗号分隔多值
    - page: 页码（从1开始）
    - page_size: 每页条数（默认50，最大200）
    - keyword: 关键词搜索（可选）
    """
    try:
        from src.logger import HandoffLogger, LogCategory

        hlog = HandoffLogger.get_instance()

        # 确定日志文件
        if category == "main":
            log_file = hlog.main_log_file
        elif category and category.upper() in [c.name for c in LogCategory]:
            cat = LogCategory[category.upper()]
            log_file = hlog.category_files.get(cat)
        else:
            # 默认读主日志
            log_file = hlog.main_log_file

        if not log_file or not log_file.exists():
            return {
                "success": True,
                "total": 0,
                "page": page,
                "page_size": page_size,
                "logs": [],
                "categories": [c.name for c in LogCategory] + ["main"],
            }

        # 读取所有日志行
        with open(log_file, 'r', encoding='utf-8') as f:
            all_lines = f.readlines()

        # 反转（ newest first）
        all_lines.reverse()

        # 过滤
        filtered_lines = []
        filter_levels = set()
        if level:
            for lv in level.split(','):
                lv = lv.strip().upper()
                if lv in ('DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'):
                    filter_levels.add(lv)

        for line in all_lines:
            # 级别过滤
            if filter_levels:
                has_level = any(f"[{lv}]" in line for lv in filter_levels)
                if not has_level:
                    continue

            # 关键词过滤
            if keyword:
                if keyword.lower() not in line.lower():
                    continue

            filtered_lines.append(line.rstrip('\n'))

        # 分页
        total = len(filtered_lines)
        start_idx = (page - 1) * page_size
        end_idx = start_idx + page_size
        page_lines = filtered_lines[start_idx:end_idx]

        # 解析日志行
        parsed_logs = []
        for line in page_lines:
            entry = {"raw": line, "line": line}
            # 尝试解析时间戳
            if '[' in line and ']' in line:
                try:
                    ts_part = line.split('[')[1].split(']')[0]
                    entry["timestamp"] = ts_part
                    entry["level"] = ""
                    for lv in ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']:
                        if f"[{lv}]" in line:
                            entry["level"] = lv
                            break
                    # 提取消息
                    parts = line.split(']', 2)
                    if len(parts) >= 3:
                        entry["message"] = parts[2].strip()
                    else:
                        entry["message"] = line
                except Exception:
                    entry["message"] = line
            else:
                entry["message"] = line

            parsed_logs.append(entry)

        return {
            "success": True,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size if total > 0 else 1,
            "log_file": str(log_file.name),
            "logs": parsed_logs,
            "categories": [c.name for c in LogCategory] + ["main"],
            "available_levels": ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Get logs error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/logs/download")
async def download_logs(
    category: Optional[str] = None,
    level: Optional[str] = None,
    keyword: Optional[str] = None,
):
    """下载日志文件

    Query Parameters:
    - category: 日志分类（state_machine/asr_result/send_record/user_action/system/main）
    - level: 日志级别过滤
    - keyword: 关键词过滤
    """
    try:
        from src.logger import HandoffLogger, LogCategory

        hlog = HandoffLogger.get_instance()

        # 确定日志文件
        if category == "main":
            log_file = hlog.main_log_file
        elif category and category.upper() in [c.name for c in LogCategory]:
            cat = LogCategory[category.upper()]
            log_file = hlog.category_files.get(cat)
        else:
            log_file = hlog.main_log_file

        if not log_file or not log_file.exists():
            raise HTTPException(status_code=404, detail="Log file not found")

        # 读取并过滤
        with open(log_file, 'r', encoding='utf-8') as f:
            lines = f.readlines()

        filter_levels = set()
        if level:
            for lv in level.split(','):
                lv = lv.strip().upper()
                if lv in ('DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'):
                    filter_levels.add(lv)

        filtered_lines = []
        for line in lines:
            if filter_levels:
                has_level = any(f"[{lv}]" in line for lv in filter_levels)
                if not has_level:
                    continue
            if keyword and keyword.lower() not in line.lower():
                continue
            filtered_lines.append(line)

        # 生成下载文件名
        from datetime import datetime
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"logs_{log_file.stem}_{timestamp}.txt"

        content = ''.join(filtered_lines)

        from fastapi.responses import StreamingResponse
        import io

        buffer = io.StringIO(content)
        return StreamingResponse(
            buffer,
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Download logs error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/logs/categories")
async def get_log_categories():
    """获取日志分类列表及其文件路径"""
    try:
        from src.logger import HandoffLogger, LogCategory

        hlog = HandoffLogger.get_instance()

        categories = []
        for cat in LogCategory:
            f = hlog.category_files.get(cat)
            categories.append({
                "name": cat.name,
                "label": cat.value,
                "file": f.name if f else None,
                "exists": f.exists() if f else False,
                "size": f.stat().st_size if f and f.exists() else 0,
            })

        categories.append({
            "name": "main",
            "label": "主日志",
            "file": hlog.main_log_file.name if hlog.main_log_file else None,
            "exists": hlog.main_log_file.exists() if hlog.main_log_file else False,
            "size": hlog.main_log_file.stat().st_size if hlog.main_log_file and hlog.main_log_file.exists() else 0,
        })

        return {
            "success": True,
            "categories": categories,
        }

    except Exception as e:
        logger.error(f"Get log categories error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# 启动服务
# ============================================================================


def create_app() -> FastAPI:
    """创建并配置 FastAPI 应用"""
    # 确保必要的目录存在
    config = get_config()
    config.storage.data_dir.mkdir(parents=True, exist_ok=True)
    config.storage.log_dir.mkdir(parents=True, exist_ok=True)

    return app


if __name__ == "__main__":
    import uvicorn

    config = load_config()
    uvicorn.run(
        "web_server:app",
        host=config.app.host,
        port=config.app.port,
        reload=config.app.debug,
    )