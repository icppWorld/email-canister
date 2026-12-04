"""The tests list every method of the .did: tools/check_method_lists.py, which
.githooks/pre-push runs.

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
