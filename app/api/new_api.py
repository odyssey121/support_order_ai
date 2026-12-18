from typing import Annotated

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel

from app.api.dependencies import get_container
from app.api.errors import ApiError
from app.api.schemas.chat import ChatReplyRequest
from app.api.schemas.common import TokenUsageResponse, build_token_usage_response
from app.api.schemas.errors import ErrorResponse
from app.application import ApplicationContainer
from app.llm.errors import LLMClientError


router = APIRouter(tags=["new_api"])


class ChatSendResponse(BaseModel):
    text: str | None
    model: str
    finish_reason: str | None
    refusal: str | None
    usage: TokenUsageResponse


@router.post(
    "/chat/send",
    responses={
        502: {"model": ErrorResponse, "description": "Ответ LLM не получен."},
    },
)
def send_chat_message(
        payload: ChatReplyRequest,
        container: Annotated[ApplicationContainer, Depends(get_container)],
) -> ChatSendResponse:
    """Отправляет сообщение напрямую в LLM."""
    try:
        result = container.llm_client.generate([
            {"role": "user", "content": payload.message},
        ])
    except LLMClientError as error:
        raise ApiError(
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="llm_request_failed",
            message="Не удалось получить ответ LLM.",
        ) from error

    return ChatSendResponse(
        text=result.text,
        model=result.model,
        finish_reason=result.finish_reason,
        refusal=result.refusal,
        usage=build_token_usage_response(
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            total_tokens=result.total_tokens,
            cost_estimator=container.cost_estimator,
        ),
    )
