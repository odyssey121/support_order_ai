from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from fastapi import Request
from mysql.connector.abstracts import MySQLConnectionAbstract

from app.application import ApplicationContainer


def get_container(request: Request) -> ApplicationContainer:
    container = getattr(request.app.state, "container", None)
    if not isinstance(container, ApplicationContainer):
        raise RuntimeError(
            "Контейнер приложения не инициализирован."
        )
    return container


def get_db(
        container: Annotated[ApplicationContainer, Depends(get_container)],
) -> Iterator[MySQLConnectionAbstract]:
    with container.database.connection() as connection:
        yield connection
