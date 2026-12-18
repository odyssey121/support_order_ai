import logging  # [LOG] Импорт модуля логирования
from dataclasses import dataclass
from collections.abc import Callable, Generator
from contextlib import closing
from time import monotonic
from openai import OpenAI
from typing import Any, Literal
from openai.types.responses import Response
from openai.types.chat import ChatCompletion
import openai
from app.llm.errors import (
    LLMAccessError,
    LLMBalanceError,
    LLMClientError,
    LLMConnectionError,
    LLMProviderError,
    LLMRateLimitError,
    LLMRequestError,
    LLMTimeoutError,
)
from app.llm.limits import LLMConcurrencyLimiter
from app.config import Settings
from app.observability.llm import LLMObserver

logger = logging.getLogger(__name__)  # [LOG] Инициализация логгера модуля

Message = dict[str, Any]
JsonSchema = dict[str, Any]
ToolDefinition = dict[str, Any]
VisionContentPart = dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class LLMResult:
    text: str | None
    refusal: str | None
    tool_calls: tuple[ToolCall, ...]
    model: str
    finish_reason: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    response_id: str


@dataclass(frozen=True)
class LLMTextDelta:
    text: str


@dataclass(frozen=True)
class LLMStreamCompleted:
    model: str
    finish_reason: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    response_id: str
    refusal: str | None = None
    tool_calls: tuple[ToolCall, ...] = ()


LLMStreamEvent = LLMTextDelta | LLMStreamCompleted


