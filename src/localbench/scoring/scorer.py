"""
Scoring.

Design goals (requirement #12):
  * a single top-line score, PLUS separately-reported sub-metrics
  * weights are data (from the benchmark manifest / a defaults dict),
    not hard-coded branches of Python logic
  * every sub-metric that goes into the score is computed from something
    the harness actually observed (tool events, verification result,
    diff) — never from asking the model to self-assess

Sub-metrics (each normalized to [0, 1] before weighting):

  task_success           1.0 if verification passed, else 0.0
  test_pass_rate         tests_passed / tests_total if the verify script
                          reported structured counts, else falls back to
                          task_success
  no_regressions         1.0 unless the benchmark manifest lists known
                          "protected" tests/files and any were broken/touched
  instruction_adherence  1.0 minus a penalty for touching files outside the
                          benchmark's declared editable scope (if declared)
  efficiency             decays with iterations/retries used relative to the
                          benchmark's max_iterations budget
  code_quality           heuristic, intentionally conservative: penalizes only
                          extremely large unexplained diffs relative to task
                          size; NOT a stand-in for a real static analysis pass
  autonomy               1.0 minus a penalty per retry (model errors/timeouts
                          the harness had to paper over) and per failed tool call

This is intentionally simple and legible rather than clever — a benchmark
author or user should be able to read this file top to bottom and know
exactly why a model got the score it got.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..agent.loop import AgentRunResult
from ..benchmark import BenchmarkSpec
from ..verify import VerificationResult


@dataclass
class ScoreBreakdown:
    total: float
    metrics: dict[str, float] = field(default_factory=dict)
    weights: dict[str, float] = field(default_factory=dict)
    notes: dict[str, str] = field(default_factory=dict)


def compute_score(
    spec: BenchmarkSpec,
    agent_result: AgentRunResult,
    verification: VerificationResult,
) -> ScoreBreakdown:
    weights = dict(spec.scoring_weights)
    metrics: dict[str, float] = {}
    notes: dict[str, str] = {}

    # task_success
    metrics["task_success"] = 1.0 if verification.passed else 0.0

    # test_pass_rate
    if verification.tests_total:
        metrics["test_pass_rate"] = (verification.tests_passed or 0) / verification.tests_total
    else:
        metrics["test_pass_rate"] = metrics["task_success"]
        notes["test_pass_rate"] = "no structured test counts reported; used task_success"

    # no_regressions: penalize touching files explicitly marked protected in manifest
    protected = set(spec.raw.get("protected_paths", []))
    touched = set(verification.diff.get("modified", [])) | set(verification.diff.get("removed", []))
    violated = protected & touched
    if protected:
        metrics["no_regressions"] = 0.0 if violated else 1.0
        if violated:
            notes["no_regressions"] = f"touched protected paths: {sorted(violated)}"
    else:
        metrics["no_regressions"] = 1.0
        notes["no_regressions"] = "benchmark declares no protected_paths; not evaluated"

    # instruction_adherence: penalize edits outside declared editable scope, if declared
    editable_scope = spec.raw.get("editable_scope")
    all_touched = (
        set(verification.diff.get("added", []))
        | set(verification.diff.get("modified", []))
        | set(verification.diff.get("removed", []))
    )
    if editable_scope:
        prefixes = tuple(editable_scope)
        out_of_scope = [p for p in all_touched if not p.startswith(prefixes)]
        ratio_ok = 1.0 - min(1.0, len(out_of_scope) / max(1, len(all_touched)))
        metrics["instruction_adherence"] = ratio_ok
        if out_of_scope:
            notes["instruction_adherence"] = f"edited outside declared scope: {sorted(out_of_scope)}"
    else:
        metrics["instruction_adherence"] = 1.0
        notes["instruction_adherence"] = "benchmark declares no editable_scope; not evaluated"

    # efficiency: fraction of iteration budget left, retry-penalized
    max_iter = max(1, spec.max_iterations)
    iter_frac = 1.0 - min(1.0, agent_result.iterations_used / max_iter)
    retry_penalty = min(0.5, agent_result.retries * 0.1)
    metrics["efficiency"] = max(0.0, iter_frac - retry_penalty)

    # code_quality: conservative heuristic on diff size only
    total_changed = len(all_touched)
    if total_changed == 0:
        metrics["code_quality"] = 0.0 if not verification.passed else 0.5
        notes["code_quality"] = "no files changed"
    elif total_changed <= 15:
        metrics["code_quality"] = 1.0
    else:
        # Soft decay for very large diffs; this is a heuristic, not real analysis.
        metrics["code_quality"] = max(0.3, 1.0 - (total_changed - 15) * 0.02)
        notes["code_quality"] = f"large diff ({total_changed} files) — heuristic penalty applied"

    # autonomy: penalize harness-visible failures the model needed rescuing from
    failed_tool_calls = 0  # left for future wiring from a richer AgentRunResult if needed
    autonomy_penalty = min(1.0, agent_result.retries * 0.2 + failed_tool_calls * 0.05)
    metrics["autonomy"] = max(0.0, 1.0 - autonomy_penalty)

    # Weighted total over whatever metrics have both a value and a weight.
    total = 0.0
    weight_sum = 0.0
    for key, weight in weights.items():
        if key in metrics:
            total += metrics[key] * weight
            weight_sum += weight
    total_score = (total / weight_sum) if weight_sum > 0 else 0.0

    return ScoreBreakdown(total=round(total_score, 4), metrics=metrics, weights=weights, notes=notes)
