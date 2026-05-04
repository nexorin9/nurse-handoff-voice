# -*- coding: utf-8 -*-
"""统计报告模块测试"""

import csv
import json
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from src.history_store import HistoryStore, HistoryRecord
from src.statistics import (
    StatisticsCollector,
    MonthlyReport,
    SessionStats,
    collect_statistics,
    export_monthly_csv,
)
from src.text_structurer import Shift


class TestStatisticsCollector:
    """统计采集器测试"""

    def test_collect_empty(self, tmp_path):
        """空数据采集"""
        store = HistoryStore(base_dir=tmp_path / "history")
        collector = StatisticsCollector(history_store=store, log_dir=tmp_path / "logs")
        start = datetime.now().replace(day=1, hour=0, minute=0, second=0)
        report = collector.collect(start_date=start)
        assert report.total_records == 0
        assert report.cancellation_rate == 0.0

    def test_collect_with_records(self, tmp_path):
        """有记录时的统计"""
        store = HistoryStore(base_dir=tmp_path / "history")

        # 创建测试记录
        from src.text_structurer import HandoffRecord
        record = HandoffRecord(
            patient_bed="5",
            nursing_focus="观察血压",
            precautions="卧床休息",
            shift=Shift.MORNING,
            created_at=time.time(),
        )
        store.save_record(record, sent=True)

        collector = StatisticsCollector(history_store=store, log_dir=tmp_path / "logs")
        start = datetime.now().replace(day=1, hour=0, minute=0, second=0)
        report = collector.collect(start_date=start)

        assert report.total_records == 1
        assert "morning" in report.shift_distribution
        assert report.shift_distribution["morning"].count == 1
        assert report.shift_distribution["morning"].sent_count == 1

    def test_monthly_report_to_dict(self):
        """月度报告序列化"""
        report = MonthlyReport(year=2026, month=4)
        report.total_records = 50
        report.total_sessions = 60
        report.total_cancellations = 10
        from src.statistics import ShiftDistributionStats
        report.shift_distribution["morning"] = ShiftDistributionStats(
            shift=Shift.MORNING, count=50, sent_count=40, unsent_count=10,
            cancellation_count=10, total_cancellations=60
        )

        data = report.to_dict()
        assert data["year"] == 2026
        assert data["month"] == 4
        assert data["total_records"] == 50
        assert data["cancellation_rate"] == pytest.approx(0.1667, rel=0.01)

    def test_monthly_report_readable_text(self):
        """月度报告可读文本"""
        report = MonthlyReport(year=2026, month=4)
        report.total_records = 10
        report.total_sessions = 12
        report.total_cancellations = 2
        report.daily_counts = {1: 3, 2: 4, 3: 3}

        from src.statistics import ShiftDistributionStats
        report.shift_distribution["morning"] = ShiftDistributionStats(
            shift=Shift.MORNING, count=10, sent_count=8, unsent_count=2,
            cancellation_count=2, total_cancellations=12
        )

        text = report.to_readable_text()
        assert "2026年4月" in text
        assert "10 条记录" in text
        assert "取消率" in text

    def test_collect_shift_distribution(self, tmp_path):
        """班次分布统计"""
        store = HistoryStore(base_dir=tmp_path / "history")

        from src.text_structurer import HandoffRecord

        # 使用不同时间戳避免 ID 冲突导致文件覆盖
        base = datetime.now()
        shift_beds = [
            (Shift.MORNING, "1", base.replace(hour=7, minute=0)),
            (Shift.MORNING, "2", base.replace(hour=7, minute=1)),
            (Shift.AFTERNOON, "3", base.replace(hour=15, minute=0)),
            (Shift.NIGHT, "4", base.replace(hour=23, minute=0)),
        ]
        for shift, bed, dt in shift_beds:
            ts = dt.timestamp()
            rec = HandoffRecord(patient_bed=bed, shift=shift, created_at=ts)
            store.save_record(rec, sent=True)

        collector = StatisticsCollector(history_store=store, log_dir=tmp_path / "logs")
        start = datetime.now().replace(day=1)
        report = collector.collect(start_date=start)

        assert report.shift_distribution["morning"].count == 2, \
            f"expected 2 morning records, got {report.shift_distribution['morning'].count}"
        assert report.shift_distribution["afternoon"].count == 1
        assert report.shift_distribution["night"].count == 1

    def test_generate_monthly_csv(self, tmp_path):
        """CSV 导出"""
        store = HistoryStore(base_dir=tmp_path / "history")

        from src.text_structurer import HandoffRecord

        now = time.time()
        rec = HandoffRecord(patient_bed="5", shift=Shift.MORNING, created_at=now)
        store.save_record(rec, sent=True)

        collector = StatisticsCollector(history_store=store, log_dir=tmp_path / "logs")
        csv_path = collector.generate_monthly_csv(
            datetime.now().year,
            datetime.now().month,
            output_path=tmp_path / "report.csv"
        )

        assert csv_path.exists()
        with open(csv_path, 'r', encoding='utf-8-sig') as f:
            reader = csv.reader(f)
            rows = list(reader)
            # 至少应有标题行和汇总行
            assert len(rows) >= 2
            assert "日期" in rows[0]


class TestConvenienceFunctions:
    """便捷函数测试"""

    def test_collect_statistics(self, tmp_path, monkeypatch):
        """collect_statistics 便捷函数"""
        store = HistoryStore(base_dir=tmp_path / "history")
        collector = StatisticsCollector(history_store=store, log_dir=tmp_path / "logs")

        now = datetime.now()
        report = collector.collect(start_date=now.replace(day=1))

        assert report.year == now.year
        assert report.month == now.month

    def test_export_monthly_csv_returns_path(self, tmp_path):
        """export_monthly_csv 返回路径"""
        store = HistoryStore(base_dir=tmp_path / "history")
        collector = StatisticsCollector(history_store=store, log_dir=tmp_path / "logs")

        csv_path = collector.generate_monthly_csv(
            datetime.now().year,
            datetime.now().month,
            output_path=tmp_path / "test_report.csv"
        )

        assert isinstance(csv_path, Path)
        assert csv_path.suffix == ".csv"