class LLMClient:
    def __init__(self, settings: Settings, observer: LLMObserver | None = None) -> None:
        self._settings = settings
        self._observer = observer
        self._limiter = LLMConcurrencyLimiter(
            max_concurrent_requests=(
                settings.llm_max_concurrent_requests
            ),
            queue_timeout_seconds=settings.llm_queue_timeout_seconds,
        )
        self._client = OpenAI(
            base_url=str(settings.base_url),
            api_key=settings.llm_api_key.get_secret_value(),
            timeout=settings.request_timeout_seconds,
            max_retries=settings.max_retries,
        )

    def close(self) -> None:
        self._client.close()

    def generate(self, messages: list[Message]) -> LLMResult:
        return self._run_observed(
            "generate",
            lambda: self._generate_once(messages),
        )

    def generate_structured(
            self,
            messages: list[Message],
            schema_name: str,
            schema: JsonSchema,
    ) -> LLMResult:
        return self._run_observed(
            "generate_structured",
            lambda: self._generate_structured_once(
                messages=messages,
                schema_name=schema_name,
                schema=schema,
            ),
        )

    def generate_with_tools(
            self,
            messages: list[Message],
            tools: list[ToolDefinition],
            tool_choice: Literal["auto", "none"] = "auto",
    ) -> LLMResult:
        return self._run_observed(
            "generate_with_tools",
            lambda: self._generate_with_tools_once(
                messages=messages,
                tools=tools,
                tool_choice=tool_choice,
            ),
        )

    def stream(
            self,
            messages: list[Message],
            tools: list[ToolDefinition] | None = None,
            tool_choice: Literal["auto", "none"] = "auto",
    ) -> Generator[LLMStreamEvent, None, None]:
        started_at = monotonic()
        completed: LLMStreamCompleted | None = None

        try:
            with self._limiter.slot():
                with closing(self._stream_once(
                        messages=messages,
                        tools=tools,
                        tool_choice=tool_choice,
                )) as events:
                    for event in events:
                        if isinstance(event, LLMStreamCompleted):
                            completed = event
                        yield event
        except openai.APIError as error:
            converted_error = self._convert_error(error)
            self._record_failure(
                "stream",
                type(converted_error).__name__,
                started_at,
            )
            raise converted_error from error
        except GeneratorExit:
            if completed is None:
                self._record_failure(
                    "stream",
                    "stream_closed",
                    started_at,
                )
            else:
                self._record_success(
                    "stream",
                    completed,
                    started_at,
                )
            raise
        except Exception as error:
            self._record_failure(
                "stream",
                type(error).__name__,
                started_at,
            )
            raise
        else:
            if completed is None:
                self._record_failure(
                    "stream",
                    "incomplete_stream",
                    started_at,
                )
            else:
                self._record_success(
                    "stream",
                    completed,
                    started_at,
                )

    def _run_observed(
            self,
            operation: str,
            call: Callable[[], LLMResult],
    ) -> LLMResult:
        started_at = monotonic()

        try:
            with self._limiter.slot():
                result = call()
        except openai.APIError as error:
            converted_error = self._convert_error(error)
            self._record_failure(
                operation,
                type(converted_error).__name__,
                started_at,
            )
            raise converted_error from error
        except Exception as error:
            self._record_failure(
                operation,
                type(error).__name__,
                started_at,
            )
            raise

        self._record_success(operation, result, started_at)
        return result

    def _record_success(
            self,
            operation: str,
            result: LLMResult | LLMStreamCompleted,
            started_at: float,
    ) -> None:
        if self._observer is None:
            return

        self._observer.record_success(
            operation=operation,
            model=result.model,
            finish_reason=result.finish_reason,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            total_tokens=result.total_tokens,
            response_id=result.response_id,
            duration_seconds=monotonic() - started_at,
        )

    def _record_failure(
            self,
            operation: str,
            error_type: str,
            started_at: float,
    ) -> None:
        if self._observer is None:
            return

        self._observer.record_failure(
            operation=operation,
            error_type=error_type,
            duration_seconds=monotonic() - started_at,
        )

    def _generate_vision_structured_once(
            self,
            instructions: str,
            content: list[VisionContentPart],
            schema_name: str,
            schema: JsonSchema,
    ) -> LLMResult:
        response = self._client.responses.create(
            model=self._settings.model,
            instructions=instructions,
            input=[
                {
                    "role": "user",
                    "content": content,
                }
            ],
            temperature=self._settings.temperature,
            max_output_tokens=self._settings.max_output_tokens,
            text={
                "format": {
                    "type": "json_schema",
                    "name": schema_name,
                    "strict": True,
                    "schema": schema,
                }
            },
            store=False,
        )
        return self._responses_to_result(response)

    def _generate_once(self, messages: list[Message]) -> LLMResult:
        response = self._client.chat.completions.create(
            model=self._settings.model,
            messages=messages,
            temperature=self._settings.temperature,
            max_completion_tokens=self._settings.max_output_tokens,
        )
        return self._to_result(response)

    def _generate_structured_once(
            self,
            messages: list[Message],
            schema_name: str,
            schema: JsonSchema,
    ) -> LLMResult:
        # [LOG] Логируем модель, URL и отправляемые сообщения перед запросом
        logger.info(
            "LLM structured request: model=%s base_url=%s schema=%s messages=%s",
            self._settings.model,
            self._settings.base_url,
            schema_name,
            messages,
        )
        response = self._client.chat.completions.create(
            model=self._settings.model,
            messages=messages,
            temperature=self._settings.temperature,
            max_completion_tokens=self._settings.max_output_tokens,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": True,
                    "schema": schema,
                },
            },
        )
        return self._to_result(response)

    def _generate_with_tools_once(
            self,
            messages: list[Message],
            tools: list[ToolDefinition],
            tool_choice: Literal["auto", "none"],
    ) -> LLMResult:
        response = self._client.chat.completions.create(
            model=self._settings.model,
            messages=messages,
            temperature=self._settings.temperature,
            max_completion_tokens=(
                self._settings.max_output_tokens
            ),
            tools=tools,
            tool_choice=tool_choice,
            parallel_tool_calls=False,
        )
        return self._to_result(response)

    def _stream_once(
            self,
            messages: list[Message],
            tools: list[ToolDefinition] | None,
            tool_choice: Literal["auto", "none"],
    ) -> Generator[LLMStreamEvent, None, None]:
        tool_options = {}
        if tools:
            tool_options = {
                "tools": tools,
                "tool_choice": tool_choice,
                "parallel_tool_calls": False,
            }

        model = self._settings.model
        response_id = ""
        finish_reason = None
        usage = None
        refusal_parts: list[str] = []
        tool_calls: dict[int, ToolCall] = {}

        with self._client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=self._settings.temperature,
            max_completion_tokens=self._settings.max_output_tokens,
            timeout=self._settings.stream_timeout_seconds,
            stream=True,
            stream_options={"include_usage": True},
            **tool_options,
        ) as stream:
            for chunk in stream:
                model = chunk.model or model
                response_id = chunk.id or response_id
                if chunk.usage is not None:
                    usage = chunk.usage
                for choice in chunk.choices:
                    if choice.index != 0:
                        continue
                    if choice.finish_reason is not None:
                        finish_reason = choice.finish_reason
                    delta = choice.delta
                    if delta.content:
                        yield LLMTextDelta(text=delta.content)
                    if delta.refusal:
                        refusal_parts.append(delta.refusal)
                    for fragment in delta.tool_calls or ():
                        previous = tool_calls.get(fragment.index, ToolCall("", "", ""))
                        function = fragment.function
                        tool_calls[fragment.index] = ToolCall(
                            id=fragment.id or previous.id,
                            name=previous.name + ((function.name or "") if function else ""),
                            arguments=previous.arguments + ((function.arguments or "") if function else ""),
                        )

        if finish_reason is None:
            raise LLMProviderError("Поток модели завершился без причины завершения.")

        if finish_reason == "stop" and tool_calls:
            logger.info("Normalizing finish_reason from stop to tool_calls")
            finish_reason = "tool_calls"

        yield LLMStreamCompleted(
            model=model,
            finish_reason=finish_reason,
            prompt_tokens=usage.prompt_tokens if usage else None,
            completion_tokens=usage.completion_tokens if usage else None,
            total_tokens=usage.total_tokens if usage else None,
            response_id=response_id,
            refusal="".join(refusal_parts) or None,
            tool_calls=tuple(tool_calls[index] for index in sorted(tool_calls)),
        )

    @staticmethod
    def _to_result(response: ChatCompletion) -> LLMResult:
        if not response.choices:
            # [LOG] Логируем пустой массив choices от провайдера
            logger.error("LLM returned empty choices: response=%s", response)
            raise LLMProviderError("Провайдер вернул ответ без вариантов продолжения.")

        choice = response.choices[0]
        message = choice.message
        usage = response.usage
        tool_calls = tuple(
            ToolCall(id=call.id, name=call.function.name, arguments=call.function.arguments)
            for call in message.tool_calls or ()
            if call.type == "function"
        )
        finish_reason = choice.finish_reason
        if finish_reason == "stop" and tool_calls:
            logger.info("Normalizing finish_reason from stop to tool_calls")
            finish_reason = "tool_calls"

        return LLMResult(
            text=message.content,
            refusal=message.refusal,
            tool_calls=tool_calls,
            model=response.model,
            finish_reason=finish_reason,
            prompt_tokens=usage.prompt_tokens if usage else None,
            completion_tokens=usage.completion_tokens if usage else None,
            total_tokens=usage.total_tokens if usage else None,
            response_id=response.id,
        )

    @staticmethod
    def _convert_error(error: openai.APIError) -> LLMClientError:
        request_id = getattr(error, "request_id", None)
        if isinstance(error, openai.APITimeoutError):
            return LLMTimeoutError("Истекло время ожидания ответа модели.", request_id)
        if isinstance(error, openai.APIConnectionError):
            return LLMConnectionError("Не удалось подключиться к провайдеру.", request_id)
        if isinstance(error, openai.RateLimitError):
            return LLMRateLimitError("Провайдер ограничил частоту запросов.", request_id)
        if isinstance(error, (openai.AuthenticationError, openai.PermissionDeniedError)):
            return LLMAccessError("Провайдер отклонил авторизацию.", request_id)
        if isinstance(error, openai.APIStatusError):
            if error.status_code == 402:
                return LLMBalanceError("Недостаточно средств у провайдера.", request_id)
            if error.status_code < 500:
                return LLMRequestError("Провайдер отклонил запрос.", request_id)
        return LLMProviderError("Провайдер не смог обработать запрос.", request_id)
