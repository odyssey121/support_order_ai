from dataclasses import dataclass, field
from threading import Lock

from app.llm.client import Message


class ChatServiceError(RuntimeError):
    pass


class ChatSessionNotFoundError(ChatServiceError):
    pass


class ChatSessionConflictError(ChatServiceError):
    pass


class ChatSessionReferenceError(ChatServiceError):
    pass


@dataclass
class ChatSession:
    history: list[Message] = field(default_factory=list)
    context_start: int = 0
    summary: str | None = None
    lock: Lock = field(default_factory=Lock)
    pending_confirmation_id: str | None = None
    cleared: bool = False
    deleted: bool = False

    @property
    def messages(self) -> list[Message]:
        return self.history[self.context_start:]

    def clear(self) -> None:
        self.history.clear()
        self.context_start = 0
        self.summary = None
        self.pending_confirmation_id = None
        self.cleared = True
