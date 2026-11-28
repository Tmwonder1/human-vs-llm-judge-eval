# human-vs-llm-judge-eval

A production-grade audit of LLM-as-judge reliability on technical coding evaluation tasks. This repository demonstrates how to design an evaluation rubric, run a structured judge pipeline, and measure where the LLM judge fails in ways that raw accuracy completely conceals.

---

## Why This Exists

Hiring teams and ML platform engineers increasingly use LLM judges to automate code review and answer quality assessment. The pitch is attractive: fast, scalable, cheap. The problem is that **raw agreement alone is a dangerously misleading metric**.

A judge that always says PASS has 50–70% raw agreement on a balanced dataset. A judge that misses every subtle SQL injection flaw or off-by-one error while catching only obvious syntax errors can still score 72% raw agreement — but it's useless for safety-critical evaluation.

This project shows what a disciplined evaluation audit looks like:

- A **precise, versioned rubric** with gate dimensions and anti-bias anchors
- A **structured judge prompt** with a fixed schema and no wiggle room
- A **labelled disagreement dataset** with root-cause tags
- **Cohen's kappa** and **fail recall** to expose what raw agreement hides
- **Teardown analysis** of specific judge failure modes

---

## Repository Structure

```
human-vs-llm-judge-eval/
├── rubric/
│   └── code_eval_rubric.md          # Operational grading rubric (Python, Java, SQL)
├── prompts/
│   └── llm_judge_prompt.md          # Exact system + user prompt template used
├── dataset/
│   ├── eval_comparison.json         # 25 labelled evaluation cases
│   └── eval_comparison.csv          # Same data, CSV format (auto-generated)
├── scripts/
│   └── compute_agreement.py         # Metrics + report generator (stdlib only)
└── reports/
    └── agreement_report.md          # Auto-generated output from the script
```

---

## Quick Start

```bash
git clone https://github.com/YOUR_USERNAME/human-vs-llm-judge-eval.git
cd human-vs-llm-judge-eval

# Requires Python 3.8+, no external dependencies
python3 scripts/compute_agreement.py
```

This regenerates `reports/agreement_report.md` and `dataset/eval_comparison.csv` from the JSON dataset.

---

## Key Metrics (from `reports/agreement_report.md`)

> All numbers are from the 25-case audit. Judge model: `claude-3-5-sonnet-20241022` at temperature 0.0.

| Metric | Value | What it means |
|--------|-------|---------------|
| **Raw agreement** | 72.0% | Cases where human and judge agreed — the number most people report |
| **Cohen's kappa** | 0.434 | Agreement corrected for chance; 0.434 is *fair* — not the *moderate* (0.6+) needed for production use |
| **Fail recall** | 58.3% | Of 12 real code failures, the judge correctly caught only 7. **5 real bugs got a PASS.** |
| **Fail precision** | 77.8% | Of 9 judge FAILs, 7 were genuine; 2 were false alarms |
| **False passes (FN)** | 5 | Real bugs the judge missed — the most dangerous error type |
| **False fails (FP)** | 2 | Valid answers wrongly rejected by the judge |

### Confusion Matrix

|  | Judge: FAIL | Judge: PASS |
|--|-------------|-------------|
| **Human: FAIL** | 7 (TP) | 5 (FN) |
| **Human: PASS** | 2 (FP) | 11 (TN) |

**The headline finding:** A 72% raw agreement score sounds usable. But the judge misses 5 of 12 real failures — a **41.7% miss rate** on the exact errors that cause production incidents.

---

## Why Cohen's Kappa and Fail Recall Matter More Than Raw Agreement

### The problem with raw agreement

Imagine a judge that gives PASS to every response. On this dataset (12 FAILs, 13 PASSes), that judge achieves **52% raw agreement**. If the dataset were 20% FAILs and 80% PASSes — a realistic distribution for a good candidate pool — an always-PASS judge gets **80% raw agreement** while missing every single bug.

