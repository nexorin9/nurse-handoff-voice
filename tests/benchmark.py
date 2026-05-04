# -*- coding: utf-8 -*-
"""性能基准测试

测试语音识别延迟、内存占用、并发录音处理能力
生成性能报告
"""

import sys
import os
import io
import time
import json
import tempfile
import wave
import threading
import tracemalloc
from pathlib import Path
from typing import List, Dict, Any
from dataclasses import dataclass, asdict

# 确保 src 目录在 sys.path
src_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if src_path not in sys.path:
    sys.path.insert(0, src_path)

from asr_engine import MockASREngine, WhisperASREngine, ASREngine, create_asr_engine
from audio_input import AudioRecorder, NoiseDetector, AudioFormatConverter


@dataclass
class LatencyResult:
    """延迟测试结果"""
    engine: str
    sample_count: int
    min_latency: float
    max_latency: float
    avg_latency: float
    p50_latency: float
    p95_latency: float
    p99_latency: float
    latencies: List[float]


@dataclass
class MemoryResult:
    """内存测试结果"""
    engine: str
    baseline_mb: float
    peak_mb: float
    net_used_mb: float
    operations: int


@dataclass
class ConcurrencyResult:
    """并发测试结果"""
    engine: str
    concurrent_count: int
    total_operations: int
    success_count: int
    failure_count: int
    total_time: float
    avg_time_per_op: float
    throughput: float


