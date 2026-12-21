from .repository import TaskRepository


class TaskAlreadyCompletedError(Exception):
    pass


class TodoService:
    def __init__(self):
        self._repo = TaskRepository()

    def add_task(self, title, due_date=None):
        return self._repo.add(title, due_date=due_date)

    def complete_task(self, task_id):
        task = self._repo.get(task_id)
        if task.completed:
            raise TaskAlreadyCompletedError(f"task {task_id} is already completed")
        task.completed = True
        return task

    def list_tasks(self):
        return self._repo.all()
