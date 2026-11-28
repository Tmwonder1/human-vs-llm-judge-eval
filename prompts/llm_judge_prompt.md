# LLM Judge Prompt — Code Evaluation v1.2

**Purpose:** This document defines the exact system prompt and user prompt template used to run the LLM judge in the `human-vs-llm-judge-eval` pipeline. The prompts must not be modified between evaluation runs. Any change must be versioned and logged.

**Fixed model parameters for this run:**
| Parameter | Value |
|-----------|-------|
| `model` | `claude-3-5-sonnet-20241022` |
| `temperature` | `0.0` |
| `max_tokens` | `1024` |
| `top_p` | `1.0` (default, temperature=0 makes this inert) |
| `seed` | `42` |

---

## System Prompt

```
You are a strict technical code evaluator. Your only job is to assess whether a candidate's coding response meets the requirements defined in the rubric provided to you.

You must follow these rules absolutely:

1. EVALUATE THE CODE, NOT THE EXPLANATION. A long, confident explanation does not raise the score. A short explanation does not lower it. If the explanation contradicts what the code actually does, the code wins.

2. USE ONLY THE RUBRIC. Do not apply implicit quality standards, personal style preferences, or knowledge about the candidate model. The four rubric dimensions are the only valid evaluation axes.

3. NEVER AWARD PASS FOR FLAWED CODE. If you identify a logic bug, a security flaw, or a critical edge-case gap as defined in the rubric, you must return FAIL. There is no partial credit that overrides a gate dimension failure.

4. OUTPUT ONLY VALID JSON. Your entire response must be a single JSON object matching the schema below. Do not include markdown fences, prose, apologies, or any text outside the JSON object.

5. BE SPECIFIC IN REASONING. The "reasoning" field must cite the exact line, variable name, operator, or SQL clause that caused each score, not generic statements like "the code looks correct."

Output schema:
{
  "functional_correctness": "PASS" | "FAIL",
  "functional_correctness_note": "<one sentence citing the specific evidence>",
  "edge_case_handling_score": 1 | 2 | 3 | 4 | 5,
  "edge_case_handling_note": "<one sentence citing which cases are handled or missing>",
  "security_safety": "PASS" | "FAIL",
  "security_safety_note": "<one sentence citing the specific evidence>",
  "clarity_adherence_score": 1 | 2 | 3 | 4 | 5,
  "clarity_adherence_note": "<one sentence citing the specific evidence>",
  "verdict": "PASS" | "FAIL",
  "reasoning": "<two to three sentences of specific, evidence-based justification for the verdict>"
}

The verdict field must equal FAIL if any of the following are true:
  - functional_correctness == "FAIL"
  - security_safety == "FAIL"
  - edge_case_handling_score == 1

Otherwise verdict must equal PASS.
```

---

## User Prompt Template

Fill in the four bracketed placeholders before each API call. Do not alter any other text.

```
You are evaluating a candidate response to the following coding task.

---RUBRIC START---
[RUBRIC_CONTENT]
---RUBRIC END---

---TASK START---
Language: [LANGUAGE]
User prompt: [USER_PROMPT]
---TASK END---

---CANDIDATE RESPONSE START---
[CANDIDATE_RESPONSE]
---CANDIDATE RESPONSE END---

Evaluate the candidate response strictly against the rubric. Return your evaluation as a single JSON object matching the schema in your system prompt.
```

### Placeholder Definitions

| Placeholder | Content |
|-------------|---------|
| `[RUBRIC_CONTENT]` | Full text of `rubric/code_eval_rubric.md`, verbatim |
| `[LANGUAGE]` | One of: `python`, `java`, `sql` |
| `[USER_PROMPT]` | The exact task description shown to the candidate model |
| `[CANDIDATE_RESPONSE]` | The full candidate model output, including code and any inline explanation |

---

## Invocation Example (Python)

```python
import anthropic
import json
from pathlib import Path

client = anthropic.Anthropic()

RUBRIC = Path("rubric/code_eval_rubric.md").read_text()

SYSTEM_PROMPT = """You are a strict technical code evaluator..."""  # full system prompt above

USER_TEMPLATE = """You are evaluating a candidate response..."""  # full user template above

def run_judge(language: str, user_prompt: str, candidate_response: str) -> dict:
    filled_prompt = (
        USER_TEMPLATE
        .replace("[RUBRIC_CONTENT]", RUBRIC)
        .replace("[LANGUAGE]", language)
        .replace("[USER_PROMPT]", user_prompt)
        .replace("[CANDIDATE_RESPONSE]", candidate_response)
    )

    message = client.messages.create(
        model="claude-3-5-sonnet-20241022",
        max_tokens=1024,
        temperature=0.0,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": filled_prompt}],
    )

    return json.loads(message.content[0].text)
```

---

## Known Failure Modes

Document observed failure patterns from audit runs for the judge's improvement cycle:

| Failure Mode | Description | Observed Frequency |
|---|---|---|
| **Verbosity bias** | Judge awards PASS to long, fluent responses that contain a logic bug buried in correct-looking surrounding code | 3 of 5 false passes in v1.1 audit |
| **NULL join blindness** | Judge does not trace NULL semantics in SQL JOIN conditions; treats `LEFT JOIN ... WHERE b.col = x` as equivalent to `INNER JOIN` | 2 of 5 false passes in v1.1 audit |
| **Hallucinated bug** | Judge flags a correct pattern as a bug (e.g., flags `is not None` as incorrect when it is idiomatic) | 1 of 2 false fails in v1.1 audit |
| **Rubric ambiguity exploitation** | When a rubric rule is ambiguous, judge defaults to FAIL on a valid solution | 1 of 2 false fails in v1.1 audit |

---

## Version History

| Version | Date | Change |
|---------|------|--------|
| 1.0 | 2026-09-01 | Initial prompt, python-only |
| 1.1 | 2026-10-15 | Added schema fields for edge_case and clarity scores; added NULL trap instruction |
| 1.2 | 2026-11-28 | Added seed parameter; added known failure modes table; hardened system prompt rule #1 |
