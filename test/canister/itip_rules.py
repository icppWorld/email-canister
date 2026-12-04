"""What an iCalendar text the canister writes must be, read from the RFCs, not
from the canister's code: content lines (RFC 5545 3.1), a VTIMEZONE for each
TZID (3.2.19), the properties a VEVENT needs (3.6.1), and the restriction
tables of RFC 5546 3.2.2 (REQUEST), 3.2.3 (REPLY) and 3.2.5 (CANCEL).

Each check raises AssertionError naming the rule it found broken."""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# The presence rules of RFC 5546's tables for a VEVENT, as (least, most),
# with None for no most: the rows that say 1, 1+, 0 or "0 or 1"
AT_MOST_ONCE = [
    "CLASS",
    "CREATED",
    "DESCRIPTION",
    "DTEND",
    "DTSTART",
    "DURATION",
    "GEO",
    "LAST-MODIFIED",
    "LOCATION",
    "PRIORITY",
    "RECURRENCE-ID",
    "RRULE",
    "SEQUENCE",
    "STATUS",
    "SUMMARY",
    "TRANSP",
    "URL",
]
Presence = Dict[str, Tuple[int, Optional[int]]]
ONCE: Presence = {name: (0, 1) for name in AT_MOST_ONCE}
TABLES: Dict[str, Presence] = {
    "REQUEST": {  # 3.2.2
        **ONCE,
        "ATTENDEE": (1, None),
        "DTSTAMP": (1, 1),
        "DTSTART": (1, 1),
        "ORGANIZER": (1, 1),
        "SUMMARY": (1, 1),
        "UID": (1, 1),
        "REQUEST-STATUS": (0, 0),
    },
    "REPLY": {  # 3.2.3
        **ONCE,
        "ATTENDEE": (1, 1),
        "DTSTAMP": (1, 1),
        "ORGANIZER": (1, 1),
        "UID": (1, 1),
    },
    "CANCEL": {  # 3.2.5
        **ONCE,
        "DTSTAMP": (1, 1),
        "ORGANIZER": (1, 1),
        "SEQUENCE": (1, 1),
        "UID": (1, 1),
        "REQUEST-STATUS": (0, 0),
    },
}
# A VEVENT of a calendar without METHOD, as the feed (RFC 5545 3.6.1)
FEED: Presence = {"UID": (1, 1), "DTSTAMP": (1, 1), "DTSTART": (1, 1)}
# The methods whose VEVENT has no VALARM, and the STATUS values a method
# allows
NO_ALARM = ("REPLY", "CANCEL")
STATUS_OF = {"REQUEST": ("TENTATIVE", "CONFIRMED"), "CANCEL": ("CANCELLED",)}


@dataclass
class Property:
    """One content line, unfolded"""

    name: str  # in upper case
    params: Dict[str, str]  # names in upper case, values unquoted
    value: str


@dataclass
class Component:
    """BEGIN to END, with its properties and the components in it"""

    name: str
    properties: List[Property] = field(default_factory=list)
    children: List["Component"] = field(default_factory=list)

    def all(self, name: str) -> List[Property]:
        """Its properties of that name"""
        return [p for p in self.properties if p.name == name]

    def one(self, name: str) -> str:
        """The value of its one property of that name"""
        found = self.all(name)
        assert len(found) == 1, f"{self.name} has {len(found)} {name}"
        return found[0].value


def content_lines(text: bytes) -> List[str]:
    """The unfolded lines of a text that RFC 5545 3.1 calls well written: each
    line ends in CRLF, is at most 75 octets, and no fold splits a UTF-8
    character"""
    assert text.endswith(b"\r\n"), "the text does not end in CRLF (3.1)"
    for line in text[:-2].split(b"\r\n"):
        assert b"\n" not in line and b"\r" not in line, "a bare CR or LF (3.1)"
        assert len(line) <= 75, f"a line of {len(line)} octets (3.1): {line!r}"
        if line[:1] in (b" ", b"\t"):
            assert (
                line[1:2] and (line[1] & 0xC0) != 0x80
            ), f"a fold inside a character (3.1): {line!r}"
    return unfolded(text)


