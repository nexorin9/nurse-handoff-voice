# -*- coding: utf-8 -*-
"""导出模块

实现导出功能（文本文件、JSON、CSV），支持导出历史交班记录
"""

import json
import csv
from pathlib import Path
from typing import Optional, List
from datetime import datetime
from dataclasses import asdict
import logging

logger = logging.getLogger(__name__)


class ExporterError(Exception):
    """导出异常"""
    pass


class BaseExporter:
    """导出器基类"""

    def export(self, records: List[dict], output_path: Path) -> None:
        """导出记录

        Args:
            records: 记录列表
            output_path: 输出路径

        Raises:
            ExporterError: 导出失败
        """
        raise NotImplementedError


class TextExporter(BaseExporter):
    """文本文件导出器"""

    def export(self, records: List[dict], output_path: Path) -> None:
        """导出为文本文件

        Args:
            records: 记录列表
            output_path: 输出路径
        """
        lines = []
        lines.append("=" * 50)
        lines.append("护理交班记录导出")
        lines.append(f"导出时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append(f"记录数量：{len(records)}")
        lines.append("=" * 50)
        lines.append("")

        for i, record in enumerate(records, 1):
            lines.append(f"--- 记录 {i} ---")

            if record.get("patient_bed"):
                lines.append(f"床号：{record['patient_bed']}")

            if record.get("patient_name"):
                lines.append(f"姓名：{record['patient_name']}")

            if record.get("shift"):
                shift_names = {"morning": "早班", "afternoon": "中班", "night": "夜班"}
                lines.append(f"班次：{shift_names.get(record['shift'], record['shift'])}")

            if record.get("handover_time"):
                lines.append(f"交接时间：{record['handover_time']}")

            if record.get("nursing_focus"):
                lines.append("护理重点：")
                for line in record["nursing_focus"].split("；"):
                    if line.strip():
                        lines.append(f"  {line.strip()}")

            if record.get("precautions"):
                lines.append("注意事项：")
                for line in record["precautions"].split("；"):
                    if line.strip():
                        lines.append(f"  {line.strip()}")

            if record.get("created_at"):
                try:
                    created_ts = float(record["created_at"])
                    created_dt = datetime.fromtimestamp(created_ts)
                    lines.append(f"记录时间：{created_dt.strftime('%Y-%m-%d %H:%M:%S')}")
                except (ValueError, TypeError):
                    pass

            lines.append("")

        with open(output_path, 'w', encoding='utf-8') as f:
            f.write("\n".join(lines))

        logger.info(f"文本文件已导出: {output_path}")


class JSONExporter(BaseExporter):
    """JSON 导出器"""

    def export(self, records: List[dict], output_path: Path) -> None:
        """导出为 JSON 文件

        Args:
            records: 记录列表
            output_path: 输出路径
        """
        export_data = {
            "export_time": datetime.now().isoformat(),
            "record_count": len(records),
            "records": records
        }

        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(export_data, f, ensure_ascii=False, indent=2)

        logger.info(f"JSON 文件已导出: {output_path}")


class CSVExporter(BaseExporter):
    """CSV 导出器（便于 Excel 分析）"""

    def export(self, records: List[dict], output_path: Path) -> None:
        """导出为 CSV 文件

        Args:
            records: 记录列表
            output_path: 输出路径
        """
        if not records:
            raise ExporterError("没有记录可导出")

        # 确定字段
        fieldnames = [
            "patient_bed", "patient_name", "shift", "handover_time",
            "nursing_focus", "precautions", "raw_text", "created_at"
        ]

        with open(output_path, 'w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()

            for record in records:
                row = {}
                for field in fieldnames:
                    value = record.get(field, "")
                    if field == "shift" and value:
                        shift_names = {"morning": "早班", "afternoon": "中班", "night": "夜班"}
                        value = shift_names.get(value, value)
                    elif field == "created_at" and value:
                        try:
                            created_ts = float(value)
                            value = datetime.fromtimestamp(created_ts).strftime("%Y-%m-%d %H:%M:%S")
                        except (ValueError, TypeError):
                            value = str(value)
                    row[field] = value

                writer.writerow(row)

        logger.info(f"CSV 文件已导出: {output_path}")


class BatchExporter:
    """批量导出器"""

    def __init__(self, output_dir: Optional[Path] = None):
        """初始化批量导出器

        Args:
            output_dir: 输出目录（默认 data/exports）
        """
        if output_dir is None:
            output_dir = Path(__file__).parent.parent / "data" / "exports"
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self.exporters = {
            "txt": TextExporter(),
            "json": JSONExporter(),
            "csv": CSVExporter(),
        }

    def export(
        self,
        records: List[dict],
        formats: Optional[List[str]] = None,
        prefix: Optional[str] = None
    ) -> dict:
        """批量导出多种格式

        Args:
            records: 记录列表
            formats: 格式列表（默认 ["txt", "json", "csv"]）
            prefix: 文件名前缀（默认 "handoff_YYYYMMDD_HHMMSS"）

        Returns:
            导出结果字典 {格式: 文件路径}
        """
        if formats is None:
            formats = ["txt", "json", "csv"]

        if prefix is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            prefix = f"handoff_{timestamp}"

        results = {}

        for fmt in formats:
            if fmt not in self.exporters:
                logger.warning(f"未知格式: {fmt}")
                continue

            output_path = self.output_dir / f"{prefix}.{fmt}"

            try:
                self.exporters[fmt].export(records, output_path)
                results[fmt] = output_path
            except Exception as e:
                logger.error(f"导出 {fmt} 失败: {e}")
                raise ExporterError(f"导出 {fmt} 失败: {e}")

        return results

    def export_by_date_range(
        self,
        records: List[dict],
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        formats: Optional[List[str]] = None
    ) -> dict:
        """按日期范围导出

        Args:
            records: 记录列表
            start_date: 开始日期
            end_date: 结束日期
            formats: 格式列表

        Returns:
            导出结果字典
        """
        filtered = records

        if start_date:
            filtered = [
                r for r in filtered
                if float(r.get("created_at", 0)) >= start_date.timestamp()
            ]

        if end_date:
            filtered = [
                r for r in filtered
                if float(r.get("created_at", 0)) <= end_date.timestamp()
            ]

        if not filtered:
            raise ExporterError("日期范围内没有记录")

        prefix = "handoff_range"
        if start_date:
            prefix += f"_{start_date.strftime('%Y%m%d')}"
        if end_date:
            prefix += f"_{end_date.strftime('%Y%m%d')}"

        return self.export(filtered, formats, prefix)


class ExportManager:
    """导出管理器（统一入口）"""

    def __init__(self, output_dir: Optional[Path] = None):
        """初始化导出管理器

        Args:
            output_dir: 输出目录
        """
        self.output_dir = output_dir
        self.batch_exporter = BatchExporter(output_dir)

    def export_single(
        self,
        record: dict,
        format: str = "json",
        output_path: Optional[Path] = None
    ) -> Path:
        """导出单条记录

        Args:
            record: 记录字典
            format: 格式（txt/json/csv）
            output_path: 输出路径（若指定则直接使用）

        Returns:
            输出文件路径
        """
        if output_path is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_path = self.batch_exporter.output_dir / f"handoff_{timestamp}.{format}"

        exporter = self.batch_exporter.exporters.get(format)
        if not exporter:
            raise ExporterError(f"未知格式: {format}")

        exporter.export([record], output_path)
        return output_path

    def export_multiple(
        self,
        records: List[dict],
        formats: Optional[List[str]] = None
    ) -> dict:
        """导出多条记录

        Args:
            records: 记录列表
            formats: 格式列表

        Returns:
            {格式: 文件路径}
        """
        return self.batch_exporter.export(records, formats)

    def export_all(
        self,
        records: List[dict],
        formats: Optional[List[str]] = None
    ) -> dict:
        """导出全部记录（批量）"""
        return self.batch_exporter.export(records, formats)


def create_exporter(output_dir: Optional[Path] = None) -> ExportManager:
    """工厂函数：创建导出管理器"""
    return ExportManager(output_dir)
