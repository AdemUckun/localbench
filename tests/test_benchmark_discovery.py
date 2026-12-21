import textwrap
from pathlib import Path

from localbench.benchmark import Difficulty, discover_benchmarks, load_benchmark


def _write_minimal_benchmark(root: Path, id_: str, difficulty: str = "easy") -> Path:
    d = root / id_
    (d / "setup").mkdir(parents=True)
    (d / "benchmark.yaml").write_text(textwrap.dedent(f"""
        id: {id_}
        name: "Test benchmark {id_}"
        description: "A test benchmark."
        difficulty: {difficulty}
        timeout_s: 10
        max_iterations: 3
    """))
    (d / "task.md").write_text("Do the thing.")
    (d / "verify.sh").write_text("#!/bin/sh\necho done\nexit 0\n")
    (d / "setup" / "file.txt").write_text("hello")
    return d


def test_discover_finds_all_valid_benchmarks(tmp_path):
    _write_minimal_benchmark(tmp_path, "bench_a")
    _write_minimal_benchmark(tmp_path, "bench_b", difficulty="hard")

    specs = discover_benchmarks(tmp_path)
    ids = {s.id for s in specs}
    assert ids == {"bench_a", "bench_b"}


def test_discover_ignores_non_benchmark_dirs(tmp_path):
    _write_minimal_benchmark(tmp_path, "real_one")
    (tmp_path / "not_a_benchmark").mkdir()
    (tmp_path / "not_a_benchmark" / "readme.txt").write_text("nothing here")

    specs = discover_benchmarks(tmp_path)
    assert [s.id for s in specs] == ["real_one"]


def test_discover_one_broken_benchmark_does_not_break_others(tmp_path):
    _write_minimal_benchmark(tmp_path, "good_one")
    broken_dir = tmp_path / "broken_one"
    broken_dir.mkdir()
    (broken_dir / "benchmark.yaml").write_text("difficulty: not_a_real_difficulty\n")

    specs = discover_benchmarks(tmp_path)
    ids = {s.id for s in specs}
    assert "good_one" in ids
    broken = [s for s in specs if "BROKEN" in s.id]
    assert len(broken) == 1


def test_discover_across_multiple_roots(tmp_path):
    root1 = tmp_path / "root1"
    root2 = tmp_path / "root2"
    root1.mkdir()
    root2.mkdir()
    _write_minimal_benchmark(root1, "from_root1")
    _write_minimal_benchmark(root2, "from_root2")

    specs = discover_benchmarks(root1, root2)
    ids = {s.id for s in specs}
    assert ids == {"from_root1", "from_root2"}


def test_discover_nonexistent_root_returns_empty(tmp_path):
    specs = discover_benchmarks(tmp_path / "does_not_exist")
    assert specs == []


def test_load_benchmark_applies_defaults(tmp_path):
    d = _write_minimal_benchmark(tmp_path, "defaults_test")
    spec = load_benchmark(d)
    assert spec.verify_cmd == "bash verify.sh"
    assert spec.setup_dir == "setup"
    assert spec.task_file == "task.md"
    assert spec.difficulty == Difficulty.EASY
    # default scoring weights should be present and non-hardcoded-branch
    assert "task_success" in spec.scoring_weights
    assert spec.scoring_weights["task_success"] > 0


def test_load_benchmark_custom_scoring_weights_override_defaults(tmp_path):
    d = tmp_path / "custom_weights"
    (d / "setup").mkdir(parents=True)
    (d / "benchmark.yaml").write_text(textwrap.dedent("""
        id: custom_weights
        name: "Custom"
        description: "x"
        difficulty: medium
        scoring_weights:
          task_success: 0.9
          test_pass_rate: 0.1
    """))
    (d / "task.md").write_text("task")
    (d / "verify.sh").write_text("exit 0")

    spec = load_benchmark(d)
    assert spec.scoring_weights["task_success"] == 0.9
    assert spec.scoring_weights["test_pass_rate"] == 0.1
    # unspecified defaults should still be present (merged, not replaced wholesale)
    assert "no_regressions" in spec.scoring_weights


def test_task_prompt_reads_task_file(tmp_path):
    d = _write_minimal_benchmark(tmp_path, "prompt_test")
    spec = load_benchmark(d)
    assert spec.task_prompt == "Do the thing."


def test_duplicate_benchmark_ids_across_dirs_raises(tmp_path):
    root = tmp_path
    _write_minimal_benchmark(root, "dup_a")
    # Create a second directory with a different folder name but same declared id
    d = root / "dup_a_other_folder"
    (d / "setup").mkdir(parents=True)
    (d / "benchmark.yaml").write_text(textwrap.dedent("""
        id: dup_a
        name: "Duplicate"
        description: "x"
        difficulty: easy
    """))
    (d / "task.md").write_text("task")
    (d / "verify.sh").write_text("exit 0")

    import pytest
    with pytest.raises(ValueError):
        discover_benchmarks(root)
