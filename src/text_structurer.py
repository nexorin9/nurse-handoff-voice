# -*- coding: utf-8 -*-
"""文本结构化模块

将语音识别结果结构化为交班记录文本（患者床号、护理重点、注意事项、交接时间）
"""

import re
import time
from dataclasses import dataclass, field, asdict
from typing import Optional
from datetime import datetime
from enum import Enum


class Shift(Enum):
    """班次枚举"""
    MORNING = "morning"    # 早班
    AFTERNOON = "afternoon"  # 中班
    NIGHT = "night"      # 夜班


@dataclass
class HandoffRecord:
    """交班记录数据结构"""
    patient_bed: str = ""           # 患者床号
    patient_name: Optional[str] = None  # 患者姓名（脱敏后）
    nursing_focus: str = ""         # 护理重点
    precautions: str = ""           # 注意事项
    handover_time: str = ""         # 交接时间
    shift: Optional[Shift] = None   # 班次
    raw_text: str = ""              # 原始语音识别文本
    created_at: float = field(default_factory=time.time)  # 创建时间戳

    def to_dict(self) -> dict:
        """转换为字典"""
        result = asdict(self)
        if self.shift:
            result["shift"] = self.shift.value
        return result

    def to_readable_text(self) -> str:
        """格式化为可读文本"""
        lines = []
        lines.append("=" * 40)
        lines.append("护理交班记录")
        lines.append("=" * 40)

        if self.patient_bed:
            lines.append(f"床号：{self.patient_bed}")

        if self.patient_name:
            lines.append(f"姓名：{self.patient_name}")

        if self.shift:
            shift_names = {
                Shift.MORNING: "早班",
                Shift.AFTERNOON: "中班",
                Shift.NIGHT: "夜班"
            }
            lines.append(f"班次：{shift_names.get(self.shift, '未知')}")

        if self.handover_time:
            lines.append(f"交接时间：{self.handover_time}")

        lines.append("-" * 40)

        if self.nursing_focus:
            lines.append("护理重点：")
            lines.append(f"  {self.nursing_focus}")

        if self.precautions:
            lines.append("注意事项：")
            lines.append(f"  {self.precautions}")

        if self.raw_text:
            lines.append("-" * 40)
            lines.append(f"原始语音：{self.raw_text}")

        lines.append("=" * 40)
        return "\n".join(lines)

    def to_wechat_message(self) -> str:
        """格式化为企业微信消息"""
        parts = []
        if self.patient_bed:
            parts.append(f"床号：{self.patient_bed}")

        if self.nursing_focus:
            parts.append(f"护理重点：{self.nursing_focus}")

        if self.precautions:
            parts.append(f"注意事项：{self.precautions}")

        if self.handover_time:
            parts.append(f"时间：{self.handover_time}")

        return "\n".join(parts)


class TextStructurerError(Exception):
    """文本结构化异常"""
    pass