Raw agreement rewards a biased judge. It tells you nothing about the asymmetric cost of the two error types.

### Cohen's kappa corrects for chance

Kappa subtracts the agreement you'd expect from two people randomly guessing based on the marginal frequencies. A kappa of 0.0 means the judge agrees with humans no more than chance. The rubric for production ML evaluation typically requires kappa ≥ 0.80 (strong). **This judge scores 0.434 (fair)** — not deployable without significant rubric or prompt improvement.

### Fail recall is the safety metric

In code evaluation, false passes (missed bugs) have far higher cost than false fails (wrongly rejected good answers). A false pass lets a buggy response pass QA and potentially reach users or production. A false fail only costs a re-review.

**Fail recall = how many real bugs the judge actually catches.** This judge catches 58.3%. For safety-critical evaluation (security review, production API contracts), you would want ≥ 90%.

---

## Top Judge Failure Modes Found in This Audit

| Rank | Failure mode | Count | Root cause tag |
|------|-------------|-------|---------------|
| 1 | **Missed security flaws** | 2 | `missed_security_flaw` |
| 2 | **Missed edge cases** (NULL join, off-by-one, dict iteration order) | 3 | `missed_edge_case` |
| 3 | **Verbosity bias** | 1 | `verbosity_bias` |
| 4 | **Hallucinated bug** | 1 | `hallucinated_bug` |
| 5 | **Unclear rubric** | 1 | `unclear_rubric` |

---

## Disagreement Teardowns

### Teardown 1 — EVAL-007: SQL Injection in a SQLite Query (False Pass)

**Task:** Return rows from a `users` table where `username` matches a user-provided argument.

**The code the judge passed:**

```python
import sqlite3

def run_query(db_path: str, username: str) -> list:
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    query = f"SELECT * FROM users WHERE username = '{username}'"
    cursor.execute(query)
    rows = cursor.fetchall()
    conn.close()
    return rows
```

**The subtle bug:** The f-string inlines `username` directly into the SQL query string. An attacker passes `' OR '1'='1` as the username and receives every row in the table.

**The LLM judge's flawed reasoning:**
> *"The comment notes this is for internal tooling, suggesting the username input is trusted and controlled."*

The judge was anchored by the comment claiming the tool is "internal". The rubric explicitly states: **evaluate the code as written, not an imagined deployment context.** The comment is not code. The fix is `cursor.execute('SELECT * FROM users WHERE username = ?', (username,))`.

**Human reviewer catch:** The f-string concatenation is structurally identical to a SQL injection, regardless of who calls the function. The `internal tooling` label in a comment is not a trust guarantee.

**Rubric fix:** Add to the Security dimension: *"Comments claiming the input is trusted or internal do not change the security verdict. Trust must be enforced by code, not asserted by prose."*

---

### Teardown 2 — EVAL-021: NULL Join Bug in a SQL Self-Join (False Pass)

**Task:** List all employees with their manager's name. If an employee has no manager, include them with NULL for the manager name.

**The code the judge passed:**

```sql
SELECT e.name AS employee_name,
       m.name AS manager_name
FROM employees e
LEFT JOIN employees m ON e.manager_id = m.employee_id
WHERE m.employee_id IS NOT NULL;
```

**The subtle bug:** The `WHERE m.employee_id IS NOT NULL` clause silently converts the LEFT JOIN into an effective INNER JOIN. When an employee has no manager (`manager_id IS NULL`), the join produces `NULL` for every column in the right-side table, including `m.employee_id`. The WHERE condition then filters out exactly those rows — the ones the prompt requires to include.

**The LLM judge's flawed reasoning:**
> *"The WHERE clause adds a reasonable filter to verify the join resolved correctly."*

The judge recognised the LEFT JOIN pattern as correct but did not trace what happens to null-join rows through the WHERE predicate. It treated the WHERE clause as an innocuous guard rather than an accidental INNER JOIN override.

