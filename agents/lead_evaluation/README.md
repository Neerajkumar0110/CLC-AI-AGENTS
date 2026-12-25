# Company Lead Interest Scoring Engine

**Project type:** AI-powered backend evaluation engine  
**Specification version:** 1.0  
**Implementation status:** Backend implemented; automated tests and local Gemini integration verified. Production readiness still requires company-form contract confirmation, representative fairness evaluation, security review and deployment validation.

## 1. Overview

The Company Lead Interest Scoring Engine evaluates candidates who submit the company's counselling form for training programs. Its objective is to assess **combined program interest and joining intent/readiness** using evidence supplied by the candidate.

The score is an evidence-based interest assessment. It is **not a calibrated probability of enrollment**. Predictive enrollment probabilities would require historical enrollment outcomes and calibration.

The engine is an independent project. It must not modify or depend on the separate Sales AI Agent or other Lead Evaluation Engine projects.

## 2. Core objectives

- Assess genuine interest in the candidate's selected program relative to their stated goal.
- Assess joining readiness and evidence of enrollment intent.
- Apply consistent, approved scoring rubrics.
- Avoid unsupported assumptions and unfair penalties.
- Distinguish missing evidence from low scores.
- Use an LLM for qualitative factor assessment and Python for deterministic final scoring.
- Support more than one LLM provider without changing the core scoring rules.
- Expose a reusable FastAPI endpoint to the company's frontend.

## 3. Technology and provider strategy

| Area | Planned technology |
|---|---|
| Language | Python |
| API | FastAPI |
| Validation | Pydantic |
| Initial LLM | Google Gemini |
| Future LLM | Anthropic Claude |
| Scoring | Deterministic Python module |
| Development database | SQLite |
| Production database compatibility | PostgreSQL |
| Tests | pytest |
| API documentation | FastAPI OpenAPI / Swagger |

### Provider independence

The application must not be Gemini-only. A common provider interface and provider factory will isolate provider-specific code. Gemini will be used first for development and testing. Claude can be added for company deployment.

Example configuration:

```env
LLM_PROVIDER=gemini
```

Future configuration:

```env
LLM_PROVIDER=claude
```

Both adapters must return the same validated internal evaluation schema. Provider switching must not change the business rubrics, factor weights, scoring calculator, labels, input contract, or company response contract. Provider outputs must be compared on a shared test dataset before production use; identical behaviour must not be assumed.

## 4. Counselling form input

The backend receives the complete counselling form payload. The exact request is divided into four logical sections.

### 4.1 Personal information

- Full name
- Mobile number (form displays +91)
- Email
- City
- State
- Gender (Male, Female, Other)

These fields are for candidate records and counselling operations. They are excluded from AI scoring input.

### 4.2 Education and work

The form has four conditional branches.

**Student / Fresher**
- Current status
- Study status: still studying / graduated
- Stream: technical / non-technical
- Course or degree
- Passing year
- College or university

**Working Professional**
- Highest qualification: technical graduate / non-technical graduate
- Work category: technical / non-technical
- Job role
- Company
- Experience
- Current salary (as entered in the form)

**Homemaker / Career Restart**
- Highest qualification: technical graduate / non-technical graduate / not a graduate
- Career break: less than 1 year / 1–3 years / 3–5 years / 5+ years

**Business / Freelancer**
- Work description
- Business/brand name (optional)
- Highest qualification: technical graduate / non-technical graduate / not a graduate

Conditional validation must follow the selected current-status branch. Exact dropdown options for passing year and work experience must be confirmed from the live form before implementing strict enums; do not invent options.

### 4.3 Candidate goals

**Main goal (single-select):**

| API value | Form option |
|---|---|
| `get_job_in_ai_data` | Get a job in AI / Data |
| `higher_salary_better_role` | Higher salary / better role |
| `start_earning_restart_career` | Start earning / restart career |
| `learn_new_skill` | Learn a new skill |
| `freelancing_grow_business` | Freelancing / grow my business |

