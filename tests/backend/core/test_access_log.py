import logging

import pytest

from backend.access_log import POLLING_PATHS, PollingAccessFilter, configure_access_log


def record(method="GET", path="/api/image/status", status=200):
    return logging.LogRecord("uvicorn.access", logging.INFO, "", 1, '%s - "%s %s HTTP/%s" %d',
                             ("127.0.0.1", method, path, "1.1", status), None)


@pytest.mark.parametrize("path", sorted(POLLING_PATHS))
def test_suppresses_only_successful_polling_gets(path):
    access_filter = PollingAccessFilter()
    assert not access_filter.filter(record(path=path))
    assert not access_filter.filter(record(path=path + "?refresh=1"))
    for status in (201, 301, 400, 404, 500):
        assert access_filter.filter(record(path=path, status=status))
    for method in ("POST", "PUT", "PATCH", "DELETE", "HEAD"):
        assert access_filter.filter(record(method=method, path=path))


@pytest.mark.parametrize("path", ["/api/image/history", "/api/coding/state", "/api/image/status/extra"])
def test_other_gets_are_preserved(path):
    assert PollingAccessFilter().filter(record(path=path))


def test_unexpected_record_is_preserved_and_registration_is_idempotent():
    access_filter = PollingAccessFilter()
    assert access_filter.filter(logging.LogRecord("uvicorn.access", logging.INFO, "", 1, "unexpected", (), None))
    configure_access_log()
    configure_access_log()
    assert sum(getattr(item, "_polling_access_filter", False) for item in logging.getLogger("uvicorn.access").filters) == 1