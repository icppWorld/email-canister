"""The tests list every method of the .did, and the test build's .did has each
as it is: tools/check_method_lists.py, which .githooks/pre-push runs.

$ pytest test/test_check_method_lists.py
"""

# pylint: disable=missing-function-docstring

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).parent.parent / "tools" / "check_method_lists.py"


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_method_lists", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test__the_lists_match_the_did() -> None:
    assert load().main() == 0


def test__a_method_missing_from_mailbox_calls_is_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    check = load()
    source = check.TEST_MAILBOX.read_text()
    assert '    "mail_blocked": "()",\n' in source
    lacking = tmp_path / "test_mailbox.py"
    lacking.write_text(source.replace('    "mail_blocked": "()",\n', ""))
    monkeypatch.setattr(check, "TEST_MAILBOX", lacking)
    assert check.main() == 1
    assert "MAILBOX_CALLS lacks mail_blocked" in capsys.readouterr().out


@pytest.mark.parametrize(
    "line, changed, name",
    [
        (
            '"admin_settings" : () -> (Settings) query;',
            '"admin_settings" : () -> (text) query;',
            "admin_settings",
        ),
        ("  quota_bytes : opt nat64;", "  quota_bytes : nat64;", "type NewMailbox"),
        ('"mail_me" :', '"mail_you" :', "mail_me"),
    ],
)
def test__a_type_or_method_that_differs_in_the_test_build_is_found(
    line: str, changed: str, name: str, tmp_path: Path
) -> None:
    check = load()
    source = check.TEST_DID.read_text()
    assert source.count(line) == 1
    differing = tmp_path / "email-canister-test.did"
    differing.write_text(source.replace(line, changed))
    want, have = check.did_interface(check.DID), check.did_interface(differing)
    assert check.differences(want, have) == 1
    assert have.get(name) != want[name]


def test__every_method_of_the_did_is_compared() -> None:
    check = load()
    compared = check.did_interface(check.DID)
    assert check.did_methods(check.DID) <= set(compared)
    assert len([name for name in compared if name.startswith("type ")]) == len(
        [x for x in check.DID.read_text().splitlines() if x.startswith("type ")]
    )
