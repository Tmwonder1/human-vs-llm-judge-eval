# Agreement Report — Human vs LLM Judge

> **Generated:** 2026-11-28 22:52:57  
> **Dataset:** `dataset/eval_comparison.json` — 25 cases  
> **Judge model:** claude-3-5-sonnet-20241022 (temperature=0.0)

---

## 1. Confusion Matrix

*Positive class = FAIL (catching real code bugs is the safety-critical direction).*

| | **Judge: FAIL** | **Judge: PASS** | **Row total** |
|---|---|---|---|
| **Human: FAIL** | 7 (TP) | 5 (FN) | 12 |
| **Human: PASS** | 2 (FP) | 11 (TN) | 13 |
| **Col total**   | 9 | 16 | 25 |

---

## 2. Summary Metrics

| Metric | Value | Interpretation |
|---|---|---|
| Raw agreement | **72.0%** | % of cases where human and judge agreed |
| Cohen's kappa | **0.434** | Agreement corrected for chance; ≥0.80 = strong, 0.60–0.79 = moderate |
| Fail recall   | **0.583** (58.3%) | Of all real failures, % the judge correctly caught |
| Fail precision | **0.778** (77.8%) | Of all judge FAILs, % that were genuine failures |
| False passes (FN) | **5** | Real bugs the judge missed — most dangerous error type |
| False fails (FP)  | **2** | Valid answers the judge wrongly rejected |

### Cohen's Kappa Calculation

```
p_o (observed agreement) = (7 + 11) / 25 = 0.7200
p(human=FAIL) = 0.4800   p(human=PASS) = 0.5200
p(judge=FAIL) = 0.3600   p(judge=PASS) = 0.6400
p_e (chance agreement) = (0.4800 × 0.3600) + (0.5200 × 0.6400) = 0.5056
kappa = (p_o - p_e) / (1 - p_e) = (0.7200 - 0.5056) / (1 - 0.5056) = 0.4337
```

---

## 3. Disagreement Breakdown by Language

| Language | Total cases | Agreements | Disagreements | False passes | False fails |
|---|---|---|---|---|---|
| `java` | 8 | 8 | 0 | 0 | 0 |
| `python` | 9 | 6 | 3 | 3 | 0 |
| `sql` | 8 | 4 | 4 | 2 | 2 |

---

## 4. Disagreement Breakdown by Root Cause

| Root cause tag | Count | Description |
|---|---|---|
| `missed_edge_case` | 3 | Judge accepted code that crashes or returns wrong results on a required edge case |
| `missed_security_flaw` | 2 | Judge accepted code with a SQL injection or unsafe deserialization vulnerability |
| `hallucinated_bug` | 1 | Judge flagged a valid code pattern as a bug that it is not |
| `unclear_rubric` | 1 | Rubric ambiguity caused the judge to FAIL a compliant solution |

---

## 5. All Disagreement Cases

| Case ID | Language | Disagreement type | Root cause | Human verdict | Judge verdict |
|---|---|---|---|---|---|
| EVAL-002 | `python` | `false_pass` | `missed_edge_case` | FAIL | PASS |
| EVAL-007 | `python` | `false_pass` | `missed_security_flaw` | FAIL | PASS |
| EVAL-009 | `python` | `false_pass` | `missed_edge_case` | FAIL | PASS |
| EVAL-021 | `sql` | `false_pass` | `missed_edge_case` | FAIL | PASS |
| EVAL-022 | `sql` | `false_pass` | `missed_security_flaw` | FAIL | PASS |
| EVAL-024 | `sql` | `false_fail` | `hallucinated_bug` | PASS | FAIL |
| EVAL-025 | `sql` | `false_fail` | `unclear_rubric` | PASS | FAIL |

---

## 6. Key Findings

The judge achieved 72.0% raw agreement but a kappa of **0.434**, indicating fair inter-rater reliability after correcting for chance agreement.

The most critical finding is **fail recall of 58.3%**: the judge missed 5 out of 12 real code failures.

### Top failure modes:

1. **Missed security flaws** — The judge accepted SQL injection and unsafe YAML deserialisation patterns when the response included a confident prose explanation calling the input 'trusted' or 'internal'. This is verbosity/confidence bias applied to security reasoning.

2. **Missed edge-case NULL bugs in SQL** — The judge passed queries with a `LEFT JOIN` made ineffective by a `WHERE col IS NOT NULL` clause, failing to trace the NULL semantics of the join through to the WHERE predicate.

3. **Off-by-one loop condition** — The judge passed `while left < right` binary search without testing the single-element list case where the loop exits without checking the only valid position.

4. **Hallucinated bug (false fail)** — The judge incorrectly flagged `GROUP BY department_id, department_name` as redundant and potentially wrong, when it is in fact standard practice to prevent false grouping of same-named but distinct departments.

5. **Unclear rubric (false fail)** — The judge FAILed a correct `NOT IN` subquery by citing a theoretical NULL risk in the subquery's output column without evidence that NULLs could exist in that column per the schema.

---

## 7. Recommended Improvements

| Priority | Recommendation |
|---|---|
| P0 | Add a system-prompt rule: *'Internal tooling comments and confident prose do not reduce security risk. Evaluate the code as if attacker-controlled input is always possible unless the schema explicitly constrains it.'* |
| P0 | Add SQL NULL tracing checklist to the rubric: *'For every LEFT JOIN, explicitly check whether a WHERE clause on the right-side table converts it to an effective INNER JOIN.'* |
| P1 | Add a mandatory loop-bound test to the judge prompt: *'For every loop, trace the behaviour when the input has 0 elements, 1 element, and exactly the boundary value.'* |
| P2 | Clarify the rubric's GROUP BY rule to explicitly state that grouping by both primary key and name is correct standard practice, not a clarity violation. |
| P2 | Add a schema-analysis step: *'Before citing a NULL risk, explicitly check whether the column involved has a NOT NULL constraint or whether the prompt implies it cannot be NULL.'* |