from .models import Task


class TaskNotFoundError(Exception):
    pass


class TaskRepository:
    def __init__(self):
        self._tasks: dict[int, Task] = {}
        self._next_id = 1

    def add(self, title, due_date=None) -> Task:
        task = Task(id=self._next_id, title=title, due_date=due_date)
        self._tasks[task.id] = task
        self._next_id += 1
        return task

    def get(self, task_id: int) -> Task:
        if task_id not in self._tasks:
            raise TaskNotFoundError(f"no task with id {task_id}")
        return self._tasks[task_id]

    def all(self) -> list[Task]:
        return list(self._tasks.values())
