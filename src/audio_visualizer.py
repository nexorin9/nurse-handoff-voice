# -*- coding: utf-8 -*-
"""音频可视化模块

提供 CLI 和 Web 音频可视化功能：
- CLI: ASCII 音量条 + 噪声级别颜色提示（绿/黄/红）
- Web: Canvas 音量条 + 颜色反馈
"""

import sys
import time
from enum import Enum
from typing import Optional, Callable


class NoiseLevel(Enum):
    """噪声级别枚举"""
    QUIET = "quiet"      # 安静（绿色）
    NORMAL = "normal"    # 正常（黄色/绿色）
    LOUD = "loud"        # 嘈杂（红色）


class CLIVolumeVisualizer:
    """CLI 音量可视化器

    显示 ASCII 音量条，根据噪声级别显示不同颜色提示：
    - 绿色 (🟢): 安静/正常范围
    - 黄色 (🟡): 适中
    - 红色 (🔴): 嘈杂/过高
    """

    BAR_LENGTH = 20
    # 噪声阈值
    GREEN_THRESHOLD = 0.3   # < 0.3: 安静（绿色）
    YELLOW_THRESHOLD = 0.6  # 0.3-0.6: 正常（绿色/黄色）
    RED_THRESHOLD = 0.85    # > 0.6: 嘈杂（红色）

    def __init__(self, bar_length: int = 20):
        self.BAR_LENGTH = bar_length
        self._last_update = 0
        self._min_update_interval = 0.05  # 50ms 最小更新间隔

    def get_noise_level(self, level: float) -> NoiseLevel:
        """根据音量级别判断噪声级别

        Args:
            level: 音量级别 0.0 - 1.0

        Returns:
            NoiseLevel 枚举
        """
        if level < self.GREEN_THRESHOLD:
            return NoiseLevel.QUIET
        elif level < self.RED_THRESHOLD:
            return NoiseLevel.NORMAL
        else:
            return NoiseLevel.LOUD

    def get_color_indicator(self, level: float) -> str:
        """获取颜色指示器 emoji

        Args:
            level: 音量级别 0.0 - 1.0

        Returns:
            颜色 emoji
        """
        noise = self.get_noise_level(level)
        if noise == NoiseLevel.QUIET:
            return "🟢"
        elif noise == NoiseLevel.NORMAL:
            return "🟡"
        else:
            return "🔴"

    def get_color_text(self, level: float) -> str:
        """获取颜色的文字描述（用于不支持 emoji 的终端）

        Args:
            level: 音量级别 0.0 - 1.0

        Returns:
            颜色描述文字
        """
        noise = self.get_noise_level(level)
        if noise == NoiseLevel.QUIET:
            return "\033[32m"  # 绿色
        elif noise == NoiseLevel.NORMAL:
            return "\033[33m"  # 黄色
        else:
            return "\033[31m"  # 红色

    def reset_color(self) -> str:
        """重置颜色（用于不支持 emoji 的终端）"""
        return "\033[0m"

    def display(self, level: float, use_color: bool = True) -> str:
        """显示音量条

        Args:
            level: 音量级别 0.0 - 1.0
            use_color: 是否使用 ANSI 颜色（False 时使用 emoji）

        Returns:
            格式化后的音量条字符串
        """
        # 节流控制
        now = time.time()
        if now - self._last_update < self._min_update_interval:
            return ""
        self._last_update = now

        # 限制范围
        level = max(0.0, min(1.0, level))

        # 计算填充
        filled = int(level * self.BAR_LENGTH)
        empty = self.BAR_LENGTH - filled

        # 生成音量条
        if use_color:
            # 使用 ANSI 颜色
            color = self.get_color_text(level)
            reset = self.reset_color()
            bar = f"{color}{'█' * filled}{'░' * empty}{reset}"
            color_indicator = self.get_color_indicator(level)
        else:
            # 使用纯文本/emoji
            bar = "█" * filled + "░" * empty
            color_indicator = self.get_color_indicator(level)

        # 组装输出
        noise_hint = self._get_noise_hint(level)
        output = f"\r  {color_indicator} 录音中: [{bar}] {level * 100:>3.0f}%  {noise_hint}  "

        return output

    def _get_noise_hint(self, level: float) -> str:
        """获取噪声提示文字

        Args:
            level: 音量级别

        Returns:
            提示文字
        """
        noise = self.get_noise_level(level)
        if noise == NoiseLevel.QUIET:
            return "安静 ✓"
        elif noise == NoiseLevel.NORMAL:
            return "正常"
        else:
            return "嘈杂 ⚠"

    def clear(self):
        """清除音量条"""
        sys.stdout.write("\r" + " " * 80 + "\r")
        sys.stdout.flush()


