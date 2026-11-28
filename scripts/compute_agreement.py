#!/usr/bin/env python3
"""
compute_agreement.py
====================
Computes inter-rater agreement metrics between human reviewers and an LLM judge
using the eval_comparison.json dataset. Outputs a formatted Markdown report to
reports/agreement_report.md.

Metrics computed:
  - 2x2 confusion matrix (human vs judge verdicts)
  - Raw agreement percentage
  - Cohen's kappa (formula: kappa = (p_o - p_e) / (1 - p_e))
  - Fail recall  = TP_fail / (TP_fail + FN_fail)
  - Fail precision = TP_fail / (TP_fail + FP_fail)
  - Disagreement breakdown by language
  - Disagreement breakdown by root_cause_tag

Usage:
    python3 scripts/compute_agreement.py

Requires:
    Python 3.8+, standard library only.
    Dataset at dataset/eval_comparison.json (relative to repo root).
    Output written to reports/agreement_report.md.
"""

import json
import csv
import sys
from pathlib import Path
from collections import Counter
from datetime import datetime

# ---------------------------------------------------------------------------
# Path resolution — find repo root regardless of where the script is run from
# ---------------------------------------------------------------------------

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent

DATASET_JSON = REPO_ROOT / "dataset" / "eval_comparison.json"
DATASET_CSV  = REPO_ROOT / "dataset" / "eval_comparison.csv"
REPORT_PATH  = REPO_ROOT / "reports" / "agreement_report.md"

# ---------------------------------------------------------------------------
# 1. Load and validate dataset
# ---------------------------------------------------------------------------

REQUIRED_FIELDS = {
    "case_id", "language", "user_prompt", "candidate_model",
    "candidate_response", "human_verdict", "human_rationale",
    "judge_model", "judge_verdict", "judge_rationale",
    "disagreement_type", "root_cause_tag",
}

VALID_VERDICTS = {"PASS", "FAIL"}
VALID_LANGUAGES = {"python", "java", "sql"}
VALID_DISAGREEMENT = {"none", "false_pass", "false_fail"}
VALID_ROOT_CAUSE = {
    "none", "verbosity_bias", "missed_edge_case", "missed_security_flaw",
    "hallucinated_bug", "style_over_substance", "unclear_rubric",
}


def load_and_validate(path: Path) -> list[dict]:
    """Load JSON dataset and validate all required fields and vocabulary."""
    if not path.exists():
        sys.exit(f"ERROR: Dataset not found at {path}")

    with path.open("r", encoding="utf-8") as f:
        try:
            cases = json.load(f)
        except json.JSONDecodeError as exc:
            sys.exit(f"ERROR: Invalid JSON in dataset — {exc}")

    if not isinstance(cases, list) or len(cases) == 0:
        sys.exit("ERROR: Dataset must be a non-empty JSON array.")

    errors = []
    seen_ids = set()
    for i, case in enumerate(cases):
        cid = case.get("case_id", f"<index {i}>")

        # Duplicate case_id check
        if cid in seen_ids:
            errors.append(f"{cid}: duplicate case_id")
        seen_ids.add(cid)

        # Required field presence
        missing = REQUIRED_FIELDS - set(case.keys())
        if missing:
            errors.append(f"{cid}: missing fields {missing}")
            continue  # skip further checks if structure is broken

        # Vocabulary checks
        if case["human_verdict"] not in VALID_VERDICTS:
            errors.append(f"{cid}: invalid human_verdict '{case['human_verdict']}'")
        if case["judge_verdict"] not in VALID_VERDICTS:
            errors.append(f"{cid}: invalid judge_verdict '{case['judge_verdict']}'")
        if case["language"] not in VALID_LANGUAGES:
            errors.append(f"{cid}: invalid language '{case['language']}'")
        if case["disagreement_type"] not in VALID_DISAGREEMENT:
            errors.append(f"{cid}: invalid disagreement_type '{case['disagreement_type']}'")
        if case["root_cause_tag"] not in VALID_ROOT_CAUSE:
            errors.append(f"{cid}: invalid root_cause_tag '{case['root_cause_tag']}'")

        # Cross-field consistency: disagreement_type must match verdict pair
        hv = case.get("human_verdict", "")
        jv = case.get("judge_verdict", "")
        dt = case.get("disagreement_type", "")
        if hv == jv and dt != "none":
            errors.append(f"{cid}: verdicts agree but disagreement_type is '{dt}' (expected 'none')")
        if hv == "FAIL" and jv == "PASS" and dt != "false_pass":
            errors.append(f"{cid}: human=FAIL, judge=PASS but disagreement_type is '{dt}' (expected 'false_pass')")
        if hv == "PASS" and jv == "FAIL" and dt != "false_fail":
            errors.append(f"{cid}: human=PASS, judge=FAIL but disagreement_type is '{dt}' (expected 'false_fail')")

    if errors:
        print("VALIDATION ERRORS:")
        for e in errors:
            print(f"  {e}")
        sys.exit("Aborting: fix validation errors before running metrics.")

    print(f"[OK] Loaded and validated {len(cases)} cases from {path}")
    return cases


