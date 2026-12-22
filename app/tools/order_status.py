from app.tools.registry import RegisteredTool, ToolAccess
from app.config import Settings
from app.database import Database
from app.services.order_repository import OrderRepository

from pydantic import BaseModel, ConfigDict, Field


GET_ORDER_STATUS_TOOL_NAME = "get_order_status"


class GetOrderStatusArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    order_id: str = Field(
        pattern=r"^(?:[A-Za-z]+-\d+(?:-\d+)*|\d+)$",
        description="Полный номер заказа, например ORD-2026-0001.",
    )


class OrderStatusResult(BaseModel):
    order_id: str
    found: bool
    status: str | None
    message: str


def get_order_status(
    arguments: GetOrderStatusArguments,
    *,
    repository: OrderRepository | None = None,
) -> OrderStatusResult:
    if repository is None:
        repository = OrderRepository(Database(Settings()))
    order = repository.find_by_number(arguments.order_id)

    if order is None:
        return OrderStatusResult(
            order_id=arguments.order_id,
            found=False,
            status=None,
            message="Заказ с таким номером не найден.",
        )

    return OrderStatusResult(
        order_id=arguments.order_id,
        found=True,
        status=order.status,
        message="Статус заказа успешно получен.",
    )


ORDER_STATUS_TOOL = RegisteredTool[GetOrderStatusArguments, OrderStatusResult](
    name=GET_ORDER_STATUS_TOOL_NAME,
    description=(
        "Возвращает актуальный статус заказа "
        "по его полному номеру, например ORD-2026-0001. "
        "Используй инструмент только для вопроса "
        "о статусе или местонахождении заказа."
    ),
    arguments_model=GetOrderStatusArguments,
    handler=get_order_status,
    access=ToolAccess.READ_ONLY,
    timeout_seconds=2.0,
)
