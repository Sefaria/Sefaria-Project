"""/healthz backs the web readiness probe and the Varnish backend probe; a slow NodeJS must not fail it."""

import json
import urllib.error
from unittest.mock import patch

import pytest
from django.test import RequestFactory


def _call_healthz(redis_ok=True, node_error=None):
    from reader import views

    request = RequestFactory().get("/healthz")
    with (
        patch.object(views.gen_cache, "redis") as redis,
        patch("reader.views.urllib.request.urlopen") as urlopen,
    ):
        redis.ping.return_value = redis_ok
        if node_error:
            urlopen.side_effect = node_error
        else:
            urlopen.return_value.status = 200
        response = views.application_health_api(request)
    return response, json.loads(response.content), urlopen


def test_healthy_when_all_dependencies_up():
    response, body, _ = _call_healthz()
    assert response.status_code == 200
    assert body["allReady"] is True
    assert body["nodejsReady"] is True


@pytest.mark.parametrize("node_error", [TimeoutError("timed out"), urllib.error.URLError("refused")])
def test_node_failure_is_reported_but_does_not_fail_the_probe(node_error):
    response, body, _ = _call_healthz(node_error=node_error)
    assert response.status_code == 200
    assert body["allReady"] is True
    assert body["nodejsReady"] is False


def test_node_check_has_a_timeout_and_runs_once():
    from reader import views

    _, _, urlopen = _call_healthz()
    urlopen.assert_called_once()
    assert urlopen.call_args.kwargs["timeout"] == views.NODE_HEALTHCHECK_TIMEOUT


def test_redis_failure_fails_the_probe():
    response, body, _ = _call_healthz(redis_ok=False)
    assert response.status_code == 503
    assert body["allReady"] is False