def unfolded(text: bytes) -> List[str]:
    """The lines of a text, unfolded byte by byte however it was folded (RFC
    5545 3.1)"""
    lines: List[bytes] = []
    for line in (text[:-2] if text.endswith(b"\r\n") else text).split(b"\r\n"):
        if line[:1] in (b" ", b"\t") and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    return [line.decode("utf-8") for line in lines]


PARAM_VALUE = r'(?:"[^"]*"|[^";:]*)'


def parse_property(line: str) -> Property:
    """NAME;PARAM=value;PARAM="quoted":VALUE (RFC 5545 3.1, 3.2)"""
    found = re.match(rf"([A-Za-z0-9-]+)((?:;[^:;=]+={PARAM_VALUE})*):(.*)$", line)
    assert found, f"not a content line (3.1): {line}"
    params = {
        name.upper(): value.strip('"')
        for name, value in re.findall(rf";([^:;=]+)=({PARAM_VALUE})", found.group(2))
    }
    return Property(found.group(1).upper(), params, found.group(3))


def parse(text: bytes) -> Component:
    """The one VCALENDAR in `text`, its components nested (RFC 5545 3.4)"""
    stack: List[Component] = []
    calendar: Optional[Component] = None
    for line in content_lines(text):
        prop = parse_property(line)
        if prop.name == "BEGIN":
            assert stack or (prop.value == "VCALENDAR" and calendar is None), line
            stack.append(Component(prop.value.upper()))
        elif prop.name == "END":
            assert stack and stack[-1].name == prop.value.upper(), f"END {line}"
            done = stack.pop()
            if stack:
                stack[-1].children.append(done)
            else:
                calendar = done
        else:
            assert stack, f"a line outside the VCALENDAR: {line}"
            stack[-1].properties.append(prop)
    assert calendar is not None and not stack, "the components do not nest (3.4)"
    return calendar


def zone_names(component: Component) -> List[str]:
    """The TZIDs its properties name, in its subcomponents too"""
    names = [p.params["TZID"] for p in component.properties if "TZID" in p.params]
    for child in component.children:
        names += zone_names(child)
    return names


def check_calendar(text: bytes, method: Optional[str] = None) -> Component:
    """Checks a whole calendar: with METHOD `method`, or none, as the feed"""
    calendar = parse(text)
    assert calendar.one("VERSION") == "2.0", "VERSION is not 2.0 (3.7.4)"
    calendar.one("PRODID")
    methods = [p.value.upper() for p in calendar.all("METHOD")]
    assert methods == ([method] if method else []), f"METHOD {methods} (3.7.2)"
    defined = [z.one("TZID") for z in calendar.children if z.name == "VTIMEZONE"]
    assert len(defined) == len(set(defined)), "a VTIMEZONE twice (3.6.5)"
    events = [c for c in calendar.children if c.name == "VEVENT"]
    assert events, "no VEVENT"
    for event in events:
        for name in zone_names(event):
            assert name in defined, f"TZID {name} has no VTIMEZONE (3.2.19)"
        check_presence(event, method or "the feed", TABLES[method] if method else FEED)
        if method:
            check_method(event, method)
    if method is not None:
        uids = {e.one("UID") for e in events}
        assert len(uids) == 1, "the VEVENTs of one message share one UID (RFC 5546)"
    return calendar


def check_presence(event: Component, what: str, table: Presence) -> None:
    """How often each property of the table is in one VEVENT"""
    for name, (least, most) in table.items():
        count = len(event.all(name))
        assert count >= least, f"{what} has {count} {name}, not {least} or more"
        assert most is None or count <= most, f"{what} has {count} {name}"


def check_method(event: Component, method: str) -> None:
    """The rest of RFC 5546's rules for the method, of one VEVENT"""
    assert not (
        event.all("DTEND") and event.all("DURATION")
    ), f"{method} has both DTEND and DURATION"
    if method in NO_ALARM:
        assert not event.children, f"a {method} VEVENT has a VALARM"
    status = [p.value for p in event.all("STATUS")]
    if status:
        assert status[0] in STATUS_OF.get(method, status), f"{method} STATUS {status}"
    for prop in event.all("ORGANIZER") + event.all("ATTENDEE"):
        assert prop.value.lower().startswith(
            "mailto:"
        ), f"{prop.name} is no mailto: address (RFC 6047 2.3)"
