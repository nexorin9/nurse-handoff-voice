# -*- coding: utf-8 -*-
"""文本结构化模块单元测试"""

import sys
import os

# 添加项目根目录到 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from src.text_structurer import (
    TextStructurer,
    HandoffRecord,
    Shift,
    TextStructurerError,
    create_structurer,
)


class TestBedNumberExtraction:
    """测试床号提取"""

    def setup_method(self):
        """每个测试方法前创建新的 structurer 实例"""
        self.structurer = TextStructurer()

    def test_bed_number_with_chinese_format(self):
        """测试中文格式床号：床1"""
        text = "床1患者需要重点观察"
        record = self.structurer.parse(text)
        assert record.patient_bed == "1"

    def test_bed_number_with_colon(self):
        """测试床号带冒号：床：1"""
        text = "床：1患者情况稳定"
        record = self.structurer.parse(text)
        assert record.patient_bed == "1"

    def test_bed_number_with_space(self):
        """测试床号带空格：床 1"""
        text = "床 1 患者无特殊"
        record = self.structurer.parse(text)
        assert record.patient_bed == "1"

    def test_bed_number_reversed(self):
        """测试床号反转格式：1床"""
        text = "1床患者术后恢复中"
        record = self.structurer.parse(text)
        assert record.patient_bed == "1"

    def test_bed_number_with_prefix(self):
        """测试床号关键词格式：床号1"""
        text = "床号1患者体温偏高"
        record = self.structurer.parse(text)
        assert record.patient_bed == "1"

    def test_bed_number_with_suffix(self):
        """测试床号带后缀：1号床"""
        text = "1号床患者已出院"
        record = self.structurer.parse(text)
        assert record.patient_bed == "1"

    def test_bed_number_with_hash(self):
        """测试床号井号格式：#1"""
        text = "#1床患者需要翻身"
        record = self.structurer.parse(text)
        assert record.patient_bed == "1"

    def test_bed_number_with_brackets(self):
        """测试床号方括号格式：[1]"""
        text = "[1]床患者血糖偏高"
        record = self.structurer.parse(text)
        assert record.patient_bed == "1"

    def test_bed_number_double_digit(self):
        """测试双位数床号"""
        text = "床12患者情绪稳定"
        record = self.structurer.parse(text)
        assert record.patient_bed == "12"

    def test_no_bed_number(self):
        """测试无床号情况"""
        text = "今日科室工作正常"
        record = self.structurer.parse(text)
        assert record.patient_bed == ""


class TestShiftExtraction:
    """测试班次提取"""

    def setup_method(self):
        self.structurer = TextStructurer()

    def test_morning_shift_keywords(self):
        """测试早班关键词"""
        for keyword in ['早班', '上午', '白班', '早上', '早']:
            text = f"床1{keyword}交接"
            record = self.structurer.parse(text)
            assert record.shift == Shift.MORNING, f"关键词 '{keyword}' 未能识别为早班"

    def test_afternoon_shift_keywords(self):
        """测试中班关键词"""
        for keyword in ['中班', '下午', '午后']:
            text = f"床1{keyword}交接"
            record = self.structurer.parse(text)
            assert record.shift == Shift.AFTERNOON, f"关键词 '{keyword}' 未能识别为中班"

    def test_night_shift_keywords(self):
        """测试夜班关键词"""
        for keyword in ['夜班', '夜', '晚班', '晚上']:
            text = f"床1{keyword}交接"
            record = self.structurer.parse(text)
            assert record.shift == Shift.NIGHT, f"关键词 '{keyword}' 未能识别为夜班"

    def test_no_shift_keyword(self):
        """测试无班次关键词"""
        text = "床1患者情况稳定"
        record = self.structurer.parse(text)
        assert record.shift is None

    def test_shift_has_priority_over_markers(self):
        """测试班次词优先级（不干扰护理重点提取）"""
        text = "床1早班重点观察血压"
        record = self.structurer.parse(text)
        assert record.shift == Shift.MORNING
        assert record.nursing_focus != "" or record.precautions != ""