**Interested program (exactly one selection):**

| API value | Form option |
|---|---|
| `data_science_ai` | Data Science & AI |
| `machine_learning` | Machine Learning |
| `generative_ai_llms` | Generative AI & LLMs |
| `ai_agents_automation` | AI Agents & Automation |
| `data_analytics` | Data Analytics |
| `python_with_ai` | Python with AI |
| `digital_marketing_ai` | Digital Marketing with AI |
| `not_sure` | Not sure — please guide me |

`interested_program` is a single enum/string, **not an array**.

**Joining timeline:**

| API value | Form option |
|---|---|
| `immediately` | Immediately |
| `within_1_month` | Within 1 month |
| `1_to_3_months` | In 1–3 months |
| `just_exploring` | Just exploring |

Other goal-section fields:
- Preferred language for the call
- Best time to call
- Additional question / free-text question
- Contact consent checkbox

Preferred language, calling time and contact consent are operational fields, not scoring factors. Consent must be handled according to the company's contact policy; absence of consent must not be converted into a low interest score.

### 4.4 Counselling preferences

Language and call-time preferences are retained for counselling operations only. They must not affect scores or labels.

## 5. Evaluation factors and approved weights

The engine evaluates five factors. Each evaluated factor receives a score from 0 to 10; decimal scores are allowed.

| Factor | Weight | What it measures |
|---|---:|---|
| Program Interest | 25% | Relevance between the main goal and the one selected program |
| Joining Readiness | 25% | Candidate's stated joining timeline |
| Career Motivation | 15% | Current situation in relation to the candidate's stated career goal |
| Program Readiness | 10% | Educational preparation and relevant background in the selected-program context |
| Joining Intent Signals | 25% | Evidence in the candidate's additional question/free-text answer |
| **Total** | **100%** | |

### 5.1 Program Interest — 25%

Assess the relevance between the candidate's main goal and selected program.

| Score anchor | Meaning |
|---:|---|
| 10 | Very Strong relevance |
| 8 | Strong relevance |
| 6 | Moderate relevance |
| 4 | Limited relevance |
| 2 | Very Limited relevance |

Rules:
- Assess goal and selected program together; do not give a fixed bonus merely for choosing a particular program.
- No goal is automatically inferior.
- `not_sure` must not automatically receive a low score. Evaluate other available evidence or mark the factor `not_evaluated` if evidence is insufficient.
- AI must provide a reason and supporting evidence.

### 5.2 Joining Readiness — 25%

The approved mapping is:

| Joining timeline | Score |
|---|---:|
| Immediately | 10 |
| Within 1 month | 8 |
| In 1–3 months | 5 |
| Just exploring | 2 |

A missing timeline is `not_evaluated`, not zero. The score reflects the stated timeline and is not a promise of enrollment.

### 5.3 Career Motivation — 15%

Assess the candidate's current situation in relation to their stated career goal. Candidate categories include Student/Fresher, Working Professional, Homemaker/Career Restart, and Business/Freelancer.

| Score anchor | Meaning |
|---:|---|
| 10 | Very clear career objective and strong motivation |
| 8 | Clear objective and positive motivation |
| 6 | Reasonably clear objective |
| 4 | Limited clarity about career direction |
| 2 | Very limited motivation evidence |

No employment category automatically receives a bonus or penalty. Missing information is not zero.

### 5.4 Program Readiness — 10%

Assess educational preparation and relevant background in the context of the selected program.

| Score anchor | Meaning |
|---:|---|
| 10 | Very strong relevant preparation |
| 8 | Strong preparation |
| 6 | Moderate preparation with some learning gaps |
| 4 | Limited preparation; significant foundational learning required |
| 2 | Very limited relevant preparation |

Graduation is not mandatory. Class 12 and non-technical candidates must not automatically receive low scores. A technical background or higher qualification does not automatically earn bonus points. Missing information is not zero.

