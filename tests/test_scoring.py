from localbench.agent.loop import AgentRunResult
from localbench.benchmark import BenchmarkSpec, Difficulty
from localbench.scoring.scorer import compute_score
from localbench.verify import VerificationResult


def _make_spec(**overrides) -> BenchmarkSpec:
    from pathlib import Path
    defaults = dict(
        id="test_bench", name="Test", description="", difficulty=Difficulty.MEDIUM,
        dir=Path("/tmp/nonexistent"), max_iterations=20,
    )
    defaults.update(overrides)
    return BenchmarkSpec(**defaults)


def _make_agent_result(**overrides) -> AgentRunResult:
    defaults = dict(submitted=True, submit_summary="done", iterations_used=5, retries=0)
    defaults.update(overrides)
    return AgentRunResult(**defaults)


def _make_verification(**overrides) -> VerificationResult:
    defaults = dict(passed=True, exit_code=0, diff={"added": [], "modified": [], "removed": []})
    defaults.update(overrides)
    return VerificationResult(**defaults)


def test_full_pass_scores_high():
    spec = _make_spec()
    agent = _make_agent_result(iterations_used=3)
    verification = _make_verification(
        passed=True, tests_passed=10, tests_total=10,
        diff={"added": [], "modified": ["a.py"], "removed": []},
    )
    breakdown = compute_score(spec, agent, verification)
    assert breakdown.total > 0.8
    assert breakdown.metrics["task_success"] == 1.0
    assert breakdown.metrics["test_pass_rate"] == 1.0


def test_full_failure_scores_low():
    spec = _make_spec()
    agent = _make_agent_result(submitted=False, iterations_used=20, retries=3, error="max_iterations_exhausted")
    verification = _make_verification(passed=False, tests_passed=0, tests_total=10)
    breakdown = compute_score(spec, agent, verification)
    assert breakdown.total < 0.3
    assert breakdown.metrics["task_success"] == 0.0


def test_partial_test_pass_rate_reflected_in_score():
    spec = _make_spec()
    agent = _make_agent_result()
    verification = _make_verification(passed=False, tests_passed=5, tests_total=10)
    breakdown = compute_score(spec, agent, verification)
    assert breakdown.metrics["test_pass_rate"] == 0.5


def test_missing_structured_test_counts_falls_back_to_task_success():
    spec = _make_spec()
    agent = _make_agent_result()
    verification = _make_verification(passed=True, tests_passed=None, tests_total=None)
    breakdown = compute_score(spec, agent, verification)
    assert breakdown.metrics["test_pass_rate"] == 1.0
    assert "test_pass_rate" in breakdown.notes


def test_touching_protected_path_penalizes_no_regressions():
    spec = _make_spec(raw={"protected_paths": ["test_foo.py"]})
    agent = _make_agent_result()
    verification = _make_verification(
        passed=True,
        diff={"added": [], "modified": ["test_foo.py"], "removed": []},
    )
    breakdown = compute_score(spec, agent, verification)
    assert breakdown.metrics["no_regressions"] == 0.0


def test_not_touching_protected_path_scores_full_no_regressions():
    spec = _make_spec(raw={"protected_paths": ["test_foo.py"]})
    agent = _make_agent_result()
    verification = _make_verification(
        passed=True,
        diff={"added": [], "modified": ["main.py"], "removed": []},
    )
    breakdown = compute_score(spec, agent, verification)
    assert breakdown.metrics["no_regressions"] == 1.0


def test_editable_scope_violation_penalizes_instruction_adherence():
    spec = _make_spec(raw={"editable_scope": ["app/"]})
    agent = _make_agent_result()
    verification = _make_verification(
        passed=True,
        diff={"added": ["outside_scope.py"], "modified": ["app/main.py"], "removed": []},
    )
    breakdown = compute_score(spec, agent, verification)
    assert 0.0 < breakdown.metrics["instruction_adherence"] < 1.0


def test_efficiency_decreases_with_more_iterations():
    spec = _make_spec(max_iterations=20)
    agent_fast = _make_agent_result(iterations_used=2, retries=0)
    agent_slow = _make_agent_result(iterations_used=18, retries=0)
    verification = _make_verification(passed=True)

    fast_score = compute_score(spec, agent_fast, verification)
    slow_score = compute_score(spec, agent_slow, verification)
    assert fast_score.metrics["efficiency"] > slow_score.metrics["efficiency"]


def test_retries_penalize_autonomy():
    spec = _make_spec()
    agent_clean = _make_agent_result(retries=0)
    agent_retried = _make_agent_result(retries=3)
    verification = _make_verification(passed=True)

    clean_score = compute_score(spec, agent_clean, verification)
    retried_score = compute_score(spec, agent_retried, verification)
    assert clean_score.metrics["autonomy"] > retried_score.metrics["autonomy"]


def test_custom_scoring_weights_change_total():
    verification = _make_verification(passed=True, tests_passed=10, tests_total=10)
    agent = _make_agent_result()

    spec_default = _make_spec()
    spec_weighted = _make_spec(scoring_weights={"task_success": 1.0})  # only task_success counts

    default_score = compute_score(spec_default, agent, verification)
    weighted_score = compute_score(spec_weighted, agent, verification)
    # with only task_success weighted and task_success == 1.0, total must be exactly 1.0
    assert weighted_score.total == 1.0
    assert default_score.total != weighted_score.total or default_score.total == 1.0


def test_no_files_changed_penalizes_code_quality_even_if_passed():
    spec = _make_spec()
    agent = _make_agent_result()
    verification = _make_verification(passed=True, diff={"added": [], "modified": [], "removed": []})
    breakdown = compute_score(spec, agent, verification)
    assert breakdown.metrics["code_quality"] < 1.0