class TestTimeExtraction:
    """测试时间提取"""

    def setup_method(self):
        self.structurer = TextStructurer()

    def test_time_with_colon(self):
        """测试冒号时间格式：8:30"""
        text = "床1交班时间8:30"
        record = self.structurer.parse(text)
        assert record.handover_time == "8:30"

    def test_time_with_chinese_colon(self):
        """测试中文冒号时间格式：8：30"""
        text = "床1交班时间8：30"
        record = self.structurer.parse(text)
        # 代码将中文冒号规范化为英文冒号
        assert record.handover_time == "8:30"

    def test_time_with_dian(self):
        """测试点时间格式：8点30分"""
        text = "床1交班时间8点30分"
        record = self.structurer.parse(text)
        assert record.handover_time == "8:30"

    def test_time_with_shi(self):
        """测试时时间格式：8时30分"""
        text = "床1交班时间8时30分"
        record = self.structurer.parse(text)
        assert record.handover_time == "8:30"

    def test_time_with_morning_prefix(self):
        """测试上午时间格式"""
        text = "床1交班时间上午8:30"
        record = self.structurer.parse(text)
        assert record.handover_time == "8:30"

    def test_time_with_afternoon_prefix(self):
        """测试下午时间格式"""
        text = "床1交班时间下午3:45"
        record = self.structurer.parse(text)
        assert record.handover_time == "3:45"

    def test_time_with_evening_prefix(self):
        """测试晚上时间格式"""
        text = "床1交班时间晚上9:00"
        record = self.structurer.parse(text)
        assert record.handover_time == "9:00"

    def test_no_time(self):
        """测试无时间情况"""
        text = "床1患者情况稳定"
        record = self.structurer.parse(text)
        assert record.handover_time == ""


class TestNursingContentExtraction:
    """测试护理内容提取"""

    def setup_method(self):
        self.structurer = TextStructurer()

    def test_nursing_focus_extraction(self):
        """测试护理重点提取"""
        text = "床1患者护理重点是翻身拍背"
        record = self.structurer.parse(text)
        # 护理重点内容被提取，可能包含床号等上下文
        assert record.nursing_focus != ""

    def test_precautions_extraction(self):
        """测试注意事项提取"""
        text = "床1患者注意事项是禁止下床"
        record = self.structurer.parse(text)
        # 注意事项内容被提取，可能包含上下文
        assert record.precautions != ""

    def test_both_focus_and_precautions(self):
        """测试同时包含护理重点和注意事项"""
        text = "床1患者护理重点是观察血压，注意避免情绪激动"
        record = self.structurer.parse(text)
        assert record.nursing_focus != "" or record.precautions != ""

    def test_focus_marker_variations(self):
        """测试护理重点标记词变体"""
        for marker in ['护理重点', '重点', '注意', '关注', '观察']:
            text = f"床1{marker}患者血糖"
            record = self.structurer.parse(text)
            assert record.nursing_focus != "", f"标记词 '{marker}' 未能提取护理重点"

    def test_precautions_marker_variations(self):
        """测试注意事项标记词变体"""
        for marker in ['注意', '禁忌', '避免', '防止', '小心']:
            text = f"床1{marker}剧烈运动"
            record = self.structurer.parse(text)
            assert record.precautions != "", f"标记词 '{marker}' 未能提取注意事项"

    def test_empty_content_when_no_markers(self):
        """测试无标记词时内容为空"""
        text = "床1患者已出院"
        record = self.structurer.parse(text)
        assert record.nursing_focus == ""
        assert record.precautions == ""


class TestEmptyTextHandling:
    """测试空文本处理"""

    def setup_method(self):
        self.structurer = TextStructurer()

    def test_empty_string_raises_error(self):
        """测试空字符串抛出异常"""
        with pytest.raises(TextStructurerError):
            self.structurer.parse("")

    def test_whitespace_only_raises_error(self):
        """测试仅空白字符抛出异常"""
        with pytest.raises(TextStructurerError):
            self.structurer.parse("   ")

    def test_newline_only_raises_error(self):
        """测试仅换行符抛出异常"""
        with pytest.raises(TextStructurerError):
            self.structurer.parse("\n\n")

    def test_tabs_only_raises_error(self):
        """测试仅制表符抛出异常"""
        with pytest.raises(TextStructurerError):
            self.structurer.parse("\t\t")