### 5.5 Joining Intent Signals — 25%

Assess the answer to the form question “Anything you want to ask?” for evidence of joining, admission or enrollment intent.

| Score anchor | Meaning |
|---:|---|
| 10 | Strong, specific evidence of joining/enrollment intent |
| 8 | Clear joining-related interest and serious questions |
| 6 | Genuine interest, but joining intent is not fully clear |
| 4 | General curiosity with limited joining-related evidence |
| 2 | Very limited evidence of joining intent |

Questions about fees, admission, duration, batches, placement, course structure and enrollment may be evidence. They do not automatically guarantee a high score. Do not reward answer length. Generic questions are not automatically high-scoring. An empty answer is `not_evaluated`, not zero.

## 6. Fairness rules: what must NOT reduce a score

The engine must not lower a candidate's interest score based on the following attributes alone:

- **Age:** Not a scoring factor. Candidates of any age, including 50+, may apply.
- **Education level:** Graduation is not compulsory; Class 12 candidates are eligible. Higher qualifications do not automatically earn more points.
- **Technical/non-technical background:** Technical candidates receive no automatic bonus; non-technical candidates receive no automatic penalty.
- **Employment category:** Student/Fresher, Working Professional, Homemaker/Career Restart, and Business/Freelancer receive no category-based automatic bonus or penalty.
- **Experience:** Years of experience are contextual only; neither a fresher nor an experienced candidate is automatically rewarded or penalized.
- **Career break:** Duration, including 5+ years, is context only and is not evidence of low joining intent.
- **Salary:** Current salary is retained for internal counselling context only. It is excluded from AI scoring input and final interest score. Do not infer payment ability, willingness to pay, seriousness or joining intent from salary.
- **Payment method:** Full payment, EMI, financial assistance or undecided status must not affect interest scoring. Payment method is excluded from the evaluator.
- **Personal/operational fields:** Name, phone, email, city, state, gender, preferred language, call time and contact consent must not affect scoring.
- **Missing information:** Never automatically convert missing evidence to zero.

There are currently **no automatic disqualification rules**. All candidates continue through evaluation. No disqualification may be inferred from age, degree level, employment status, career break, salary, payment method or missing information.

## 7. AI evaluator input boundary

The API accepts the complete form payload, but the evaluator receives only information needed for the five approved factors.

Expected scoring-relevant fields may include:
- Main goal
- One selected program
- Joining timeline
- Current status/category
- Relevant work category and job role
- Relevant education, study status, stream and course/degree
- Experience or career context where supplied and relevant
- Additional question text

Explicit exclusions from the AI evaluator:
- Name, mobile, email, city, state and gender
- Current salary
- Payment method
- Preferred language and calling time
- Contact consent

The AI evaluator must not receive excluded fields through a hidden or nested payload. Data minimization should be enforced when constructing the evaluator request.

## 8. Missing information and evaluation status

Each factor must have an explicit internal status, at minimum:
- `evaluated`
- `not_evaluated`
- `uncertain`

Only evidence-supported factor scores with status `evaluated` participate in the final score. A missing factor is not assigned zero. If evidence is insufficient, the factor must be `not_evaluated`. Uncertainty and manual-review reasons must be retained internally.

## 9. Evidence coverage and manual review

Evidence coverage is based on the total weights of evaluated factors:

`evidence_coverage = sum(weight of evaluated factors) / 100 * 100`

If coverage is **below 60%**, flag the evaluation for internal manual review. This is not rejection or disqualification. The company-facing response remains limited to `score` and `label`.

## 10. Contradictory answers

The AI must identify and document contradictions with their supporting answers/evidence. The affected factor may be marked `uncertain` or `not_evaluated` as appropriate. Serious or material contradictions trigger internal manual review. The system must not silently resolve conflicts or invent an answer. Contradictions do not automatically disqualify a candidate.

