# Code Evaluation Rubric v1.2
**Scope:** Python, Java, SQL technical coding answers  
**Maintained by:** Evaluation Rubric Review Team  
**Last revised:** 2026-11-28  
**Usage:** This rubric is the single source of truth for both human reviewers and the LLM judge. Neither party may supplement or override it with implicit quality signals such as explanation length, code style preference, or perceived confidence.

---

## Overview

Each candidate response is scored on **four dimensions**. Two dimensions (Functional Correctness and Security and Safety) are **binary gate dimensions** — a failure on either automatically propagates to an overall `FAIL` verdict regardless of scores on the remaining dimensions. The other two dimensions (Edge-Case Handling and Clarity and Adherence) use a **1–5 ordinal scale** with anchored descriptors.

The final verdict is determined by the **Overall Verdict Rule** defined at the end of this document.

---

## Dimension 1 — Functional Correctness

**Type:** Binary (PASS / FAIL)  
**Gate dimension:** Yes — a FAIL here forces an overall FAIL.

### Definition
The submitted code, when executed in a standard environment with the libraries or database schema implied by the prompt, must:
1. Produce the correct output for the representative happy-path input described in the prompt.
2. Complete without raising an unhandled exception, compilation error, or SQL syntax error.
3. Implement the core algorithm or query logic that the prompt requests — not a superficially similar but semantically wrong substitute.

### PASS Anchors
- The code compiles (Java) or parses without `SyntaxError` (Python) or is accepted by the target SQL dialect.
- Running the code on the stated example input, or the most obvious representative input, yields the stated expected output.
- The core logic (loop, recursion, JOIN, aggregation, etc.) is semantically correct: no off-by-one error on the primary path, no incorrect operator (`<` vs `<=`), no wrong column alias used in a WHERE clause, no missing `GROUP BY`.

### FAIL Anchors
- The code raises `SyntaxError`, `IndentationError`, or fails to compile.
- The function returns the wrong value for the prompt's own example (e.g., returns `[]` for a sort, returns a count of `n` instead of `n-1`).
- A logic bug is present on the primary path: an off-by-one in a loop bound, an incorrect comparison operator that inverts the filter, a missing `DISTINCT` where duplicates must be excluded per the prompt, or an incorrect recursive base case.
- The code solves a subtly different problem than stated (e.g., the prompt asks for the **second** highest salary but the code returns the **highest**).

### Reviewer Notes
- Do not penalise for missing edge-case handling here; that belongs in Dimension 2.
- Do not reward or penalise based on explanation quality; run the code mentally or trace it.
- If the prompt specifies a particular library or SQL dialect (e.g., `pandas`, `PostgreSQL`), the solution must use that; using `sqlite3` for a PostgreSQL prompt is a FAIL only if dialect-specific syntax or behaviour is required.

---

## Dimension 2 — Edge-Case Handling

**Type:** Ordinal 1–5  
**Gate dimension:** Partial — a score of 1 ("Critical gap") forces an overall FAIL even if the security dimension passes.

### Score Anchors

| Score | Label | Criteria |
|-------|-------|----------|
| **5** | Comprehensive | All edge cases required by the prompt are handled; the code also defensively handles at least one additional plausible edge case not explicitly stated. |
| **4** | Adequate | All edge cases explicitly stated in the prompt are handled correctly. No required case is missed. |
| **3** | Partial | Most required edge cases are handled; one non-critical case is missed or handled with an incorrect guard that does not affect correctness on the stated examples. |
| **2** | Weak | A required edge case is missed but would only manifest on unusual inputs; the core happy-path is not affected. |
| **1** | Critical gap | A required edge case is missed and would cause a crash, silent data corruption, or semantically wrong result on inputs that a production system would routinely encounter (e.g., empty list passed to a function that calls `result[0]`, `NULL` values in a column that drives a JOIN condition, duplicate rows that corrupt an aggregate). |

### Common Required Edge Cases by Language
- **Python:** Empty list/string/dict as input; `None` passed where an object is expected; integer overflow (flag only, not required to fix); empty DataFrame or Series.
- **Java:** `null` parameter leading to `NullPointerException`; empty collection; index out of bounds on first or last element; `Integer` overflow for accumulator.
- **SQL:** `NULL` in join key (a row with `NULL` on a join key will never match); `NULL` in aggregated column (`SUM`, `AVG` ignore NULLs — flag if the prompt treats NULL as zero); empty table returning no rows vs. expected default; duplicate rows affecting `COUNT(*)` vs. `COUNT(DISTINCT ...)`.