class TestHandoffRecord:
    """测试交班记录数据类"""

    def test_to_dict(self):
        """测试转换为字典"""
        record = HandoffRecord(
            patient_bed="1",
            nursing_focus="观察血压",
            shift=Shift.MORNING
        )
        result = record.to_dict()
        assert isinstance(result, dict)
        assert result["patient_bed"] == "1"
        assert result["nursing_focus"] == "观察血压"
        assert result["shift"] == "morning"

    def test_to_dict_without_shift(self):
        """测试无班次时转换为字典"""
        record = HandoffRecord(patient_bed="1")
        result = record.to_dict()
        assert result["patient_bed"] == "1"
        assert result["shift"] is None

    def test_to_readable_text(self):
        """测试格式化为可读文本"""
        record = HandoffRecord(
            patient_bed="1",
            nursing_focus="观察血压",
            precautions="避免激动",
            shift=Shift.MORNING,
            handover_time="8:30"
        )
        text = record.to_readable_text()
        assert "床号：1" in text
        assert "早班" in text
        assert "8:30" in text
        assert "观察血压" in text
        assert "避免激动" in text

    def test_to_wechat_message(self):
        """测试格式化为企业微信消息"""
        record = HandoffRecord(
            patient_bed="1",
            nursing_focus="观察血压",
            precautions="避免激动",
            handover_time="8:30"
        )
        msg = record.to_wechat_message()
        assert "床号：1" in msg
        assert "护理重点：观察血压" in msg
        assert "注意事项：避免激动" in msg
        assert "8:30" in msg


class TestTimestampFormatting:
    """测试时间戳格式化"""

    def setup_method(self):
        self.structurer = TextStructurer()

    def test_format_timestamp_with_default(self):
        """测试使用默认时间戳"""
        result = self.structurer.format_timestamp()
        assert isinstance(result, str)
        assert len(result) == 19  # YYYY-MM-DD HH:MM:SS
        assert "20" in result  # 年份以20开头

    def test_format_timestamp_with_specific_value(self):
        """测试使用指定时间戳"""
        # 2023-01-01 08:00:00 的时间戳（北京时间）
        timestamp = 1672531200.0
        result = self.structurer.format_timestamp(timestamp)
        assert result == "2023-01-01 08:00:00"


class TestParseMultiple:
    """测试多记录解析"""

    def setup_method(self):
        self.structurer = TextStructurer()

    def test_parse_multiple_records(self):
        """测试解析多条记录"""
        text = "床1患者重点观察血压，床2患者注意翻身，床3患者已出院"
        records = self.structurer.parse_multiple(text)
        assert len(records) >= 1  # 至少解析出一条

    def test_parse_multiple_empty_text(self):
        """测试解析空文本"""
        records = self.structurer.parse_multiple("")
        assert len(records) == 0


class TestFactory:
    """测试工厂函数"""

    def test_create_structurer(self):
        """测试工厂函数创建实例"""
        structurer = create_structurer()
        assert isinstance(structurer, TextStructurer)

    def test_alias_works(self):
        """测试别名可用"""
        from src.text_structurer import Structurer
        structurer = Structurer()
        assert isinstance(structurer, TextStructurer)


class TestIntegration:
    """集成测试"""

    def setup_method(self):
        self.structurer = TextStructurer()

    def test_full_parsing_flow(self):
        """测试完整解析流程"""
        text = "床5早班8点30分交班，护理重点是定时翻身，注意防止压疮"
        record = self.structurer.parse(text)

        assert record.patient_bed == "5"
        assert record.shift == Shift.MORNING
        assert record.handover_time == "8:30"
        assert record.nursing_focus != "" or record.precautions != ""

    def test_raw_text_preserved(self):
        """测试原始文本被保留"""
        text = "床3下午3点半交班"
        record = self.structurer.parse(text)
        assert record.raw_text == text

    def test_created_at_is_set(self):
        """测试创建时间戳被设置"""
        import time
        before = time.time()
        record = self.structurer.parse("床1早班交班")
        after = time.time()

        assert before <= record.created_at <= after

    def test_structurer_is_reusable(self):
        """测试结构化器可重复使用"""
        record1 = self.structurer.parse("床1早班")
        record2 = self.structurer.parse("床2中班")

        assert record1.patient_bed == "1"
        assert record2.patient_bed == "2"
        assert record1.shift == Shift.MORNING
        assert record2.shift == Shift.AFTERNOON