The detailed operational definition of “serious/material” should be validated during testing and documented as a versioned rule before production.

## 11. Deterministic final score calculation

The LLM returns factor-level evaluations. Python calculates the final score; the LLM must not calculate or override it.

Let `s_i` be a factor score from 0 to 10 and `w_i` its approved percentage weight. Include only factors whose status is `evaluated`.

`final_score = (sum(s_i * w_i) / sum(w_i)) * 10`

Round the final score to one decimal place.

For complete evidence, the denominator is 100. For missing factors, the denominator is the sum of evaluated weights only; missing factors are not treated as zero.

Example with all five factors:

| Factor | Score | Weight |
|---|---:|---:|
| Program Interest | 9 | 25 |
| Joining Readiness | 8 | 25 |
| Career Motivation | 8 | 15 |
| Program Readiness | 8 | 10 |
| Joining Intent Signals | 9 | 25 |

`final_score = (9*25 + 8*25 + 8*15 + 8*10 + 9*25) / 100 * 10 = 85.0`

Example with only Program Interest (9) and Joining Readiness (8) evaluated:

`final_score = (9*25 + 8*25) / 50 * 10 = 85.0`

Coverage is 50%, so manual review is flagged. This score is based on the available evaluated evidence and must be interpreted alongside internal coverage/review information.

If no factor can be evaluated, the current API returns HTTP 422 because a defensible score and label cannot be generated. The company must approve the frontend message and operational handling for this edge case; do not silently invent a numeric score or classify the candidate as zero intent.

## 12. Initial labels

| Final score | Label |
|---:|---|
| 80–100 | High Intent |
| 65–79.99 | Interested |
| 45–64.99 | Moderate Intent |
| Below 45 | Low Intent |

Operational meanings:
- **High Intent:** Strong program interest and clear joining readiness.
- **Interested:** Genuine program interest and positive joining signals.
- **Moderate Intent:** Some interest, but joining intention/readiness is uncertain.
- **Low Intent:** Limited demonstrated interest or primarily exploratory behaviour.

These are initial thresholds and may be calibrated later using actual company outcomes. A label is not a guarantee of enrollment. The no-evaluated-factors edge case currently returns HTTP 422 and requires company approval of the frontend message and operational handling before production.

## 13. Contradictions, confidence and auditability

Use evidence coverage rather than subjective LLM confidence as the approved coverage/reliability measure. Store factor statuses, evidence, reasons, contradictions, coverage and manual-review reasons. Do not present an LLM-generated confidence score as a substitute for evidence coverage.

Retain provider/model, prompt version, scoring-ruleset version and evaluation timestamp to support audit and reproducibility.

## 14. Company API contract

Planned endpoint:

`POST /api/v1/evaluate`

The frontend sends the complete validated counselling form JSON. The backend validates it, constructs and persists a minimized scoring payload, calls the configured provider with that minimized payload, validates its structured output, calculates the score and label in Python, stores internal evaluation details, and returns the company response.

The successful company-facing response must contain **exactly two fields**:

```json
{
  "score": 85.5,
  "label": "High Intent"
}
```

Do not expose factor scores, evidence, coverage, contradictions, manual-review flags, provider details or internal audit data in the successful response.

Health/liveness endpoint: `GET /health`  
Readiness endpoint: `GET /ready` (checks database connectivity and AI provider configuration).  
Interactive API documentation: `/docs`

Error response behaviour and the no-evaluated-factors case must be specified and tested separately while preserving the successful response contract.

## 15. Internal data retention

The internal database may retain:
- Minimized scoring input JSON (not the full original form or direct personal identifiers)
- Individual factor scores and statuses
- Reasons and supporting evidence
- Missing/uncertain factors
- Evidence coverage
- Contradictions and manual-review reasons/status
- Final score and label
- Provider and model identifiers
- Prompt and scoring-ruleset versions
- Evaluation timestamp and evaluation history

