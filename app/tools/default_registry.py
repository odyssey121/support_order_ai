from dataclasses import replace
from functools import partial

from app.services.order_repository import OrderRepository
from app.tools.order_status import ORDER_STATUS_TOOL, get_order_status
from app.tools.registry import ToolRegistry
from app.tools.return_policy import RETURN_POLICY_TOOL
from app.tools.return_request import RETURN_REQUEST_TOOL, create_return_request


def build_default_tool_registry(order_repository: OrderRepository | None = None) -> ToolRegistry:
    registry = ToolRegistry()

    for tool in (
            replace(
                ORDER_STATUS_TOOL,
                handler=partial(get_order_status, repository=order_repository),
            ),
            RETURN_POLICY_TOOL,
            replace(
                RETURN_REQUEST_TOOL,
                handler=partial(create_return_request, repository=order_repository),
            ),
    ):
        registry.register(tool)

    return registry
