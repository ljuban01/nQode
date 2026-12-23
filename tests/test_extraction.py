from types import SimpleNamespace

import pytest
from google.genai import errors

from expense_pipeline.extraction import (
    DailyQuotaExceeded, ExtractionError, GeminiExtractor)
from tests.factories import extraction


def api_error(code, message="busy"):
    return errors.APIError(code, {"error": {"code": code, "message": message}})


def make(tmp_path, *answers):
    """Extractor whose client returns or raises the given answers in order."""
    queue, calls = list(answers), []

    def generate_content(**kwargs):
        calls.append(kwargs)
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return SimpleNamespace(text=answer)

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    extractor = GeminiExtractor("key", "model", "policy", 100, tmp_path, client,
                                sleep=lambda _: None)
    return extractor, calls


GOOD = extraction().model_dump_json()


def test_recovers_from_503_and_invalid_json(tmp_path):
    extractor, calls = make(tmp_path, api_error(503), "{", GOOD)
    assert extractor.extract(b"pdf", "lunch") == extraction()
    assert len(calls) == 3


def test_cache_avoids_a_second_request(tmp_path):
    extractor, calls = make(tmp_path, GOOD)
    extractor.extract(b"pdf", "lunch")
    extractor.extract(b"pdf", "lunch")
    assert len(calls) == 1


def test_permanent_error_is_not_retried(tmp_path):
    extractor, calls = make(tmp_path, api_error(400))
    with pytest.raises(ExtractionError):
        extractor.extract(b"pdf", "lunch")
    assert len(calls) == 1


def test_daily_quota_stops_all_further_requests(tmp_path):
    extractor, calls = make(tmp_path, api_error(429, "GenerateRequestsPerDay"))
    for pdf in (b"one", b"two"):
        with pytest.raises(DailyQuotaExceeded):
            extractor.extract(pdf, "lunch")
    assert len(calls) == 1