Use access controls and secure handling for personal information. Keep personally identifying information out of the LLM payload wherever possible.

## 16. Proposed backend structure

```text
company-lead-interest-scoring-engine/
├── app/
│   ├── main.py
│   ├── api/
│   │   └── routes.py
│   ├── schemas/
│   │   ├── input_schema.py
│   │   ├── ai_output_schema.py
│   │   └── response_schema.py
│   ├── ai/
│   │   ├── evaluator.py
│   │   ├── prompts.py
│   │   ├── base.py
│   │   ├── provider_factory.py
│   │   └── providers/
│   │       ├── base_provider.py
│   │       ├── gemini_provider.py
│   │       └── claude_provider.py
│   ├── scoring/
│   │   ├── weights.py
│   │   ├── calculator.py
│   │   └── label_generator.py
│   ├── services/
│   │   └── evaluation_service.py
│   └── database/
│       ├── models.py
│       ├── db.py
│       └── repository.py
├── tests/
│   ├── test_input_schema.py
│   ├── test_ai_evaluator.py
│   ├── test_scoring.py
│   ├── test_api.py
│   └── test_provider_factory.py
├── .env.example
├── .gitignore
├── requirements.txt
├── pytest.ini
└── README.md
```

This is a proposed modular structure and can be refined without changing approved business rules.

## 17. Testing requirements

### Input validation
- Valid submissions for all four current-status branches
- Invalid enum values and malformed payloads
- Missing optional fields
- Conditional field validation
- Exactly one selected program
- Form/API mapping and unknown-field policy

### Scoring
- All factors evaluated
- Each factor missing individually and in combinations
- Decimal factor values and score bounds
- Correct weighted result and one-decimal rounding
- Evidence coverage calculation
- Label boundary values
- No-evaluated-factor edge case

### Fairness and exclusions
- Class 12 candidates
- Technical and non-technical backgrounds
- Freshers and experienced professionals
- Homemakers and career restart candidates
- Long career breaks
- Different ages
- Different salary values
- Different payment methods
- Personal and counselling fields varied while scoring payload remains unchanged

### AI evaluation
- Strong and weak evidence
- `not_sure` program selection
- Empty additional question
- Generic versus specific questions
- Insufficient evidence
- Contradictory statements
- Invalid or out-of-range provider output

### Provider and API
- Gemini adapter and provider factory
- Claude adapter when implemented
- Shared structured output validation
- Provider timeout/failure handling
- Database failure handling
- Exact successful response keys
- Duplicate submission behaviour
- Security, privacy and access controls

## 18. Development roadmap

1. Finalize README and versioned business specification.
2. Set up repository, local environment and project structure.
3. Implement Pydantic input and AI output schemas.
4. Implement provider interface and provider factory.
5. Integrate Gemini for initial development/testing.
6. Implement AI evaluator and versioned prompts.
7. Implement deterministic factor scoring, coverage and labels.
8. Integrate FastAPI endpoints and service layer.
9. Add database persistence and evaluation history.
10. Add unit, integration, fairness and failure tests.
11. Validate Gemini behaviour against a representative test dataset.
12. Add Claude adapter and compare provider outputs before company deployment.
13. Prepare security, monitoring and production deployment.

## 19. Non-negotiable business principles

1. Evaluate combined program interest and joining intent/readiness.
2. Do not automatically disqualify candidates.
3. Do not use age as a penalty.
4. Graduation is not mandatory; Class 12 candidates are eligible.
5. Do not automatically penalize non-technical candidates.
6. Do not automatically reward/penalize employment category, experience or career-break duration.
7. Exclude salary and payment method from scoring.
8. Exclude personal and operational information from scoring.
9. Missing evidence is not zero.
10. AI evaluates factors; Python calculates the final score.
11. Apply only the approved factor weights and rubrics.
12. Record contradictions and supporting evidence; do not silently resolve them.
13. Coverage below 60% triggers internal manual review, not rejection.
14. Successful company API response contains exactly `score` and `label`.
15. Keep the core system provider-independent.

