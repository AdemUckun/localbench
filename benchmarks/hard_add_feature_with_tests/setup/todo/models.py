from dataclasses import dataclass
from datetime import date
from typing import Optional


@dataclass
class Task:
    id: int
    title: str
    completed: bool = False
    due_date: Optional[date] = None
