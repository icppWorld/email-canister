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
        ["requirements.txt"],
        ["docker/.env"],
        ["docker/Dockerfile.base", "src/main.cpp"],
    ],
)
def test__a_toolchain_change_gets_the_reproducible_build(files: list[str]) -> None:
    assert decide(*files) == {"run-tests": "true", "toolchain": "true"}


@pytest.mark.parametrize(
    "files",
    [
        ["src/main.cpp"],
        ["test/requirements.txt"],
        ["webmail/docker/x.ts"],
        ["requirements.txt.bak"],
        [],
    ],
)
def test__other_changes_do_not(files: list[str]) -> None:
    assert decide(*files) == {"run-tests": "true", "toolchain": "false"}


def test__only_docs_skips_the_tests() -> None:
    assert decide("docs/design.md", "README.md") == {
        "run-tests": "false",
        "toolchain": "false",
    }
