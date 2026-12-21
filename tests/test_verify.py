from pathlib import Path

from localbench.eventbus import EventBus
from localbench.events import EventType
from localbench.sandbox.local_sandbox import LocalProcessSandbox
from localbench.verify import run_verification, stage_verify_assets


async def _make_sandbox(tmp_path, files: dict[str, str]) -> LocalProcessSandbox:
    seed = tmp_path / "seed"
    seed.mkdir()
    for rel, content in files.items():
        p = seed / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
    sbx = LocalProcessSandbox()
    await sbx.start(seed)
    return sbx


async def test_structured_result_line_is_parsed(tmp_path):
    sbx = await _make_sandbox(tmp_path, {
        "verify.sh": (
            "#!/bin/sh\n"
            'echo \'LOCALBENCH_RESULT: {"passed": true, "tests_passed": 4, "tests_total": 5, "details": "ok"}\'\n'
            "exit 0\n"
        )
    })
    bus = EventBus(run_id="r1", log_path=tmp_path / "events.jsonl")
    try:
        result = await run_verification(sbx, "sh verify.sh", timeout_s=10, bus=bus, seed_dir=sbx._seed_dir)
        assert result.passed is True
        assert result.tests_passed == 4
        assert result.tests_total == 5
    finally:
        await sbx.stop()
        bus.close()


async def test_no_structured_line_falls_back_to_exit_code(tmp_path):
    sbx = await _make_sandbox(tmp_path, {
        "verify.sh": "#!/bin/sh\necho 'just some output'\nexit 1\n"
    })
    bus = EventBus(run_id="r1", log_path=tmp_path / "events.jsonl")
    try:
        result = await run_verification(sbx, "sh verify.sh", timeout_s=10, bus=bus, seed_dir=sbx._seed_dir)
        assert result.passed is False
        assert result.exit_code == 1
        assert result.tests_passed is None
        assert "exit code only" in result.details
    finally:
        await sbx.stop()
        bus.close()


async def test_structured_pass_cannot_override_failed_verify_command(tmp_path):
    sbx = await _make_sandbox(tmp_path, {
        "verify.sh": (
            "#!/bin/sh\n"
            "echo 'LOCALBENCH_RESULT: {\"passed\": true}'\n"
            "exit 1\n"
        )
    })
    bus = EventBus(run_id="r1", log_path=tmp_path / "events.jsonl")
    try:
        result = await run_verification(sbx, "sh verify.sh", timeout_s=10, bus=bus, seed_dir=sbx._seed_dir)
        assert result.exit_code == 1
        assert result.passed is False
    finally:
        await sbx.stop()
        bus.close()


async def test_verification_emits_test_run_events(tmp_path):
    sbx = await _make_sandbox(tmp_path, {"verify.sh": "#!/bin/sh\necho hi\nexit 0\n"})
    bus = EventBus(run_id="r1", log_path=tmp_path / "events.jsonl")
    received = []
    bus.subscribe(received.append)
    try:
        await run_verification(sbx, "sh verify.sh", timeout_s=10, bus=bus, seed_dir=sbx._seed_dir)
    finally:
        await sbx.stop()
        bus.close()
    types = [e.type for e in received]
    assert EventType.TEST_RUN_STARTED in types
    assert EventType.TEST_RUN_FINISHED in types


async def test_verification_includes_diff_summary(tmp_path):
    sbx = await _make_sandbox(tmp_path, {
        "verify.sh": "#!/bin/sh\necho done > new_file.txt\nexit 0\n"
    })
    bus = EventBus(run_id="r1", log_path=tmp_path / "events.jsonl")
    try:
        result = await run_verification(sbx, "sh verify.sh", timeout_s=10, bus=bus, seed_dir=sbx._seed_dir)
        assert "new_file.txt" in result.diff.get("added", [])
    finally:
        await sbx.stop()
        bus.close()


async def test_stage_verify_assets_copies_hidden_file_into_sandbox(tmp_path):
    bench_dir = tmp_path / "benchmark"
    bench_dir.mkdir()
    (bench_dir / "verify.sh").write_text("#!/bin/sh\nexit 0\n")
    (bench_dir / "hidden_test.py").write_text("def test_x(): assert True")

    seed = tmp_path / "seed"
    seed.mkdir()
    sbx = LocalProcessSandbox()
    await sbx.start(seed)
    try:
        assert not await sbx.exists("hidden_test.py")
        await stage_verify_assets(sbx, bench_dir, "verify.sh", ["hidden_test.py"])
        assert await sbx.exists("hidden_test.py")
        assert await sbx.exists("verify.sh")
        content = await sbx.read_file("hidden_test.py")
        assert "test_x" in content
    finally:
        await sbx.stop()


async def test_stage_verify_assets_ignores_missing_declared_files(tmp_path):
    bench_dir = tmp_path / "benchmark"
    bench_dir.mkdir()
    (bench_dir / "verify.sh").write_text("exit 0")

    seed = tmp_path / "seed"
    seed.mkdir()
    sbx = LocalProcessSandbox()
    await sbx.start(seed)
    try:
        # Should not raise even though "does_not_exist.py" isn't there.
        await stage_verify_assets(sbx, bench_dir, "verify.sh", ["does_not_exist.py"])
        assert not await sbx.exists("does_not_exist.py")
    finally:
        await sbx.stop()


async def test_diff_captured_before_staging_excludes_harness_files(tmp_path):
    """Regression test: verify.sh and staged hidden test files must never be
    misattributed to the model as files it added, since they are written by
    the harness itself, after the agent already stopped."""
    bench_dir = tmp_path / "benchmark"
    bench_dir.mkdir()
    (bench_dir / "verify.sh").write_text("#!/bin/sh\nexit 0\n")
    (bench_dir / "hidden.py").write_text("def test_x(): assert True")

    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / "real_change.py").write_text("print('model wrote this')")

    sbx = LocalProcessSandbox()
    await sbx.start(seed)
    try:
        # Simulate the correct ordering: snapshot the diff BEFORE staging.
        diff_before_staging = await sbx.snapshot_diff(seed)
        await stage_verify_assets(sbx, bench_dir, "verify.sh", ["hidden.py"])
        diff_after_staging = await sbx.snapshot_diff(seed)

        assert diff_before_staging["added"] == []
        # After staging, naive diffing WOULD see verify.sh/hidden.py as
        # "added" -- which is exactly why the runner must use the
        # pre-staging snapshot for scoring, not recompute after.
        assert "verify.sh" in diff_after_staging["added"]
        assert "hidden.py" in diff_after_staging["added"]
    finally:
        await sbx.stop()
