import logging  # [LOG] Импорт модуля логирования
import json
from dataclasses import dataclass
from time import perf_counter

from pydantic import ValidationError

from app.llm.client import LLMClient, LLMResult, Message
from app.llm.errors import LLMClientError
from app.models.support_request import MissingField, ORDER_NUMBER_PATTERN, SupportRequestAnalysis
from app.models.support_request_validation import (
    SupportRequestSemanticError,
    validate_support_request,
)
from app.prompts.support_request_analysis import (
    SUPPORT_REQUEST_ANALYSIS_PROMPT,
)
from app.services.order_repository import OrderRecord, OrderRepository

logger = logging.getLogger(__name__)  # [LOG] Инициализация логгера модуля

SUPPORT_REQUEST_SCHEMA_NAME = "support_request"
SUPPORT_REQUEST_SCHEMA = SupportRequestAnalysis.model_json_schema()
MAX_REPAIR_ATTEMPTS = 1


class SupportRequestAnalyzerError(RuntimeError):
    pass


class SupportRequestRefusalError(SupportRequestAnalyzerError):
    pass


class IncompleteSupportRequestError(SupportRequestAnalyzerError):
    pass


class InvalidSupportRequestError(SupportRequestAnalyzerError):
    pass


@dataclass(frozen=True)
class SupportRequestResult:
    analysis: SupportRequestAnalysis
    model: str
    prompt_id: str
    prompt_version: str
    elapsed_seconds: float
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    response_id: str
    repair_attempts: int
    order_status: str | None = None


