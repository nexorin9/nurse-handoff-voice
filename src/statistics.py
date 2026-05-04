# -*- coding: utf-8 -*-
"""统计报告模块

实现交班记录统计报告（次数/班次/时长/撤销率），生成月度统计 CSV
"""

import csv
import json
import logging
import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from src.history_store import HistoryStore, HistoryRecord
from src.text_structurer import Shift

logger = logging.getLogger(__name__)


@dataclass
class SessionStats:
    """单次录音会话统计"""
    session_id: str
    start_time: float
    end_time: float
    duration_seconds: float
    cancelled: bool
    cancel_reason: str = ""
    shift: str = ""


@dataclass
class ShiftDistributionStats:
    """班次分布统计"""
    shift: Shift
    count: int = 0
    sent_count: int = 0
    unsent_count: int = 0
    cancellation_count: int = 0
    total_cancellations: int = 0  # 该班次所有录音会话中的取消次数

    @property
    def cancellation_rate(self) -> float:
        """取消率"""
        if self.total_cancellations == 0:
            return 0.0
        return self.cancellation_count / self.total_cancellations


@dataclass
class MonthlyReport:
    """月度统计报告"""
    year: int
    month: int
    total_records: int = 0
    total_sessions: int = 0  # 总录音会话数
    total_cancellations: int = 0
    shift_distribution: Dict[str, ShiftDistributionStats] = field(default_factory=dict)
    daily_counts: Dict[int, int] = field(default_factory=dict)  # day -> count
    generated_at: float = field(default_factory=time.time)
    _total_duration_seconds: float = 0.0

    @property
    def cancellation_rate(self) -> float:
        """总取消率"""
        if self.total_sessions == 0:
            return 0.0
        return self.total_cancellations / self.total_sessions

    @property
    def average_records_per_day(self) -> float:
        """日均记录数"""
        if not self.daily_counts:
            return 0.0
        return self.total_records / len(self.daily_counts)

    def to_dict(self) -> dict:
        """转换为字典"""
        shift_data = {}
        for shift_name, stats in self.shift_distribution.items():
            shift_data[shift_name] = {
                "count": stats.count,
                "sent_count": stats.sent_count,
                "unsent_count": stats.unsent_count,
                "cancellation_count": stats.cancellation_count,
                "total_cancellations": stats.total_cancellations,
                "cancellation_rate": round(stats.cancellation_rate, 4),
            }

        return {
            "year": self.year,
            "month": self.month,
            "total_records": self.total_records,
            "total_sessions": self.total_sessions,
            "total_cancellations": self.total_cancellations,
            "cancellation_rate": round(self.cancellation_rate, 4),
            "average_records_per_day": round(self.average_records_per_day, 2),
            "shift_distribution": shift_data,
            "daily_counts": {str(k): v for k, v in self.daily_counts.items()},
            "generated_at": self.generated_at,
            "generated_at_str": datetime.fromtimestamp(self.generated_at).strftime("%Y-%m-%d %H:%M:%S"),
        }

    def to_readable_text(self) -> str:
        """格式化为可读文本"""
        lines = []
        lines.append("=" * 55)
        lines.append(f"  📊 {self.year}年{self.month}月 交班记录月度统计报告")
        lines.append("=" * 55)
        lines.append(f"  统计周期：{self.year}年{self.month}月1日 ~ {self.month}月末")
        lines.append(f"  生成时间：{datetime.fromtimestamp(self.generated_at).strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append("-" * 55)
        lines.append(f"  交班记录总数：{self.total_records} 条")
        lines.append(f"  录音会话总数：{self.total_sessions} 次")
        lines.append(f"  取消会话数：  {self.total_cancellations} 次")
        lines.append(f"  整体取消率：  {self.cancellation_rate * 100:.1f}%")
        lines.append(f"  日均记录数：  {self.average_records_per_day:.1f} 条")
        lines.append("-" * 55)
        lines.append("  📅 班次分布：")

        shift_names = {"morning": "早班", "afternoon": "中班", "night": "夜班"}
        for shift_name in ["morning", "afternoon", "night"]:
            stats = self.shift_distribution.get(shift_name)
            if stats:
                name = shift_names.get(shift_name, shift_name)
                rate = stats.cancellation_rate * 100
                lines.append(
                    f"    {name}：{stats.count} 条记录，"
                    f"{stats.sent_count} 已发送，"
                    f"{stats.unsent_count} 未发送，"
                    f"取消率 {rate:.1f}%"
                )

        if self.daily_counts:
            lines.append("-" * 55)
            lines.append("  📆 日统计：")
            for day in sorted(self.daily_counts.keys()):
                count = self.daily_counts[day]
                bar = "█" * min(count, 20)
                lines.append(f"    {day:2d}日：{bar} {count}")

        lines.append("=" * 55)
        return "\n".join(lines)


class StatisticsCollector:
    """统计采集器

    从历史记录和状态机日志中采集统计数据
    """

    def __init__(self, history_store: Optional[HistoryStore] = None, log_dir: Optional[Path] = None):
        """初始化统计采集器

        Args:
            history_store: 历史记录存储器
            log_dir: 日志目录（用于解析状态机日志获取取消率）
        """
        self._history_store = history_store or HistoryStore()
        if log_dir is None:
            log_dir = Path(__file__).parent.parent / "logs"
        self._log_dir = Path(log_dir)

    def _parse_state_machine_log(self, start_date: datetime, end_date: datetime) -> List[SessionStats]:
        """解析状态机日志，提取录音会话统计

        Args:
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            SessionStats 列表
        """
        log_file = self._log_dir / "state_machine.log"
        if not log_file.exists():
            return []

        sessions: List[SessionStats] = []
        current_session: Optional[Dict] = None

        # 匹配状态转换日志行
        # 格式: 2026-04-27 10:30:45 [INFO] handoff.STATE_MACHINE: 状态转换: idle → listening | 原因: ...
        transition_pattern = re.compile(
            r'^\S+\s+\S+\s+\[INFO\]\s+handoff\.STATE_MACHINE:\s+'
            r'状态转换:\s*(\w+)\s*→\s*(\w+)'
            r'(?:\|.*)?$'
        )

        timestamp_pattern = re.compile(r'^(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{digit})')

        try:
            with open(log_file, 'r', encoding='utf-8') as f:
                for line in f:
                    # 解析时间戳
                    ts_match = re.match(r'^(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})', line)
                    if not ts_match:
                        continue
                    try:
                        ts = datetime.strptime(ts_match.group(1), "%Y-%m-%d %H:%M:%S")
                    except ValueError:
                        continue

                    if not (start_date <= ts <= end_date):
                        continue

                    # 解析状态转换
                    m = transition_pattern.search(line)
                    if not m:
                        continue

                    from_state = m.group(1).lower()
                    to_state = m.group(2).lower()

                    # 检测录音会话开始（idle → listening）
                    if from_state == 'idle' and to_state == 'listening':
                        if current_session:
                            # 上一会话未正常结束，标记为异常
                            current_session['cancelled'] = False
                            sessions.append(SessionStats(**current_session))
                        current_session = {
                            'session_id': f"session_{ts.strftime('%Y%m%d_%H%M%S')}",
                            'start_time': ts.timestamp(),
                            'end_time': 0.0,
                            'duration_seconds': 0.0,
                            'cancelled': False,
                            'cancel_reason': '',
                        }

                    # 检测会话结束
                    if current_session:
                        if to_state == 'confirmed':
                            current_session['end_time'] = ts.timestamp()
                            current_session['duration_seconds'] = (
                                current_session['end_time'] - current_session['start_time']
                            )
                            current_session['cancelled'] = False
                            sessions.append(SessionStats(**current_session))
                            current_session = None

                        elif to_state == 'cancelled':
                            # 提取取消原因
                            reason_match = re.search(r'原因[:：]\s*(.+?)(?:\||$)', line)
                            reason = reason_match.group(1).strip() if reason_match else "用户取消"
                            current_session['end_time'] = ts.timestamp()
                            current_session['duration_seconds'] = (
                                current_session['end_time'] - current_session['start_time']
                            )
                            current_session['cancelled'] = True
                            current_session['cancel_reason'] = reason
                            sessions.append(SessionStats(**current_session))
                            current_session = None

            # 处理未关闭的会话（如果最后状态是 listening/confirming，可能是未完成）
            # 不计入统计

        except Exception as e:
            logger.warning(f"解析状态机日志失败: {e}")

        return sessions

    def _compute_shift_cancellations(
        self,
        sessions: List[SessionStats],
        records: List[HistoryRecord]
    ) -> Dict[str, int]:
        """计算每个班次的取消会话数

        通过会话时间戳推断班次

        Args:
            sessions: 会话列表
            records: 记录列表（用于获取班次）

        Returns:
            shift -> cancellation count
        """
        # 创建时间 -> 班次 的映射
        shift_map: Dict[int, str] = {}
        for rec in records:
            if rec.shift:
                dt = datetime.fromtimestamp(rec.created_at)
                shift_map[int(dt.timestamp())] = rec.shift

        def infer_shift(ts: float) -> str:
            """根据时间戳推断班次"""
            dt = datetime.fromtimestamp(ts)
            hour = dt.hour
            if 6 <= hour < 14:
                return "morning"
            elif 14 <= hour < 22:
                return "afternoon"
            else:
                return "night"

        counts: Dict[str, int] = {"morning": 0, "afternoon": 0, "night": 0}
        for s in sessions:
            if s.cancelled:
                shift = infer_shift(s.start_time)
                counts[shift] = counts.get(shift, 0) + 1

        return counts

    def collect(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None
    ) -> MonthlyReport:
        """采集统计

        Args:
            start_date: 开始日期（默认本月初）
            end_date: 结束日期（默认今天）

        Returns:
            MonthlyReport
        """
        if end_date is None:
            end_date = datetime.now()
        if start_date is None:
            # 默认本月初
            start_date = end_date.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        # 收集历史记录
        records = self._history_store.list_records_by_date_range(start_date, end_date)

        # 解析状态机日志获取会话统计
        sessions = self._parse_state_machine_log(start_date, end_date)

        # 构建报告
        year = start_date.year
        month = start_date.month

        report = MonthlyReport(year=year, month=month)

        # 基本统计
        report.total_records = len(records)
        report.total_sessions = len(sessions)
        report.total_cancellations = sum(1 for s in sessions if s.cancelled)

        # 班次分布
        for shift_val in ["morning", "afternoon", "night"]:
            try:
                shift_enum = Shift(shift_val)
            except ValueError:
                continue

            shift_records = [r for r in records if r.shift == shift_val]
            shift_sessions = [s for s in sessions if (
                datetime.fromtimestamp(s.start_time).hour in
                (range(6, 14) if shift_val == "morning" else
                 range(14, 22) if shift_val == "afternoon" else
                 list(range(22, 24)) + list(range(0, 6)))
            )]
            shift_cancelled = sum(1 for s in shift_sessions if s.cancelled)

            stats = ShiftDistributionStats(
                shift=shift_enum,
                count=len(shift_records),
                sent_count=sum(1 for r in shift_records if r.sent),
                unsent_count=sum(1 for r in shift_records if not r.sent),
                cancellation_count=shift_cancelled,
                total_cancellations=len(shift_sessions),
            )
            report.shift_distribution[shift_val] = stats

        # 日统计
        daily: Dict[int, int] = defaultdict(int)
        for rec in records:
            dt = datetime.fromtimestamp(rec.created_at)
            daily[dt.day] += 1
        report.daily_counts = dict(daily)

        return report

    def generate_monthly_csv(
        self,
        year: int,
        month: int,
        output_path: Optional[Path] = None
    ) -> Path:
        """生成月度统计 CSV

        Args:
            year: 年份
            month: 月份
            output_path: 输出路径（默认 data/reports/月年_月统计.csv）

        Returns:
            CSV 文件路径
        """
        start_date = datetime(year, month, 1)
        if month == 12:
            end_date = datetime(year + 1, 1, 1) - timedelta(seconds=1)
        else:
            end_date = datetime(year, month + 1, 1) - timedelta(seconds=1)

        report = self.collect(start_date, end_date)

        if output_path is None:
            reports_dir = Path(__file__).parent.parent / "data" / "reports"
            reports_dir.mkdir(parents=True, exist_ok=True)
            output_path = reports_dir / f"{year}_{month:02d}_月统计.csv"

        # 写入 CSV
        with open(output_path, 'w', encoding='utf-8-sig', newline='') as f:
            writer = csv.writer(f)

            # 标题行
            writer.writerow([
                "日期", "班次", "记录数", "已发送", "未发送",
                "录音会话数", "取消数", "取消率",
            ])

            # 每日数据
            records = self._history_store.list_records_by_date_range(start_date, end_date)

            for day in sorted(report.daily_counts.keys()):
                day_records = [
                    r for r in records
                    if datetime.fromtimestamp(r.created_at).day == day
                ]
                for shift_val in ["morning", "afternoon", "night"]:
                    shift_recs = [r for r in day_records if r.shift == shift_val]
                    if not shift_recs:
                        continue

                    day_dt = datetime(year, month, day)
                    # 计算该班次当日的会话数（近似）
                    shift_sessions = [
                        s for s in self._parse_state_machine_log(day_dt, day_dt)
                        if (
                            datetime.fromtimestamp(s.start_time).hour in
                            (range(6, 14) if shift_val == "morning" else
                             range(14, 22) if shift_val == "afternoon" else
                             list(range(22, 24)) + list(range(0, 6)))
                        )
                    ]
                    cancelled = sum(1 for s in shift_sessions if s.cancelled)
                    total_sessions = len(shift_sessions)
                    rate = cancelled / total_sessions if total_sessions > 0 else 0.0

                    shift_name_cn = {"morning": "早班", "afternoon": "中班", "night": "夜班"}[shift_val]
                    writer.writerow([
                        f"{year}-{month:02d}-{day:02d}",
                        shift_name_cn,
                        len(shift_recs),
                        sum(1 for r in shift_recs if r.sent),
                        sum(1 for r in shift_recs if not r.sent),
                        total_sessions,
                        cancelled,
                        f"{rate * 100:.1f}%",
                    ])

            # 汇总行
            total_sessions_all = report.total_sessions
            writer.writerow([
                "合计",
                "全部",
                report.total_records,
                sum(1 for r in records if r.sent),
                sum(1 for r in records if not r.sent),
                total_sessions_all,
                report.total_cancellations,
                f"{report.cancellation_rate * 100:.1f}%",
            ])

        logger.info(f"月度统计 CSV 已生成: {output_path}")
        return output_path

    def generate_monthly_summary_json(
        self,
        year: int,
        month: int
    ) -> dict:
        """生成月度统计 JSON 摘要

        Args:
            year: 年份
            month: 月份

        Returns:
            统计字典
        """
        start_date = datetime(year, month, 1)
        if month == 12:
            end_date = datetime(year + 1, 1, 1) - timedelta(seconds=1)
        else:
            end_date = datetime(year, month + 1, 1) - timedelta(seconds=1)

        report = self.collect(start_date, end_date)
        return report.to_dict()


# ---------------------------------------------------------------------------
# 便捷函数
# ---------------------------------------------------------------------------

def collect_statistics(
    year: Optional[int] = None,
    month: Optional[int] = None,
    history_store: Optional[HistoryStore] = None
) -> MonthlyReport:
    """采集本月统计

    Args:
        year: 年份（默认今年）
        month: 月份（默认本月）
        history_store: 历史存储器

    Returns:
        MonthlyReport
    """
    if year is None:
        year = datetime.now().year
    if month is None:
        month = datetime.now().month

    start_date = datetime(year, month, 1)
    collector = StatisticsCollector(history_store=history_store)
    return collector.collect(start_date=start_date)


def export_monthly_csv(
    year: Optional[int] = None,
    month: Optional[int] = None,
    output_path: Optional[Path] = None
) -> Path:
    """导出本月统计 CSV

    Args:
        year: 年份（默认今年）
        month: 月份（默认本月）
        output_path: 输出路径

    Returns:
        CSV 文件路径
    """
    if year is None:
        year = datetime.now().year
    if month is None:
        month = datetime.now().month

    collector = StatisticsCollector()
    return collector.generate_monthly_csv(year, month, output_path)

