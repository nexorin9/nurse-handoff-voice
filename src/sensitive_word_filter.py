# -*- coding: utf-8 -*-
"""敏感词过滤模块

实现患者姓名、诊断等敏感信息的脱敏处理
"""

import re
import os
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional, Set, List, Tuple
from enum import Enum


class SensitiveType(Enum):
    """敏感信息类型"""
    PATIENT_NAME = "patient_name"       # 患者姓名
    DIAGNOSIS = "diagnosis"            # 诊断信息
    ID_NUMBER = "id_number"            # 身份证号
    PHONE_NUMBER = "phone_number"       # 电话号码
    ADDRESS = "address"                 # 地址


@dataclass
class SensitiveWord:
    """敏感词结构"""
    word: str                           # 敏感词原文
    word_type: SensitiveType            # 类型
    replacement: str = "[脱敏]"         # 脱敏替代词


@dataclass
class SensitiveFilterResult:
    """过滤结果"""
    original_text: str                  # 原始文本
    filtered_text: str                  # 过滤后文本
    detected_words: List[SensitiveWord] = field(default_factory=list)
    has_sensitive: bool = False         # 是否检测到敏感词


class WhitelistManager:
    """白名单管理器"""

    def __init__(self, whitelist_path: Optional[Path] = None):
        self.whitelist: Set[str] = set()
        self.whitelist_path = whitelist_path
        if whitelist_path and whitelist_path.exists():
            self._load_whitelist()

    def _load_whitelist(self):
        """加载白名单文件"""
        try:
            with open(self.whitelist_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#"):
                        self.whitelist.add(line)
        except Exception:
            pass

    def is_whitelisted(self, word: str) -> bool:
        """检查词是否在白名单中"""
        return word in self.whitelist

    def add(self, word: str):
        """添加白名单词"""
        self.whitelist.add(word)

    def remove(self, word: str):
        """移除白名单词"""
        self.whitelist.discard(word)

    def save(self):
        """保存白名单到文件"""
        if self.whitelist_path:
            try:
                self.whitelist_path.parent.mkdir(parents=True, exist_ok=True)
                with open(self.whitelist_path, "w", encoding="utf-8") as f:
                    f.write("# 白名单配置\n")
                    f.write("# 每行一个词条，# 开头为注释\n")
                    for word in sorted(self.whitelist):
                        f.write(f"{word}\n")
            except Exception:
                pass


class SensitiveWordFilter:
    """敏感词过滤器

    用于检测和脱敏交班记录中的敏感信息（患者姓名、诊断等）
    """

    # 常见患者姓名（示例，实际使用时从配置文件或数据库加载）
    COMMON_PATIENT_NAMES = {
        # 单字姓名
        "伟", "芳", "娜", "敏", "静", "丽", "强", "磊", "洋", "勇",
        "艳", "军", "杰", "涛", "明", "超", "华", "平", "刚", "桂",
        "英", "华", "玲", "红", "波", "鹏", "飞", "霞", "辉", "琳",
        # 双字姓名
        "建国", "建军", "国庆", "建党", "志国", "志强", "志明", "志刚",
        "淑珍", "淑英", "淑华", "秀兰", "秀英", "秀珍", "秀芳", "秀敏",
        "丽华", "丽英", "丽珍", "丽芳", "美玲", "美英", "美华", "美珍",
        "建华", "建平", "建伟", "建强", "文华", "文兵", "文武", "文强",
        "小红", "小芳", "小丽", "小明", "小华", "小刚", "小静", "小燕",
        "老张", "老王", "老李", "老赵", "老陈", "老刘", "老周", "老吴",
    }

    # 诊断相关敏感词
    DIAGNOSIS_KEYWORDS = {
        "艾滋病", "HIV", "梅毒", "淋病", "尖锐湿疣", "生殖器疱疹",
        "性病", "乙肝", "丙肝", "肺结核", "麻风病", "新冠", "COVID",
        "精神分裂", "抑郁症", "躁狂症", "神经病", "癫痫", "肿瘤",
        "癌症", "白血病", "淋巴瘤", "骨癌", "胃癌", "肺癌", "肝癌",
        "乳腺癌", "宫颈癌", "卵巢癌", "前列腺癌", "膀胱癌",
        "吸毒", "戒毒", "药物依赖", "酒精依赖",
        "宫外孕", "人工流产", "药物流产",
        "不孕症", "试管婴儿", "人工授精",
    }

    # 身份证号正则（不使用 word boundary，兼容中文上下文）
    # 注意：18位优先于15位，避免部分匹配
    ID_NUMBER_PATTERN = re.compile(
        r'\d{18}|\d{17}[xX]|\d{15}'
    )

    # 电话号码正则
    PHONE_NUMBER_PATTERNS = [
        re.compile(r'1[3-9]\d{9}'),  # 手机号
        re.compile(r'0\d{2,3}[-\s]?\d{7,8}'),  # 固话
    ]

    # 地址关键词
    ADDRESS_KEYWORDS = {
        "身份证", "住址", "家庭地址", "户籍", "户口", "地址",
    }

    def __init__(
        self,
        whitelist_path: Optional[Path] = None,
        enable_logging: bool = True
    ):
        """初始化敏感词过滤器

        Args:
            whitelist_path: 白名单文件路径
            enable_logging: 是否启用日志记录
        """
        self.whitelist_manager = WhitelistManager(whitelist_path)
        self.enable_logging = enable_logging

        # 编译诊断关键词正则
        self._diagnosis_pattern = self._build_diagnosis_pattern()

    def _build_diagnosis_pattern(self) -> re.Pattern:
        """构建诊断关键词正则模式"""
        escaped_keywords = [re.escape(k) for k in self.DIAGNOSIS_KEYWORDS]
        pattern = '|'.join(escaped_keywords)
        return re.compile(pattern, re.IGNORECASE)

    def _build_name_pattern(self) -> re.Pattern:
        """构建姓名检测正则模式（按常见姓名词库匹配）"""
        # 按姓名长度分组，构造模式
        single = [re.escape(n) for n in self.COMMON_PATIENT_NAMES if len(n) == 1]
        double = [re.escape(n) for n in self.COMMON_PATIENT_NAMES if len(n) == 2]
        triple_plus = [re.escape(n) for n in self.COMMON_PATIENT_NAMES if len(n) >= 3]

        parts = []
        if single:
            parts.append(f'[{"|".join(single)}]')
        if double:
            parts.append(f'(?:{"|".join(double)})')
        if triple_plus:
            parts.append(f'(?:{"|".join(triple_plus)})')

        pattern = '|'.join(parts)
        return re.compile(pattern)

    def _is_common_name(self, word: str) -> bool:
        """检查是否为常见姓名"""
        return word in self.COMMON_PATIENT_NAMES

    def _detect_patient_names(self, text: str) -> List[Tuple[str, int, int]]:
        """检测文本中的患者姓名

        Returns:
            List[Tuple[word, start, end]]
        """
        detected = []
        pattern = self._build_name_pattern()

        for match in pattern.finditer(text):
            word = match.group()
            start, end = match.start(), match.end()

            # 检查是否在白名单
            if self.whitelist_manager.is_whitelisted(word):
                continue

            # 检查是否为常见姓名
            if self._is_common_name(word):
                detected.append((word, start, end))

        return detected

    def _detect_diagnosis(self, text: str) -> List[Tuple[str, int, int]]:
        """检测文本中的诊断关键词

        Returns:
            List[Tuple[word, start, end]]
        """
        detected = []

        for match in self._diagnosis_pattern.finditer(text):
            word = match.group()
            start, end = match.start(), match.end()

            if self.whitelist_manager.is_whitelisted(word):
                continue

            detected.append((word, start, end))

        return detected

    def _detect_id_numbers(self, text: str) -> List[Tuple[str, int, int]]:
        """检测文本中的身份证号

        Returns:
            List[Tuple[word, start, end]]
        """
        detected = []

        for match in self.ID_NUMBER_PATTERN.finditer(text):
            word = match.group()
            start, end = match.start(), match.end()

            # 检测到身份证号即记录，不做严格校验（防止随机数误判已足够）
            detected.append((word, start, end))

        return detected

    def _validate_id_checksum(self, id18: str) -> bool:
        """验证18位身份证校验位"""
        if len(id18) != 18:
            return False

        try:
            # 权重系数
            weights = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
            #校验码映射
            checkcodes = ['1', '0', 'X', '9', '8', '7', '6', '5', '4', '3', '2']

            id17 = id18[:-1]
            if not id17.isdigit():
                return False

            total = sum(int(id18[i]) * weights[i] for i in range(17))
            expected_check = checkcodes[total % 11]

            actual_check = id18[-1].upper()
            return actual_check == expected_check
        except Exception:
            return False

    def _detect_phone_numbers(self, text: str) -> List[Tuple[str, int, int]]:
        """检测文本中的电话号码

        Returns:
            List[Tuple[word, start, end]]
        """
        detected = []

        for pattern in self.PHONE_NUMBER_PATTERNS:
            for match in pattern.finditer(text):
                word = match.group()
                start, end = match.start(), match.end()
                detected.append((word, start, end))

        return detected

    def detect(
        self,
        text: str,
        sensitive_types: Optional[List[SensitiveType]] = None
    ) -> SensitiveFilterResult:
        """检测文本中的敏感词

        Args:
            text: 待检测文本
            sensitive_types: 指定检测类型，None表示检测所有类型

        Returns:
            SensitiveFilterResult: 检测结果
        """
        if sensitive_types is None:
            sensitive_types = list(SensitiveType)

        result = SensitiveFilterResult(
            original_text=text,
            filtered_text=text,
            has_sensitive=False
        )

        all_detections = []

        # 检测患者姓名
        if SensitiveType.PATIENT_NAME in sensitive_types:
            names = self._detect_patient_names(text)
            for word, start, end in names:
                all_detections.append((word, start, end, SensitiveType.PATIENT_NAME))

        # 检测诊断关键词
        if SensitiveType.DIAGNOSIS in sensitive_types:
            diagnoses = self._detect_diagnosis(text)
            for word, start, end in diagnoses:
                all_detections.append((word, start, end, SensitiveType.DIAGNOSIS))

        # 检测身份证号
        if SensitiveType.ID_NUMBER in sensitive_types:
            ids = self._detect_id_numbers(text)
            for word, start, end in ids:
                all_detections.append((word, start, end, SensitiveType.ID_NUMBER))

        # 检测电话号码
        if SensitiveType.PHONE_NUMBER in sensitive_types:
            phones = self._detect_phone_numbers(text)
            for word, start, end in phones:
                all_detections.append((word, start, end, SensitiveType.PHONE_NUMBER))

        # 按位置排序（从后往前替换，避免位置偏移）
        all_detections.sort(key=lambda x: x[1], reverse=True)

        # 构建敏感词列表并执行替换
        filtered_text = text
        for word, start, end, word_type in all_detections:
            result.detected_words.append(SensitiveWord(
                word=word,
                word_type=word_type,
                replacement="[脱敏]"
            ))
            filtered_text = filtered_text[:start] + "[脱敏]" + filtered_text[end:]

        result.filtered_text = filtered_text
        result.has_sensitive = len(result.detected_words) > 0

        # 记录日志
        if result.has_sensitive and self.enable_logging:
            self._log_detection(result)

        return result

    def filter(self, text: str) -> str:
        """过滤文本中的敏感词

        Args:
            text: 待过滤文本

        Returns:
            str: 过滤后的文本
        """
        result = self.detect(text)
        return result.filtered_text

    def filter_record(self, record) -> tuple:
        """过滤交班记录中的敏感词

        Args:
            record: HandoffRecord 对象

        Returns:
            tuple: (filtered_record, detection_result)
        """
        result = self.detect(record.raw_text)

        # 创建过滤后的记录副本
        filtered_record = record
        if result.has_sensitive:
            # 更新原始文本为过滤后的文本
            filtered_record.raw_text = result.filtered_text

        return filtered_record, result

    def _log_detection(self, result: SensitiveFilterResult):
        """记录敏感词检测日志"""
        try:
            from src.logger import get_logger
            logger = get_logger()

            detected_types = {}
            for sw in result.detected_words:
                type_name = sw.word_type.value
                if type_name not in detected_types:
                    detected_types[type_name] = []
                detected_types[type_name].append(sw.word)

            logger.warning(
                "检测到敏感词",
                original_preview=result.original_text[:50],
                detected_count=len(result.detected_words),
                types=detected_types
            )
        except Exception:
            # 日志失败不影响主流程
            pass

    def add_to_whitelist(self, word: str):
        """添加词到白名单"""
        self.whitelist_manager.add(word)

    def remove_from_whitelist(self, word: str):
        """从白名单移除词"""
        self.whitelist_manager.remove(word)

    def save_whitelist(self):
        """保存白名单"""
        self.whitelist_manager.save()


# 全局过滤器实例（延迟加载）
_filter: Optional[SensitiveWordFilter] = None


def get_filter(
    whitelist_path: Optional[Path] = None,
    enable_logging: bool = True
) -> SensitiveWordFilter:
    """获取全局过滤器实例"""
    global _filter
    if _filter is None:
        # 默认白名单路径：项目根目录/data/whitelist.txt
        if whitelist_path is None:
            project_root = Path(__file__).parent.parent
            whitelist_path = project_root / "data" / "whitelist.txt"
        _filter = SensitiveWordFilter(whitelist_path, enable_logging)
    return _filter


def reset_filter():
    """重置全局过滤器（用于测试）"""
    global _filter
    _filter = None


def filter_text(text: str) -> str:
    """快捷函数：过滤文本中的敏感词"""
    return get_filter().filter(text)


def detect_sensitive(text: str) -> SensitiveFilterResult:
    """快捷函数：检测文本中的敏感词"""
    return get_filter().detect(text)
