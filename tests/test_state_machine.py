# -*- coding: utf-8 -*-
"""状态机单元测试"""

import sys
import os

# 添加项目根目录到 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
import time
from src.state_machine import (
    StateMachine,
    State,
    InvalidTransitionError,
    create_state_machine,
)


class TestStateTransitions:
    """测试状态转换"""

    def test_idle_to_listening(self):
        """测试 Idle → Listening"""
        sm = StateMachine()
        assert sm.current_state == State.IDLE
        assert sm.is_idle

        sm.start_listening()
        assert sm.current_state == State.LISTENING
        assert sm.is_listening
        assert sm.previous_state == State.IDLE

    def test_listening_to_confirming(self):
        """测试 Listening → Confirming"""
        sm = StateMachine()
        sm.start_listening()
        assert sm.is_listening

        sm.stop_listening()
        assert sm.current_state == State.CONFIRMING
        assert sm.is_confirming
        assert sm.previous_state == State.LISTENING

    def test_confirming_to_confirmed(self):
        """测试 Confirming → Confirmed"""
        sm = StateMachine()
        sm.start_listening()
        sm.stop_listening()
        assert sm.is_confirming

        sm.confirm()
        assert sm.current_state == State.CONFIRMED
        assert sm.is_confirmed
        assert sm.previous_state == State.CONFIRMING

    def test_confirming_to_cancelled(self):
        """测试 Confirming → Cancelled"""
        sm = StateMachine()
        sm.start_listening()
        sm.stop_listening()
        assert sm.is_confirming

        sm.cancel()
        assert sm.current_state == State.CANCELLED
        assert sm.is_cancelled

    def test_listening_to_cancelled(self):
        """测试 Listening → Cancelled（录音中取消）"""
        sm = StateMachine()
        sm.start_listening()
        assert sm.is_listening

        sm.cancel()
        assert sm.current_state == State.CANCELLED
        assert sm.is_cancelled

    def test_confirmed_to_idle(self):
        """测试 Confirmed → Idle（重置）"""
        sm = StateMachine()
        sm.start_listening()
        sm.stop_listening()
        sm.confirm()
        assert sm.is_confirmed

        sm.reset()
        assert sm.current_state == State.IDLE
        assert sm.is_idle

    def test_cancelled_to_idle(self):
        """测试 Cancelled → Idle（重置）"""
        sm = StateMachine()
        sm.start_listening()
        sm.cancel()
        assert sm.is_cancelled

        sm.reset()
        assert sm.current_state == State.IDLE
        assert sm.is_idle


class TestUndoOperation:
    """测试撤销操作"""

    def test_undo_from_confirming(self):
        """测试撤销操作（Confirming → Listening）"""
        sm = StateMachine()
        sm.start_listening()
        sm.stop_listening()
        assert sm.is_confirming

        # 撤销回到 Listening
        sm.undo()
        assert sm.current_state == State.LISTENING
        assert sm.previous_state == State.CONFIRMING

    def test_cannot_undo_when_not_confirming(self):
        """测试非确认状态不能撤销"""
        sm = StateMachine()
        sm.start_listening()
        # 当前是 Listening，不在 Confirming，无法撤销
        assert not sm.can_undo

        with pytest.raises(InvalidTransitionError):
            sm.undo()

    def test_cannot_undo_twice(self):
        """测试撤销后不能再撤销"""
        sm = StateMachine()
        sm.start_listening()
        sm.stop_listening()
        # 撤销一次
        sm.undo()
        assert sm.current_state == State.LISTENING
        assert not sm.can_undo

        # 再次撤销应该失败（不是 Confirming 状态）
        with pytest.raises(InvalidTransitionError):
            sm.undo()

    def test_can_undo_property(self):
        """测试 can_undo 属性"""
        sm = StateMachine()
        assert not sm.can_undo

        sm.start_listening()
        assert not sm.can_undo

        sm.stop_listening()
        assert sm.can_undo

        sm.undo()
        assert not sm.can_undo


class TestTimeout:
    """测试超时逻辑"""

    def test_timeout_detection(self):
        """测试超时检测"""
        sm = StateMachine(timeout_seconds=1)
        sm.start_listening()
        sm.stop_listening()
        assert sm.is_confirming
        assert not sm.is_timed_out

        # 等待超时
        time.sleep(1.1)
        assert sm.is_timed_out

    def test_check_timeout_triggers_cancel(self):
        """测试 check_timeout 触发自动取消"""
        sm = StateMachine(timeout_seconds=1)
        sm.start_listening()
        sm.stop_listening()
        assert sm.is_confirming

        # 等待超时
        time.sleep(1.1)

        # check_timeout 应该返回 True 并取消
        result = sm.check_timeout()
        assert result is True
        assert sm.is_cancelled

    def test_no_timeout_when_not_confirming(self):
        """测试非确认状态不检查超时"""
        sm = StateMachine(timeout_seconds=1)
        assert not sm.is_timed_out

        sm.start_listening()
        assert not sm.is_timed_out

        time.sleep(1.1)
        # Listening 状态不会超时
        assert not sm.is_timed_out

    def test_check_timeout_returns_false_when_not_timed_out(self):
        """测试未超时时 check_timeout 返回 False"""
        sm = StateMachine(timeout_seconds=30)
        sm.start_listening()
        sm.stop_listening()

        result = sm.check_timeout()
        assert result is False
        assert sm.is_confirming


