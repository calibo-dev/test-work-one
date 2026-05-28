import logging
import os
from dotenv import load_dotenv

load_dotenv()

from latest_ai_development.secrets_manager import SecretsManager

logger = logging.getLogger("uvicorn.error")


def get_tracing_backend() -> str:
    """Return the normalized tracing backend name."""
    value = os.getenv("TRACING_BACKEND", "CREWAI")
    logger.info(f"Tracing backend: {value}")
    return value.strip().upper() or "CREWAI"


def _resolve_langsmith_api_key() -> str | None:
    api_key = os.getenv("LANGSMITH_API_KEY")
    if api_key:
        return api_key

    secret_name = os.getenv("LANGSMITH_API_KEY_SECRET")
    if not secret_name:
        return None

    return SecretsManager().get_secret(secret_name)


def initialize_langsmith_tracing() -> None:
    if get_tracing_backend() != "LANGSMITH":
        return
    logger.info(f"langsmith tracing initialized")
    try:
        # Disable CrewAI's anonymous telemetry when LangSmith is the selected backend.
        os.environ["CREWAI_DISABLE_TELEMETRY"] = "true"

        api_key = _resolve_langsmith_api_key()
        if not api_key:
            raise ValueError(
                "TRACING_BACKEND is LANGSMITH but LANGSMITH_API_KEY or "
                "LANGSMITH_API_KEY_SECRET is not configured."
            )

        os.environ["LANGSMITH_API_KEY"] = api_key

        from langsmith.integrations.otel import OtelSpanProcessor
        from opentelemetry import trace
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.trace import ProxyTracerProvider
        from openinference.instrumentation.openai import OpenAIInstrumentor

        tracer_provider = trace.get_tracer_provider()
        if isinstance(tracer_provider, ProxyTracerProvider):
            tracer_provider = TracerProvider()
            trace.set_tracer_provider(tracer_provider)

        tracer_provider.add_span_processor(
            OtelSpanProcessor(api_key=api_key, project=os.getenv("LANGSMITH_PROJECT"))
        )

        openai_instrumentor = OpenAIInstrumentor()
        if not openai_instrumentor.is_instrumented_by_opentelemetry:
            openai_instrumentor.instrument()

        logger.info(
            "LangSmith tracing enabled | project=%s",
            os.getenv("LANGSMITH_PROJECT") or "not set",
        )
    except Exception as e:
        os.environ["TRACING_BACKEND"] = "CREWAI"
        logger.warning(
            "LangSmith tracing initialization failed; falling back to CrewAI tracing | error=%s",
            e,
        )
