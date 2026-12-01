"""What a pull request's changed files ask of CI: scripts/pr-changes.sh.

$ pytest test/test_pr_changes.py
"""

import subprocess
from pathlib import Path

import pytest

# pylint: disable=missing-function-docstring

SCRIPT = Path(__file__).parent.parent / "scripts" / "pr-changes.sh"


def decide(*files: str) -> dict[str, str]:
    out = subprocess.run(
        [SCRIPT], input="\n".join(files), capture_output=True, text=True, check=True
    ).stdout
    return dict(line.split("=", 1) for line in out.splitlines())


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
    assert decide(*files) == {"run-tests": "true", "toolchain": "true"}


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
    assert decide(*files) == {"run-tests": "true", "toolchain": "false"}


@pytest.mark.parametrize(
    "files", [["docs/design.md", "README.md"], ["docker/README.md"]]
)
def test__only_docs_skips_the_tests_and_the_build(files: list[str]) -> None:
    assert decide(*files) == {"run-tests": "false", "toolchain": "false"}


def test__a_name_that_is_not_utf8_is_read_as_text() -> None:
    out = subprocess.run(
        [SCRIPT], input=b"docker/\xff\n", capture_output=True, check=True
    ).stdout
    assert b"toolchain=true" in out
