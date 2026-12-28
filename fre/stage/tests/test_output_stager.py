import tarfile
import os
from pathlib import Path

from click.testing import CliRunner
import click
import pytest

from fre.stage import output_stager


def test_validate_path_rejects_missing_path(tmp_path):
    missing_path = tmp_path / "missing"

    with pytest.raises(click.ClickException, match="doesn't exist"):
        output_stager.validate_path(missing_path)


def test_create_tar_archive_contains_work_files(tmp_path):
    work_dir = tmp_path / "work"
    arch_dir = tmp_path / "archive"
    work_dir.mkdir()
    arch_dir.mkdir()
    (work_dir / "input.txt").write_text("staged output")

    output_stager.create_tar_archive(work_dir, arch_dir)

    with tarfile.open(arch_dir / "archive.tar") as archive:
        input_member = next(
            member for member in archive.getmembers()
            if Path(member.name).name == "input.txt"
        )
        assert archive.extractfile(input_member).read() == b"staged output"


def test_acquire_lock_uses_filelock_and_releases_it(tmp_path):
    lock_target = tmp_path / "experiment.history"

    for _ in range(2):
        with output_stager.acquire_lock(lock_target):
            assert Path(f"{lock_target}.lock").exists()


def test_acquire_lock_reports_contention(tmp_path, monkeypatch):
    acquired = {}

    class ContendedFileLock:
        def __init__(self, _path):
            pass

        def acquire(self, timeout):
            acquired["timeout"] = timeout
            raise output_stager.Timeout(timeout)

    monkeypatch.setattr(output_stager, "FileLock", ContendedFileLock)
    lock_target = tmp_path / "experiment.history"

    with pytest.raises(click.ClickException, match="locked by another process"):
        with output_stager.acquire_lock(lock_target):
            pass
    assert acquired["timeout"] == output_stager.LOCK_TIMEOUT_SECONDS


def test_output_stager_cli_creates_archive(tmp_path):
    work_dir = tmp_path / "work"
    arch_dir = tmp_path / "archive"
    work_dir.mkdir()
    arch_dir.mkdir()
    (work_dir / "input.txt").write_text("staged output")

    result = CliRunner().invoke(
        output_stager.outputStager,
        ["--mode", "history", "experiment", str(work_dir), str(arch_dir)],
    )

    assert result.exit_code == 0, result.output
    assert (arch_dir / "archive.tar").is_file()


@pytest.mark.parametrize("invalid_dir", ["work", "archive"])
def test_output_stager_rejects_non_directory(tmp_path, invalid_dir):
    work_dir = tmp_path / "work"
    arch_dir = tmp_path / "archive"
    for path in (work_dir, arch_dir):
        if path.name == invalid_dir:
            path.touch()
        else:
            path.mkdir()

    result = CliRunner().invoke(
        output_stager.outputStager,
        ["--mode", "history", "experiment", str(work_dir), str(arch_dir)],
    )

    assert result.exit_code != 0
    assert f"Error: The pathname '{tmp_path / invalid_dir}' is not a directory" in result.output


def test_output_stager_rejects_unwritable_archive_directory(tmp_path, monkeypatch):
    work_dir = tmp_path / "work"
    arch_dir = tmp_path / "archive"
    work_dir.mkdir()
    arch_dir.mkdir()
    real_access = os.access

    def access(path, mode):
        if path == arch_dir and mode == (os.W_OK | os.X_OK):
            return False
        return real_access(path, mode)

    monkeypatch.setattr(output_stager.os, "access", access)
    result = CliRunner().invoke(
        output_stager.outputStager,
        ["--mode", "history", "experiment", str(work_dir), str(arch_dir)],
    )

    assert result.exit_code != 0
    assert f"Error: The directory '{arch_dir}' must be writable and accessible" in result.output
    assert not (arch_dir / "archive.tar").exists()


def test_output_stager_reports_lock_failure(tmp_path, monkeypatch):
    work_dir = tmp_path / "work"
    arch_dir = tmp_path / "archive"
    work_dir.mkdir()
    arch_dir.mkdir()

    def fail_lock(*args, **kwargs):
        raise PermissionError("permission denied")

    monkeypatch.setattr(output_stager, "FileLock", fail_lock)
    result = CliRunner().invoke(
        output_stager.outputStager,
        ["--mode", "history", "experiment", str(work_dir), str(arch_dir)],
    )

    assert result.exit_code != 0
    assert "Error: Failed to acquire lock" in result.output
    assert "permission denied" in result.output


def test_output_stager_reports_archive_failure(tmp_path, monkeypatch):
    work_dir = tmp_path / "work"
    arch_dir = tmp_path / "archive"
    work_dir.mkdir()
    arch_dir.mkdir()

    def fail_open(*args, **kwargs):
        raise PermissionError("permission denied")

    monkeypatch.setattr(output_stager.tarfile, "open", fail_open)
    result = CliRunner().invoke(
        output_stager.outputStager,
        ["--mode", "history", "experiment", str(work_dir), str(arch_dir)],
    )

    assert result.exit_code != 0
    assert "Error: Failed to create TAR archive: permission denied" in result.output


def test_output_stager_reports_interrupt(tmp_path, monkeypatch):
    work_dir = tmp_path / "work"
    arch_dir = tmp_path / "archive"
    work_dir.mkdir()
    arch_dir.mkdir()
    requeued = []

    def interrupt(*args):
        raise KeyboardInterrupt

    monkeypatch.setattr(output_stager, "create_tar_archive", interrupt)
    monkeypatch.setattr(output_stager, "requeue_slurm_job", lambda: requeued.append(True))
    result = CliRunner().invoke(
        output_stager.outputStager,
        ["--mode", "history", "experiment", str(work_dir), str(arch_dir)],
    )

    assert result.exit_code == 130
    assert "Error: Output staging interrupted." in result.output
    assert requeued == [True]