# ---------------------------------------------------------------------------
# 2. Build confusion matrix
# ---------------------------------------------------------------------------
# Convention (treating FAIL as "positive" because we care about catching bugs):
#   TP: human=FAIL, judge=FAIL  (judge correctly caught a real failure)
#   FN: human=FAIL, judge=PASS  (judge missed a real failure = false pass)
#   FP: human=PASS, judge=FAIL  (judge wrongly flagged a passing answer = false fail)
#   TN: human=PASS, judge=PASS  (judge correctly passed a good answer)

def build_confusion_matrix(cases: list[dict]) -> dict:
    tp = fn = fp = tn = 0
    for c in cases:
        hv = c["human_verdict"]
        jv = c["judge_verdict"]
        if hv == "FAIL" and jv == "FAIL":
            tp += 1
        elif hv == "FAIL" and jv == "PASS":
            fn += 1
        elif hv == "PASS" and jv == "FAIL":
            fp += 1
        else:  # both PASS
            tn += 1
    return {"TP": tp, "FN": fn, "FP": fp, "TN": tn}


# ---------------------------------------------------------------------------
# 3. Compute metrics
# ---------------------------------------------------------------------------

def compute_metrics(cm: dict, n: int) -> dict:
    tp, fn, fp, tn = cm["TP"], cm["FN"], cm["FP"], cm["TN"]

    # Raw agreement
    p_o = (tp + tn) / n

    # Expected agreement (Cohen's kappa formula)
    p_actual_fail   = (tp + fn) / n   # fraction human says FAIL
    p_actual_pass   = (fp + tn) / n   # fraction human says PASS
    p_judge_fail    = (tp + fp) / n   # fraction judge says FAIL
    p_judge_pass    = (fn + tn) / n   # fraction judge says PASS

    # p_e = P(both FAIL by chance) + P(both PASS by chance)
    p_e = (p_actual_fail * p_judge_fail) + (p_actual_pass * p_judge_pass)

    kappa = (p_o - p_e) / (1 - p_e) if (1 - p_e) != 0 else float("nan")

    # Fail recall (sensitivity): of all real FAILs, how many did judge catch?
    total_real_fail = tp + fn
    fail_recall = tp / total_real_fail if total_real_fail > 0 else float("nan")

    # Fail precision: of all judge FAILs, how many were real FAILs?
    total_judge_fail = tp + fp
    fail_precision = tp / total_judge_fail if total_judge_fail > 0 else float("nan")

    return {
        "n": n,
        "p_o": p_o,
        "p_e": p_e,
        "kappa": kappa,
        "fail_recall": fail_recall,
        "fail_precision": fail_precision,
        "pct_agreement": p_o * 100,
    }


