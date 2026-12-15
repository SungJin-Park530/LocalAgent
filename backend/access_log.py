import logging
from urllib.parse import urlsplit


POLLING_PATHS = frozenset({
    "/health",
    "/status",
    "/api/ollama/status",
    "/api/system/ollama-status",
    "/api/system/metrics",
    "/api/system/metrics/stream",
    "/api/system/ai-runtime",
    "/api/image/status",
    "/api/image/server/status",
    "/api/image/lora/train/status",
})


class PollingAccessFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if not isinstance(args, tuple) or len(args) != 5:
            return True
        _, method, target, _, status = args
        if method != "GET" or status != 200 or not isinstance(target, str):
            return True
        try:
            return urlsplit(target).path not in POLLING_PATHS
        except ValueError:
            return True


def configure_access_log() -> None:
    logger = logging.getLogger("uvicorn.access")
    if not any(getattr(item, "_polling_access_filter", False) for item in logger.filters):
        access_filter = PollingAccessFilter()
        access_filter._polling_access_filter = True
        logger.addFilter(access_filter)