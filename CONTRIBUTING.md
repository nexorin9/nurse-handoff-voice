# 贡献指南

感谢您对护理交班语音记录器项目的关注！欢迎提交 Issue 和 Pull Request。

## 目录

- [行为准则](#行为准则)
- [开发环境](#开发环境)
- [开发流程](#开发流程)
- [测试要求](#测试要求)
- [代码风格](#代码风格)
- [提交规范](#提交规范)
- [版本发布](#版本发布)

---

## 行为准则

请尊重所有项目参与者。以下行为将不被容忍：
- 人身攻击或贬低性言论
- 公开或私下骚扰
- 泄露他人隐私信息
- 其他不专业的行为

## 开发环境

### 环境要求

- Python 3.10 或更高版本
- Git
- 麦克风设备（用于实际录音测试）

### 快速开始

```bash
# 1. 克隆仓库
git clone <repo-url>
cd nurse-handoff-voice

# 2. 创建虚拟环境
python -m venv venv
source venv/bin/activate  # Linux/Mac
# venv\Scripts\activate   # Windows

# 3. 安装依赖
pip install -r requirements.txt

# 4. 配置环境变量
cp .env.example .env
# 编辑 .env 填入必要的配置

# 5. 运行初始化脚本
# Linux/Mac:
bash scripts/init.sh
# Windows:
scripts\init.bat
```

### 验证环境

```bash
# 运行测试确保环境正常
pytest tests/ -v

# 启动应用（CLI 模式）
python -m src.main --mode cli --offline
```

## 开发流程

### 1. 创建功能分支

```bash
# 从 main 分支创建新分支
git checkout main
git pull origin main
git checkout -b feature/your-feature-name
# 或
git checkout -b fix/your-bug-fix
```

### 2. 开发与测试

```bash
# 开启调试模式方便开发
python -m src.main --mode cli --debug

# 运行相关测试
pytest tests/test_state_machine.py -v

# 运行所有测试
pytest tests/ -v
```

### 3. 提交代码

```bash
# 暂存文件
git add src/your_changed_file.py

# 提交（使用语义化提交信息）
git commit -m "feat: 添加新功能"
git commit -m "fix: 修复确认条超时问题"
git commit -m "test: 添加状态机单元测试"
```

### 4. 推送与创建 Pull Request

```bash
# 推送分支
git push origin feature/your-feature-name
```

然后在 GitHub 上创建 Pull Request，等待代码审查。

## 测试要求

### 测试框架

项目使用 **pytest** 作为测试框架。

### 运行测试

```bash
# 运行所有测试
pytest tests/ -v

# 运行带覆盖率报告的测试
pytest tests/ --cov=src --cov-report=html

# 运行特定测试文件
pytest tests/test_state_machine.py -v

# 运行带详细输出的测试
pytest tests/ -v -s
```

### 编写测试

所有新功能**必须**包含对应的单元测试：

```python
# tests/test_your_module.py
# -*- coding: utf-8 -*-
"""模块测试"""

import pytest
from src.your_module import YourClass


class TestYourClass:
    """测试 YourClass"""

    def test_basic_function(self):
        """测试基本功能"""
        obj = YourClass()
        result = obj.do_something()
        assert result == expected_value

    def test_edge_case(self):
        """测试边界情况"""
        obj = YourClass()
        with pytest.raises(ExpectedException):
            obj.do_edge_case()
```

### 测试覆盖要求

- **核心模块**（状态机、ASR 引擎、文本结构化）：覆盖率 ≥ 80%
- **辅助模块**：覆盖率 ≥ 60%
- 所有公共 API 必须有对应测试

### Mock 使用

对于外部依赖（企业微信 API、ASR 模型等），使用 Mock：

```python
from unittest.mock import Mock, patch

def test_with_mock_wechat():
    """使用 Mock 测试企业微信发送"""
    with patch('src.wechat_bot.requests.post') as mock_post:
        mock_post.return_value = Mock(status_code=200)
        # 执行测试...
```

## 代码风格

### 格式规范

项目遵循 **PEP 8** 规范，并使用以下工具：

```bash
# 安装格式工具
pip install black ruff mypy

# 格式化代码
black src/ tests/

# 运行 lint 检查
ruff check src/ tests/

# 类型检查
mypy src/
```

### 代码模板

新增模块时使用以下模板：

```python
# -*- coding: utf-8 -*-
"""模块名称

模块功能描述
"""

import typing
from dataclasses import dataclass


class ModuleError(Exception):
    """模块异常"""
    pass


@dataclass
class ModuleData:
    """数据结构"""
    field1: str
    field2: int = 0


def main_function(param: str) -> bool:
    """主要函数

    Args:
        param: 参数说明

    Returns:
        返回值说明

    Raises:
        ModuleError: 异常情况说明
    """
    # 实现...
    return True
```

### 中文注释

- 公开 API 必须有中文文档字符串
- 复杂逻辑添加行内注释说明
- 变量命名使用英文，注释使用中文

### 导入顺序

```python
# -*- coding: utf-8 -*-
"""模块文档"""

# 标准库
import os
import sys
from typing import Optional, Dict, List

# 第三方库
import pytest
from dataclasses import dataclass

# 本地模块
from src.config import AppConfig
```

## 提交规范

### 提交信息格式

```
<type>(<scope>): <subject>

<body>

<footer>
```

### Type 类型

| Type | 说明 |
|------|------|
| feat | 新功能 |
| fix | Bug 修复 |
| docs | 文档更新 |
| style | 代码格式（不影响功能） |
| refactor | 重构（既不是新功能也不是修复） |
| test | 测试相关 |
| chore | 构建/工具相关 |

### 示例

```bash
# 功能提交
git commit -m "feat(state_machine): 添加撤销操作支持

- 实现 can_undo 属性
- 实现 undo() 方法
- 添加撤销相关单元测试

Closes #123"

# 修复提交
git commit -m "fix(asr_engine): 修复 Whisper 模型加载超时问题

- 增加超时重试机制
- 添加加载失败降级处理

Fixes #456"
```

### 提交前检查

```bash
# 运行完整测试
pytest tests/ -v

# 运行 lint
ruff check src/

# 格式化代码
black src/ tests/
```

## 版本发布

### 版本号规范

项目使用语义化版本（SemVer）：
- **主版本号**：不兼容的 API 变更
- **次版本号**：向后兼容的功能新增
- **修订号**：向后兼容的问题修复

### 发布流程

1. 更新 `CHANGELOG.md`
2. 更新版本号（如果是 Python 包，更新 `__version__`）
3. 创建 GitHub Release
4. 推送标签

---

## 提问与反馈

- 提交 Bug：使用 GitHub Issues
- 功能建议：使用 GitHub Discussions
- 紧急问题：联系维护者

感谢您的贡献！