# ---------------------------------------------------------------------------
# 4. Disagreement breakdowns
# ---------------------------------------------------------------------------

def breakdown_by_language(cases: list[dict]) -> dict:
    """For each language: total cases, agreements, disagreements."""
    result = {}
    for lang in VALID_LANGUAGES:
        subset = [c for c in cases if c["language"] == lang]
        total = len(subset)
        agree = sum(1 for c in subset if c["human_verdict"] == c["judge_verdict"])
        disagree = total - agree
        false_passes = sum(1 for c in subset if c["disagreement_type"] == "false_pass")
        false_fails  = sum(1 for c in subset if c["disagreement_type"] == "false_fail")
        result[lang] = {
            "total": total,
            "agree": agree,
            "disagree": disagree,
            "false_passes": false_passes,
            "false_fails": false_fails,
        }
    return result


def breakdown_by_root_cause(cases: list[dict]) -> Counter:
    """Count each root_cause_tag across all disagreements."""
    counter = Counter()
    for c in cases:
        if c["disagreement_type"] != "none":
            counter[c["root_cause_tag"]] += 1
    return counter


# ---------------------------------------------------------------------------
# 5. Generate CSV from JSON
# ---------------------------------------------------------------------------

CSV_COLUMNS = [
    "case_id", "language", "candidate_model", "judge_model",
    "human_verdict", "judge_verdict", "disagreement_type", "root_cause_tag",
    "human_rationale", "judge_rationale",
]


