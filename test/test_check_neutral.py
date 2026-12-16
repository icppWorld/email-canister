"""The neutral check lets the repository's own address and the webmail's default
look through, and still finds its owner's name anywhere else:
scripts/check-neutral.sh, with a denylist that holds only that name.

$ pytest test/test_check_neutral.py
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

# pylint: disable=missing-function-docstring


SCRIPT = Path(__file__).parent.parent / "scripts" / "check-neutral.sh"
# The owner's name is never written out here: the check would find it
_address = re.search(
    r"^OWN_ADDRESS=(\S+)$", SCRIPT.read_text(encoding="utf-8"), re.MULTILINE
)
ADDRESS = _address.group(1) if _address else ""
OWNER = ADDRESS.split("/", maxsplit=1)[0]


def check(*args: str, names: str = OWNER) -> "subprocess.CompletedProcess[str]":
    return subprocess.run(
        [str(SCRIPT), *args],
        env={**os.environ, "NEUTRAL_DENYLIST_TEXT": names},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "line",
    [
        ADDRESS,
        f"https://github.com/{ADDRESS}",
        f"git@github.com:{ADDRESS}.git",
        f"See {ADDRESS}.",
        f"See {ADDRESS}...",
        f"{ADDRESS} {ADDRESS},{ADDRESS}",
        f"[here](https://github.com/{ADDRESS}/releases) or `{ADDRESS}`",
        f"the {OWNER} brand, and the {OWNER} brand's logo.",
    ],
)
def test_own_address_passes(tmp_path: Path, line: str) -> None:
    (tmp_path / "file.md").write_text(f"{line}\n", encoding="utf-8")
    result = check(str(tmp_path))
    assert result.returncode == 0, result.stdout + result.stderr
    result = check("--message", str(tmp_path / "file.md"))
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "line",
    [
        OWNER,
        f"mail.{OWNER}.com",
        f"github.com/{OWNER}",
        f"{OWNER}/another-repository",
        f"{ADDRESS}-mail",
        f"{ADDRESS}.mail",
        f"{ADDRESS}...mail",
        f"my{ADDRESS}",
        f"my-{ADDRESS}",
        f"{ADDRESS} runs for {OWNER}",
        f"the {OWNER} branding",
        f"my-{OWNER} brand",
        f"the {OWNER} brand of {OWNER}",
    ],
)
def test_owner_elsewhere_is_found(tmp_path: Path, line: str) -> None:
    (tmp_path / "file.md").write_text(f"first\n{line}\n", encoding="utf-8")
    result = check(str(tmp_path))
    assert result.returncode == 1, result.stdout + result.stderr
    # The report shows the line as it is in the file
    assert f"file.md:2:{line}" in result.stdout


def test_owner_in_a_file_name_is_found(tmp_path: Path) -> None:
    (tmp_path / f"{OWNER}.md").write_text("nothing\n", encoding="utf-8")
    assert check(str(tmp_path)).returncode == 1


@pytest.mark.parametrize(
    "folder", ["webmail/brand/default-brand", "webmail/default-brand"]
)
def test_only_the_default_brands_files_hold_the_owner(
    tmp_path: Path, folder: str
) -> None:
    logo = tmp_path / folder / "logos" / "logo.svg"
    logo.parent.mkdir(parents=True)
    logo.write_text(f"<svg><title>{OWNER}</title></svg>\n", encoding="utf-8")
    result = check(str(tmp_path))
    assert result.returncode == 0, result.stdout + result.stderr

    # None of the other names
    logo.write_text(f"<svg><title>{OWNER} example</title></svg>\n", encoding="utf-8")
    assert check(str(tmp_path), names=f"{OWNER}\nexample").returncode == 1

    # Nor one that holds the owner's name
    logo.write_text(f"<svg><title>{OWNER}-mail</title></svg>\n", encoding="utf-8")
    assert check(str(tmp_path), names=f"{OWNER}-mail").returncode == 1

    # Nor another repository of the owner's
    logo.write_text(f"{OWNER}/another-repository\n", encoding="utf-8")
    assert check(str(tmp_path)).returncode == 1

    # And the same file next to that folder
    logo.write_text("<svg/>\n", encoding="utf-8")
    other = tmp_path / folder / ".." / "logo.svg"
    other.write_text(f"<svg><title>{OWNER}</title></svg>\n", encoding="utf-8")
    assert check(str(tmp_path)).returncode == 1
