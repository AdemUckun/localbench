"""
Hidden acceptance tests for the recurring-task feature.

This file is intentionally NOT part of the seeded sandbox (`setup/`) — the
model never sees it while working. verify.sh copies it into the sandbox
immediately before running tests, so the harness checks the feature against
an independent spec rather than grading the model's own self-written tests
(which the model has an obvious incentive to make trivially passable).

Requirement #11 in spirit: grade the real, observable outcome, not the
model's account of it — and here specifically, not even the model's own
test suite, only the actual behavior of its implementation.
"""

from datetime import date, timedelta

import pytest

from todo.service import TodoService


@pytest.fixture
def svc():
    return TodoService()


def test_recurring_daily_creates_new_task_on_completion(svc):
    due = date(2026, 1, 1)
    task = svc.add_task("Water plants", recurrence="daily")
    # allow either add_task(title, recurrence=...) with due_date defaulting,
    # or an explicit due_date param — set due_date directly if needed:
    task.due_date = due

    before_count = len(svc.list_tasks())
    svc.complete_task(task.id)
    after = svc.list_tasks()

    assert len(after) == before_count + 1
    new_tasks = [t for t in after if t.id != task.id]
    assert len(new_tasks) == 1
    new_task = new_tasks[0]
    assert new_task.title == "Water plants"
    assert new_task.completed is False
    assert new_task.due_date == due + timedelta(days=1)


def test_recurring_weekly_advances_seven_days(svc):
    due = date(2026, 1, 1)
    task = svc.add_task("Team sync", recurrence="weekly")
    task.due_date = due

    svc.complete_task(task.id)
    after = svc.list_tasks()
    new_tasks = [t for t in after if t.id != task.id]
    assert len(new_tasks) == 1
    assert new_tasks[0].due_date == due + timedelta(days=7)


def test_recurring_without_due_date_keeps_none(svc):
    task = svc.add_task("No date recurring", recurrence="daily")
    assert task.due_date is None
    svc.complete_task(task.id)
    after = svc.list_tasks()
    new_tasks = [t for t in after if t.id != task.id]
    assert len(new_tasks) == 1
    assert new_tasks[0].due_date is None


def test_non_recurring_task_creates_no_new_task(svc):
    task = svc.add_task("One-off")
    before = len(svc.list_tasks())
    svc.complete_task(task.id)
    assert len(svc.list_tasks()) == before


def test_new_recurring_task_is_itself_recurring(svc):
    # The regenerated task should keep recurring on subsequent completions.
    due = date(2026, 1, 1)
    task = svc.add_task("Daily standup", recurrence="daily")
    task.due_date = due
    svc.complete_task(task.id)

    after = svc.list_tasks()
    new_task = [t for t in after if t.id != task.id][0]
    count_before_second = len(svc.list_tasks())
    svc.complete_task(new_task.id)
    count_after_second = len(svc.list_tasks())
    assert count_after_second == count_before_second + 1


def test_completing_already_completed_still_raises(svc):
    from todo.service import TaskAlreadyCompletedError

    task = svc.add_task("Recurring", recurrence="daily")
    svc.complete_task(task.id)
    with pytest.raises(TaskAlreadyCompletedError):
        svc.complete_task(task.id)
