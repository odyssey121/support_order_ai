from dataclasses import dataclass

from app.database import Database


@dataclass(frozen=True)
class OrderRecord:
    status: str
    description: str | None


class OrderRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def find_by_number(self, order_number: str) -> OrderRecord | None:
        with self._database.connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT status, description FROM orders WHERE order_number = %s",
                    (order_number,),
                )
                row = cursor.fetchone()
        if row is None:
            return None
        return OrderRecord(status=row[0], description=row[1])
