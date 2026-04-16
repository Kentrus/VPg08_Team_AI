"""
Модуль прослушивания — буфер сообщений между /start_listening и /stop_listening.

Хранит сообщения для конкретного чата в памяти.
При /stop_listening отдаёт накопленный буфер для суммаризации.
"""

import logging
from datetime import datetime, timezone
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class ChatMessage:
    """Одно сообщение в буфере."""
    author: str
    user_id: str
    text: str
    timestamp: str


@dataclass
class ListeningSession:
    """Сессия прослушивания для одного чата."""
    chat_id: int
    started_by: str
    started_at: str
    messages: list[ChatMessage] = field(default_factory=list)


class ListenerManager:
    """Управляет сессиями прослушивания по чатам."""

    def __init__(self):
        # chat_id → ListeningSession
        self._sessions: dict[int, ListeningSession] = {}

    def is_listening(self, chat_id: int) -> bool:
        return chat_id in self._sessions

    def start(self, chat_id: int, started_by: str) -> None:
        """Начинаем новую сессию прослушивания."""
        self._sessions[chat_id] = ListeningSession(
            chat_id=chat_id,
            started_by=started_by,
            started_at=datetime.now(timezone.utc).isoformat(),
        )
        logger.info("[LISTENER] Сессия начата в чате %s пользователем %s", chat_id, started_by)

    def add_message(self, chat_id: int, author: str, user_id: str, text: str) -> None:
        """Добавляем сообщение в буфер (если сессия активна)."""
        session = self._sessions.get(chat_id)
        if not session:
            return
        msg = ChatMessage(
            author=author,
            user_id=user_id,
            text=text,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )
        session.messages.append(msg)
        logger.debug("[LISTENER] Буфер чата %s: +1 сообщение от %s (всего %d)",
                     chat_id, author, len(session.messages))

    def stop(self, chat_id: int) -> list[ChatMessage] | None:
        """Завершаем сессию и возвращаем накопленные сообщения."""
        session = self._sessions.pop(chat_id, None)
        if not session:
            return None
        logger.info("[LISTENER] Сессия в чате %s завершена: %d сообщений",
                    chat_id, len(session.messages))
        return session.messages

    def format_for_summary(self, messages: list[ChatMessage]) -> str:
        """Форматируем буфер в текст для передачи в LLM."""
        lines = []
        for msg in messages:
            lines.append(f"[{msg.author}]: {msg.text}")
        return "\n".join(lines)