class SupportRequestAnalyzer:
    def __init__(self, llm_client: LLMClient, order_repository: OrderRepository) -> None:
        self._llm_client = llm_client
        self._order_repository = order_repository

    def analyze(self, user_text: str) -> SupportRequestResult:
        text = user_text.strip()
        if not text:
            raise SupportRequestAnalyzerError(
                "Обращение не должно быть пустым."
            )

        logger.info("Starting support request analysis: text=%r", text)  # [LOG] Старт анализа обращения
        started_at = perf_counter()
        order_statuses = {
            order_id: self._order_repository.find_by_number(order_id)
            for order_id in dict.fromkeys(
                number.upper() for number in ORDER_NUMBER_PATTERN.findall(text)
            )
        }

        try:
            analysis, llm_result, repair_attempts = self._request_analysis(text, order_statuses)
        except LLMClientError as error:
            # [LOG] Сбой на уровне HTTP/LLM-клиента
            logger.error("LLMClientError during support request analysis: %s", error)
            raise SupportRequestAnalyzerError(
                f"Не удалось получить анализ обращения: {error}"
            ) from error

        elapsed = perf_counter() - started_at
        # [LOG] Успешное завершение анализа и итоговый JSON
        logger.info(
            "Support request analysis completed: elapsed=%.3fs repair_attempts=%d analysis=%s",
            elapsed,
            repair_attempts,
            analysis.model_dump_json(),
        )

        order = order_statuses.get(analysis.order_id) if analysis.order_id is not None else None
        return SupportRequestResult(
            analysis=analysis,
            model=llm_result.model,
            prompt_id=SUPPORT_REQUEST_ANALYSIS_PROMPT.prompt_id,
            prompt_version=SUPPORT_REQUEST_ANALYSIS_PROMPT.version,
            elapsed_seconds=elapsed,
            prompt_tokens=llm_result.prompt_tokens,
            completion_tokens=llm_result.completion_tokens,
            total_tokens=llm_result.total_tokens,
            response_id=llm_result.response_id,
            repair_attempts=repair_attempts,
            order_status=order.status if order is not None else None,
        )

    @staticmethod
    def _build_messages(
            user_text: str,
            order_statuses: dict[str, OrderRecord | None],
    ) -> list[Message]:
        order_context = [
            {
                "order_id": order_id,
                "found": order is not None,
                "status": order.status if order is not None else None,
                "description": order.description if order is not None else None,
            }
            for order_id, order in order_statuses.items()
        ]
        return [
            {
                "role": "system",
                "content": SUPPORT_REQUEST_ANALYSIS_PROMPT.render(
                    order_context=json.dumps(order_context, ensure_ascii=False),
                ),
            },
            {
                "role": "user",
                "content": (
                    "<customer_request>\n"
                    f"{user_text}\n"
                    "</customer_request>"
                ),
            },
        ]

    @classmethod
    def _build_repair_messages(
            cls,
            user_text: str,
            order_statuses: dict[str, OrderRecord | None],
            issues: tuple[str, ...],
    ) -> list[Message]:
        messages = cls._build_messages(user_text, order_statuses)
        issue_text = "\n".join(f"- {issue}" for issue in issues)

        messages.append({
            "role": "user",
            "content": (
                "Предыдущий результат не прошел проверку.\n"
                "Исправь перечисленные противоречия:\n"
                f"{issue_text}"
            ),
        })
        return messages

    @staticmethod
    def _parse_result(result: LLMResult) -> SupportRequestAnalysis:
        if result.refusal is not None:
            # [LOG] Отказ модели отвечать
            logger.warning("Model refused to process support request: %s", result.refusal)
            raise SupportRequestRefusalError(result.refusal)

        if result.finish_reason == "length":
            # [LOG] Обрыв генерации из-за лимита токенов
            logger.warning("Model output truncated due to max tokens limit")
            raise IncompleteSupportRequestError(
                "Модели не хватило выходных токенов."
            )

        if result.finish_reason != "stop":
            # [LOG] Неожиданный статус завершения (не stop)
            logger.error("Unexpected finish_reason: %s", result.finish_reason)
            raise InvalidSupportRequestError(
                "Неожиданная причина завершения: "
                f"{result.finish_reason}."
            )

        if result.text is None:
            # [LOG] Модель вернула пустой ответ (None)
            logger.error("Model returned None text")
            raise InvalidSupportRequestError(
                "Модель не вернула данные."
            )

        try:
            analysis = SupportRequestAnalysis.model_validate_json(result.text)
        except ValidationError as error:
            # [LOG] Сырой текст от модели не соответствует Pydantic-схеме
            logger.error(
                "Failed to parse model JSON. Raw text=%r | Validation error=%s",
                result.text,
                error,
            )
            raise InvalidSupportRequestError(
                "Ответ модели не соответствует контракту."
            ) from error

        return analysis

    def _request_analysis(
            self,
            user_text: str,
            order_statuses: dict[str, OrderRecord | None],
    ) -> tuple[SupportRequestAnalysis, LLMResult, int]:
        messages = self._build_messages(user_text, order_statuses)

        for repair_attempts in range(
                MAX_REPAIR_ATTEMPTS + 1
        ):
            # [LOG] Номер текущей попытки генерации
            logger.info(
                "Requesting analysis (attempt %d/%d)",
                repair_attempts + 1,
                MAX_REPAIR_ATTEMPTS + 1,
            )
            result = self._llm_client.generate_structured(
                messages=messages,
                schema_name=SUPPORT_REQUEST_SCHEMA_NAME,
                schema=SUPPORT_REQUEST_SCHEMA,
            )
            analysis = self._parse_result(result)

            if not order_statuses:
                analysis.order_id = None

            if (
                analysis.product is not None
                and MissingField.PRODUCT in analysis.missing_fields
                and analysis.product.casefold() not in " ".join(user_text.split()).casefold()
            ):
                analysis.product = None

            analysis.missing_fields = [
                field for field in MissingField
                if getattr(analysis, field.value) is None
            ]

            try:
                validate_support_request(analysis, user_text)
            except SupportRequestSemanticError as error:
                # [LOG] Ошибки смысловой валидации и переход к исправлению
                logger.warning(
                    "Semantic validation failed on attempt %d: issues=%s",
                    repair_attempts + 1,
                    error.issues,
                )
                if repair_attempts == MAX_REPAIR_ATTEMPTS:
                    issue_text = " ".join(error.issues)
                    raise InvalidSupportRequestError(
                        "Результат не прошел смысловую "
                        f"проверку: {issue_text}"
                    ) from error

                messages = self._build_repair_messages(
                    user_text,
                    order_statuses,
                    error.issues,
                )
                continue

            return analysis, result, repair_attempts

        raise RuntimeError("Недостижимое состояние.")
