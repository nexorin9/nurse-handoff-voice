# -*- coding: utf-8 -*-
"""历史记录存储模块

实现交班记录的历史存储、查询和导出
按班次/日期组织目录，支持 JSON 持久化
"""

import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, List, Tuple
from dataclasses import dataclass, asdict
import logging
import re

from src.text_structurer import HandoffRecord, Shift

logger = logging.getLogger(__name__)


@dataclass
class HistoryRecord:
    """历史记录数据结构"""
    record_id: str           # 记录唯一ID
    patient_bed: str = ""    # 患者床号
    nursing_focus: str = ""  # 护理重点
    precautions: str = ""    # 注意事项
    handover_time: str = ""  # 交接时间
    shift: str = ""          # 班次 (morning/afternoon/night)
    raw_text: str = ""       # 原始语音文本
    created_at: float = 0.0  # 创建时间戳
    sent: bool = False       # 是否已发送

    @classmethod
    def from_handoff_record(cls, record: HandoffRecord, record_id: str, sent: bool = True) -> "HistoryRecord":
        """从 HandoffRecord 转换为 HistoryRecord"""
        return cls(
            record_id=record_id,
            patient_bed=record.patient_bed or "",
            nursing_focus=record.nursing_focus or "",
            precautions=record.precautions or "",
            handover_time=record.handover_time or "",
            shift=record.shift.value if record.shift else "",
            raw_text=record.raw_text or "",
            created_at=record.created_at,
            sent=sent
        )

    def to_dict(self) -> dict:
        """转换为字典"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "HistoryRecord":
        """从字典创建"""
        return cls(**data)

    def to_handoff_record(self) -> HandoffRecord:
        """转换为 HandoffRecord"""
        record = HandoffRecord(
            patient_bed=self.patient_bed,
            nursing_focus=self.nursing_focus,
            precautions=self.precautions,
            handover_time=self.handover_time,
            shift=Shift(self.shift) if self.shift else None,
            raw_text=self.raw_text,
            created_at=self.created_at
        )
        return record

    def format_display(self) -> str:
        """格式化显示"""
        shift_names = {
            "morning": "早班",
            "afternoon": "中班",
            "night": "夜班"
        }
        shift_display = shift_names.get(self.shift, self.shift)
        created_dt = datetime.fromtimestamp(self.created_at)
        time_str = created_dt.strftime("%H:%M:%S")

        lines = []
        lines.append(f"[{self.record_id}] {created_dt.strftime('%Y-%m-%d')} {shift_display} {time_str}")
        if self.patient_bed:
            lines.append(f"  床号: {self.patient_bed}")
        if self.nursing_focus:
            lines.append(f"  重点: {self.nursing_focus[:50]}{'...' if len(self.nursing_focus) > 50 else ''}")
        if self.precautions:
            lines.append(f"  注意: {self.precautions[:50]}{'...' if len(self.precautions) > 50 else ''}")
        lines.append(f"  状态: {'已发送' if self.sent else '未发送'}")
        return "\n".join(lines)


class HistoryStore:
    """历史记录存储器"""

    def __init__(
        self,
        base_dir: Optional[Path] = None,
        retention_days: int = 30
    ):
        if base_dir is None:
            base_dir = Path(__file__).parent.parent / "data" / "history"
        self.base_dir = Path(base_dir)
        self.retention_days = retention_days
        self._ensure_base_dir()

    def _ensure_base_dir(self):
        """确保基础目录存在"""
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _get_date_dir(self, date: Optional[datetime] = None) -> Path:
        """获取日期目录路径"""
        if date is None:
            date = datetime.now()
        date_dir = self.base_dir / date.strftime("%Y%m%d")
        date_dir.mkdir(parents=True, exist_ok=True)
        return date_dir

    def _get_shift_dir(self, shift: str, date: Optional[datetime] = None) -> Path:
        """获取班次目录路径"""
        date_dir = self._get_date_dir(date)
        shift_dir = date_dir / shift
        shift_dir.mkdir(parents=True, exist_ok=True)
        return shift_dir

    def _generate_record_id(self, shift: str, date: Optional[datetime] = None) -> str:
        """生成记录ID"""
        if date is None:
            date = datetime.now()
        date_str = date.strftime("%Y%m%d")
        time_str = date.strftime("%H%M%S")
        return f"{shift}_{date_str}_{time_str}"

    def save_record(self, record: HandoffRecord, sent: bool = True) -> Tuple[str, Path]:
        """保存交班记录

        Args:
            record: 交班记录
            sent: 是否已发送

        Returns:
            (记录ID, 文件路径)
        """
        if record.shift is None:
            shift_str = "unknown"
        else:
            shift_str = record.shift.value

        record_id = self._generate_record_id(shift_str, datetime.fromtimestamp(record.created_at))
        shift_dir = self._get_shift_dir(shift_str, datetime.fromtimestamp(record.created_at))

        history_record = HistoryRecord.from_handoff_record(record, record_id, sent)
        file_path = shift_dir / f"{record_id}.json"

        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(history_record.to_dict(), f, ensure_ascii=False, indent=2)

        logger.info(f"历史记录已保存: {file_path}")
        return record_id, file_path

    def get_record(self, record_id: str) -> Optional[HistoryRecord]:
        """获取单条记录

        Args:
            record_id: 记录ID

        Returns:
            HistoryRecord 或 None
        """
        # 在所有日期目录中搜索
        for date_dir in self.base_dir.iterdir():
            if not date_dir.is_dir():
                continue
            # 尝试直接匹配
            file_path = date_dir / f"{record_id}.json"
            if file_path.exists():
                with open(file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    return HistoryRecord.from_dict(data)
            # 在班次子目录中搜索
            for shift_dir in date_dir.iterdir():
                if not shift_dir.is_dir():
                    continue
                file_path = shift_dir / f"{record_id}.json"
                if file_path.exists():
                    with open(file_path, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                        return HistoryRecord.from_dict(data)
        return None

    def list_records(
        self,
        date: Optional[datetime] = None,
        shift: Optional[str] = None,
        limit: Optional[int] = None,
        offset: int = 0
    ) -> List[HistoryRecord]:
        """列出历史记录

        Args:
            date: 日期（默认今天）
            shift: 班次（默认全部）
            limit: 返回数量限制
            offset: 跳过数量

        Returns:
            历史记录列表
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
        pattern = re.compile(r"^(morning|afternoon|night|unknown)_\d{8}_\d{6}\.json$")

        # 收集所有文件
        files = []
        if shift:
            files = list(target_dir.glob("*.json"))
        else:
            for shift_dir in target_dir.iterdir():
                if shift_dir.is_dir():
                    files.extend(shift_dir.glob("*.json"))

        # 按修改时间排序（最新的在前）
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)

        for file_path in files:
            if not pattern.match(file_path.name):
                continue

            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    record = HistoryRecord.from_dict(data)
                    result.append(record)
            except (json.JSONDecodeError, KeyError) as e:
                logger.warning(f"读取记录失败: {file_path}, error: {e}")
                continue

        # 应用分页
        total = len(result)
        if offset > 0:
            result = result[offset:]
        if limit and limit > 0:
            result = result[:limit]

        return result

    def list_records_by_date_range(
        self,
        start_date: datetime,
        end_date: Optional[datetime] = None,
        shift: Optional[str] = None,
        limit: Optional[int] = None
    ) -> List[HistoryRecord]:
        """按日期范围查询记录

        Args:
            start_date: 开始日期
            end_date: 结束日期（默认今天）
            shift: 班次过滤
            limit: 返回数量限制

        Returns:
            历史记录列表
        """
        if end_date is None:
            end_date = datetime.now()

        result = []
        current_date = start_date

        while current_date <= end_date:
            records = self.list_records(date=current_date, shift=shift)
            result.extend(records)
            current_date += timedelta(days=1)

            if limit and len(result) >= limit:
                break

        if limit:
            result = result[:limit]

        return result

    def count_records(
        self,
        date: Optional[datetime] = None,
        shift: Optional[str] = None
    ) -> int:
        """统计记录数量

        Args:
            date: 日期（默认今天）
            shift: 班次

        Returns:
            记录数量
        """
        return len(self.list_records(date=date, shift=shift))

    def delete_record(self, record_id: str) -> bool:
        """删除记录

        Args:
            record_id: 记录ID

        Returns:
            是否成功删除
        """
        record = self.get_record(record_id)
        if record is None:
            return False

        # 重建文件路径
        created_dt = datetime.fromtimestamp(record.created_at)
        shift_str = record.shift or "unknown"
        file_path = self.base_dir / created_dt.strftime("%Y%m%d") / shift_str / f"{record_id}.json"

        if file_path.exists():
            try:
                file_path.unlink()
                logger.info(f"记录已删除: {record_id}")
                return True
            except OSError as e:
                logger.error(f"删除记录失败: {record_id}, error: {e}")
                return False
        return False

    def cleanup_old_records(self, days: Optional[int] = None) -> int:
        """清理过期记录

        Args:
            days: 保留天数（默认使用 self.retention_days）

        Returns:
            删除的记录数量
        """
        if days is None:
            days = self.retention_days

        cutoff_date = datetime.now() - timedelta(days=days)
        deleted_count = 0

        for date_dir in self.base_dir.iterdir():
            if not date_dir.is_dir():
                continue

            try:
                dir_date = datetime.strptime(date_dir.name, "%Y%m%d")
            except ValueError:
                continue

            if dir_date < cutoff_date:
                try:
                    shutil.rmtree(date_dir)
                    deleted_count += 1
                    logger.info(f"已删除过期记录目录: {date_dir}")
                except Exception as e:
                    logger.error(f"删除目录失败: {date_dir}, error: {e}")

        return deleted_count

    def get_statistics(self) -> dict:
        """获取统计信息

        Returns:
            统计字典
        """
        total = 0
        by_shift = {"morning": 0, "afternoon": 0, "night": 0, "unknown": 0}
        by_date = {}

        for date_dir in self.base_dir.iterdir():
            if not date_dir.is_dir():
                continue

            try:
                datetime.strptime(date_dir.name, "%Y%m%d")
            except ValueError:
                continue

            by_date[date_dir.name] = 0

            for shift_dir in date_dir.iterdir():
                if not shift_dir.is_dir():
                    continue

                count = len(list(shift_dir.glob("*.json")))
                if shift_dir.name in by_shift:
                    by_shift[shift_dir.name] += count
                total += count
                by_date[date_dir.name] += count

        return {
            "total": total,
            "by_shift": by_shift,
            "by_date": by_date,
            "retention_days": self.retention_days
        }

    def export_to_dict(self, records: List[HistoryRecord]) -> List[dict]:
        """将记录列表转换为导出格式

        Args:
            records: 历史记录列表

        Returns:
            字典列表
        """
        return [r.to_dict() for r in records]


def create_history_store(base_dir: Optional[Path] = None) -> HistoryStore:
    """工厂函数：创建历史存储器"""
    return HistoryStore(base_dir)