def write_csv(cases: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(cases)
    print(f"[OK] CSV written to {path}")


# ---------------------------------------------------------------------------
# 6. Write Markdown report
# ---------------------------------------------------------------------------

def write_report(
    cases: list[dict],
    cm: dict,
    metrics: dict,
    lang_breakdown: dict,
    root_cause_breakdown: Counter,
    path: Path,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    tp, fn, fp, tn = cm["TP"], cm["FN"], cm["FP"], cm["TN"]
    n             = metrics["n"]
    pct           = metrics["pct_agreement"]
    kappa         = metrics["kappa"]
    recall        = metrics["fail_recall"]
    precision     = metrics["fail_precision"]

    # Disagree cases for the detail table
    disagreements = [c for c in cases if c["disagreement_type"] != "none"]

    lines = []
    a = lines.append  # shorthand

    a("# Agreement Report — Human vs LLM Judge")
    a("")
    a(f"> **Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  ")
    a(f"> **Dataset:** `dataset/eval_comparison.json` — {n} cases  ")
    a(f"> **Judge model:** claude-3-5-sonnet-20241022 (temperature=0.0)")
    a("")
    a("---")
    a("")
    a("## 1. Confusion Matrix")
    a("")
    a("*Positive class = FAIL (catching real code bugs is the safety-critical direction).*")
    a("")
    a("| | **Judge: FAIL** | **Judge: PASS** | **Row total** |")
    a("|---|---|---|---|")
    a(f"| **Human: FAIL** | {tp} (TP) | {fn} (FN) | {tp + fn} |")
    a(f"| **Human: PASS** | {fp} (FP) | {tn} (TN) | {fp + tn} |")
    a(f"| **Col total**   | {tp + fp} | {fn + tn} | {n} |")
    a("")
    a("---")
    a("")
    a("## 2. Summary Metrics")
    a("")
    a("| Metric | Value | Interpretation |")
    a("|---|---|---|")
    a(f"| Raw agreement | **{pct:.1f}%** | % of cases where human and judge agreed |")
    a(f"| Cohen's kappa | **{kappa:.3f}** | Agreement corrected for chance; ≥0.80 = strong, 0.60–0.79 = moderate |")
    a(f"| Fail recall   | **{recall:.3f}** ({recall*100:.1f}%) | Of all real failures, % the judge correctly caught |")
    a(f"| Fail precision | **{precision:.3f}** ({precision*100:.1f}%) | Of all judge FAILs, % that were genuine failures |")
    a(f"| False passes (FN) | **{fn}** | Real bugs the judge missed — most dangerous error type |")
    a(f"| False fails (FP)  | **{fp}** | Valid answers the judge wrongly rejected |")
    a("")
    a("### Cohen's Kappa Calculation")
    a("")
    a("```")
    a(f"p_o (observed agreement) = ({tp} + {tn}) / {n} = {metrics['p_o']:.4f}")
    p_actual_fail = (tp + fn) / n
    p_actual_pass = (fp + tn) / n
    p_judge_fail  = (tp + fp) / n
    p_judge_pass  = (fn + tn) / n
    a(f"p(human=FAIL) = {p_actual_fail:.4f}   p(human=PASS) = {p_actual_pass:.4f}")
    a(f"p(judge=FAIL) = {p_judge_fail:.4f}   p(judge=PASS) = {p_judge_pass:.4f}")
    a(f"p_e (chance agreement) = ({p_actual_fail:.4f} × {p_judge_fail:.4f}) + ({p_actual_pass:.4f} × {p_judge_pass:.4f}) = {metrics['p_e']:.4f}")
    a(f"kappa = (p_o - p_e) / (1 - p_e) = ({metrics['p_o']:.4f} - {metrics['p_e']:.4f}) / (1 - {metrics['p_e']:.4f}) = {kappa:.4f}")
    a("```")
    a("")
    a("---")
    a("")
    a("## 3. Disagreement Breakdown by Language")
    a("")
    a("| Language | Total cases | Agreements | Disagreements | False passes | False fails |")
    a("|---|---|---|---|---|---|")
    for lang in sorted(lang_breakdown.keys()):
        d = lang_breakdown[lang]
        a(f"| `{lang}` | {d['total']} | {d['agree']} | {d['disagree']} | {d['false_passes']} | {d['false_fails']} |")
    a("")
    a("---")
    a("")
    a("## 4. Disagreement Breakdown by Root Cause")
    a("")
    if root_cause_breakdown:
        a("| Root cause tag | Count | Description |")
        a("|---|---|---|")
        descriptions = {
            "missed_edge_case":    "Judge accepted code that crashes or returns wrong results on a required edge case",
            "missed_security_flaw":"Judge accepted code with a SQL injection or unsafe deserialization vulnerability",
            "hallucinated_bug":    "Judge flagged a valid code pattern as a bug that it is not",
            "unclear_rubric":      "Rubric ambiguity caused the judge to FAIL a compliant solution",
            "verbosity_bias":      "Judge gave PASS credit influenced by a fluent, lengthy explanation",
            "style_over_substance":"Judge penalised cosmetic issues and missed functional correctness",
            "none":                "No disagreement",
        }
        for tag, count in root_cause_breakdown.most_common():
            desc = descriptions.get(tag, "")
            a(f"| `{tag}` | {count} | {desc} |")
    else:
        a("*No disagreements found.*")
    a("")
    a("---")
    a("")
    a("## 5. All Disagreement Cases")
    a("")
    a("| Case ID | Language | Disagreement type | Root cause | Human verdict | Judge verdict |")
    a("|---|---|---|---|---|---|")
    for c in sorted(disagreements, key=lambda x: x["case_id"]):
        a(f"| {c['case_id']} | `{c['language']}` | `{c['disagreement_type']}` | `{c['root_cause_tag']}` | {c['human_verdict']} | {c['judge_verdict']} |")
    a("")
    a("---")
    a("")
    a("## 6. Key Findings")
    a("")
    a(f"The judge achieved {pct:.1f}% raw agreement but a kappa of **{kappa:.3f}**, indicating {_kappa_label(kappa)} inter-rater reliability after correcting for chance agreement.")
    a("")
    a("The most critical finding is **fail recall of {:.1f}%**: the judge missed {:d} out of {:d} real code failures.".format(
        recall * 100, fn, tp + fn))
    a("")
    a("### Top failure modes:")
    a("")
    a("1. **Missed security flaws** — The judge accepted SQL injection and unsafe YAML deserialisation patterns when the response included a confident prose explanation calling the input 'trusted' or 'internal'. This is verbosity/confidence bias applied to security reasoning.")
    a("")
    a("2. **Missed edge-case NULL bugs in SQL** — The judge passed queries with a `LEFT JOIN` made ineffective by a `WHERE col IS NOT NULL` clause, failing to trace the NULL semantics of the join through to the WHERE predicate.")
    a("")
    a("3. **Off-by-one loop condition** — The judge passed `while left < right` binary search without testing the single-element list case where the loop exits without checking the only valid position.")
    a("")
    a("4. **Hallucinated bug (false fail)** — The judge incorrectly flagged `GROUP BY department_id, department_name` as redundant and potentially wrong, when it is in fact standard practice to prevent false grouping of same-named but distinct departments.")
    a("")
    a("5. **Unclear rubric (false fail)** — The judge FAILed a correct `NOT IN` subquery by citing a theoretical NULL risk in the subquery's output column without evidence that NULLs could exist in that column per the schema.")
    a("")
    a("---")
    a("")
    a("## 7. Recommended Improvements")
    a("")
    a("| Priority | Recommendation |")
    a("|---|---|")
    a("| P0 | Add a system-prompt rule: *'Internal tooling comments and confident prose do not reduce security risk. Evaluate the code as if attacker-controlled input is always possible unless the schema explicitly constrains it.'* |")
    a("| P0 | Add SQL NULL tracing checklist to the rubric: *'For every LEFT JOIN, explicitly check whether a WHERE clause on the right-side table converts it to an effective INNER JOIN.'* |")
    a("| P1 | Add a mandatory loop-bound test to the judge prompt: *'For every loop, trace the behaviour when the input has 0 elements, 1 element, and exactly the boundary value.'* |")
    a("| P2 | Clarify the rubric's GROUP BY rule to explicitly state that grouping by both primary key and name is correct standard practice, not a clarity violation. |")
    a("| P2 | Add a schema-analysis step: *'Before citing a NULL risk, explicitly check whether the column involved has a NOT NULL constraint or whether the prompt implies it cannot be NULL.'* |")

    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"[OK] Report written to {path}")


def _kappa_label(k: float) -> str:
    if k >= 0.80:
        return "strong"
    elif k >= 0.60:
        return "moderate"
    elif k >= 0.40:
        return "fair"
    else:
        return "poor"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    print("=" * 60)
    print("compute_agreement.py — Human vs LLM Judge Evaluation")
    print("=" * 60)

    # 1. Load and validate
    cases = load_and_validate(DATASET_JSON)

    # 2. Generate CSV (synced from JSON)
    write_csv(cases, DATASET_CSV)

    # 3. Confusion matrix
    cm = build_confusion_matrix(cases)
    print(f"\nConfusion matrix:")
    print(f"  TP={cm['TP']}  FN={cm['FN']}")
    print(f"  FP={cm['FP']}  TN={cm['TN']}")

    # 4. Metrics
    metrics = compute_metrics(cm, len(cases))
    print(f"\nMetrics:")
    print(f"  Raw agreement : {metrics['pct_agreement']:.1f}%")
    print(f"  Cohen's kappa : {metrics['kappa']:.4f}")
    print(f"  Fail recall   : {metrics['fail_recall']:.4f}")
    print(f"  Fail precision: {metrics['fail_precision']:.4f}")

    # 5. Breakdowns
    lang_bd = breakdown_by_language(cases)
    rc_bd   = breakdown_by_root_cause(cases)

    # 6. Write report
    write_report(cases, cm, metrics, lang_bd, rc_bd, REPORT_PATH)

    print("\nDone.")


if __name__ == "__main__":
    main()
