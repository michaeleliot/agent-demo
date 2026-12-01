"""Per-request hooks around Wikipedia searches."""

from typing import Literal

from pydantic import BaseModel


class SearchEvent(BaseModel):
    query: str
    status: Literal["completed", "failed", "duplicate"]


class SearchHooks:
    def __init__(self) -> None:
        self.attempted: set[str] = set()
        self.events: list[SearchEvent] = []

    def before_search(self, query: str) -> bool:
        # Guardrail: block repeat queries in this run.
        key = " ".join(query.split()).casefold()
        if key in self.attempted:
            self.events.append(SearchEvent(query=query, status="duplicate"))
            return False
        self.attempted.add(key)
        return True

    def after_search(self, query: str, *, is_error: bool) -> None:
        self.events.append(SearchEvent(query=query, status="failed" if is_error else "completed"))