class TextStructurer:
    """文本结构化器

    从语音识别文本中提取结构化信息
    """

    # 床号正则表达式（支持多种格式）
    BED_NUMBER_PATTERNS = [
        r'床[\s：:]?(\d+)',
        r'(\d+)床',
        r'床号[\s：:]?(\d+)',
        r'(\d+)号床',
        r'#(\d+)',
        r'\[(\d+)\]',
    ]

    # 班次关键词
    SHIFT_KEYWORDS = {
        Shift.MORNING: ['早班', '上午', '白班', '早上', '早'],
        Shift.AFTERNOON: ['中班', '下午', '午后', '下午', '中'],
        Shift.NIGHT: ['夜班', '夜', '晚班', '晚上', '夜班'],
    }

    # 时间正则表达式
    TIME_PATTERNS = [
        r'(\d{1,2})[:：](\d{2})',
        r'(\d{1,2})点(\d{2})分',
        r'(\d{1,2})时(\d{2})分',
        r'上午(\d{1,2})[:：](\d{2})',
        r'下午(\d{1,2})[:：](\d{2})',
        r'晚上(\d{1,2})[:：](\d{2})',
    ]

    # 护理重点标记词
    NURSING_FOCUS_MARKERS = [
        '护理重点', '重点', '注意', '关注', '观察',
        '注意事项', '护理', '监护', '翻身', '扣背',
    ]

    # 注意事项标记词
    PRECAUTIONS_MARKERS = [
        '注意', '禁忌', '避免', '防止', '小心',
        '不可', '禁止', '不得', '需注意', '要小心',
    ]

    def __init__(self):
        """初始化文本结构化器"""
        self._compiled_bed_patterns = [
            re.compile(p, re.IGNORECASE) for p in self.BED_NUMBER_PATTERNS
        ]
        self._compiled_time_patterns = [
            re.compile(p) for p in self.TIME_PATTERNS
        ]

    def parse(self, text: str) -> HandoffRecord:
        """解析语音文本为结构化记录

        Args:
            text: 语音识别结果文本

        Returns:
            HandoffRecord: 结构化交班记录

        Raises:
            TextStructurerError: 解析失败
        """
        if not text or not text.strip():
            raise TextStructurerError("输入文本为空")

        record = HandoffRecord(raw_text=text)

        # 提取床号
        record.patient_bed = self._extract_bed_number(text)

        # 提取班次
        record.shift = self._extract_shift(text)

        # 提取时间
        record.handover_time = self._extract_time(text)

        # 提取护理重点和注意事项
        nursing_focus, precautions = self._extract_nursing_content(text)
        record.nursing_focus = nursing_focus
        record.precautions = precautions

        return record

    def _extract_bed_number(self, text: str) -> str:
        """提取床号"""
        for pattern in self._compiled_bed_patterns:
            match = pattern.search(text)
            if match:
                return match.group(1)
        return ""

    def _extract_shift(self, text: str) -> Optional[Shift]:
        """提取班次"""
        for shift, keywords in self.SHIFT_KEYWORDS.items():
            for keyword in keywords:
                if keyword in text:
                    return shift
        return None

    def _extract_time(self, text: str) -> str:
        """提取时间"""
        for pattern in self._compiled_time_patterns:
            match = pattern.search(text)
            if match:
                if len(match.groups()) >= 2:
                    return f"{match.group(1)}:{match.group(2)}"
        return ""

    def _extract_nursing_content(self, text: str) -> tuple[str, str]:
        """提取护理重点和注意事项

        Returns:
            tuple[nursing_focus, precautions]
        """
        # 简单策略：按句子分割，查找关键词
        sentences = re.split(r'[。；\n]', text)

        nursing_focus_parts = []
        precautions_parts = []

        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue

            # 检查是否包含护理重点标记
            has_nursing_marker = any(marker in sentence for marker in self.NURSING_FOCUS_MARKERS)
            has_precautions_marker = any(marker in sentence for marker in self.PRECAUTIONS_MARKERS)

            if has_nursing_marker:
                # 移除标记词后保留内容
                content = sentence
                for marker in self.NURSING_FOCUS_MARKERS:
                    content = content.replace(marker, '')
                content = content.strip()
                if content:
                    nursing_focus_parts.append(content)

            if has_precautions_marker:
                content = sentence
                for marker in self.PRECAUTIONS_MARKERS:
                    content = content.replace(marker, '')
                content = content.strip()
                if content:
                    precautions_parts.append(content)

        # 如果没有找到明确的分类，则将整句作为护理重点
        if not nursing_focus_parts and not precautions_parts:
            # 过滤掉床号和时间相关的句子
            filtered = []
            for s in sentences:
                if not self._extract_bed_number(s) and not self._extract_time(s):
                    if s.strip():
                        filtered.append(s.strip())

            if filtered:
                nursing_focus_parts = filtered

        return (
            '；'.join(nursing_focus_parts) if nursing_focus_parts else '',
            '；'.join(precautions_parts) if precautions_parts else ''
        )

    def parse_multiple(self, text: str) -> list[HandoffRecord]:
        """解析包含多条记录的文本

        Args:
            text: 可能包含多条交班记录的文本

        Returns:
            list[HandoffRecord]: 结构化记录列表
        """
        # 按床号分割文本
        records = []

        # 尝试按床号分割
        bed_splits = re.split(r'(床\d+[#床号]?)', text)

        if len(bed_splits) > 1:
            # 有多个床号
            current_text = ""
            for part in bed_splits:
                if re.match(r'床\d+', part):
                    if current_text:
                        try:
                            records.append(self.parse(current_text.strip()))
                        except TextStructurerError:
                            pass
                    current_text = part
                else:
                    current_text += part

            if current_text.strip():
                try:
                    records.append(self.parse(current_text.strip()))
                except TextStructurerError:
                    pass
        else:
            # 单条记录
            try:
                records.append(self.parse(text))
            except TextStructurerError:
                pass

        return records

    def format_timestamp(self, timestamp: Optional[float] = None) -> str:
        """格式化时间戳为可读时间

        Args:
            timestamp: 时间戳，默认当前时间

        Returns:
            str: 格式化的时间字符串
        """
        if timestamp is None:
            timestamp = time.time()
        dt = datetime.fromtimestamp(timestamp)
        return dt.strftime("%Y-%m-%d %H:%M:%S")


def create_structurer() -> TextStructurer:
    """工厂函数：创建文本结构化器实例"""
    return TextStructurer()


# 导出别名
Structurer = TextStructurer
create_handoff_record = HandoffRecord