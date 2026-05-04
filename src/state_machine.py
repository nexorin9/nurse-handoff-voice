# -*- coding: utf-8 -*-
"""确认条状态机

实现交班记录确认流程状态转换：
Idle → Listening → Confirming → Confirmed → Cancelled
支持可撤销操作（上一步）
"""

import time
from enum import Enum
from typing import Optional, Callable
from dataclasses import dataclass, field


class State(Enum):
    """状态枚举"""
    IDLE = "idle"
    LISTENING = "listening"
    CONFIRMING = "confirming"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


@dataclass
class Transition:
    """状态转换记录"""
    from_state: State
    to_state: State
    timestamp: float = field(default_factory=time.time)


class StateMachineError(Exception):
    """状态机异常"""
    pass


class InvalidTransitionError(StateMachineError):
    """无效转换异常"""
    pass


class TimeoutError(StateMachineError):
    """超时异常"""
    pass


class StateMachine:
    """确认条状态机

    状态流转：
    1. Idle（空闲）→ Listening（录音中）
    2. Listening → Confirming（确认中，自动超时跳转）
    3. Confirming → Confirmed（已确认）或 Cancelled（已取消）
    4. Confirming → Cancelled（用户取消）
    5. Confirmed/Cancelled → Idle（重置，开始新流程）
    6. 支持撤销：Confirming → Listening（重新录音）
    """

    # 有效转换映射
    VALID_TRANSITIONS = {
        State.IDLE: {State.LISTENING},
        State.LISTENING: {State.CONFIRMING, State.CANCELLED},
        State.CONFIRMING: {State.CONFIRMED, State.CANCELLED, State.LISTENING},  # Listening 用于撤销
        State.CONFIRMED: {State.IDLE},
        State.CANCELLED: {State.IDLE},
    }

    def __init__(self, timeout_seconds: int = 30):
        """初始化状态机

        Args:
            timeout_seconds: 确认阶段超时时间（秒），超时后自动取消
        """
        self._current_state = State.IDLE
        self._previous_state: Optional[State] = None
        self._history: list[Transition] = []
        self._timeout_seconds = timeout_seconds
        self._state_entry_time: Optional[float] = None
        self._listeners: list[Callable[[State, State], None]] = []

    @property
    def current_state(self) -> State:
        """获取当前状态"""
        return self._current_state

    @property
    def previous_state(self) -> Optional[State]:
        """获取上一状态（用于撤销）"""
        return self._previous_state

    @property
    def is_idle(self) -> bool:
        """是否处于空闲状态"""
        return self._current_state == State.IDLE

    @property
    def is_listening(self) -> bool:
        """是否处于录音状态"""
        return self._current_state == State.LISTENING

    @property
    def is_confirming(self) -> bool:
        """是否处于确认状态"""
        return self._current_state == State.CONFIRMING

    @property
    def is_confirmed(self) -> bool:
        """是否已确认"""
        return self._current_state == State.CONFIRMED

    @property
    def is_cancelled(self) -> bool:
        """是否已取消"""
        return self._current_state == State.CANCELLED

    @property
    def can_undo(self) -> bool:
        """是否可以撤销（回到上一状态）"""
        # 只有在 Confirming 状态且上一状态是 Listening 时可撤销
        return (
            self._current_state == State.CONFIRMING
            and self._previous_state == State.LISTENING
        )

    @property
    def can_confirm(self) -> bool:
        """是否可以确认"""
        return self._current_state == State.CONFIRMING

    @property
    def can_cancel(self) -> bool:
        """是否可以取消"""
        return self._current_state in {State.LISTENING, State.CONFIRMING}

    @property
    def elapsed_time(self) -> float:
        """获取当前状态已持续时间（秒）"""
        if self._state_entry_time is None:
            return 0.0
        return time.time() - self._state_entry_time

    @property
    def is_timed_out(self) -> bool:
        """检查是否超时"""
        if self._current_state != State.CONFIRMING:
            return False
        return self.elapsed_time >= self._timeout_seconds

    def add_listener(self, listener: Callable[[State, State], None]) -> None:
        """添加状态转换监听器

        Args:
            listener: 回调函数，参数为 (旧状态, 新状态)
        """
        self._listeners.append(listener)

    def remove_listener(self, listener: Callable[[State, State], None]) -> None:
        """移除状态转换监听器"""
        if listener in self._listeners:
            self._listeners.remove(listener)

    def _notify_listeners(self, old_state: State, new_state: State) -> None:
        """通知所有监听器"""
        for listener in self._listeners:
            try:
                listener(old_state, new_state)
            except Exception:
                pass  # 忽略监听器异常

    def _transition_to(self, new_state: State) -> None:
        """执行状态转换

        Args:
            new_state: 目标状态

        Raises:
            InvalidTransitionError: 无效转换
        """
        old_state = self._current_state

        if new_state not in self.VALID_TRANSITIONS.get(old_state, set()):
            raise InvalidTransitionError(
                f"无效转换：{old_state.value} → {new_state.value}"
            )

        self._previous_state = old_state
        self._current_state = new_state
        self._state_entry_time = time.time()

        # 记录转换历史
        self._history.append(Transition(old_state, new_state))

        # 通知监听器
        self._notify_listeners(old_state, new_state)

    def start_listening(self) -> None:
        """开始录音（Idle → Listening）

        Raises:
            InvalidTransitionError: 当前状态不能开始录音
        """
        self._transition_to(State.LISTENING)

    def stop_listening(self) -> None:
        """停止录音（Listening → Confirming）

        录音结束，进入确认阶段

        Raises:
            InvalidTransitionError: 当前不在录音状态
        """
        self._transition_to(State.CONFIRMING)

    def confirm(self) -> None:
        """确认（Confirming → Confirmed）

        用户确认交班记录

        Raises:
            InvalidTransitionError: 当前不在确认状态
        """
        self._transition_to(State.CONFIRMED)

    def cancel(self) -> None:
        """取消（Confirming/Listening → Cancelled）

        用户取消当前流程

        Raises:
            InvalidTransitionError: 当前状态不能取消
        """
        self._transition_to(State.CANCELLED)

    def undo(self) -> None:
        """撤销（Confirming → Listening）

        撤销确认，回到重新录音状态

        Raises:
            InvalidTransitionError: 当前不能撤销
        """
        if not self.can_undo:
            raise InvalidTransitionError(
                f"无法撤销：当前状态 {self._current_state.value}，"
                f"上一状态 {self._previous_state.value if self._previous_state else '无'}"
            )
        self._transition_to(State.LISTENING)

    def reset(self) -> None:
        """重置（Confirmed/Cancelled → Idle）

        重置状态机，开始新流程
        """
        self._transition_to(State.IDLE)

    def check_timeout(self) -> bool:
        """检查并处理超时

        若处于确认状态且超时，自动取消

        Returns:
            True 表示发生了超时取消，False 表示未超时
        """
        if self.is_timed_out:
            self._transition_to(State.CANCELLED)
            return True
        return False

    def get_history(self) -> list[Transition]:
        """获取转换历史"""
        return list(self._history)

    def get_last_transition(self) -> Optional[Transition]:
        """获取最后一次转换"""
        return self._history[-1] if self._history else None

    def __repr__(self) -> str:
        return (
            f"StateMachine(current={self._current_state.value}, "
            f"previous={self._previous_state.value if self._previous_state else 'None'}, "
            f"elapsed={self.elapsed_time:.1f}s)"
        )


def create_state_machine(timeout_seconds: int = 30) -> StateMachine:
    """工厂函数：创建状态机实例"""
    return StateMachine(timeout_seconds=timeout_seconds)