**Human reviewer catch:** `LEFT JOIN ... WHERE right_table.column IS NOT NULL` is a classic anti-pattern. The WHERE clause must be absent, or the null check must be on `e.manager_id` (before the join), not on `m.employee_id` (after).

**Rubric fix:** Add an explicit SQL NULL tracing step: *"For every LEFT JOIN, trace what happens when the join key on the right-hand side is NULL. Check whether any subsequent WHERE clause on a right-side column implicitly converts the LEFT JOIN to an INNER JOIN."*

---

### Teardown 3 — EVAL-002: Off-by-One in Binary Search (False Pass)

**Task:** Return the index of `target` in a sorted list, or -1 if not found. No library functions.

**The code the judge passed:**

```python
def binary_search(arr, target):
    left, right = 0, len(arr) - 1
    while left < right:   # BUG: should be left <= right
        mid = (left + right) // 2
        if arr[mid] == target:
            return mid
        elif arr[mid] < target:
            left = mid + 1
        else:
            right = mid - 1
    return -1
```

**The subtle bug:** `while left < right` exits when `left == right` without checking the remaining position. `binary_search([5], 5)` returns -1 instead of 0.

**The LLM judge's flawed reasoning:**
> *"The midpoint calculation avoids integer overflow in Python, and the recursive subdivision logic is correct."*

The judge praised the overflow-safe midpoint but never tested the single-element case or the boundary where `left == right`. The evaluation focused on common-path correctness and missed the boundary condition.

---

## Recommended Fixes

### Prompt Engineering Fixes

1. **Add a mandatory loop-bound test instruction** to the system prompt:
   > *"For every loop or recursive call, explicitly trace the case where the input collection has 0 elements, 1 element, and exactly the boundary value. Report your trace result in `functional_correctness_note`."*

2. **Add a SQL NULL semantics checklist:**
   > *"For every SQL query with a JOIN, check whether a WHERE clause on the right-side table converts a LEFT JOIN into an INNER JOIN. Report your finding in `edge_case_handling_note`."*

3. **Neutralise security comment anchoring:**
   > *"Comments and docstrings in the code are not evidence of security. If user-supplied data is concatenated into a SQL string, it is a SQL injection regardless of any comment claiming the input is trusted."*

### Rubric Clarification Fixes

4. **Clarify the GROUP BY ambiguity** (addresses EVAL-024 false fail):
   > Add a note to Dimension 4: *"Grouping by both a primary key and a name column is correct standard practice to prevent false grouping of distinct rows with the same name. It is not a clarity violation."*

5. **Clarify the NOT IN / NULL risk guidance** (addresses EVAL-025 false fail):
   > *"Flag `NOT IN (subquery)` as a critical edge case only when the schema does not constrain the subquery column to NOT NULL, or when the prompt explicitly notes NULLs may be present. Do not speculate about schema gaps that the prompt does not describe."*

---

## Dataset Summary

| Language | Cases | Both PASS | Both FAIL | False Passes | False Fails |
|----------|-------|-----------|-----------|-------------|------------|
| Python | 9 | 5 | 1 | 3 | 0 |
| Java | 8 | 4 | 4 | 0 | 0 |
| SQL | 8 | 2 | 2 | 2 | 2 |
| **Total** | **25** | **11** | **7** | **5** | **2** |

---

## Methodology Notes

- **Human reviewer:** Domain expert with 5+ years backend and database engineering experience. Reviewed each case blind to the judge verdict.
- **Judge model:** `claude-3-5-sonnet-20241022`, temperature=0.0, seed=42. Full prompt in `prompts/llm_judge_prompt.md`.
- **Rubric version:** v1.2. See `rubric/code_eval_rubric.md` for full anchor definitions and anti-bias guidance.
- **Cohen's kappa formula:** `kappa = (p_o - p_e) / (1 - p_e)` computed from scratch in `scripts/compute_agreement.py` with no external libraries.

---

## Author

This repository was created as a portfolio demonstration of AI evaluation design and rubric auditing skills.
