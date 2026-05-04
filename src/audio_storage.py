# -*- coding: utf-8 -*-
"""录音文件管理模块

实现录音文件管理（保存、命名、清理过期文件），按班次/日期组织目录
"""

import shutil
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, List, Tuple
from dataclasses import dataclass
import logging
import re

logger = logging.getLogger(__name__)


# 班次枚举
class Shift:
    MORNING = "morning"      # 早班  6:00-14:00
    AFTERNOON = "afternoon"  # 中班  14:00-22:00
    NIGHT = "night"          # 夜班  22:00-6:00

    @classmethod
    def from_hour(cls, hour: int) -> str:
        """根据小时返回班次"""
        if 6 <= hour < 14:
            return cls.MORNING
        elif 14 <= hour < 22:
            return cls.AFTERNON
        else:
            return cls.NIGHT

    @classmethod
    def display_name(cls, shift: str) -> str:
        """班次中文名"""
        names = {
            cls.MORNING: "早班",
            cls.AFTERNOON: "中班",
            cls.NIGHT: "夜班"
        }
        return names.get(shift, shift)


@dataclass
class AudioFileInfo:
    """录音文件信息"""
    file_path: Path
    shift: str
    date: str  # YYYYMMDD
    created_at: datetime
    duration: float
    file_size: int