## 20. Completion criteria

The engine is ready for company evaluation when input validation, all five factor rubrics, provider abstraction, Gemini evaluation, deterministic scoring, evidence coverage, manual-review rules, contradiction handling, labels, database persistence, exact API response contract, automated tests and security/privacy checks have been implemented and validated.

**Project goal:** Build a reusable, fair, evidence-based and provider-independent backend engine that evaluates company counselling form submissions and returns a consistent lead interest score and label through an API.


## 21. Current implementation and local setup

The repository currently includes the FastAPI application, Pydantic request and AI-output schemas, Gemini provider adapter, provider factory, deterministic scoring, database persistence and automated tests.

### Run locally

1. Create and activate a Python virtual environment.
2. Install dependencies:

```powershell
pip install -r requirements.txt
```

3. Copy `.env.example` to `.env` and configure `LLM_PROVIDER`, `LLM_MODEL`, `GEMINI_API_KEY` and `DATABASE_URL`. Keep `.env` private; never commit API keys.
4. Apply the database schema migration:

```powershell
python -m app.database.migrations
```

5. Start the API:

```powershell
uvicorn app.main:app --reload --port 8010
```

6. Open `http://127.0.0.1:8010/docs` for Swagger documentation.

### Database migration

The migration command is safe to rerun. It creates missing tables and adds missing evaluation metadata columns to an existing `lead_evaluations` table without deleting existing records. It currently handles the metadata columns `provider_name`, `model_name`, `prompt_version` and `ruleset_version`.

### Automated tests

Run:

```powershell
python -m pytest -v
python -m pytest --cov=app --cov-report=term-missing
```

The test suite includes scoring boundaries, missing-evidence handling, evaluator-payload exclusions, API response shape, API validation/failure behaviour, readiness checks and database migration idempotency.

### Production deployment preparation

The repository includes a `Procfile` for platforms that support Procfile-based Python web services:

```text
web: uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

Configure these environment variables in the hosting platform's secret/configuration dashboard (do not commit production values):

| Variable | Production guidance |
|---|---|
| `APP_ENV` | `production` |
| `DEBUG` | `false` |
| `LLM_PROVIDER` | `gemini` |
| `LLM_MODEL` | Approved Gemini model identifier |
| `GEMINI_API_KEY` | Store as a secret |
| `DATABASE_URL` | Managed PostgreSQL connection URL |
| `LLM_TIMEOUT_SECONDS` | `30` initially; tune from observed latency |
| `MAX_REQUEST_BODY_BYTES` | `65536` unless the company approves another limit |

Use `/health` as a liveness check and `/ready` as a readiness check after database and provider configuration. Run the database migration as a controlled release/deployment step before routing production traffic:

```bash
python -m app.database.migrations
```

Do not use the local SQLite database for a multi-instance production deployment. Configure managed PostgreSQL, backups, restricted database credentials, TLS, secret rotation and a documented retention/deletion policy. Keep authentication/authorization and rate limiting behind the company's approved gateway or implement them after the deployment topology is confirmed.

### Current limitations before production

- Gemini is the implemented provider; Claude is not yet implemented.
- The no-evaluable-factor case currently returns HTTP 422; the company must approve this error behaviour.
- The detailed meaning of a material contradiction needs a versioned operational rule.
- Fairness tests verify input exclusions and schema acceptance. Model-output fairness still requires a representative, reviewed candidate dataset.
- The request schema and exact live counselling form fields must be reconciled before frontend integration.
- Authentication and authorization strategy must be agreed with the company before public exposure. Rate limiting should be enforced at the company gateway or deployment edge, or implemented after expected traffic and proxy topology are confirmed. A retention/deletion policy, production secrets management, encrypted storage/backups and deployment hardening remain required.
