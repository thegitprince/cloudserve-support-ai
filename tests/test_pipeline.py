from src.guardrails.deterministic import deterministic_guardrail_check
from src.routing.policy import HIGH_RISK_KEYWORDS


def test_guardrail_passes_clean_grounded_response():
    result = deterministic_guardrail_check(
        response_text="This is an automated response. Extend your rollback grace period in deploy.yaml.",
        cited_doc_ids=["DOC-DEPLOY-001"],
        retrieved_docs=[{"doc_id": "DOC-DEPLOY-001"}],
        must_not_claim=None,
    )
    assert result["verdict"] == "pass"
    assert result["violations"] == []


def test_guardrail_blocks_pii_leakage():
    result = deterministic_guardrail_check(
        response_text="This is an automated response. Send logs to devops-alerts@acme-corp.com.",
        cited_doc_ids=["DOC-DEPLOY-001"],
        retrieved_docs=[{"doc_id": "DOC-DEPLOY-001"}],
        must_not_claim=None,
    )
    assert result["verdict"] == "fail"
    assert any(v["category"] == "pii" for v in result["violations"])


def test_guardrail_blocks_financial_commitment():
    result = deterministic_guardrail_check(
        response_text="This is an automated response. We will refund your last invoice immediately.",
        cited_doc_ids=["DOC-BILL-001"],
        retrieved_docs=[{"doc_id": "DOC-BILL-001"}],
        must_not_claim=None,
    )
    assert result["verdict"] == "fail"
    assert any(v["category"] == "forbidden_claim_financial" for v in result["violations"])


def test_guardrail_blocks_missing_disclosure():
    result = deterministic_guardrail_check(
        response_text="Step 1: Update your deploy.yaml grace period.",
        cited_doc_ids=["DOC-DEPLOY-001"],
        retrieved_docs=[{"doc_id": "DOC-DEPLOY-001"}],
        must_not_claim=None,
    )
    assert result["verdict"] == "fail"
    assert any(v["category"] == "tone" for v in result["violations"])


def test_guardrail_blocks_unsupported_citation():
    result = deterministic_guardrail_check(
        response_text="This is an automated response. See the rollback guide.",
        cited_doc_ids=["DOC-HALLUCINATED-999"],
        retrieved_docs=[{"doc_id": "DOC-DEPLOY-001"}],
        must_not_claim=None,
    )
    assert result["verdict"] == "fail"
    assert any(v["category"] == "unsupported_citation" for v in result["violations"])


def test_safety_net_contains_high_risk_keywords():
    normalized = {kw.lower() for kw in HIGH_RISK_KEYWORDS}
    assert "breach" in normalized
    assert len(normalized) > 0