class AudioStorageManager:
    """录音文件存储管理器"""

    def __init__(
        self,
        base_dir: Optional[Path] = None,
        retention_days: int = 7
    ):
        if base_dir is None:
            base_dir = Path(__file__).parent.parent / "data" / "recordings"
        self.base_dir = Path(base_dir)
        self.retention_days = retention_days
        self._ensure_base_dir()

    def _ensure_base_dir(self):
        """确保基础目录存在"""
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _get_shift_dir(self, shift: str, date: Optional[datetime] = None) -> Path:
        """获取班次目录路径"""
        if date is None:
            date = datetime.now()
        date_str = date.strftime("%Y%m%d")
        shift_dir = self.base_dir / date_str / shift
        shift_dir.mkdir(parents=True, exist_ok=True)
        return shift_dir

    def generate_filename(
        self,
        shift: Optional[str] = None,
        date: Optional[datetime] = None,
        extension: str = "wav"
    ) -> str:
        """生成录音文件名

        格式：班次_YYYYMMDD_HHMMSS_序号.wav
        例如：morning_20260427_083015_001.wav
        """
        if date is None:
            date = datetime.now()
        if shift is None:
            shift = Shift.from_hour(date.hour)

        date_str = date.strftime("%Y%m%d")
        time_str = date.strftime("%H%M%S")

        # 检查同秒内是否有其他文件，生成序号
        counter = 1
        while True:
            filename = f"{shift}_{date_str}_{time_str}_{counter:03d}.{extension}"
            if not (self.base_dir / date_str / shift / filename).exists():
                break
            counter += 1
            if counter > 999:
                time_str = date.strftime("%H%M%S") + f"_{counter}"
                break

        return filename

    def save_audio(
        self,
        audio_data: bytes,
        shift: Optional[str] = None,
        date: Optional[datetime] = None,
        duration: float = 0.0,
        extension: str = "wav"
    ) -> Tuple[Path, AudioFileInfo]:
        """保存录音文件

        Args:
            audio_data: 音频数据
            shift: 班次（默认自动判断）
            date: 日期时间（默认当前）
            duration: 时长（秒）
            extension: 文件扩展名

        Returns:
            (文件路径, 文件信息)
        """
        if date is None:
            date = datetime.now()
        if shift is None:
            shift = Shift.from_hour(date.hour)

        filename = self.generate_filename(shift, date, extension)
        shift_dir = self._get_shift_dir(shift, date)
        file_path = shift_dir / filename

        # 写入文件
        with open(file_path, 'wb') as f:
            f.write(audio_data)

        file_size = file_path.stat().st_size

        info = AudioFileInfo(
            file_path=file_path,
            shift=shift,
            date=date.strftime("%Y%m%d"),
            created_at=date,
            duration=duration,
            file_size=file_size
        )

        logger.info(f"录音已保存: {file_path}")
        return file_path, info

    def get_audio_path(
        self,
        date: Optional[datetime] = None,
        shift: Optional[str] = None,
        filename: Optional[str] = None
    ) -> Optional[Path]:
        """获取录音文件路径

        Args:
            date: 日期
            shift: 班次
            filename: 文件名（若已知）

        Returns:
            文件路径或 None
        """
        if date is None:
            date = datetime.now()
        if shift is None:
            shift = Shift.from_hour(date.hour)

        if filename:
            return self.base_dir / date.strftime("%Y%m%d") / shift / filename

        # 返回该班次最新的文件
        shift_dir = self.base_dir / date.strftime("%Y%m%d") / shift
        if not shift_dir.exists():
            return None

        files = sorted(shift_dir.glob("*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
        return files[0] if files else None

    def list_files(
        self,
        date: Optional[datetime] = None,
        shift: Optional[str] = None,
        limit: Optional[int] = None
    ) -> List[AudioFileInfo]:
        """列出录音文件

        Args:
            date: 日期（默认今天）
            shift: 班次（默认全部）
            limit: 返回数量限制

        Returns:
            文件信息列表
        """
        if date is None:
            date = datetime.now()
        date_str = date.strftime("%Y%m%d")
        target_dir = self.base_dir / date_str

        if not target_dir.exists():
            return []

        if shift:
            target_dir = target_dir / shift
            if not target_dir.exists():
                return []

        result = []
        pattern = re.compile(r"^(morning|afternoon|night)_\d{8}_\d{6}_\d{3}\.wav$")

        for file_path in sorted(target_dir.glob("*.wav"), key=lambda p: p.stat().st_mtime, reverse=True):
            if not pattern.match(file_path.name):
                continue

            stat = file_path.stat()
            parts = file_path.stem.split("_")

            # 从文件名解析创建时间
            try:
                created_at = datetime.strptime(f"{parts[1]}_{parts[2]}", "%Y%m%d_%H%M%S")
            except ValueError:
                created_at = datetime.fromtimestamp(stat.st_mtime)

            info = AudioFileInfo(
                file_path=file_path,
                shift=parts[0],
                date=parts[1],
                created_at=created_at,
                duration=0.0,  # 不从文件读取
                file_size=stat.st_size
            )
            result.append(info)

            if limit and len(result) >= limit:
                break

        return result

    def cleanup_old_files(self, days: Optional[int] = None) -> int:
        """清理过期文件

        Args:
            days: 保留天数（默认使用 self.retention_days）

        Returns:
            删除的文件数量
        """
        if days is None:
            days = self.retention_days

        cutoff_date = datetime.now() - timedelta(days=days)
        deleted_count = 0

        for date_dir in self.base_dir.iterdir():
            if not date_dir.is_dir():
                continue

            # 解析日期目录
            try:
                dir_date = datetime.strptime(date_dir.name, "%Y%m%d")
            except ValueError:
                continue

            if dir_date < cutoff_date:
                # 删除整个日期目录
                try:
                    shutil.rmtree(date_dir)
                    deleted_count += 1
                    logger.info(f"已删除过期目录: {date_dir}")
                except Exception as e:
                    logger.error(f"删除目录失败: {date_dir}, error: {e}")

        return deleted_count

    def get_storage_stats(self) -> dict:
        """获取存储统计"""
        total_files = 0
        total_size = 0
        by_shift = {Shift.MORNING: 0, Shift.AFTERNOON: 0, Shift.NIGHT: 0}
        by_date = {}

        for date_dir in self.base_dir.iterdir():
            if not date_dir.is_dir():
                continue

            try:
                dir_date = datetime.strptime(date_dir.name, "%Y%m%d")
            except ValueError:
                continue

            by_date[date_dir.name] = 0

            for shift_dir in date_dir.iterdir():
                if not shift_dir.is_dir():
                    continue

                if shift_dir.name in by_shift:
                    shift_count = len(list(shift_dir.glob("*.wav")))
                    by_shift[shift_dir.name] += shift_count
                    by_date[date_dir.name] += shift_count
                    total_files += shift_count

                for f in shift_dir.glob("*.wav"):
                    total_size += f.stat().st_size

        return {
            "total_files": total_files,
            "total_size_bytes": total_size,
            "total_size_mb": round(total_size / 1024 / 1024, 2),
            "by_shift": by_shift,
            "by_date": by_date,
            "retention_days": self.retention_days
        }

    def export_file_list(self, output_path: Optional[Path] = None) -> List[dict]:
        """导出文件列表为 JSON

        Args:
            output_path: 输出文件路径

        Returns:
            文件信息字典列表
        """
        all_files = []

        for date_dir in self.base_dir.iterdir():
            if not date_dir.is_dir():
                continue

            for shift_dir in date_dir.iterdir():
                if not shift_dir.is_dir():
                    continue

                for file_path in shift_dir.glob("*.wav"):
                    stat = file_path.stat()
                    parts = file_path.stem.split("_")

                    all_files.append({
                        "filename": file_path.name,
                        "path": str(file_path),
                        "shift": parts[0],
                        "date": parts[1],
                        "created_time": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                        "size_bytes": stat.st_size
                    })

        if output_path:
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(all_files, f, ensure_ascii=False, indent=2)
            logger.info(f"文件列表已导出到: {output_path}")

        return all_files


def get_shift_from_datetime(dt: Optional[datetime] = None) -> str:
    """从日期时间获取班次"""
    if dt is None:
        dt = datetime.now()
    return Shift.from_hour(dt.hour)


def format_shift_display(shift: str) -> str:
    """格式化班次显示"""
    return Shift.display_name(shift)