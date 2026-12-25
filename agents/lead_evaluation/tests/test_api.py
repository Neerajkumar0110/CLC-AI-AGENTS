
from fastapi.testclient import TestClient

from app.main import app


def test_health_endpoint():
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
    }


def test_root_endpoint():
    with TestClient(app) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert "message" in response.json()


def test_evaluate_without_provider(monkeypatch):
    # Isolate this test from the developer's local .env configuration.
    monkeypatch.setattr("app.main.create_ai_provider", lambda: None)

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/evaluate",
            json={
                "candidate_goals": {
                    "main_goal": "learn_new_skill",
                    "interested_program": "python_with_ai",
                    "joining_timeline": "immediately",
                }
            },
        )

    assert response.status_code == 503


def test_successful_evaluation_returns_exact_company_contract(monkeypatch):
    from app.ai.ai_evaluator import AIEvaluator
    from app.schemas.response import LeadEvaluationResponse

    monkeypatch.setattr(
        "app.main.create_ai_provider",
        lambda: object(),
    )
    monkeypatch.setattr(
        "app.api.routes.evaluate_lead",
        lambda **kwargs: LeadEvaluationResponse(
            score=85.5,
            label="High Intent",
        ),
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/evaluate",
            json={
                "candidate_goals": {
                    "main_goal": "get_job_in_ai_data",
                    "interested_program": "generative_ai_llms",
                    "joining_timeline": "immediately",
                }
            },
        )

    assert response.status_code == 200
    assert response.json() == {
        "score": 85.5,
        "label": "High Intent",
    }
    assert set(response.json()) == {"score", "label"}


def test_invalid_enum_input_returns_422(monkeypatch):
    monkeypatch.setattr(
        "app.main.create_ai_provider",
        lambda: object(),
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/evaluate",
            json={
                "candidate_goals": {
                    "main_goal": "not_a_valid_goal",
                    "interested_program": "generative_ai_llms",
                    "joining_timeline": "immediately",
                }
            },
        )

    assert response.status_code == 422


def test_provider_or_service_failure_returns_502(monkeypatch):
    monkeypatch.setattr(
        "app.main.create_ai_provider",
        lambda: object(),
    )

    def raise_provider_error(**kwargs):
        raise RuntimeError("simulated provider outage")

    monkeypatch.setattr(
        "app.api.routes.evaluate_lead",
        raise_provider_error,
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/evaluate",
            json={
                "candidate_goals": {
                    "main_goal": "get_job_in_ai_data",
                    "interested_program": "generative_ai_llms",
                    "joining_timeline": "immediately",
                }
            },
        )

    assert response.status_code == 502
    assert response.json() == {
        "detail": "Lead evaluation could not be completed."
    }


def test_no_evaluable_factors_returns_422(monkeypatch):
    from app.scoring.calculator import NoEvaluableFactorsError

    monkeypatch.setattr(
        "app.main.create_ai_provider",
        lambda: object(),
    )

    def raise_no_evidence(**kwargs):
        raise NoEvaluableFactorsError(
            "No factors could be evaluated. A final score and label cannot be generated."
        )

    monkeypatch.setattr(
        "app.api.routes.evaluate_lead",
        raise_no_evidence,
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/evaluate",
            json={
                "candidate_goals": {
                    "main_goal": "learn_new_skill",
                    "interested_program": "not_sure",
                    "joining_timeline": "just_exploring",
                }
            },
        )

    assert response.status_code == 422
    assert "No factors could be evaluated" in response.json()["detail"]



def test_ai_validation_value_error_returns_502_not_422(monkeypatch):
    monkeypatch.setattr(
        "app.main.create_ai_provider",
        lambda: object(),
    )

    def raise_invalid_ai_output(**kwargs):
        raise ValueError("AI returned invalid factor data")

    monkeypatch.setattr(
        "app.api.routes.evaluate_lead",
        raise_invalid_ai_output,
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/evaluate",
            json={
                "candidate_goals": {
                    "main_goal": "get_job_in_ai_data",
                    "interested_program": "generative_ai_llms",
                    "joining_timeline": "immediately",
                }
            },
        )

    assert response.status_code == 502
    assert response.json() == {
        "detail": "Lead evaluation could not be completed."
    }


def test_oversized_content_length_is_rejected(monkeypatch):
    monkeypatch.setattr("app.core.config.settings.MAX_REQUEST_BODY_BYTES", 1024)
    with TestClient(app) as client:
        response = client.post("/api/v1/evaluate", content=b"x", headers={"content-length": "2048"})
    assert response.status_code == 413
    assert response.json() == {"detail": "Request body is too large."}


def test_invalid_content_length_is_rejected():
    with TestClient(app) as client:
        response = client.post("/api/v1/evaluate", content=b"x", headers={"content-length": "invalid"})
    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid Content-Length header."}


def test_streamed_request_body_without_content_length_is_rejected(monkeypatch):
    import asyncio

    from app.main import RequestBodyLimitMiddleware

    monkeypatch.setattr("app.core.config.settings.MAX_REQUEST_BODY_BYTES", 1024)

    messages = [
        {"type": "http.request", "body": b"x" * 700, "more_body": True},
        {"type": "http.request", "body": b"y" * 700, "more_body": False},
    ]
    sent = []

    async def receive():
        return messages.pop(0)

    async def send(message):
        sent.append(message)

    async def downstream(scope, receive, send):
        while True:
            message = await receive()
            if not message.get("more_body", False):
                break

    middleware = RequestBodyLimitMiddleware(downstream)
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/evaluate",
        "headers": [(b"transfer-encoding", b"chunked")],
    }

    asyncio.run(middleware(scope, receive, send))

    response_start = next(
        message for message in sent
        if message["type"] == "http.response.start"
    )
    response_body = next(
        message for message in sent
        if message["type"] == "http.response.body"
    )

    assert response_start["status"] == 413
    assert b"Request body is too large." in response_body["body"]


def test_security_headers_are_present():
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["permissions-policy"] == (
        "camera=(), microphone=(), geolocation=()"
    )


def test_readiness_endpoint_returns_503_when_provider_is_not_configured(monkeypatch):
    monkeypatch.setattr("app.main.create_ai_provider", lambda: None)

    with TestClient(app) as client:
        response = client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "reason": "ai_provider_unavailable",
    }


def test_readiness_endpoint_returns_ready_when_database_and_provider_available(monkeypatch):
    monkeypatch.setattr("app.main.create_ai_provider", lambda: object())

    with TestClient(app) as client:
        response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}
