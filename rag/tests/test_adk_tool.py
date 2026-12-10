from buildconnect_rag import adk_tool


def test_adk_tool_forwards_question_and_safe_metadata_filters(monkeypatch):
    captured = {}

    def fake_retrieve(**kwargs):
        captured.update(kwargs)
        return {"query": kwargs["query"], "passages": [], "insufficient_evidence": True}

    monkeypatch.setattr(adk_tool, "retrieve_regulatory_evidence", fake_retrieve)

    result = adk_tool.retrieve_building_regulations(
        "What is required?",
        {
            "category": "zoning_site_access",
            "jurisdiction": "Colombo",
            "authority": "Test authority",
            "applicant_nic": "not forwarded",
        },
    )

    assert captured == {
        "query": "What is required?",
        "category": "zoning_site_access",
        "jurisdiction": "Colombo",
        "authority": "Test authority",
    }
    assert result["insufficient_evidence"] is True
