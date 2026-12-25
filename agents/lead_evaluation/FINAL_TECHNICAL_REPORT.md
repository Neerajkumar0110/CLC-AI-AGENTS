# Final Technical Report — Company Lead Interest Scoring Engine

**Repository:** https://github.com/sy28595-collab/clc-lead-interest-scoring-engine  
**Primary branch:** `main`  
**Report status:** Development and local verification summary  
**Latest user-reported test result:** 55 passed

---

## 1. Executive summary

The Company Lead Interest Scoring Engine is an independent Python/FastAPI backend that evaluates counselling-form submissions for program interest and joining intent/readiness.

The implementation validates incoming form data, minimizes the information sent to the AI provider, obtains structured factor-level evaluations, calculates the final weighted score deterministically in Python, stores internal evaluation records, and returns a compact response for the company's frontend.

The engine is **not** a calibrated probability-of-enrollment model. Production deployment, company form reconciliation, security controls at the company boundary, and business acceptance remain separate activities.

## 2. Scope delivered

- Independent backend repository; no dependency on or modification of the Sales AI Agent project.
- FastAPI API and OpenAPI/Swagger documentation.
- Pydantic request and response validation.
- Provider abstraction and Gemini provider integration.
- Versioned AI prompt and structured factor evaluation.
- Deterministic weighted scoring and label generation.
- Evidence coverage and internal manual-review flag.
- SQLAlchemy persistence and database migration support.
- Request-size protection and response security headers.
- Minimized AI evaluator payload.
- Liveness and readiness endpoints.
- Automated tests.
- Deployment preparation and company handover documentation.

## 3. Business scoring model

The approved model uses five factors:

| Factor | Weight |
|---|---:|
| Program Interest | 25% |
| Joining Readiness | 25% |
| Career Motivation | 15% |
| Program Readiness | 10% |
| Joining Intent Signals | 25% |
| **Total** | **100%** |

Each evaluated factor is scored from 0 to 10; decimal values are supported.

### Score calculation

Only factors with status `evaluated` are included:

`final_score = (sum(factor_score × factor_weight) / sum(evaluated_weights)) × 10`

The final score is rounded to one decimal place.

### Evidence coverage

`coverage = sum(evaluated factor weights) / 100 × 100`

Coverage below 60% sets the internal manual-review flag. Missing evidence is not treated as a zero score.

### Labels

| Score | Label |
|---:|---|
| 80–100 | High Intent |
| 65–79.9 | Interested |
| 45–64.9 | Moderate Intent |
| Below 45 | Low Intent |

These are initial business thresholds and require company review/calibration against real outcomes before being treated as predictive.

## 4. Fairness and data-minimization controls

The implementation and prompt rules establish the following boundaries:

- No automatic candidate disqualification.
- Age is not a scoring factor.
- Graduation is not mandatory; Class 12 candidates are eligible.
- Non-technical candidates are not automatically penalized.
- No automatic bonus/penalty for employment category, experience or career-break duration.
- Salary and payment method are excluded from evaluator scoring input.
- Personal and operational fields such as name, phone, email, city, state, gender, preferred language, call time and contact consent are excluded from the evaluator payload.
- Missing evidence is not automatically converted to zero.
- Contradictions should be retained and routed for review rather than silently resolved.

The service builds an allowlisted evaluator payload and persists the minimized scoring input rather than the full original form. The company must still establish its approved retention/deletion policy and production data access controls.

## 5. API contract

### Evaluate a lead

`POST /api/v1/evaluate`

The frontend submits the validated counselling-form JSON. The successful response contains exactly two fields:

```json
{
  "score": 85.5,
  "label": "High Intent"
}
```

The response does not expose factor-level evidence, coverage, contradictions, manual-review flags, or provider metadata.

### Operational endpoints

| Endpoint | Purpose |
|---|---|
| `GET /` | Basic API root response |
| `GET /health` | Liveness check |
| `GET /ready` | Database connectivity and AI provider readiness |
| `/docs` | Interactive Swagger documentation |

### Error behaviour

- `400`: malformed Content-Length header.
- `413`: request body exceeds configured limit.
- `422`: request validation failure or no evaluable factors.
- `502`: provider/service evaluation failure.
- `503`: provider is not configured/available.

The company should approve the no-evaluable-factor HTTP 422 behaviour and frontend messaging.

## 6. Architecture and technology

| Layer | Implementation |
|---|---|
| Language | Python |
| API | FastAPI |
| Schema validation | Pydantic |
| AI integration | Provider abstraction with Gemini adapter |
| AI structured output | Shared internal evaluation schema |
| Scoring | Deterministic Python module |
| Persistence | SQLAlchemy |
| Development database | SQLite |
| Production database target | PostgreSQL |
| Automated tests | pytest |
| API documentation | OpenAPI / Swagger |

Gemini is the implemented provider. Claude is not currently implemented. The provider abstraction is intended to support another provider without changing the scoring rules or public response contract.

## 7. Security and reliability work completed

The following controls were added:

