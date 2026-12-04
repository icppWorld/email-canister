"""The RFC 5546 examples that test_itip.py sends, and the copies its tests
make of them, read by itip_rules.py alone. It needs no replica, so it runs in
seconds before a push:

$ pytest test/test_itip_fixtures.py

A copy that breaks its example, such as a substitution that leaves a line's
indent behind and so folds the next line into the one before, fails here
instead of on CI.
"""

import re
from typing import List

import pytest

# pylint: disable=missing-function-docstring

from canister import test_itip
from canister.itip_rules import Component, parse

# Printed wrong in the RFC (docs/protocols.md lists them): test_itip.py sends
# them as printed, and the first two corrected as well
PRINTED_WRONG = {"REQUEST_4_2_1", "FUTURE_4_4_5", "CANCEL_4_2_9"}

# What test_itip.py sends as a calendar: its constants in upper case that
# hold one
EXAMPLES = sorted(
    name
    for name, value in vars(test_itip).items()
    if name.isupper()
    and isinstance(value, str)
    and "BEGIN:VCALENDAR" in value
    and name not in PRINTED_WRONG
)

# The properties whose values are dates or times (RFC 5545 3.3.4, 3.3.5), and
# the form of one
TIMES = ("DTSTART", "DTEND", "DTSTAMP", "RECURRENCE-ID", "EXDATE", "RDATE")
DATE_TIME = re.compile(r"\d{8}(T\d{6}Z?)?")
# A part of a recurrence rule: NAME=value (RFC 5545 3.3.10)
RULE_PART = re.compile(r"[A-Z]+=[A-Za-z0-9,+-]+")


def events(calendar: Component) -> List[Component]:
    return [c for c in calendar.children if c.name == "VEVENT"]


def test__test_itip_sends_examples() -> None:
    assert len(EXAMPLES) > 20
    for name in ("GROUP_REQUEST", "REPEAT_4_4_1_WITHOUT_RDATE", "NAMED_FUTURE_4_4_5"):
        assert name in EXAMPLES


@pytest.mark.parametrize("name", EXAMPLES)
def test__each_example_is_well_formed(name: str) -> None:
    """Its lines, as test_itip.py sends them, are content lines of components
    that nest, with dates and rules of the RFC's forms"""
    calendar = parse(test_itip.example(getattr(test_itip, name), {}).encode())
    assert events(calendar), f"{name} has no VEVENT"
    for event in events(calendar):
        for prop in event.properties:
            if prop.name in TIMES:
                for value in prop.value.split(","):
                    assert DATE_TIME.fullmatch(value), f"{name}: {prop.name}:{value}"
            if prop.name == "RRULE":
                for part in prop.value.split(";"):
                    assert RULE_PART.fullmatch(part), f"{name}: RRULE part {part}"