class TestInvalidTransitions:
    """测试无效转换"""

    def test_cannot_start_listening_from_confirmed(self):
        """测试从 Confirmed 不能开始录音（需先重置）"""
        sm = StateMachine()
        sm.start_listening()
        sm.stop_listening()
        sm.confirm()
        assert sm.is_confirmed

        # Confirmed 状态下不能直接 start_listening
        with pytest.raises(InvalidTransitionError):
            sm.start_listening()

    def test_confirming_can_go_to_listening_via_undo(self):
        """测试 Confirming 可以通过 undo 回到 Listening"""
        sm = StateMachine()
        sm.start_listening()
        sm.stop_listening()
        assert sm.is_confirming

        # Confirming → Listening 是有效的撤销转换
        sm.undo()
        assert sm.current_state == State.LISTENING

    def test_cannot_confirm_from_listening(self):
        """测试从 Listening 不能直接确认"""
        sm = StateMachine()
        sm.start_listening()

        with pytest.raises(InvalidTransitionError):
            sm.confirm()

    def test_cannot_confirm_from_idle(self):
        """测试从 Idle 不能直接确认"""
        sm = StateMachine()

        with pytest.raises(InvalidTransitionError):
            sm.confirm()

    def test_cannot_cancel_from_idle(self):
        """测试从 Idle 不能取消"""
        sm = StateMachine()

        with pytest.raises(InvalidTransitionError):
            sm.cancel()

    def test_cannot_cancel_from_confirmed(self):
        """测试从 Confirmed 不能取消"""
        sm = StateMachine()
        sm.start_listening()
        sm.stop_listening()
        sm.confirm()

        with pytest.raises(InvalidTransitionError):
            sm.cancel()


class TestHistory:
    """测试转换历史"""

    def test_history_records_transitions(self):
        """测试历史记录"""
        sm = StateMachine()
        sm.start_listening()
        sm.stop_listening()
        sm.confirm()

        history = sm.get_history()
        assert len(history) == 3

        assert history[0].from_state == State.IDLE
        assert history[0].to_state == State.LISTENING

        assert history[1].from_state == State.LISTENING
        assert history[1].to_state == State.CONFIRMING

        assert history[2].from_state == State.CONFIRMING
        assert history[2].to_state == State.CONFIRMED

    def test_get_last_transition(self):
        """测试获取最后一次转换"""
        sm = StateMachine()
        assert sm.get_last_transition() is None

        sm.start_listening()
        last = sm.get_last_transition()
        assert last.from_state == State.IDLE
        assert last.to_state == State.LISTENING


class TestListeners:
    """测试状态转换监听器"""

    def test_listener_called_on_transition(self):
        """测试监听器被调用"""
        sm = StateMachine()
        events = []

        def listener(old: State, new: State):
            events.append((old, new))

        sm.add_listener(listener)
        sm.start_listening()

        assert len(events) == 1
        assert events[0] == (State.IDLE, State.LISTENING)

    def test_listener_removed(self):
        """测试移除监听器"""
        sm = StateMachine()
        events = []

        def listener(old: State, new: State):
            events.append((old, new))

        sm.add_listener(listener)
        sm.remove_listener(listener)
        sm.start_listening()

        assert len(events) == 0


class TestFactory:
    """测试工厂函数"""

    def test_create_state_machine(self):
        """测试工厂函数"""
        sm = create_state_machine(timeout_seconds=60)
        assert isinstance(sm, StateMachine)
        assert sm._timeout_seconds == 60


class TestElapsedTime:
    """测试状态持续时间"""

    def test_elapsed_time_increases(self):
        """测试持续时间增加"""
        sm = StateMachine()
        sm.start_listening()
        time.sleep(0.1)

        elapsed = sm.elapsed_time
        assert elapsed >= 0.1

    def test_elapsed_time_resets_on_transition(self):
        """测试状态转换后时间重置"""
        sm = StateMachine()
        sm.start_listening()
        time.sleep(0.1)
        elapsed1 = sm.elapsed_time

        sm.stop_listening()
        elapsed2 = sm.elapsed_time
        assert elapsed2 < elapsed1


class TestCanConfirmCanCancel:
    """测试 can_confirm 和 can_cancel 属性"""

    def test_can_confirm_only_in_confirming(self):
        """测试只有确认状态才能确认"""
        sm = StateMachine()
        assert not sm.can_confirm

        sm.start_listening()
        assert not sm.can_confirm

        sm.stop_listening()
        assert sm.can_confirm

        sm.confirm()
        assert not sm.can_confirm

    def test_can_cancel_in_listening_and_confirming(self):
        """测试在录音和确认状态可以取消"""
        sm = StateMachine()
        assert not sm.can_cancel

        sm.start_listening()
        assert sm.can_cancel

        sm.stop_listening()
        assert sm.can_cancel

        sm.confirm()
        assert not sm.can_cancel
