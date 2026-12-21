import pytest

from todo.repository import TaskNotFoundError
from todo.service import TaskAlreadyCompletedError, TodoService


@pytest.fixture
def svc():
    return TodoService()


def test_add_task(svc):
    task = svc.add_task("Buy milk")
    assert task.title == "Buy milk"
    assert task.completed is False


def test_complete_task(svc):
    task = svc.add_task("Buy milk")
    completed = svc.complete_task(task.id)
    assert completed.completed is True


def test_complete_already_completed_raises(svc):
    task = svc.add_task("Buy milk")
    svc.complete_task(task.id)
    with pytest.raises(TaskAlreadyCompletedError):
        svc.complete_task(task.id)


def test_complete_unknown_task_raises(svc):
    with pytest.raises(TaskNotFoundError):
        svc.complete_task(999)


def test_list_tasks(svc):
    svc.add_task("A")
    svc.add_task("B")
    titles = {t.title for t in svc.list_tasks()}
    assert titles == {"A", "B"}


def test_complete_non_recurring_creates_no_new_task(svc):
    svc.add_task("One-off")
    before = len(svc.list_tasks())
    task = svc.list_tasks()[0]
    svc.complete_task(task.id)
    after = len(svc.list_tasks())
    assert after == before
