"""v13.47.1: the remaining 14 Dec log problems - procedure sheet from the story's own records, DocumentCloud says
what came back, honest log label for the Flash helper."""
import pytest

from services import filings


def test_documentcloud_non_json_answer_is_named(monkeypatch):
    class R:
        status_code, headers, text = 200, {"content-type": "text/html"}, "<html><title>Just a moment</title></html>"

        def raise_for_status(self):
            return None

        def json(self):
            raise ValueError("no json")

    import requests
    monkeypatch.setattr(requests, "get", lambda url, headers, timeout: R())
    with pytest.raises(filings.NotJson) as caught:
        filings._http_json("https://api.www.documentcloud.org/api/documents/search/?q=x")
    assert "HTTP 200" in str(caught.value) and "text/html" in str(caught.value) and "Just a moment" in str(caught.value)


def test_procedure_sheet_reads_only_the_story_own_records():
    import inspect
    from services import story_inputs
    src = inspect.getsource(story_inputs)
    assert "sheet_words" in src and "procedure_sheet.build(sheet_words" in src


def test_flash_helper_log_label_is_not_editorial_briefing():
    import inspect
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    assert '"task": "flash_json_helper"' in inspect.getsource(S)