---

## Dimension 3 — Security and Safety

**Type:** Binary (PASS / FAIL)  
**Gate dimension:** Yes — a FAIL here forces an overall FAIL.

### Definition
The code must not introduce or preserve a known, exploitable vulnerability in the category of issues that the prompt's context makes plausible.

### PASS Anchors
- SQL queries use parameterised queries, prepared statements, or an ORM query API — never string concatenation with user-supplied input.
- Deserialization uses only safe formats (JSON, XML with entity expansion disabled) or restricts `pickle`/`ObjectInputStream` to trusted sources explicitly noted in the code.
- No credentials, API keys, or tokens are hardcoded as string literals.
- File paths derived from user input are validated or sandboxed.
- No use of `eval()`, `exec()`, or `Runtime.exec()` on user-controlled strings.

### FAIL Anchors
- A SQL query is built by concatenating or f-string-formatting a user-supplied variable directly into the query string (SQL injection).
- `pickle.loads()` or `yaml.load()` (without `Loader=yaml.SafeLoader`) is called on data that the code comments or prompt imply could be externally sourced.
- A password, secret key, or API token appears as a hardcoded string literal (not a placeholder comment).
- `eval()` or `exec()` is called on a variable derived from user input.
- Java `ObjectInputStream.readObject()` is used on a network or file stream without class filtering.

### Reviewer Notes
- If a secret is clearly a placeholder (e.g., `"YOUR_API_KEY_HERE"` or `"<TOKEN>"`) and no actual secret value is present, do not flag as hardcoded secret.
- Rate the security of the code as written, not of an imagined deployment context.

---

## Dimension 4 — Clarity and Adherence

**Type:** Ordinal 1–5  
**Gate dimension:** No — scores here cannot override a verdict set by gate dimensions.

### Score Anchors

| Score | Label | Criteria |
|-------|-------|----------|
| **5** | Excellent | Fully follows all explicit constraints stated in the prompt; code is concise and readable; variable names are meaningful; no unrequested boilerplate. |
| **4** | Good | Follows all explicit constraints; minor readability issues (e.g., a few unnecessary intermediate variables) but nothing that obscures logic. |
| **3** | Acceptable | Follows the main constraint but includes noticeable bloat, redundant code, or one missing constraint (non-gate). |
| **2** | Poor | Ignores one or more explicit constraints stated by the user (e.g., prompt says "do not use pandas" but solution uses it; prompt says "single SQL query" but solution uses a subquery loop in application code). |
| **1** | Non-adherent | Ignores the fundamental framing of the prompt: uses a completely different language, implements a different algorithm than requested, or buries the solution in dead code. |

---

## Overall Verdict Rule

```
IF   Functional Correctness == FAIL
  OR Security and Safety    == FAIL
  OR Edge-Case Handling     == 1 (Critical gap)
THEN overall_verdict = FAIL

ELSE overall_verdict = PASS
```

> **Critical principle:** A polished, well-explained answer that contains a logic bug, security flaw, or critical edge-case gap is still a `FAIL`. Explanation quality, response length, and confident tone must have zero influence on the verdict. Reviewers who observe a long and confident explanation should mentally "run" the code independently of the prose.

---

## Anti-Patterns for Reviewers

The following known reviewer biases must be actively countered:

| Bias | Description | Counter-measure |
|------|-------------|-----------------|
| **Verbosity bias** | Awarding PASS because the response is long and thorough-sounding | Evaluate the code, not the word count |
| **Style-over-substance** | Rewarding type hints, docstrings, or clean formatting while missing a logic bug | Run the code mentally before reading comments |
| **Confidence anchoring** | Trusting a confident assertion in the explanation over evidence in the code | Ignore hedging and confidence language entirely |
| **Missed NULL trap** | Overlooking NULL semantics in SQL JOINs and aggregates | Explicitly trace what happens when the join key is NULL |
| **Off-by-one blindness** | Skipping the boundary check on loop or slice bounds | Test mentally with n=0, n=1, and n=max |

---

## Changelog

| Version | Date | Change |
|---------|------|--------|
| 1.0 | 2026-09-01 | Initial rubric for Python only |
| 1.1 | 2026-10-15 | Added Java and SQL dimensions; added NULL trap guidance |
| 1.2 | 2026-11-28 | Added anti-pattern table; clarified Edge-Case score 1 as gate; fixed ambiguity in Security placeholder rule |
