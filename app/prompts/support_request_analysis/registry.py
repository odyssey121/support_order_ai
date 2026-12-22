from app.prompts.support_request_analysis.v1_0_0 import (
    SUPPORT_REQUEST_ANALYSIS_PROMPT_V1_0_0,
)
from app.prompts.support_request_analysis.v1_0_1 import (
    SUPPORT_REQUEST_ANALYSIS_PROMPT_V1_0_1,
)
from app.prompts.support_request_analysis.v1_0_2 import (
    SUPPORT_REQUEST_ANALYSIS_PROMPT_V1_0_2,
)
from app.prompts.support_request_analysis.v2_0_0 import (
    SUPPORT_REQUEST_ANALYSIS_PROMPT_V2_0_0,
)
from app.prompts.support_request_analysis.v2_0_1 import (
    SUPPORT_REQUEST_ANALYSIS_PROMPT_V2_0_1,
)
from app.prompts.support_request_analysis.v2_0_3 import (
    SUPPORT_REQUEST_ANALYSIS_PROMPT_V2_0_3,
)
from app.prompts.template import PromptTemplate, PromptTemplateError


ACTIVE_SUPPORT_REQUEST_ANALYSIS_VERSION = "2.0.3"

_PROMPTS: dict[str, PromptTemplate] = {
    SUPPORT_REQUEST_ANALYSIS_PROMPT_V1_0_0.version: (
        SUPPORT_REQUEST_ANALYSIS_PROMPT_V1_0_0
    ),
    SUPPORT_REQUEST_ANALYSIS_PROMPT_V1_0_1.version: (
        SUPPORT_REQUEST_ANALYSIS_PROMPT_V1_0_1
    ),
    SUPPORT_REQUEST_ANALYSIS_PROMPT_V1_0_2.version: (
        SUPPORT_REQUEST_ANALYSIS_PROMPT_V1_0_2
    ),
    SUPPORT_REQUEST_ANALYSIS_PROMPT_V2_0_0.version: (
        SUPPORT_REQUEST_ANALYSIS_PROMPT_V2_0_0
    ),
    SUPPORT_REQUEST_ANALYSIS_PROMPT_V2_0_1.version: (
        SUPPORT_REQUEST_ANALYSIS_PROMPT_V2_0_1
    ),
    SUPPORT_REQUEST_ANALYSIS_PROMPT_V2_0_3.version: (
        SUPPORT_REQUEST_ANALYSIS_PROMPT_V2_0_3
    ),
}


def get_support_request_analysis_prompt(
    version: str | None = None,
) -> PromptTemplate:
    selected = (
        ACTIVE_SUPPORT_REQUEST_ANALYSIS_VERSION
        if version is None
        else version.strip()
    )

    try:
        return _PROMPTS[selected]
    except KeyError as error:
        available = ", ".join(_PROMPTS)
        raise PromptTemplateError(
            f"Неизвестная версия: {selected}. "
            f"Доступны: {available}."
        ) from error


def list_support_request_analysis_versions() -> tuple[str, ...]:
    return tuple(_PROMPTS)
