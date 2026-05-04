# -*- coding: utf-8 -*-
"""单元测试：多班次管理器"""

import pytest
import time

from src.shift_manager import (
    ShiftManager,
    ShiftManagerState,
    ShiftSummary,
    ShiftMergedRecord,
    ShiftManagerError,
)
from src.text_structurer import HandoffRecord, Shift


class TestShiftManager:
    """测试 ShiftManager 类"""

    def setup_method(self):
        """每个测试方法前创建新的 ShiftManager"""
        self.manager = ShiftManager()

    def test_initial_state(self):
        """测试初始状态"""
        assert self.manager.state == ShiftManagerState.IDLE
        assert self.manager.current_shift is None
        assert self.manager.pending_record_count == 0
        assert not self.manager.is_collecting

    def test_start_shift(self):
        """测试开始班次"""
        self.manager.start_shift(Shift.MORNING)

        assert self.manager.current_shift == Shift.MORNING
        assert self.manager.is_collecting
        assert self.manager.state == ShiftManagerState.COLLECTING

    def test_add_record(self):
        """测试添加记录"""
        self.manager.start_shift(Shift.MORNING)

        record = HandoffRecord(
            patient_bed="12",
            nursing_focus="血压监测",
            precautions="绝对卧床",
            shift=Shift.MORNING
        )
        self.manager.add_record(record)

        assert self.manager.pending_record_count == 1

    def test_add_record_without_shift(self):
        """测试添加无班次记录"""
        self.manager.start_shift(Shift.AFTERNOON)

        record = HandoffRecord(
            patient_bed="5",
            nursing_focus="术后护理"
        )
        self.manager.add_record(record)

        # 应该自动设置为当前班次
        assert self.manager._pending_records[0].shift == Shift.AFTERNOON

    def test_add_record_wrong_state(self):
        """测试在非收集状态添加记录"""
        with pytest.raises(ShiftManagerError):
            self.manager.add_record(HandoffRecord())

    def test_merge_records(self):
        """测试合并记录"""
        self.manager.start_shift(Shift.MORNING)

        # 添加多条记录
        record1 = HandoffRecord(
            patient_bed="12",
            nursing_focus="血压监测",
            precautions="绝对卧床",
            shift=Shift.MORNING
        )
        record2 = HandoffRecord(
            patient_bed="15",
            nursing_focus="血糖监测",
            shift=Shift.MORNING
        )
        record3 = HandoffRecord(
            patient_bed="12",  # 重复床号
            nursing_focus="心电监护",
            shift=Shift.MORNING
        )

        self.manager.add_record(record1)
        self.manager.add_record(record2)
        self.manager.add_record(record3)

        merged = self.manager.merge_records()

        assert isinstance(merged, ShiftMergedRecord)
        assert merged.shift == Shift.MORNING
        assert merged.record_count == 3
        assert "12" in merged.beds
        assert "15" in merged.beds
        assert len(merged.beds) == 2  # 去重后2个床位
        assert "血压监测" in merged.focus_points
        assert "血糖监测" in merged.focus_points
        assert "心电监护" in merged.focus_points
        assert "绝对卧床" in merged.precautions

    def test_finalize_shift(self):
        """测试完成班次"""
        self.manager.start_shift(Shift.MORNING)

        record = HandoffRecord(
            patient_bed="8",
            nursing_focus="常规护理",
            shift=Shift.MORNING
        )
        self.manager.add_record(record)

        summary = self.manager.finalize_shift()

        assert isinstance(summary, ShiftSummary)
        assert summary.shift == Shift.MORNING
        assert summary.total_records == 1
        assert summary.bed_count == 1
        assert self.manager.state == ShiftManagerState.REVIEWING

    def test_confirm_sent(self):
        """测试确认发送"""
        self.manager.start_shift(Shift.MORNING)
        record = HandoffRecord(patient_bed="10", shift=Shift.MORNING)
        self.manager.add_record(record)

        summary = self.manager.finalize_shift()
        self.manager.send_summary(summary)
        self.manager.confirm_sent(summary)

        assert summary.sent is True
        assert summary.sent_at is not None
        assert self.manager.state == ShiftManagerState.IDLE
        assert self.manager.current_shift is None

    def test_cancel_shift(self):
        """测试取消班次"""
        self.manager.start_shift(Shift.NIGHT)
        record = HandoffRecord(patient_bed="20", shift=Shift.NIGHT)
        self.manager.add_record(record)

        assert self.manager.pending_record_count == 1

        self.manager.cancel_shift()

        assert self.manager.pending_record_count == 0
        assert self.manager.current_shift is None
        assert self.manager.state == ShiftManagerState.IDLE

    def test_get_shift_records(self):
        """测试获取班次记录"""
        self.manager.start_shift(Shift.MORNING)
        record = HandoffRecord(patient_bed="3", shift=Shift.MORNING)
        self.manager.add_record(record)
        self.manager.finalize_shift()
        self.manager.cancel_shift()  # 重置状态

        # 切换到另一个班次
        self.manager.start_shift(Shift.AFTERNOON)

        records = self.manager.get_shift_records(Shift.MORNING)
        assert len(records) == 1
        assert records[0].patient_bed == "3"

    def test_get_all_records(self):
        """测试获取所有记录"""
        self.manager.start_shift(Shift.MORNING)
        self.manager.add_record(HandoffRecord(patient_bed="1", shift=Shift.MORNING))
        self.manager.finalize_shift()
        self.manager.cancel_shift()

        self.manager.start_shift(Shift.AFTERNOON)
        self.manager.add_record(HandoffRecord(patient_bed="2", shift=Shift.AFTERNOON))
        self.manager.finalize_shift()

        all_records = self.manager.get_all_records()
        assert len(all_records) == 2

    def test_review_records(self):
        """测试审核记录"""
        self.manager.start_shift(Shift.MORNING)
        self.manager.add_record(HandoffRecord(patient_bed="7", shift=Shift.MORNING))
        self.manager.add_record(HandoffRecord(patient_bed="8", shift=Shift.MORNING))

        self.manager.finalize_shift()

        review = self.manager.review_records()
        assert len(review) == 2


