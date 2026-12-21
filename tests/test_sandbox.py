import pytest

from localbench.sandbox.base import IsolationLevel
from localbench.sandbox.local_sandbox import LocalProcessSandbox
from localbench.sandbox.docker_sandbox import DockerSandbox


@pytest.fixture
def seed_dir(tmp_path):
    d = tmp_path / "seed"
    d.mkdir()
    (d / "file.txt").write_text("original content")
    (d / "subdir").mkdir()
    (d / "subdir" / "nested.txt").write_text("nested original")
    return d


async def test_sandbox_seeds_from_setup_dir(seed_dir):
    sbx = LocalProcessSandbox()
    await sbx.start(seed_dir)
    try:
        assert await sbx.exists("file.txt")
        assert await sbx.read_file("file.txt") == "original content"
        assert await sbx.exists("subdir/nested.txt")
    finally:
        await sbx.stop()


async def test_sandbox_write_and_read_roundtrip(seed_dir):
    sbx = LocalProcessSandbox()
    await sbx.start(seed_dir)
    try:
        await sbx.write_file("new_file.txt", "hello world")
        assert await sbx.read_file("new_file.txt") == "hello world"
    finally:
        await sbx.stop()


async def test_sandbox_write_does_not_affect_seed_dir(seed_dir):
    sbx = LocalProcessSandbox()
    await sbx.start(seed_dir)
    try:
        await sbx.write_file("file.txt", "modified content")
        assert await sbx.read_file("file.txt") == "modified content"
    finally:
        await sbx.stop()

    # The original seed directory (representing the benchmark's setup/) must
    # be untouched, so the NEXT run starts clean regardless of what a
    # previous model did.
    assert (seed_dir / "file.txt").read_text() == "original content"


async def test_two_sandboxes_from_same_seed_are_independent(seed_dir):
    sbx1 = LocalProcessSandbox()
    sbx2 = LocalProcessSandbox()
    await sbx1.start(seed_dir)
    await sbx2.start(seed_dir)
    try:
        await sbx1.write_file("file.txt", "sandbox1 change")
        await sbx2.write_file("file.txt", "sandbox2 change")
        assert await sbx1.read_file("file.txt") == "sandbox1 change"
        assert await sbx2.read_file("file.txt") == "sandbox2 change"
    finally:
        await sbx1.stop()
        await sbx2.stop()


async def test_sandbox_delete_file(seed_dir):
    sbx = LocalProcessSandbox()
    await sbx.start(seed_dir)
    try:
        assert await sbx.exists("file.txt")
        await sbx.delete_file("file.txt")
        assert not await sbx.exists("file.txt")
    finally:
        await sbx.stop()


async def test_sandbox_path_escape_is_blocked(seed_dir):
    sbx = LocalProcessSandbox()
    await sbx.start(seed_dir)
    try:
        with pytest.raises(ValueError):
            await sbx.read_file("../../etc/passwd")
    finally:
        await sbx.stop()


async def test_sandbox_run_command_captures_output_and_exit_code(seed_dir):
    sbx = LocalProcessSandbox()
    await sbx.start(seed_dir)
    try:
        chunks = []
        async for chunk in sbx.run_command_stream("echo hello; exit 3", timeout_s=5):
            chunks.append(chunk)
        result = sbx.last_result
        assert result is not None
        assert result.exit_code == 3
        assert "hello" in result.stdout
    finally:
        await sbx.stop()


async def test_sandbox_command_timeout_is_recorded(seed_dir):
    sbx = LocalProcessSandbox()
    await sbx.start(seed_dir)
    try:
        async for _ in sbx.run_command_stream("sleep 5", timeout_s=0.2):
            pass
        result = sbx.last_result
        assert result is not None
        assert result.timed_out is True
    finally:
        await sbx.stop()


async def test_sandbox_stop_cleans_up_workdir(seed_dir):
    sbx = LocalProcessSandbox()
    await sbx.start(seed_dir)
    workdir = sbx._workdir
    assert workdir.exists()
    await sbx.stop()
    assert not workdir.exists()


async def test_snapshot_diff_detects_added_modified_removed(seed_dir):
    sbx = LocalProcessSandbox()
    await sbx.start(seed_dir)
    try:
        await sbx.write_file("file.txt", "changed")          # modified
        await sbx.write_file("brand_new.txt", "new content")  # added
        await sbx.delete_file("subdir/nested.txt")             # removed
        diff = await sbx.snapshot_diff(seed_dir)
        assert "file.txt" in diff["modified"]
        assert "brand_new.txt" in diff["added"]
        assert "subdir/nested.txt" in diff["removed"]
    finally:
        await sbx.stop()


async def test_snapshot_diff_ignores_pycache_and_pytest_cache_noise(seed_dir):
    sbx = LocalProcessSandbox()
    await sbx.start(seed_dir)
    try:
        await sbx.write_file("__pycache__/module.cpython-312.pyc", "binary junk")
        await sbx.write_file(".pytest_cache/README.md", "cache readme")
        await sbx.write_file("real_change.py", "print('hi')")
        diff = await sbx.snapshot_diff(seed_dir)
        assert diff["added"] == ["real_change.py"]
    finally:
        await sbx.stop()


def test_local_sandbox_isolation_level_is_process_only():
    sbx = LocalProcessSandbox()
    assert sbx.isolation_level == IsolationLevel.PROCESS_ONLY


@pytest.mark.parametrize("sandbox_type, root_attr", [
    (LocalProcessSandbox, "_workdir"),
    (DockerSandbox, "_host_dir"),
])
async def test_file_tool_rejects_sibling_with_matching_root_prefix(tmp_path, sandbox_type, root_attr):
    root = tmp_path / "work"
    root.mkdir()
    sibling = tmp_path / "work-other"
    sibling.mkdir()
    (sibling / "secret.txt").write_text("outside")
    sandbox = sandbox_type()
    setattr(sandbox, root_attr, root)

    with pytest.raises(ValueError, match="escapes sandbox"):
        await sandbox.read_file("../work-other/secret.txt")


@pytest.mark.parametrize("sandbox_type, root_attr", [
    (LocalProcessSandbox, "_workdir"),
    (DockerSandbox, "_host_dir"),
])
async def test_file_tool_accepts_symlinked_root(tmp_path, sandbox_type, root_attr):
    real_root = tmp_path / "real"
    real_root.mkdir()
    (real_root / "file.txt").write_text("inside")
    linked_root = tmp_path / "linked"
    linked_root.symlink_to(real_root, target_is_directory=True)
    sandbox = sandbox_type()
    setattr(sandbox, root_attr, linked_root)
    assert await sandbox.read_file("file.txt") == "inside"