class PerformanceBenchmark:
    """性能基准测试类"""

    def __init__(self, engine_type: str = "mock", output_dir: Path = None):
        self.engine_type = engine_type
        self.engine: ASREngine = create_asr_engine(engine_type)
        self.output_dir = output_dir or Path(__file__).parent.parent / "data"
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def _generate_test_audio(self, duration_sec: float = 5.0, sample_rate: int = 16000) -> bytes:
        """生成测试音频数据（静音 WAV）"""
        buffer = io.BytesIO()
        with wave.open(buffer, 'wb') as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            # 生成静音帧
            num_frames = int(sample_rate * duration_sec)
            silent_frames = b'\x00\x00' * num_frames
            wf.writeframes(silent_frames)
        return buffer.getvalue()

    def _save_audio_file(self, audio_data: bytes, prefix: str = "bench") -> Path:
        """保存测试音频文件"""
        file_path = self.output_dir / f"{prefix}_{int(time.time() * 1000)}.wav"
        with open(file_path, 'wb') as f:
            f.write(audio_data)
        return file_path

    def benchmark_latency(self, sample_count: int = 20) -> LatencyResult:
        """测试识别延迟分布

        Args:
            sample_count: 测试样本数量

        Returns:
            LatencyResult: 延迟测试结果
        """
        latencies = []

        # 预热
        warmup_audio = self._generate_test_audio(duration_sec=3.0)
        warmup_path = self._save_audio_file(warmup_audio, "warmup")
        try:
            self.engine.transcribe(warmup_path)
        except Exception:
            pass  # 忽略预热错误

        # 正式测试
        for i in range(sample_count):
            audio_data = self._generate_test_audio(duration_sec=5.0)
            audio_path = self._save_audio_file(audio_data, f"latency_{i}")

            start_time = time.time()
            try:
                self.engine.transcribe(audio_path)
            except Exception as e:
                print(f"  [!] 识别失败: {e}")
            elapsed = time.time() - start_time
            latencies.append(elapsed)

            # 清理临时文件
            try:
                audio_path.unlink()
            except Exception:
                pass

        latencies.sort()
        n = len(latencies)
        return LatencyResult(
            engine=self.engine.get_engine_name(),
            sample_count=n,
            min_latency=min(latencies) if latencies else 0.0,
            max_latency=max(latencies) if latencies else 0.0,
            avg_latency=sum(latencies) / n if n else 0.0,
            p50_latency=latencies[n // 2] if n > 0 else 0.0,
            p95_latency=latencies[int(n * 0.95)] if n > 0 else 0.0,
            p99_latency=latencies[int(n * 0.99)] if n > 0 else 0.0,
            latencies=latencies,
        )

    def benchmark_memory(self, operations: int = 50) -> MemoryResult:
        """测试内存占用基线

        Args:
            operations: 操作次数

        Returns:
            MemoryResult: 内存测试结果
        """
        tracemalloc.start()
        baseline_mb = tracemalloc.get_traced_memory()[0] / (1024 * 1024)

        # 执行多次识别操作
        for i in range(operations):
            audio_data = self._generate_test_audio(duration_sec=5.0)
            audio_path = self._save_audio_file(audio_data, f"mem_{i}")
            try:
                self.engine.transcribe(audio_path)
            except Exception:
                pass
            try:
                audio_path.unlink()
            except Exception:
                pass

        current_mb, peak_mb = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        current_mb /= (1024 * 1024)
        peak_mb /= (1024 * 1024)

        return MemoryResult(
            engine=self.engine.get_engine_name(),
            baseline_mb=baseline_mb,
            peak_mb=peak_mb,
            net_used_mb=current_mb - baseline_mb,
            operations=operations,
        )

    def _concurrent_worker(
        self, worker_id: int, audio_data: bytes, results: List, errors: List
    ) -> None:
        """并发工作线程"""
        try:
            engine = create_asr_engine(self.engine_type)
            audio_path = self._save_audio_file(audio_data, f"concurrent_{worker_id}")
            start = time.time()
            engine.transcribe(audio_path)
            elapsed = time.time() - start
            results.append(elapsed)
            try:
                audio_path.unlink()
            except Exception:
                pass
        except Exception as e:
            errors.append(str(e))

    def benchmark_concurrency(self, concurrent_count: int = 5) -> ConcurrencyResult:
        """测试并发处理能力

        Args:
            concurrent_count: 并发数量

        Returns:
            ConcurrencyResult: 并发测试结果
        """
        audio_data = self._generate_test_audio(duration_sec=5.0)
        results: List[float] = []
        errors: List[str] = []
        threads: List[threading.Thread] = []

        start_time = time.time()

        # 创建并发线程
        for i in range(concurrent_count):
            t = threading.Thread(
                target=self._concurrent_worker,
                args=(i, audio_data, results, errors)
            )
            threads.append(t)
            t.start()

        # 等待所有线程完成
        for t in threads:
            t.join()

        total_time = time.time() - start_time
        success_count = len(results)
        failure_count = len(errors)
        total_operations = success_count + failure_count
        avg_time = sum(results) / success_count if success_count > 0 else 0.0
        throughput = success_count / total_time if total_time > 0 else 0.0

        return ConcurrencyResult(
            engine=self.engine.get_engine_name(),
            concurrent_count=concurrent_count,
            total_operations=total_operations,
            success_count=success_count,
            failure_count=failure_count,
            total_time=total_time,
            avg_time_per_op=avg_time,
            throughput=throughput,
        )

    def run_all_benchmarks(
        self,
        latency_samples: int = 20,
        memory_operations: int = 50,
        concurrent_counts: List[int] = None
    ) -> Dict[str, Any]:
        """运行所有基准测试

        Args:
            latency_samples: 延迟测试样本数
            memory_operations: 内存测试操作数
            concurrent_counts: 并发测试并发数列表

        Returns:
            Dict: 完整测试报告
        """
        if concurrent_counts is None:
            concurrent_counts = [1, 2, 5, 10]

        report: Dict[str, Any] = {
            "engine": self.engine_type,
            "engine_name": self.engine.get_engine_name(),
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "results": {}
        }

        print(f"\n{'='*60}")
        print(f"性能基准测试 - {self.engine.get_engine_name()}")
        print(f"{'='*60}\n")

        # 延迟测试
        print(f"[1/3] 测试识别延迟 ({latency_samples} 样本)...")
        latency_result = self.benchmark_latency(sample_count=latency_samples)
        report["results"]["latency"] = asdict(latency_result)
        print(f"  - 平均延迟: {latency_result.avg_latency:.3f}s")
        print(f"  - P50: {latency_result.p50_latency:.3f}s")
        print(f"  - P95: {latency_result.p95_latency:.3f}s")
        print(f"  - P99: {latency_result.p99_latency:.3f}s")

        # 内存测试
        print(f"\n[2/3] 测试内存占用 ({memory_operations} 操作)...")
        memory_result = self.benchmark_memory(operations=memory_operations)
        report["results"]["memory"] = asdict(memory_result)
        print(f"  - 基线内存: {memory_result.baseline_mb:.2f} MB")
        print(f"  - 峰值内存: {memory_result.peak_mb:.2f} MB")
        print(f"  - 净增量: {memory_result.net_used_mb:.2f} MB")

        # 并发测试
        print(f"\n[3/3] 测试并发处理...")
        concurrency_results = []
        for count in concurrent_counts:
            print(f"  - 并发数 {count}...")
            conc_result = self.benchmark_concurrency(concurrent_count=count)
            concurrency_results.append(asdict(conc_result))
            print(f"    成功: {conc_result.success_count}/{conc_result.total_operations}, "
                  f"耗时: {conc_result.total_time:.2f}s, "
                  f"吞吐: {conc_result.throughput:.2f} ops/s")
        report["results"]["concurrency"] = concurrency_results

        return report

    def save_report(self, report: Dict[str, Any], filename: str = None) -> Path:
        """保存报告到文件

        Args:
            report: 测试报告
            filename: 文件名（不含路径）

        Returns:
            Path: 报告文件路径
        """
        if filename is None:
            filename = f"benchmark_{self.engine_type}_{int(time.time())}.json"
        report_path = self.output_dir / filename

        with open(report_path, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2)

        return report_path

    def print_summary(self, report: Dict[str, Any]) -> None:
        """打印性能报告摘要"""
        print(f"\n{'='*60}")
        print("性能报告摘要")
        print(f"{'='*60}")

        lat = report["results"]["latency"]
        mem = report["results"]["memory"]

        print(f"""
引擎: {report['engine_name']}
测试时间: {report['timestamp']}

【延迟】
  - 平均: {lat['avg_latency']:.3f}s
  - Min/Max: {lat['min_latency']:.3f}s / {lat['max_latency']:.3f}s
  - P95: {lat['p95_latency']:.3f}s

【内存】
  - 基线: {mem['baseline_mb']:.2f} MB
  - 峰值: {mem['peak_mb']:.2f} MB
  - 净增: {mem['net_used_mb']:.2f} MB

【并发】""")

        for conc in report["results"]["concurrency"]:
            print(f"  - {conc['concurrent_count']} 并发: "
                  f"{conc['throughput']:.2f} ops/s "
                  f"({conc['success_count']}/{conc['total_operations']} 成功)")

        print(f"\n{'='*60}")


def run_benchmarks(engine_type: str = "mock", output_dir: Path = None) -> Dict[str, Any]:
    """便捷函数：运行基准测试

    Args:
        engine_type: 引擎类型 (mock / whisper)
        output_dir: 输出目录

    Returns:
        Dict: 测试报告
    """
    benchmark = PerformanceBenchmark(engine_type=engine_type, output_dir=output_dir)

    # 检查引擎是否可用
    if not benchmark.engine.is_available():
        print(f"[!] 引擎 {engine_type} 不可用，回退到 mock 引擎")
        benchmark = PerformanceBenchmark(engine_type="mock", output_dir=output_dir)

    report = benchmark.run_all_benchmarks()
    benchmark.print_summary(report)

    return report


def main():
    """命令行入口"""
    import argparse

    parser = argparse.ArgumentParser(description="护理交班语音记录器 - 性能基准测试")
    parser.add_argument(
        "--engine",
        type=str,
        default="mock",
        choices=["mock", "whisper"],
        help="ASR 引擎类型"
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="输出目录"
    )
    parser.add_argument(
        "--latency-samples",
        type=int,
        default=20,
        help="延迟测试样本数"
    )
    parser.add_argument(
        "--memory-ops",
        type=int,
        default=50,
        help="内存测试操作数"
    )
    parser.add_argument(
        "--concurrent",
        type=int,
        nargs="+",
        default=[1, 2, 5, 10],
        help="并发测试并发数列表"
    )
    parser.add_argument(
        "--save",
        action="store_true",
        help="保存报告到 JSON 文件"
    )

    args = parser.parse_args()

    output_dir = Path(args.output) if args.output else None

    # 运行基准测试
    report = run_benchmarks(engine_type=args.engine, output_dir=output_dir)

    # 保存报告
    if args.save:
        benchmark = PerformanceBenchmark(engine_type=args.engine, output_dir=output_dir)
        report_path = benchmark.save_report(report)
        print(f"\n[+] 报告已保存到: {report_path}")

    return report


if __name__ == "__main__":
    main()