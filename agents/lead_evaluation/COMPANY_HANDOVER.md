# Company Handover — Lead Interest Scoring Engine

**Repository:** https://github.com/sy28595-collab/clc-lead-interest-scoring-engine  
**API prefix:** `/api/v1`  
**Current status:** Backend implementation and local automated tests completed. Production hosting and company-side integration are not yet performed.

## 1. What the backend does

The service accepts the counselling-form payload, validates it, sends only minimized scoring-relevant fields to the configured AI provider, validates the factor evaluation, calculates the final score deterministically in Python, and returns the approved two-field response.

The score is an evidence-based interest assessment, not a calibrated probability of enrollment.

## 2. Frontend integration contract

### Endpoint

`POST /api/v1/evaluate`

### Request headers

`Content-Type: application/json`

### Request body example

```json
{
  "personal_information": {
    "full_name": "Example Candidate",
    "mobile": "9876543210",
    "email": "candidate@example.com",
    "city": "Agra",
    "state": "Uttar Pradesh",
    "gender": "Other"
  },
  "education_work": {
    "student_fresher": {
      "study_status": "graduated",
      "stream": "non_technical",
      "course_degree": "Class 12",
      "passing_year": "2024",
      "college_university": "Example College"
    }
  },
  "candidate_goals": {
    "main_goal": "get_job_in_ai_data",
    "interested_program": "generative_ai_llms",
    "joining_timeline": "within_1_month",
    "additional_question": "Please share the next batch and admission process.",
    "preferred_language": "Hindi",
    "best_time_to_call": "Evening",
    "contact_consent": true
  }
}
```

This is an illustrative payload. The frontend must send enum values exactly as listed in the API schema/README, not the human-readable labels. The `education_work` section can contain at most one of its four category objects.

### Successful response

HTTP `200`

```json
{
  "score": 85.5,
  "label": "High Intent"
}
```

The successful response contains exactly `score` and `label`. Internal factor evidence, coverage and manual-review details are not exposed.

### Error responses

| HTTP | Meaning | Frontend handling |
|---:|---|---|
| 400 | Invalid request Content-Length | Treat as malformed request |
| 413 | Request body exceeds configured limit | Reduce payload size |
| 422 | Input validation failed or no factor could be evaluated | Show validation/processable-input message; do not treat as rejection |
| 502 | Evaluation provider/service failure | Show temporary failure and allow a controlled retry |
| 503 | AI provider is not configured/available | Show service temporarily unavailable |

Do not automatically retry a request repeatedly on 502/503. Use bounded retries with backoff if retry behaviour is added.

## 3. Health checks

- `GET /health` — process liveness.
- `GET /ready` — checks database connectivity and AI provider configuration.

Use `/health` for liveness and `/ready` for readiness in the hosting platform.

## 4. Scoring rules

| Factor | Weight |
|---|---:|
| Program Interest | 25% |
| Joining Readiness | 25% |
| Career Motivation | 15% |
| Program Readiness | 10% |
| Joining Intent Signals | 25% |

The AI assesses factor-level evidence. Python computes the weighted score. Missing evidence is not converted to zero; evidence coverage below 60% triggers internal manual review. No candidate is automatically disqualified.

Age, salary, payment method, gender, contact details and counselling preferences are not scoring inputs. Graduation is not mandatory; Class 12 and non-technical candidates remain eligible.

## 5. Company actions required before production

1. Confirm the live frontend form field names, enum values and conditional branch mapping against the Pydantic request schema.
2. Approve the no-evaluable-factor response behaviour (currently HTTP 422).
3. Agree on a versioned definition of material contradictions and the manual-review workflow.
4. Provide/approve the production hosting account and deployment owner.
5. Provision managed PostgreSQL and provide its connection string through the hosting secret manager.
6. Provision the Gemini API key through the hosting secret manager and approve model, quota and billing.
7. Configure TLS/custom domain, restricted database credentials, backups and restore testing.
8. Decide authentication/authorization, CORS allowlist, rate limiting and gateway/proxy topology before public exposure.
9. Approve data retention/deletion, access control, encryption at rest and incident handling.
10. Run representative, reviewed fairness tests and acceptance tests with company-approved sample leads.

## 6. Deployment configuration

Set the following in the hosting platform; never commit production secrets:

- `APP_ENV=production`
- `DEBUG=false`
- `LLM_PROVIDER=gemini`
- `LLM_MODEL=<company-approved-model>`
- `GEMINI_API_KEY=<secret>`
- `DATABASE_URL=<managed-postgresql-url>`
- `LLM_TIMEOUT_SECONDS=30`
- `MAX_REQUEST_BODY_BYTES=65536`

The repository has a Procfile for platforms that support it. Run `python -m app.database.migrations` as a controlled release step before routing traffic. Do not use local SQLite for a multi-instance production deployment.

## 7. Acceptance checklist

- [ ] Frontend payload passes schema validation.
- [ ] Successful response has exactly two keys: `score`, `label`.
- [ ] All four education/work branches are mapped and tested.
- [ ] Missing fields do not create automatic disqualification.
- [ ] Class 12 and non-technical test profiles are included.
- [ ] Personal/financial/operational fields are excluded from evaluator input.
- [ ] Provider outage and database outage behaviour are tested.
- [ ] Readiness and liveness checks work in the deployed environment.
- [ ] Authentication, authorization, rate limiting and CORS are configured.
- [ ] Backup, retention and deletion policies are approved.
- [ ] Company signs off on score interpretation and manual-review process.

## 8. Important limitations

The backend repository does not itself provision hosting, managed PostgreSQL, secrets, company gateway controls or frontend integration. Gemini is the implemented provider; Claude is not currently implemented. The score thresholds are initial business rules and should be calibrated only after the company has reviewed historical outcomes. A score is not a guarantee that a candidate will enroll.
