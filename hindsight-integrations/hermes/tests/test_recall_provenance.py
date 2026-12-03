"""Recall provenance stays attached to the existing shared formatter."""

from datetime import timezone
from types import SimpleNamespace

import pytest
from conftest import FakeClient, plugin


@pytest.mark.parametrize("shape", [dict, lambda **kw: SimpleNamespace(**kw)])
def test_provenance_shapes_dates_and_private_metadata(shape):
    result = shape(
        text="First line\nsecond line [REDACTED]",
        id="fact-17",
        bank_id="team",
        document_id="session-23",
        mentioned_at="2026-12-03T00:00:00Z",
        occurred_start="2026-09-01T00:00:00Z",
        created_at="2026-12-02T00:00:00Z",
        metadata={"source": "hermes", "api_key": "DO-NOT-EXPOSE", "password": "PRIVATE"},
    )
    text = plugin._format_memory(result, timezone.utc)
    assert text.startswith("First line\nsecond line [REDACTED]")
    for value in ["bank: team", "id: fact-17", "document: session-23", "source: hermes"]:
        assert value in text
    assert "occurred from: 2026-09-01" in text
    assert "mentioned: 2026-12-03" in text
    assert "2026-12-02" not in text
    assert "DO-NOT-EXPOSE" not in text and "PRIVATE" not in text


@pytest.mark.parametrize("shape", [dict, lambda **kw: SimpleNamespace(**kw)])
def test_missing_or_unsafe_metadata_is_explicit(shape):
    result = shape(
        text="t",
        created_at="2026-12-03",
        occurred_start="bad date",
        metadata={"source": "https://user:PRIVATE@example.test/path?token=SECRET"},
    )
    text = plugin._format_memory(result, timezone.utc)
    for field in ["bank", "id", "source", "document", "occurred"]:
        assert f"{field}: unavailable" in text
    assert "PRIVATE" not in text and "SECRET" not in text and "2026-12-03" not in text


def test_both_recall_paths_keep_actual_bank(provider):
    instance, _ = provider({"bank_id": "primary"}, client=FakeClient(recall_texts=["fact"]))
    text, count = instance._do_recall("q")
    assert count == 1 and "bank: primary" in text
    assert "bank: primary" in instance._tool_recall({"query": "q"})
    instance.shutdown()


@pytest.mark.parametrize("serialized", [True, False])
def test_extra_bank_provenance_and_sdk_assignment_validation(provider, serialized):
    from pydantic import BaseModel, ConfigDict

    class SdkResult(BaseModel):
        model_config = ConfigDict(validate_assignment=True)
        id: str
        text: str

    class BankClient(FakeClient):
        async def arecall(self, **kwargs):
            bank = kwargs["bank_id"]
            result = SdkResult(id=f"id-{bank}", text=f"fact from {bank}")
            return SimpleNamespace(results=[result.model_dump() if serialized else result])

    instance, _ = provider({"bank_id": "primary", "recall_additional_banks": ["extra"]}, client=BankClient())
    text, count = instance._do_recall("q")
    assert count == 2
    lines = text.splitlines()
    assert "bank: primary" in lines[0] and "id: id-primary" in lines[0]
    assert "bank: extra" in lines[1] and "id: id-extra" in lines[1]
    instance.shutdown()
