# -*- coding: utf-8 -*-
"""pytest 配置文件 - 处理导入路径问题"""

import sys
import os

# 将 src 目录添加到 sys.path，使其可以作为 config 导入
src_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if src_path not in sys.path:
    sys.path.insert(0, src_path)