1. Debug defaults to disabled.
2. Public health/root responses do not expose application environment details.
3. Request body size is bounded using configurable `MAX_REQUEST_BODY_BYTES`.
4. Both Content-Length and streamed request bodies are checked.
5. Security response headers are added:
   - `X-Content-Type-Options: nosniff`
   - `X-Frame-Options: DENY`
   - `Referrer-Policy: no-referrer`
   - `Cache-Control: no-store`
   - `Permissions-Policy: camera=(), microphone=(), geolocation=()`
6. Personal and financial data is excluded from evaluator input.
7. Gemini provider errors are logged with generic messages to reduce risk of sensitive provider/request details entering logs.
8. Environment-specific files are ignored by Git while `.env.example` remains trackable.
9. Readiness and liveness checks are available.

These controls do not replace authentication, authorization, rate limiting, TLS, managed secrets, database encryption, backup security, monitoring or incident response.

## 8. Important fixes and regression coverage

The project history includes fixes and tests for:

- Gemini structured-response schema handling.
- Test isolation from developer-local environment configuration.
- Evidence coverage test expectations.
- Exact successful API response contract.
- Provider failure and no-evaluable-factor API behaviour.
- Database migration creation and idempotency.
- Startup migration execution.
- Prompt syntax and fairness regressions.
- Degree-only Program Readiness bias.
- Career Motivation prompt fairness.
- Deterministic scoring validation for missing, non-numeric, boolean, NaN, Infinity and out-of-range values.
- Request body limit handling, including streamed/chunked bodies.
- Security response headers.
- Evaluator payload exclusions and minimized persistence.
- Generic Gemini provider error logging.
- Readiness endpoint behaviour.

## 9. Test status

The latest result reported by the developer/user is:

**55 tests passed.**

The test suite has covered scoring, evaluator payload minimization, API response shape, validation and failure paths, migration idempotency, request-size controls, security headers and readiness behaviour.

This is a local automated test result. It is not equivalent to a production load test, provider reliability test, penetration test, or company acceptance test. Re-run the suite from the current `main` checkout before release.

Recommended commands:

```powershell
git pull origin main
python -m pytest -v
python -m pytest --cov=app --cov-report=term-missing
```

## 10. Deployment preparation

The repository includes a Procfile:

```text
web: uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

Production configuration should be supplied through the hosting provider's secret/configuration manager:

- `APP_ENV=production`
- `DEBUG=false`
- `LLM_PROVIDER=gemini`
- `LLM_MODEL=<company-approved-model>`
- `GEMINI_API_KEY=<secret>`
- `DATABASE_URL=<managed-postgresql-url>`
- `LLM_TIMEOUT_SECONDS=30`
- `MAX_REQUEST_BODY_BYTES=65536`

Run the database migration as a controlled release step:

```bash
python -m app.database.migrations
```

The app has not been represented as deployed. A hosting account, managed PostgreSQL instance, production Gemini secret, domain/TLS and production validation are still required.

## 11. Company actions still required

### Form and business acceptance
1. Reconcile live frontend form keys, conditional fields and enum values against the API schema.
2. Confirm the four education/work branches and exact dropdown values.
3. Approve no-evaluable-factor HTTP 422 behaviour.
4. Define and version what counts as a material contradiction.
5. Approve scoring thresholds and review the score interpretation.
6. Validate with a representative, anonymized and reviewed candidate dataset.
7. Approve the manual-review operating process.

### Production and security
1. Provision hosting and managed PostgreSQL.
2. Configure production Gemini credentials and approved model/quota.
3. Configure TLS, domain, restricted database credentials and secret rotation.
4. Agree authentication and authorization.
5. Configure CORS allowlist and rate limiting at the agreed gateway/application boundary.
6. Approve retention/deletion, encryption at rest, backup and restore procedures.
7. Configure monitoring, alerting and incident response.
8. Perform production smoke, failure, load and security testing.

### Frontend integration
1. Send the JSON payload to `POST /api/v1/evaluate`.
2. Read `score` and `label` from the HTTP 200 response.
3. Handle 422, 502 and 503 without treating technical errors as candidate rejection.
4. Do not assume that a score is an enrollment probability.
5. Do not expose internal review/evidence fields unless the company separately approves an internal API contract.

## 12. Final status

| Area | Status |
|---|---|
| Backend implementation | Complete for current agreed scope |
| Five-factor deterministic scoring | Implemented |
| Gemini provider integration | Implemented |
| Fairness/data-minimization rules | Implemented with regression coverage |
| Database persistence/migration | Implemented |
| API and response contract | Implemented |
| Security baseline | Implemented; production controls remain |
| Local automated tests | 55 passed, as reported |
| Deployment preparation | Documentation and Procfile added |
| Live production deployment | Pending |
| Company acceptance and form reconciliation | Pending |
| Production security/operational sign-off | Pending |

**Conclusion:** The backend is ready for company review and controlled deployment preparation. It should not be described as production-live or fully production-approved until the company completes the outstanding provisioning, security, form-contract and acceptance activities.
