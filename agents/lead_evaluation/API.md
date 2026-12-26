# Lead Evaluation API

Scores a counselling form submission for interest and readiness to join. The score is an assessment of the evidence in the form. It is not a probability of enrolment.

| | |
|---|---|
| Local base URL | `http://127.0.0.1:8200` |
| Live base URL | To be added after deployment |
| Interactive docs | `<base URL>/docs` |

## Call it from a server, not the browser

The request contains personal details and the endpoint code shows no login or key check. Send the form to your own backend (for example a Next.js route handler) and call this API from there. Do not show the score to the candidate.

## Evaluate a lead

`POST /api/v1/evaluate`

```json
{
  "personal_information": {
    "full_name": "Test Candidate",
    "email": "test.candidate@example.com",
    "city": "Noida",
    "state": "Uttar Pradesh"
  },
  "education_work": {
    "student_fresher": {
      "study_status": "Final year",
      "stream": "Computer Science",
      "course_degree": "B.Tech",
      "passing_year": "2027"
    }
  },
  "candidate_goals": {
    "main_goal": "get_job_in_ai_data",
    "interested_program": "ai_agents_automation",
    "joining_timeline": "within_1_month",
    "additional_question": "Does the program include real projects and placement support?",
    "contact_consent": true
  }
}
```

### Response

The values below are only an illustration.

```json
{
  "score": 78.5,
  "label": "Interested"
}
```

| Field | Values |
|---|---|
| `score` | Number from 0 to 100 |
| `label` | `High Intent`, `Interested`, `Moderate Intent` or `Low Intent` |

## Request fields

Only `candidate_goals` is required. **Field names must match exactly: any extra or misspelled field is rejected with a 422 error.**

### `candidate_goals` (required)

| Field | Required | Allowed values |
|---|---|---|
| `main_goal` | Yes | `get_job_in_ai_data`, `higher_salary_better_role`, `start_earning_restart_career`, `learn_new_skill`, `freelancing_grow_business` |
| `interested_program` | Yes | `data_science_ai`, `machine_learning`, `generative_ai_llms`, `ai_agents_automation`, `data_analytics`, `python_with_ai`, `digital_marketing_ai`, `not_sure` |
| `joining_timeline` | Yes | `immediately`, `within_1_month`, `1_to_3_months`, `just_exploring` |
| `additional_question` | No | Text, up to 5,000 characters |
| `preferred_language` | No | Text |
| `best_time_to_call` | No | Text |
| `contact_consent` | No | `true` or `false` |

### `personal_information` (optional)

All fields are optional text: `full_name`, `mobile`, `email` (must be a valid address), `city`, `state`, `gender`.

### `education_work` (optional)

Send **only one** of these groups. All fields inside them are optional text, including years and salary.

| Group | Fields |
|---|---|
| `student_fresher` | `study_status`, `stream`, `course_degree`, `passing_year`, `college_university` |
| `working_professional` | `highest_qualification`, `work_category`, `job_role`, `company`, `experience`, `current_salary` |
| `homemaker_career_restart` | `highest_qualification`, `career_break` |
| `business_freelancer` | `work_description`, `business_name`, `highest_qualification` |

Leave out optional fields the candidate did not fill in, or send `null`. An empty string in `email` is rejected.

## Errors

| Status | Meaning | What to do |
|---|---|---|
| 422 | A field is missing, misspelled or has a value that is not allowed, or there was not enough information to score | Read `detail` and fix the request |
| 502 | The evaluation failed, for example because the AI service returned an error | Keep the lead and try again later |
| 503 | No AI provider is configured on the API server | Set the AI provider and key on the server |

Always save the form submission before calling this API, so that a failed evaluation never loses a lead.

## Example (server-side)

```ts
export async function evaluateLead(lead: unknown) {
  const res = await fetch(`${process.env.LEAD_API_URL}/api/v1/evaluate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(lead),
  });
  if (!res.ok) {
    throw new Error(`Lead evaluation failed: ${res.status}`);
  }
  return (await res.json()) as { score: number; label: string };
}
```
