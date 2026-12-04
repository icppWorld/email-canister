"""What a pull request's changed files ask of CI: scripts/pr-changes.sh.

$ pytest test/test_pr_changes.py
"""

import re
import subprocess
from pathlib import Path

import pytest

# pylint: disable=missing-function-docstring

ROOT = Path(__file__).parent.parent
SCRIPT = ROOT / "scripts" / "pr-changes.sh"
JOBS = ("build", "native", "replica", "webmail", "bridge")


def decide(*files: str) -> dict[str, str]:
    out = subprocess.run(
        [SCRIPT], input="\n".join(files), capture_output=True, text=True, check=True
    ).stdout
    return dict(line.split("=", 1) for line in out.splitlines())


def jobs(*files: str) -> set[str]:
    """The jobs the files need"""
    asks = decide(*files)
    return {job for job in JOBS if asks[job] == "true"}


@pytest.mark.parametrize(
    "files",
    [
        ["docker/.env"],
        ["docker/Dockerfile.base", "src/main.cpp"],
        ["scripts/build_wasm_docker.sh"],
        ["scripts/make-release-zip.sh"],
        [".dockerignore"],
        ["docs/design.md", "docker/.env"],
    ],
)
def test__a_toolchain_change_gets_the_reproducible_build(files: list[str]) -> None:
    assert decide(*files)["toolchain"] == "true"
    assert jobs(*files) == set(JOBS)


@pytest.mark.parametrize(
    "files",
    [
        ["src/main.cpp"],
        ["requirements.txt"],
        ["webmail/docker/x.ts"],
        ["scripts/build_wasm_docker.sh.bak"],
        ['"docs/a\\nb.md"'],
        [],
    ],
)
def test__other_changes_do_not(files: list[str]) -> None:
    assert decide(*files)["toolchain"] == "false"


@pytest.mark.parametrize(
    "files", [["docs/design.md", "README.md"], ["docker/README.md"]]
)
def test__only_docs_skips_the_tests_and_the_build(files: list[str]) -> None:
    assert decide(*files) == {job: "false" for job in (*JOBS, "toolchain")}


@pytest.mark.parametrize(
    "files, needed",
    [
        (["test/canister/test_mailbox.py"], {"build", "replica"}),
        (["test/canister/test_outbox.py", "docs/x.md"], {"build", "replica"}),
        (["webmail/src/Inbox.tsx"], {"build", "webmail"}),
        (["webmail/e2e/basics.spec.ts", "webmail/package.json"], {"build", "webmail"}),
        (["bridge/lib/Relay.mo"], {"bridge"}),
        (["test/bridge/relay.test.ts"], {"bridge"}),
        (
            ["test/canister/test_check.py", "webmail/src/App.tsx"],
            {"build", "replica", "webmail"},
        ),
    ],
)
def test__an_area_runs_only_its_own_jobs(files: list[str], needed: set[str]) -> None:
    assert jobs(*files) == needed


@pytest.mark.parametrize(
    "files",
    [
        # The backend's Candid interface, which the webmail and its tests share
        ["webmail/src/idl.ts"],
        ["webmail/src/App.tsx", "src/main.cpp"],
        ["test/canister/test_check.py", "test/test_charsets.py"],
        ["test/canister.py"],
        ["webmail"],
        ["Makefile"],
        [".github/workflows/cicd.yml"],
        ["scripts/pr-changes.sh"],
        ["icp.yaml"],
        ['"webmail/a\\nb.ts"'],
        [],
    ],
)
def test__a_path_no_area_claims_runs_every_job(files: list[str]) -> None:
    assert jobs(*files) == set(JOBS)


def test__the_workflow_gates_a_job_on_each_output() -> None:
    workflow = (ROOT / ".github" / "workflows" / "cicd.yml").read_text()
    for name in (*JOBS, "toolchain"):
        assert re.search(rf"needs\.changes\.outputs\.{name} == 'true'", workflow), name


def test__a_name_that_is_not_utf8_is_read_as_text() -> None:
    out = subprocess.run(
        [SCRIPT], input=b"docker/\xff\n", capture_output=True, check=True
    ).stdout
    assert b"toolchain=true" in out
