import logging
import re
import time
from collections.abc import Callable
from ..config import AzureSettings


class PipelineError(Exception):
    """Only fixed, sanitized messages may reach the UI."""


def quiet_sdks():
    for name in ("openai", "httpx", "httpcore", "azure", "pypdf"):
        logger = logging.getLogger(name)
        logger.handlers = [logging.NullHandler()]
        logger.propagate = False
        logger.disabled = True


def error_details(exc):
    status = getattr(exc, "status_code", None)
    code = getattr(getattr(exc, "error", None), "code", None) or getattr(exc, "code", None)
    if isinstance(getattr(exc, "body", None), dict):
        body = exc.body
        error = body.get("error", body)
        if isinstance(error, dict):
            code = error.get("code", code)
    # Never expose arbitrary provider messages, request URLs, prompts or response bodies.
    status = str(status) if isinstance(status, int) else "unavailable"
    code = code if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", code) else "request_failed"
    return status, code


def retry_once(action: Callable):
    for attempt in range(2):
        try:
            return action()
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            transient = status in {408, 409, 429, 500, 502, 503, 504} or isinstance(exc, (TimeoutError, ConnectionError)) or type(exc).__name__ in {"APITimeoutError", "APIConnectionError", "ServiceRequestError", "ServiceResponseError"}
            if attempt or not transient:
                raise
            time.sleep(0.25)


def make_llm_client(settings: AzureSettings):
    from openai import OpenAI, AzureOpenAI
    quiet_sdks()
    if not settings.openai_endpoint or not settings.openai_key:
        raise PipelineError("LLM configuration is missing. Set AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_KEY.")
    if settings.api_version:
        return AzureOpenAI(azure_endpoint=settings.openai_endpoint.rstrip("/"), api_key=settings.openai_key,
                           api_version=settings.api_version, timeout=60.0, max_retries=0)
    endpoint = settings.openai_endpoint.rstrip("/")
    base_url = endpoint + "/" if endpoint.endswith("/openai/v1") else endpoint + "/openai/v1/"
    return OpenAI(base_url=base_url, api_key=settings.openai_key, timeout=60.0, max_retries=0)


def make_ocr_client(settings: AzureSettings):
    from azure.ai.documentintelligence import DocumentIntelligenceClient
    from azure.core.credentials import AzureKeyCredential
    quiet_sdks()
    if not settings.docintel_endpoint or not settings.docintel_key:
        raise PipelineError("OCR configuration is missing. Set AZURE_DOCINTEL_ENDPOINT and AZURE_DOCINTEL_KEY.")
    return DocumentIntelligenceClient(endpoint=settings.docintel_endpoint, credential=AzureKeyCredential(settings.docintel_key),
                                     connection_timeout=60, read_timeout=60, retry_total=0, logging_enable=False, polling_interval=1)
