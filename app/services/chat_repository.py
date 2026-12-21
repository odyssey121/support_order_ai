from collections.abc import Iterator
from contextlib import contextmanager

from app.database import Database
from app.services.chat_session import (
    ChatSession,
    ChatSessionNotFoundError,
    ChatSessionReferenceError,
)


class ChatRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def create(self, session_uuid: str, customer_id: int, order_id: int | None) -> None:
        with self._database.connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT id FROM customers WHERE id = %s FOR SHARE",
                    (customer_id,),
                )
                if cursor.fetchone() is None:
                    raise ChatSessionReferenceError("Клиент не найден.")

                if order_id is not None:
                    cursor.execute(
                        "SELECT id FROM orders WHERE id = %s AND customer_id = %s FOR SHARE",
                        (order_id, customer_id),
                    )
                    if cursor.fetchone() is None:
                        raise ChatSessionReferenceError("Заказ клиента не найден.")

                cursor.execute(
                    "INSERT INTO chat_sessions (session_uuid, customer_id, order_id) VALUES (%s, %s, %s)",
                    (session_uuid, customer_id, order_id),
                )

    @contextmanager
    def session(self, session_uuid: str) -> Iterator[ChatSession]:
        with self._database.connection() as connection:
            with connection.cursor(dictionary=True) as cursor:
                cursor.execute(
                    """
                    SELECT id, customer_id, conversation_summary,
                           summary_through_message_id, pending_confirmation_id
                    FROM chat_sessions WHERE session_uuid = %s FOR UPDATE
                    """,
                    (session_uuid,),
                )
                row = cursor.fetchone()
                if row is None:
                    raise ChatSessionNotFoundError("Чат-сессия не найдена.")

                cursor.execute(
                    """
                    SELECT id, sender_type, content FROM chat_messages
                    WHERE session_id = %s AND sender_type IN ('user', 'assistant', 'customer', 'ai', 'operator')
                    ORDER BY id
                    """,
                    (row["id"],),
                )
                messages = cursor.fetchall()
                message_ids = [message["id"] for message in messages]
                summary_through = row["summary_through_message_id"]
                session = ChatSession(
                    history=[
                        {
                            "role": "user" if message["sender_type"] in ("user", "customer") else "assistant",
                            "content": message["content"],
                        }
                        for message in messages
                    ],
                    context_start=sum(message_id <= summary_through for message_id in message_ids)
                    if summary_through is not None else 0,
                    summary=row["conversation_summary"],
                    pending_confirmation_id=row["pending_confirmation_id"],
                )
                yield session

                if session.deleted:
                    cursor.execute("DELETE FROM chat_sessions WHERE id = %s", (row["id"],))
                    return

                if session.cleared:
                    cursor.execute("DELETE FROM chat_messages WHERE session_id = %s", (row["id"],))
                    message_ids.clear()

                new_messages = session.history[len(message_ids):]
                for message in new_messages:
                    cursor.execute(
                        """
                        INSERT INTO chat_messages (session_id, sender_type, sender_id, content)
                        VALUES (%s, %s, %s, %s)
                        """,
                        (
                            row["id"],
                            message["role"],
                            row["customer_id"] if message["role"] == "user" else None,
                            message["content"],
                        ),
                    )
                    message_ids.append(cursor.lastrowid)

                if new_messages or session.cleared:
                    cursor.execute(
                        "UPDATE chat_sessions SET last_message_at = CURRENT_TIMESTAMP WHERE id = %s",
                        (row["id"],),
                    )

                summary_through = message_ids[session.context_start - 1] if session.context_start else None
                if (
                    session.summary != row["conversation_summary"]
                    or summary_through != row["summary_through_message_id"]
                    or session.pending_confirmation_id != row["pending_confirmation_id"]
                ):
                    cursor.execute(
                        """
                        UPDATE chat_sessions
                        SET conversation_summary = %s, summary_through_message_id = %s,
                            pending_confirmation_id = %s
                        WHERE id = %s
                        """,
                        (session.summary, summary_through, session.pending_confirmation_id, row["id"]),
                    )