class WebAudioVisualizer:
    """Web 音频可视化器

    使用 Canvas 绘制音量条，支持颜色反馈：
    - 绿色: 安静/正常
    - 黄色: 适中
    - 红色: 嘈杂
    """

    # 颜色配置
    COLORS = {
        NoiseLevel.QUIET: {"start": "#52c41a", "end": "#73d13d"},      # 绿色渐变
        NoiseLevel.NORMAL: {"start": "#faad14", "end": "#ffc53d"},   # 黄色渐变
        NoiseLevel.LOUD: {"start": "#ff4d4f", "end": "#ff7875"},     # 红色渐变
    }

    # 阈值（与 CLI 保持一致）
    GREEN_THRESHOLD = 0.3
    RED_THRESHOLD = 0.85

    def __init__(self, canvas_id: str, width: int = 300, height: int = 24):
        """初始化 Web 音量条

        Args:
            canvas_id: Canvas 元素 ID
            width: 宽度（像素）
            height: 高度（像素）
        """
        self.canvas_id = canvas_id
        self.width = width
        self.height = height
        self._current_level = 0
        self._target_level = 0
        self._animation_id = None

    def get_noise_level(self, level: float) -> NoiseLevel:
        """判断噪声级别"""
        if level < self.GREEN_THRESHOLD:
            return NoiseLevel.QUIET
        elif level < self.RED_THRESHOLD:
            return NoiseLevel.NORMAL
        else:
            return NoiseLevel.LOUD

    def get_colors(self, level: float) -> tuple:
        """获取当前级别对应的颜色

        Args:
            level: 音量级别 0.0 - 1.0

        Returns:
            (start_color, end_color) 元组
        """
        noise = self.get_noise_level(level)
        colors = self.COLORS[noise]
        return colors["start"], colors["end"]

    def generate_canvas_code(self) -> str:
        """生成 Canvas 音量条的 HTML/CSS/JS 代码

        Returns:
            可嵌入的 HTML 代码块
        """
        return f'''
<!-- 音量可视化 Canvas -->
<div class="volume-visualizer" id="volumeVisualizer" style="
    display: none;
    margin: 12px 0;
    padding: 12px;
    background: #f5f7fa;
    border-radius: 8px;
">
    <div style="
        display: flex;
        align-items: center;
        gap: 12px;
        margin-bottom: 8px;
    ">
        <span id="volumeStatusIcon" style="font-size: 16px;">🟢</span>
        <span id="volumeStatusText" style="font-size: 13px; color: #666;">安静</span>
    </div>
    <canvas
        id="{self.canvas_id}"
        width="{self.width}"
        height="{self.height}"
        style="
            width: 100%;
            height: {self.height}px;
            border-radius: 4px;
            background: #e8e8e8;
        "
    ></canvas>
</div>

<script>
(function() {{
    const canvas = document.getElementById('{self.canvas_id}');
    const ctx = canvas.getContext('2d');
    const statusIcon = document.getElementById('volumeStatusIcon');
    const statusText = document.getElementById('volumeStatusText');
    const visualizer = document.getElementById('volumeVisualizer');

    const GREEN_THRESHOLD = {self.GREEN_THRESHOLD};
    const RED_THRESHOLD = {self.RED_THRESHOLD};

    let currentLevel = 0;
    let targetLevel = 0;
    let animationId = null;

    function getNoiseLevel(level) {{
        if (level < GREEN_THRESHOLD) return 'quiet';
        if (level < RED_THRESHOLD) return 'normal';
        return 'loud';
    }}

    function getColors(level) {{
        const noise = getNoiseLevel(level);
        const colors = {{
            quiet: {{ start: '#52c41a', end: '#73d13d', icon: '🟢', text: '安静 ✓' }},
            normal: {{ start: '#faad14', end: '#ffc53d', icon: '🟡', text: '适中' }},
            loud: {{ start: '#ff4d4f', end: '#ff7875', icon: '🔴', text: '嘈杂 ⚠' }}
        }};
        return colors[noise];
    }}

    function drawBar(level) {{
        const colors = getColors(level);
        const width = canvas.width;
        const height = canvas.height;

        // 清除画布
        ctx.clearRect(0, 0, width, height);

        // 绘制背景
        ctx.fillStyle = '#e8e8e8';
        ctx.fillRect(0, 0, width, height);

        // 计算填充宽度
        const fillWidth = Math.min(width, level * width);

        // 创建渐变
        const gradient = ctx.createLinearGradient(0, 0, width, 0);
        gradient.addColorStop(0, colors.start);
        gradient.addColorStop(1, colors.end);

        // 绘制填充
        ctx.fillStyle = gradient;
        ctx.fillRect(0, 0, fillWidth, height);

        // 绘制分割线
        ctx.strokeStyle = 'rgba(255,255,255,0.3)';
        ctx.lineWidth = 1;
        for (let i = 1; i < 10; i++) {{
            const x = (width / 10) * i;
            ctx.beginPath();
            ctx.moveTo(x, 0);
            ctx.lineTo(x, height);
            ctx.stroke();
        }}

        // 更新状态文字
        statusIcon.textContent = colors.icon;
        statusText.textContent = colors.text;
    }}

    function animate() {{
        // 平滑过渡
        currentLevel += (targetLevel - currentLevel) * 0.3;
        if (Math.abs(currentLevel - targetLevel) > 0.01) {{
            drawBar(currentLevel);
            animationId = requestAnimationFrame(animate);
        }} else {{
            drawBar(currentLevel);
        }}
    }}

    function updateLevel(level) {{
        targetLevel = Math.max(0, Math.min(1, level));

        // 显示可视化器
        visualizer.style.display = 'block';

        // 开始动画
        if (!animationId) {{
            animate();
        }}
    }}

    function clear() {{
        targetLevel = 0;
        currentLevel = 0;
        if (animationId) {{
            cancelAnimationFrame(animationId);
            animationId = null;
        }}
        visualizer.style.display = 'none';
        ctx.clearRect(0, 0, canvas.width, canvas.height);
    }}

    function isActive() {{
        return targetLevel > 0 || currentLevel > 0;
    }}

    // 暴露全局接口
    window.volumeVisualizer = {{
        updateLevel,
        clear,
        isActive,
        canvas
    }};
}})();
</script>
'''

    def get_javascript_interface(self) -> str:
        """获取 JavaScript 接口代码（供外部调用）

        Returns:
            JavaScript 代码片段
        """
        return '''
// 音量可视化全局接口
window.updateVolumeLevel = function(level) {
    if (window.volumeVisualizer) {
        window.volumeVisualizer.updateLevel(level);
    }
};

window.clearVolumeLevel = function() {
    if (window.volumeVisualizer) {
        window.volumeVisualizer.clear();
    }
};
'''


def create_cli_visualizer() -> CLIVolumeVisualizer:
    """创建 CLI 可视化器（便捷函数）"""
    return CLIVolumeVisualizer()


def create_web_visualizer(canvas_id: str = "volumeCanvas") -> WebAudioVisualizer:
    """创建 Web 可视化器（便捷函数）"""
    return WebAudioVisualizer(canvas_id=canvas_id)
