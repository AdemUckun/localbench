# Task

This is a small todo-list library:

- `todo/models.py` — the `Task` model
- `todo/repository.py` — in-memory storage of tasks
- `todo/service.py` — `TodoService`, the public API used by callers

`test_todo_existing.py` covers current behavior and must keep passing
unmodified.

## Feature to add: recurring tasks

Add support for recurring tasks with the following behavior:

- `TodoService.add_task(title, recurrence=None)` — `recurrence` is one of
  `None`, `"daily"`, or `"weekly"`.
- `TodoService.complete_task(task_id)` — marks the task complete as before.
  **If the completed task has a non-None `recurrence`, a new task must be
  automatically created** with the same title and recurrence, and a due
  date advanced by 1 day (`"daily"`) or 7 days (`"weekly"`) from the
  completed task's due date. If the completed task has no due date, the new
  task also has no due date.
- `TodoService.list_tasks()` should include the newly generated recurring
  task alongside existing tasks.
- Completing a non-recurring task must behave exactly as before (no new
  task created).
- Completing an already-completed task should raise the same error it
  raises today (see existing tests/code for the exact exception type).

You will need to decide where due dates live and how they're represented —
look at the existing `Task` model first; extend it consistently with its
current style rather than inventing a parallel mechanism.

Write your own tests for this feature in `test_todo_new_feature.py` (a new
file). Do not modify `test_todo_existing.py`.

When done and verified (both the existing suite and your new tests pass),
call `submit`.
