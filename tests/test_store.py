from localbench.store import ResultStore, RunMeta, RunResult, new_run_id


def _make_result(**overrides) -> RunResult:
    defaults = dict(
        run_id="run1", model="test-model", benchmark_id="bench1", difficulty="easy",
        status="passed", score_total=0.9, score_metrics={"task_success": 1.0},
        submitted=True, verification_passed=True, tests_passed=5, tests_total=5,
        iterations_used=3, retries=0, tool_call_counts={"read_file": 2},
        native_usage_totals={}, started_at=100.0, finished_at=110.0, duration_s=10.0,
    )
    defaults.update(overrides)
    return RunResult(**defaults)


def test_new_run_id_is_unique_and_contains_model_and_benchmark():
    id1 = new_run_id("llama3", "my_bench")
    id2 = new_run_id("llama3", "my_bench")
    assert id1 != id2
    assert "llama3" in id1
    assert "my_bench" in id1


def test_new_run_id_sanitizes_model_special_chars():
    run_id = new_run_id("qwen2.5-coder:7b", "bench")
    assert ":" not in run_id
    assert "/" not in run_id


def test_write_and_load_result_roundtrip(tmp_path):
    store = ResultStore(tmp_path)
    result = _make_result()
    store.write_result(result)

    loaded = store.load_result("run1")
    assert loaded is not None
    assert loaded.model == "test-model"
    assert loaded.score_total == 0.9


def test_write_and_load_meta_roundtrip(tmp_path):
    store = ResultStore(tmp_path)
    meta = RunMeta(
        run_id="run1", model="m", benchmark_id="b", benchmark_name="B",
        difficulty="easy", isolation_level="container", started_at=1.0,
    )
    store.write_meta(meta)
    loaded = store.load_meta("run1")
    assert loaded is not None
    assert loaded.isolation_level == "container"


def test_list_runs_returns_all_written_runs(tmp_path):
    store = ResultStore(tmp_path)
    store.write_result(_make_result(run_id="run_a"))
    store.write_result(_make_result(run_id="run_b"))
    runs = store.list_runs()
    assert set(runs) == {"run_a", "run_b"}


def test_load_nonexistent_result_returns_none(tmp_path):
    store = ResultStore(tmp_path)
    assert store.load_result("nope") is None


def test_mark_interrupted_and_check(tmp_path):
    store = ResultStore(tmp_path)
    store.write_result(_make_result(run_id="run_x"))
    assert not store.is_interrupted("run_x")
    store.mark_interrupted("run_x")
    assert store.is_interrupted("run_x")


def test_multiple_runs_do_not_overwrite_each_other(tmp_path):
    store = ResultStore(tmp_path)
    for i in range(5):
        store.write_result(_make_result(run_id=f"run_{i}", score_total=i / 10))
    assert len(store.list_runs()) == 5
    for i in range(5):
        r = store.load_result(f"run_{i}")
        assert r.score_total == i / 10


def test_events_path_is_per_run(tmp_path):
    store = ResultStore(tmp_path)
    p1 = store.events_path("run1")
    p2 = store.events_path("run2")
    assert p1 != p2
    assert p1.parent.exists()
