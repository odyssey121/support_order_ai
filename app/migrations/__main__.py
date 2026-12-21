from pathlib import Path

from app.config import Settings
from app.database import Database


def main() -> None:
    directory = Path(__file__).resolve().parent
    with Database(Settings()).connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT GET_LOCK('support-ai:migrations', 30)")
            if cursor.fetchone()[0] != 1:
                raise RuntimeError("Не удалось получить блокировку миграций.")

            try:
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS schema_migrations (
                        version VARCHAR(255) PRIMARY KEY,
                        applied_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                """)
                cursor.execute("SELECT version FROM schema_migrations")
                applied = {row[0] for row in cursor.fetchall()}

                for migration in sorted(directory.glob("*.sql")):
                    if migration.stem in applied:
                        continue

                    cursor.execute(migration.read_text(encoding="utf-8"))
                    cursor.execute(
                        "INSERT INTO schema_migrations (version) VALUES (%s)",
                        (migration.stem,),
                    )
                    connection.commit()
                    print(f"Применена миграция {migration.name}")
            finally:
                cursor.execute("SELECT RELEASE_LOCK('support-ai:migrations')")
                cursor.fetchone()


if __name__ == "__main__":
    main()