class TestShiftSummary:
    """测试 ShiftSummary 类"""

    def test_shift_summary_creation(self):
        """测试创建班次汇总"""
        records = [
            HandoffRecord(patient_bed="5", shift=Shift.MORNING),
            HandoffRecord(patient_bed="6", shift=Shift.MORNING),
        ]
        summary = ShiftSummary(shift=Shift.MORNING, records=records)

        assert summary.shift == Shift.MORNING
        assert summary.total_records == 2
        assert summary.bed_count == 2
        assert not summary.sent

    def test_shift_summary_to_dict(self):
        """测试转换为字典"""
        record = HandoffRecord(patient_bed="10", shift=Shift.MORNING)
        summary = ShiftSummary(shift=Shift.MORNING, records=[record])

        data = summary.to_dict()

        assert data["shift"] == "morning"
        assert data["shift_label"] == "早班"
        assert data["bed_count"] == 1
        assert data["total_records"] == 1
        assert data["sent"] is False

    def test_shift_summary_to_readable_text(self):
        """测试转换为可读文本"""
        record = HandoffRecord(
            patient_bed="10",
            nursing_focus="术后护理",
            precautions="防跌倒",
            shift=Shift.MORNING
        )
        summary = ShiftSummary(shift=Shift.MORNING, records=[record])

        text = summary.to_readable_text()

        assert "早班" in text
        assert "10" in text
        assert "术后护理" in text
        assert "防跌倒" in text
        assert "待发送" in text

    def test_shift_summary_to_wechat_message(self):
        """测试转换为企业微信消息"""
        record = HandoffRecord(
            patient_bed="10",
            nursing_focus="术后护理",
            precautions="防跌倒",
            shift=Shift.MORNING
        )
        summary = ShiftSummary(shift=Shift.MORNING, records=[record])

        msg = summary.to_wechat_message()

        assert "早班" in msg
        assert "10" in msg


class TestShiftMergedRecord:
    """测试 ShiftMergedRecord 类"""

    def test_to_handoff_record(self):
        """测试转换为标准交班记录"""
        merged = ShiftMergedRecord(
            shift=Shift.AFTERNOON,
            merged_text="原始文本1\n---\n原始文本2",
            beds=["5", "6", "7"],
            focus_points=["血压监测", "血糖监测"],
            precautions=["卧床", "禁食"]
        )

        record = merged.to_handoff_record()

        assert record.shift == Shift.AFTERNOON
        assert "5" in record.patient_bed
        assert "6" in record.patient_bed
        assert "7" in record.patient_bed
        assert "血压监测" in record.nursing_focus
        assert "卧床" in record.precautions
        assert "原始文本1" in record.raw_text

    def test_to_handoff_record_many_beds(self):
        """测试转换多床位截断"""
        merged = ShiftMergedRecord(
            shift=Shift.NIGHT,
            beds=["1", "2", "3", "4", "5", "6", "7"]
        )

        record = merged.to_handoff_record()

        # 床位超过5个时应该截断
        assert "等7个" in record.patient_bed


class TestShiftManagerStateTransitions:
    """测试状态转换"""

    def setup_method(self):
        """每个测试前创建新管理器"""
        self.manager = ShiftManager()

    def test_state_transition_listeners(self):
        """测试状态转换监听器"""
        transitions = []

        def listener(old, new):
            transitions.append((old, new))

        self.manager.add_listener(listener)

        self.manager.start_shift(Shift.MORNING)
        assert len(transitions) == 1
        assert transitions[0] == (ShiftManagerState.IDLE, ShiftManagerState.COLLECTING)

    def test_shift_lifecycle(self):
        """测试完整班次生命周期"""
        # IDLE -> COLLECTING
        assert self.manager.state == ShiftManagerState.IDLE
        self.manager.start_shift(Shift.MORNING)
        assert self.manager.state == ShiftManagerState.COLLECTING

        # COLLECTING -> REVIEWING
        self.manager.add_record(HandoffRecord(patient_bed="1", shift=Shift.MORNING))
        summary = self.manager.finalize_shift()
        assert self.manager.state == ShiftManagerState.REVIEWING

        # REVIEWING -> SENDING -> IDLE
        self.manager.send_summary(summary)
        assert self.manager.state == ShiftManagerState.SENDING
        self.manager.confirm_sent(summary)
        assert self.manager.state == ShiftManagerState.IDLE