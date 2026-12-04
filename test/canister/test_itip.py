"""The calendar against iTIP (RFC 5546) and iCalendar (RFC 5545), on a local
replica. First the examples of RFC 5546 section 4, sent by mail as the RFC
writes them, with what the calendar keeps, what its feed serves and what it
sends, each checked against the RFCs' rules in itip_rules.py. Then the edge
cases of each method: no ORGANIZER, one date of a repeat, a lower SEQUENCE,
an equal DTSTAMP, an attendee removed, a TZID without its VTIMEZONE and a fold
inside a character. docs/protocols.md maps them to the RFCs' sections.

$ make build-test
$ icp network start -d
$ pytest --network=local --identity=$TEST_IDENTITY test/canister/test_itip.py

Reinstalls the email-canister-test canister, which erases its mail.
"""

# pylint: disable=missing-function-docstring, redefined-outer-name, unused-argument

import re
import textwrap
from typing import Dict, List, Optional

import pytest

from .itip_rules import Component, check_calendar, unfolded
from .support import CANISTER_NAME, DOMAIN, add_mailbox, call, icp, unescaped
from .test_calendar import feed, put, uids_in, vevent
from .test_invitation import (
    DAILY,
    GUESTS,
    ZONED,
    accept,
    address,
    answer,
    answer_from,
    answered,
    events,
    guest_line,
    ics,
    one_date,
    only_event,
    put_with_guests,
    reply,
    send,
    sent_calendar,
    to_guests,
)
from .test_invitation import clean  # pylint: disable=unused-import
from .test_mailbox import USER_A, principal_of

ALICE = f"alice@{DOMAIN}"
CONFERENCE = "calsrv.example.com-873970198738777@example.com"


@pytest.fixture(scope="module", autouse=True)
def canister(network: str, identity: str) -> None:
    icp("deploy", CANISTER_NAME, "--mode", "reinstall", "--yes", identity=identity)
    icp("canister", "top-up", "--amount", "20t", CANISTER_NAME, identity=identity)
    call("admin_set_domain", f'("{DOMAIN}")')
    assert "error" not in add_mailbox("alice", principal_of(USER_A)).lower()
    # Nothing receives what it is sent: the message only waits in the outbox
    call("admin_set_bridge", '(principal "aaaaa-aa")')


# Two cycles of 28 years: the examples' dates fall on the same weekdays, and
# in the future, where the feed serves them
YEARS = 56


def example(text: str, addresses: Dict[str, str]) -> str:
    """An example of RFC 5546 section 4 as mail carries it: its lines end in
    CRLF, its dates are YEARS later, and each address in `addresses` is
    replaced"""
    out = textwrap.dedent(text).strip("\n").replace("\n", "\r\n") + "\r\n"
    out = re.sub(r"\b(199[78])(?=\d{4})", lambda m: str(int(m[1]) + YEARS), out)
    for old, new in addresses.items():
        out = re.sub(rf"(?<![\w.]){re.escape(old)}", new, out)
    return out


def from_organizer(
    text: str, alice_is: str = "b@example.com", sender: str = "a@example.com"
) -> None:
    """An example as its organizer sends it, to the mailbox in the place of
    `alice_is`"""
    send(example(text, {alice_is: ALICE}), sender=sender, domain="example.com")


def from_guest(text: str, guest: str) -> None:
    """An example as `guest` answers the mailbox in the place of "A" """
    answer_from(example(text, {"a@example.com": ALICE}), guest, "example.com")


def stored() -> List[List[str]]:
    """The unfolded lines of each event as the calendar stores it: folded as
    its writer chose"""
    blocks = re.findall(r'\bvevent = "((?:[^"\\]|\\.)*)"', events())
    return [unfolded(unescaped(block)) for block in blocks]


def vevents(calendar: Component) -> List[Component]:
    return [c for c in calendar.children if c.name == "VEVENT"]


def checked(text: str, method: Optional[str] = None) -> List[Component]:
    """The VEVENTs of a calendar that meets the RFCs' rules"""
    return vevents(check_calendar(text.encode(errors="surrogateescape"), method))


def folded_inside_characters(text: str) -> bytes:
    """`text`, folded inside each character of more than one byte: RFC 5545
    3.1 asks writers not to, and a reader unfolds byte by byte"""
    out = bytearray()
    for char in text:
        data = char.encode()
        out += data[:1] + (b"\r\n " if len(data) > 1 else b"") + data[1:]
    return bytes(out)


# RFC 5546 4.2: a group event

REQUEST_4_2_1 = """
    BEGIN:VCALENDAR
    PRODID:-//Example/ExampleCalendarClient//EN
    METHOD:REQUEST
    VERSION:2.0
    BEGIN:VEVENT
    ORGANIZER:mailto:a@example.com
    ATTENDEE;ROLE=CHAIR;PARTSTAT=ACCEPTED;CN=A:mailto:a@example.com
    ATTENDEE;RSVP=TRUE;CUTYPE=INDIVIDUAL;CN=B:mailto:b@example.com
    ATTENDEE;RSVP=TRUE;CUTYPE=INDIVIDUAL;CN=C:mailto:c@example.com
    ATTENDEE;RSVP=TRUE;CUTYPE=INDIVIDUAL;CN=Hal:mailto:d@example.com
    ATTENDEE;RSVP=FALSE;CUTYPE=ROOM:conf_big@example.com
    ATTENDEE;ROLE=NON-PARTICIPANT;RSVP=FALSE:mailto:e@example.com
    DTSTAMP:19970611T190000Z
    DTSTART:19970701T200000Z
    DTEND:19970701T2100000Z
    SUMMARY:Conference
    UID:calsrv.example.com-873970198738777@example.com
    SEQUENCE:0
    STATUS:CONFIRMED
    END:VEVENT
    END:VCALENDAR
"""
# Its DTEND, as printed, has a digit too many
GROUP_REQUEST = REQUEST_4_2_1.replace("T2100000Z", "T210000Z")


def test__4_2_1_a_group_event_request_is_kept_answered_and_served() -> None:
    token = address()
    # As printed, the DTEND is no DATE-TIME (RFC 5545 3.3.5): not added
    from_organizer(REQUEST_4_2_1)
    assert uids_in(events()) == []
    from_organizer(GROUP_REQUEST)
    ((begin, uid_line, *rest),) = stored()
    assert begin == "BEGIN:VEVENT"
    assert re.fullmatch(r"UID:invitation-[0-9a-f]+", uid_line)
    # Only what docs/protocols.md, D4, keeps
    assert rest == [
        "DTSTAMP:20530611T190000Z",
        "SEQUENCE:0",
        "DTSTART:20530701T200000Z",
        "DTEND:20530701T210000Z",
        "SUMMARY:Conference",
        # Its organizer and guests, each as an address with its answer
        "ORGANIZER:mailto:a@example.com",
        "ATTENDEE;PARTSTAT=ACCEPTED:mailto:a@example.com",
        f"ATTENDEE:mailto:{ALICE}",
        "ATTENDEE:mailto:c@example.com",
        "ATTENDEE:mailto:d@example.com",
        "ATTENDEE:mailto:conf_big@example.com",
        "ATTENDEE:mailto:e@example.com",
        "STATUS:CONFIRMED",
        "END:VEVENT",
    ]
    sent, text = answered(only_event())
    assert 'to = vec { "a@example.com" }' in sent
    (event,) = checked(text, "REPLY")
    assert event.one("UID") == CONFERENCE and event.one("SEQUENCE") == "0"
    assert event.one("ORGANIZER") == "mailto:a@example.com"
    (attendee,) = event.all("ATTENDEE")
    assert attendee.value == f"mailto:{ALICE}"
    assert attendee.params == {"PARTSTAT": "ACCEPTED"}
    # Accepted with the answer, it is in the feed, a calendar without METHOD
    (served,) = checked(feed(token))
    assert served.one("SUMMARY") == "Conference"


UPDATE_4_2_3 = """
    BEGIN:VCALENDAR
    PRODID:-//Example/ExampleCalendarClient//EN
    METHOD:REQUEST
    VERSION:2.0
    BEGIN:VEVENT
    ORGANIZER:mailto:a@example.com
    ATTENDEE;ROLE=CHAIR;PARTSTAT=ACCEPTED:mailto:a@example.com
    ATTENDEE;RSVP=TRUE;CUTYPE=INDIVIDUAL:mailto:b@example.com
    ATTENDEE;RSVP=TRUE;CUTYPE=INDIVIDUAL:mailto:c@example.com
    ATTENDEE;RSVP=TRUE;CUTYPE=INDIVIDUAL;CN=Hal:mailto:d@example.com
    ATTENDEE;ROLE=NON-PARTICIPANT;RSVP=FALSE;
     CUTYPE=ROOM:mailto:conf@example.com
    ATTENDEE;ROLE=NON-PARTICIPANT;RSVP=FALSE:mailto:e@example.com
    DTSTART:19970701T180000Z
    DTEND:19970701T190000Z
    SUMMARY:Phone Conference
    UID:calsrv.example.com-873970198738777@example.com
    SEQUENCE:1
    DTSTAMP:19970613T190000Z
    STATUS:CONFIRMED
    END:VEVENT
    END:VCALENDAR
"""


def test__4_2_3_an_update_moves_the_event() -> None:
    from_organizer(GROUP_REQUEST)
    uid = only_event()
    from_organizer(UPDATE_4_2_3)
    assert only_event() == uid
    (lines,) = stored()
    assert {
        "SEQUENCE:1",
        "DTSTAMP:20530613T190000Z",
        "DTSTART:20530701T180000Z",
        "DTEND:20530701T190000Z",
        "SUMMARY:Phone Conference",
    } <= set(lines)


CANCEL_4_2_9 = """
    BEGIN:VCALENDAR
    PRODID:-//Example/ExampleCalendarClient//EN
    METHOD:CANCEL
    VERSION:2.0
    BEGIN:VEVENT
    ORGANIZER:mailto:a@example.com
    ATTENDEE;CUTYPE=INDIVIDUAL;mailto:a@example.com
    ATTENDEE;CUTYPE=INDIVIDUAL:mailto:b@example.com
    ATTENDEE;CUTYPE=INDIVIDUAL:mailto:c@example.com
    ATTENDEE;CUTYPE=INDIVIDUAL:mailto:d@example.com
    COMMENT:Mr. B cannot attend.  It's raining.  Lets cancel.
    UID:calsrv.example.com-873970198738777@example.com
    SEQUENCE:1
    STATUS:CANCELLED
    DTSTAMP:19970613T190000Z
    END:VEVENT
    END:VCALENDAR
"""


def test__4_2_9_a_cancel_deletes_the_event() -> None:
    from_organizer(GROUP_REQUEST)
    only_event()
    # Its first ATTENDEE line, whose last parameter has no value, is no
    # content line (RFC 5545 3.1); the rest of the message is read
    from_organizer(CANCEL_4_2_9)
    assert uids_in(events()) == []


CANCEL_4_2_10 = """
    BEGIN:VCALENDAR
    PRODID:-//Example/ExampleCalendarClient//EN
    METHOD:CANCEL
    VERSION:2.0
    BEGIN:VEVENT
    ORGANIZER:mailto:a@example.com
    ATTENDEE:mailto:b@example.com
    COMMENT:You're off the hook for this meeting
    UID:calsrv.example.com-873970198738777@example.com
    DTSTAMP:19970613T193000Z
    SEQUENCE:1
    END:VEVENT
    END:VCALENDAR
"""
UPDATE_4_2_10 = """
    BEGIN:VCALENDAR
    PRODID:-//Example/ExampleCalendarClient//EN
    METHOD:REQUEST
    VERSION:2.0
    BEGIN:VEVENT
    ORGANIZER:mailto:a@example.com
    ATTENDEE;ROLE=CHAIR;PARTSTAT=ACCEPTED:mailto:a@example.com
    ATTENDEE;CUTYPE=INDIVIDUAL:mailto:c@example.com
    ATTENDEE;CUTYPE=INDIVIDUAL:mailto:d@example.com
    ATTENDEE;CUTYPE=ROOM:mailto:cr_big@example.com
    ATTENDEE;ROLE=NON-PARTICIPANT;
     RSVP=FALSE:mailto:e@example.com
    DTSTAMP:19970611T190000Z
    DTSTART:19970701T200000Z
    DTEND:19970701T203000Z
    SUMMARY:Phone Conference
    UID:calsrv.example.com-873970198738777@example.com
    SEQUENCE:2
    STATUS:CONFIRMED
    END:VEVENT
    END:VCALENDAR
"""


def test__4_2_10_a_removed_attendee_loses_the_event() -> None:
    # "B" is sent a CANCEL without STATUS
    from_organizer(GROUP_REQUEST)
    from_organizer(CANCEL_4_2_10)
    assert uids_in(events()) == []


def test__4_2_10_the_attendees_left_get_the_update() -> None:
    from_organizer(GROUP_REQUEST, alice_is="c@example.com")
    # Its DTSTAMP is the first version's, its SEQUENCE later
    from_organizer(UPDATE_4_2_10, alice_is="c@example.com")
    (lines,) = stored()
    assert {"SEQUENCE:2", "DTEND:20530701T203000Z", "SUMMARY:Phone Conference"} <= set(
        lines
    )


NEW_ORGANIZER_4_2_11 = """
    BEGIN:VCALENDAR
    PRODID:-//Example/ExampleCalendarClient//EN
    METHOD:REQUEST
    VERSION:2.0
    BEGIN:VEVENT
    ORGANIZER:mailto:b@example.com
    ATTENDEE;ROLE=CHAIR;STATUS=ACCEPTED:mailto:b@example.com
    ATTENDEE;CUTYPE=INDIVIDUAL:mailto:c@example.com
    ATTENDEE;CUTYPE=INDIVIDUAL:mailto:d@example.com
    DTSTAMP:19970611T190000Z
    DTSTART:19970701T200000Z
    DTEND:19970701T203000Z
    RRULE:FREQ=WEEKLY
    SUMMARY:Phone Conference
    UID:123456@example.com
    SEQUENCE:1
    STATUS:CONFIRMED
    END:VEVENT
    END:VCALENDAR
"""


# The event as "A" sent it before: the RFC does not print it
FIRST_4_2_11 = NEW_ORGANIZER_4_2_11.replace(
    "ORGANIZER:mailto:b@example.com", "ORGANIZER:mailto:a@example.com"
).replace("SEQUENCE:1", "SEQUENCE:0")


def test__4_2_11_a_new_organizer_makes_a_new_invitation() -> None:
    """docs/protocols.md, D9: the organizer is part of what an update must
    match, so the old event stays"""
    from_organizer(FIRST_4_2_11, alice_is="c@example.com")
    old = only_event()
    from_organizer(NEW_ORGANIZER_4_2_11, "c@example.com", sender="b@example.com")
    assert len(set(uids_in(events())) - {old}) == 1


REQUEST_4_2_4 = """
    BEGIN:VCALENDAR
    PRODID:-//Example/ExampleCalendarClient//EN
    METHOD:REQUEST
    VERSION:2.0
    BEGIN:VEVENT
    ORGANIZER:mailto:a@example.com
    ATTENDEE;ROLE=CHAIR;PARTSTAT=ACCEPTED:mailto:a@example.com
    ATTENDEE;RSVP=TRUE;CUTYPE=INDIVIDUAL:mailto:b@example.com
    ATTENDEE;RSVP=TRUE;CUTYPE=INDIVIDUAL:mailto:c@example.com
    DTSTART:19970701T190000Z
    DTEND:19970701T200000Z
    SUMMARY:Discuss the Merits of the election results
    LOCATION:Green Conference Room
    UID:calsrv.example.com-873970198738777a@example.com
    SEQUENCE:0
    DTSTAMP:19970611T190000Z
    STATUS:CONFIRMED
    END:VEVENT
    END:VCALENDAR
"""
COUNTER_4_2_4 = """
    BEGIN:VCALENDAR
    PRODID:-//Example/ExampleCalendarClient//EN
    METHOD:COUNTER
    VERSION:2.0
    BEGIN:VEVENT
    ORGANIZER:mailto:a@example.com
    ATTENDEE;ROLE=CHAIR;PARTSTAT=ACCEPTED:mailto:a@example.com
    ATTENDEE;RSVP=TRUE;CUTYPE=INDIVIDUAL:mailto:b@example.com
    ATTENDEE;RSVP=TRUE;CUTYPE=INDIVIDUAL:mailto:c@example.com
    DTSTART:19970701T160000Z
    DTEND:19970701T170000Z
    DTSTAMP:19970612T190000Z
    SUMMARY:Discuss the Merits of the election results
    LOCATION:Blue Conference Room
    COMMENT:This time works much better and I think the big conference
     room is too big
    UID:calsrv.example.com-873970198738777a@example.com
    SEQUENCE:0
    END:VEVENT
    END:VCALENDAR
"""
DECLINECOUNTER_4_2_4 = """
    BEGIN:VCALENDAR
    PRODID:-//Example/ExampleCalendarClient//EN
    METHOD:DECLINECOUNTER
    VERSION:2.0
    BEGIN:VEVENT
    ORGANIZER:mailto:a@example.com
    ATTENDEE;RSVP=TRUE;CUTYPE=INDIVIDUAL:mailto:b@example.com
    COMMENT:Sorry, I cannot change this meeting time
    UID:calsrv.example.com-873970198738777@example.com
    SEQUENCE:0
    DTSTAMP:19970614T190000Z
    END:VEVENT
    END:VCALENDAR
"""


def test__4_2_4_a_counter_and_a_declinecounter_change_nothing() -> None:
    """Neither method is read: docs/protocols.md, the RFC 5546 table"""
    # The mailbox as "A": B's counter proposal leaves the event as it is
    put_with_guests(
        "calsrv.example.com-873970198738777a@example.com",
        guests=("b@example.com", "c@example.com"),
    )
    before = stored()
    from_guest(COUNTER_4_2_4, "b@example.com")
    assert stored() == before
    call("dev_file_exec", '("alice", "DELETE FROM events")')
    # The mailbox as "B": the invitation stays as it came
    from_organizer(REQUEST_4_2_4)
    before = stored()
    from_organizer(DECLINECOUNTER_4_2_4)
    assert stored() == before


REPLY_4_2_2 = """
    BEGIN:VCALENDAR
    PRODID:-//Example/ExampleCalendarClient//EN
    METHOD:REPLY
    VERSION:2.0
    BEGIN:VEVENT
    ATTENDEE;PARTSTAT=ACCEPTED:mailto:b@example.com
    ORGANIZER:mailto:a@example.com
    UID:calsrv.example.com-873970198738777@example.com
    SEQUENCE:0
    REQUEST-STATUS:2.0;Success
    DTSTAMP:19970612T190000Z
    END:VEVENT
    END:VCALENDAR
"""
GROUP_GUESTS = ("b@example.com", "c@example.com", "d@example.com")


def test__4_2_2_a_reply_marks_its_attendee() -> None:
    put_with_guests(CONFERENCE, guests=GROUP_GUESTS)
    from_guest(REPLY_4_2_2, "b@example.com")
    assert "PARTSTAT=ACCEPTED" in guest_line("b@example.com")
    assert "PARTSTAT=NEEDS-ACTION" in guest_line("c@example.com")


DELEGATED_4_2_5 = """
    BEGIN:VCALENDAR
    PRODID:-//Example/ExampleCalendarClient//EN
    METHOD:REPLY
    VERSION:2.0
    BEGIN:VEVENT
    ORGANIZER:mailto:a@example.com
    ATTENDEE;PARTSTAT=DELEGATED;DELEGATED-
     TO="mailto:e@example.com":mailto:c@example.com
    UID:calsrv.example.com-873970198738777@example.com
    SEQUENCE:0
    REQUEST-STATUS:2.0;Success
    DTSTAMP:19970611T190000Z
    END:VEVENT
    END:VCALENDAR
"""
DELEGATE_REQUEST_4_2_5 = """
    BEGIN:VCALENDAR
    PRODID:-//Example/ExampleCalendarClient//EN
    METHOD:REQUEST
    VERSION:2.0
    BEGIN:VEVENT
    ORGANIZER:mailto:a@example.com
    ATTENDEE;PARTSTAT=DELEGATED;DELEGATED-
     TO="mailto:e@example.com":mailto:c@example.com
    ATTENDEE;RSVP=TRUE;
     DELEGATED-FROM="mailto:c@example.com":mailto:e@example.com
    DTSTART:19970701T180000Z
    DTEND:19970701T200000Z
    SUMMARY:Phone Conference
    UID:calsrv.example.com-873970198738777@example.com
    SEQUENCE:0
    STATUS:CONFIRMED
    DTSTAMP:19970611T190000Z
    END:VEVENT
    END:VCALENDAR
"""
DELEGATE_ACCEPTS_4_2_6 = """
    BEGIN:VCALENDAR
    PRODID:-//Example/ExampleCalendarClient//EN
    METHOD:REPLY
    VERSION:2.0
    BEGIN:VEVENT
    ORGANIZER:mailto:a@example.com
    ATTENDEE;PARTSTAT=ACCEPTED;DELEGATED-
     FROM="mailto:c@example.com":mailto:e@example.com
    ATTENDEE;PARTSTAT=DELEGATED;
     DELEGATED-TO="mailto:e@example.com":mailto:c@example.com
    UID:calsrv.example.com-873970198738777@example.com
    SEQUENCE:0
    REQUEST-STATUS:2.0;Success
    DTSTAMP:19970614T190000Z
    END:VEVENT
    END:VCALENDAR
"""


def test__4_2_5_delegation_is_not_built() -> None:
    """docs/protocols.md, D10: the organizer's event takes neither answer;
    a delegate's own answer goes to the organizer alone"""
    put_with_guests(CONFERENCE, guests=GROUP_GUESTS)
    from_guest(DELEGATED_4_2_5, "c@example.com")
    from_guest(DELEGATE_ACCEPTS_4_2_6, "e@example.com")
    assert events().count("PARTSTAT=NEEDS-ACTION;RSVP=TRUE") == 3
    call("dev_file_exec", '("alice", "DELETE FROM events")')
    # The mailbox as "E", sent C's copy, which names "A" as its organizer
    from_organizer(DELEGATE_REQUEST_4_2_5, "e@example.com", sender="c@example.com")
    sent, text = answered(only_event())
    assert 'to = vec { "a@example.com" }' in sent
    (event,) = checked(text, "REPLY")
    assert event.one("ORGANIZER") == "mailto:a@example.com"


ERROR_REQUEST_4_4_10 = """
    BEGIN:VCALENDAR
    METHOD:REQUEST
    PRODID:-//Example/ExampleCalendarClient//EN
    VERSION:2.0
    BEGIN:VEVENT
    UID:guid-1@example.com
    SEQUENCE:0
    RRULE:FREQ=MONTHLY;BYMONTHDAY=1
    ORGANIZER:mailto:a@example.com
    ATTENDEE;ROLE=CHAIR:mailto:a@example.com
    ATTENDEE;RSVP=TRUE:mailto:b@example.com
    ATTENDEE;RSVP=TRUE:mailto:c@example.com
    ATTENDEE;RSVP=TRUE:mailto:d@example.com
    DESCRIPTION:IETF-C&S Conference Call
    CLASS:PUBLIC
    SUMMARY:IETF Calendaring Working Group Meeting
    DTSTART:19970601T210000Z
    DTEND:19970601T220000Z
    DTSTAMP:19970602T094000Z
    LOCATION:Conference Call
    STATUS:CONFIRMED
    FOO:BAR
    END:VEVENT
    END:VCALENDAR
"""
ERROR_REPLY_4_4_10 = """
    BEGIN:VCALENDAR
    PRODID:-//Example/ExampleCalendarClient//EN
    METHOD:REPLY
    VERSION:2.0
    BEGIN:VEVENT
    ORGANIZER:mailto:a@example.com
    ATTENDEE:mailto:b@example.com
    REQUEST-STATUS:3.0;Invalid Property Name;FOO
    UID:guid-1@example.com
    SEQUENCE:0
    DTSTAMP:19970603T094000Z
    END:VEVENT
    END:VCALENDAR
"""


def test__4_4_10_an_error_reply_is_no_answer() -> None:
    # The mailbox as "B": the unknown property is not kept (D4)
    from_organizer(ERROR_REQUEST_4_4_10)
    listed = events()
    assert "FOO" not in listed and "IETF Calendaring" in listed
    call("dev_file_exec", '("alice", "DELETE FROM events; DELETE FROM invitations")')
    # The mailbox as "A": a REPLY without PARTSTAT changes nothing
    put_with_guests("guid-1@example.com", guests=GROUP_GUESTS)
    from_guest(ERROR_REPLY_4_4_10, "b@example.com")
    assert events().count("PARTSTAT=NEEDS-ACTION;RSVP=TRUE") == 3


PUBLISH_4_1_1 = """
    BEGIN:VCALENDAR
    METHOD:PUBLISH
    PRODID:-//Example/ExampleCalendarClient//EN
    VERSION:2.0
    BEGIN:VEVENT
    ORGANIZER:mailto:a@example.com
    DTSTART:19970701T200000Z
    DTSTAMP:19970611T190000Z
    SUMMARY:ST. PAUL SAINTS -VS- DULUTH-SUPERIOR DUKES
    UID:0981234-1234234-23@example.com
    END:VEVENT
    END:VCALENDAR
"""


def test__4_1_1_a_published_event_is_not_added() -> None:
    """Only REQUEST, CANCEL and REPLY are read: docs/protocols.md"""
    from_organizer(PUBLISH_4_1_1)
    assert uids_in(events()) == []


# RFC 5546 4.4: repeats and time zones

REPEAT_4_4_1 = """
    BEGIN:VCALENDAR
    PRODID:-//Example/ExampleCalendarClient//EN
    METHOD:REQUEST
    VERSION:2.0
    BEGIN:VTIMEZONE
    TZID:America-SanJose
    TZURL:http://example.com/tz/America-SanJose
    BEGIN:STANDARD
    DTSTART:19671029T020000
    RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=10
    TZOFFSETFROM:-0700
    TZOFFSETTO:-0800
    TZNAME:PST
    END:STANDARD
    BEGIN:DAYLIGHT
    DTSTART:19870405T020000
    RRULE:FREQ=YEARLY;BYDAY=1SU;BYMONTH=4
    TZOFFSETFROM:-0800
    TZOFFSETTO:-0700
    TZNAME:PDT
    END:DAYLIGHT
    END:VTIMEZONE
    BEGIN:VEVENT
    ORGANIZER:mailto:a@example.com
    ATTENDEE;ROLE=CHAIR;PARTSTAT=ACCEPTED;
     CUTYPE=INDIVIDUAL:a@example.com
    ATTENDEE;RSVP=TRUE;CUTYPE=INDIVIDUAL:b@example.fr
    ATTENDEE;RSVP=TRUE;CUTYPE=INDIVIDUAL:c@example.jp
    DTSTAMP:19970613T190030Z
    DTSTART;TZID=America-SanJose:19970701T140000
    DTEND;TZID=America-SanJose:19970701T150000
    RRULE:FREQ=WEEKLY;COUNT=20;WKST=SU;BYDAY=TU
    RDATE;TZID=America-SanJose:19970910T140000
    EXDATE;TZID=America-SanJose:19970909T140000
    EXDATE;TZID=America-SanJose:19971028T140000
    SUMMARY:Weekly Phone Conference
    UID:calsrv.example.com-873970198738777@example.com
    SEQUENCE:0
    STATUS:CONFIRMED
    END:VEVENT
    END:VCALENDAR
"""


# Without its RDATE line, which the calendar refuses: docs/protocols.md, D2
REPEAT_4_4_1_WITHOUT_RDATE = re.sub(r"\n *RDATE;[^\n]*", "", REPEAT_4_4_1)


def rule_parts(lines: List[str]) -> List[str]:
    (rule,) = [line for line in lines if line.startswith("RRULE:")]
    return sorted(rule[len("RRULE:") :].split(";"))


def test__4_4_1_a_repeat_across_zones_is_kept_without_its_rdate() -> None:
    token = address()
    # RDATE refuses it: docs/protocols.md, D2
    from_organizer(REPEAT_4_4_1, alice_is="b@example.fr")
    assert uids_in(events()) == []
    from_organizer(REPEAT_4_4_1_WITHOUT_RDATE, alice_is="b@example.fr")
    (lines,) = stored()
    assert "DTSTART;TZID=America-SanJose:20530701T140000" in lines
    assert "EXDATE;TZID=America-SanJose:20530909T140000" in lines
    assert "EXDATE;TZID=America-SanJose:20531028T140000" in lines
    assert rule_parts(lines) == ["BYDAY=TU", "COUNT=20", "FREQ=WEEKLY", "WKST=SU"]
    assert "(true)" in accept(only_event())
    (served,) = checked(feed(token))
    assert served.one("SUMMARY") == "Weekly Phone Conference"


SERIES_4_4_2 = """
    BEGIN:VCALENDAR
    METHOD:REQUEST
    PRODID:-//Example/ExampleCalendarClient//EN
    VERSION:2.0
    BEGIN:VEVENT
    UID:guid-1@example.com
    SEQUENCE:0
    RRULE:FREQ=MONTHLY;BYMONTHDAY=1;UNTIL=19980901T210000Z
    ORGANIZER:mailto:a@example.com
    ATTENDEE;ROLE=CHAIR;PARTSTAT=ACCEPTED:mailto:a@example.com
    ATTENDEE:mailto:b@example.com
    ATTENDEE:mailto:c@example.com
    ATTENDEE:mailto:d@example.com
    DESCRIPTION:IETF-C&S Conference Call
    CLASS:PUBLIC
    SUMMARY:IETF Calendaring Working Group Meeting
    DTSTART:19970601T210000Z
    DTEND:19970601T220000Z
    LOCATION:Conference Call
    DTSTAMP:19970526T083000Z
    STATUS:CONFIRMED
    END:VEVENT
    END:VCALENDAR
"""
INSTANCE_4_4_2 = """
    BEGIN:VCALENDAR
    METHOD:REQUEST
    PRODID:-//Example/ExampleCalendarClient//EN
    VERSION:2.0
    BEGIN:VEVENT
    UID:guid-1@example.com
    RECURRENCE-ID:19970701T210000Z
    SEQUENCE:1
    ORGANIZER:mailto:a@example.com
    ATTENDEE;ROLE=CHAIR;PARTSTAT=ACCEPTED:mailto:a@example.com
    ATTENDEE:mailto:b@example.com
    ATTENDEE:mailto:c@example.com
    ATTENDEE:mailto:d@example.com
    DESCRIPTION:IETF-C&S Conference Call
    CLASS:PUBLIC
    SUMMARY:IETF Calendaring Working Group Meeting
    DTSTART:19970703T210000Z
    DTEND:19970703T220000Z
    LOCATION:Conference Call
    DTSTAMP:19970626T093000Z
    STATUS:CONFIRMED
    END:VEVENT
    END:VCALENDAR
"""
CANCEL_INSTANCE_4_4_3 = """
    BEGIN:VCALENDAR
    METHOD:CANCEL
    PRODID:-//Example/ExampleCalendarClient//EN
    VERSION:2.0
    BEGIN:VEVENT
    UID:guid-1@example.com
    ORGANIZER:mailto:a@example.com
    ATTENDEE;ROLE=CHAIR;PARTSTAT=ACCEPTED:mailto:a@example.com
    ATTENDEE:mailto:b@example.com
    ATTENDEE:mailto:c@example.com
    ATTENDEE:mailto:d@example.com
    RECURRENCE-ID:19970801T210000Z
    SEQUENCE:2
    STATUS:CANCELLED
    DTSTAMP:19970721T093000Z
    END:VEVENT
    END:VCALENDAR
"""
CANCEL_SERIES_4_4_4 = """
    BEGIN:VCALENDAR
    METHOD:CANCEL
    PRODID:-//Example/ExampleCalendarClient//EN
    VERSION:2.0
    BEGIN:VEVENT
    UID:guid-1@example.com
    ORGANIZER:mailto:a@example.com
    ATTENDEE;ROLE=CHAIR;PARTSTAT=ACCEPTED:mailto:a@example.com
    ATTENDEE:mailto:b@example.com
    ATTENDEE:mailto:c@example.com
    ATTENDEE:mailto:d@example.com
    DTSTAMP:19970721T103000Z
    STATUS:CANCELLED
    SEQUENCE:3
    END:VEVENT
    END:VCALENDAR
"""
FUTURE_4_4_5 = """
    BEGIN:VCALENDAR
    METHOD:REQUEST
    PRODID:-//Example/ExampleCalendarClient//EN
    VERSION:2.0
    BEGIN:VEVENT
    UID:guid-1@example.com
    RECURRENCE-ID;THISANDFUTURE:19970901T210000Z
    SEQUENCE:3
    ORGANIZER:mailto:a@example.com
    ATTENDEE;ROLE=CHAIR;PARTSTAT=ACCEPTED:mailto:a@example.com
    ATTENDEE;RSVP=TRUE:mailto:b@example.com
    ATTENDEE;RSVP=TRUE:mailto:c@example.com
    ATTENDEE;RSVP=TRUE:mailto:d@example.com
    DESCRIPTION:IETF-C&S Discussion
    CLASS:PUBLIC
    SUMMARY:IETF Calendaring Working Group Meeting
    DTSTART:19970901T210000Z
    DTEND:19970901T220000Z
    LOCATION:Building 32, Microsoft, Seattle, WA
    DTSTAMP:19970526T083000Z
    STATUS:CONFIRMED
    END:VEVENT
    END:VCALENDAR
"""


def test__4_4_2_to_4_4_4_a_date_moved_a_date_cancelled_then_all() -> None:
    token = address()
    from_organizer(SERIES_4_4_2)
    series = only_event()
    from_organizer(INSTANCE_4_4_2)
    listed = events()
    (moved,) = set(uids_in(listed)) - {series}
    assert "EXDATE:20530701T210000Z" in listed
    assert "DTSTART:20530703T210000Z" in listed
    # Accepted with its repeat, the moved date is served as an event of its own
    assert "(true)" in accept(series)
    assert len(checked(feed(token))) == 2
    from_organizer(CANCEL_INSTANCE_4_4_3)
    listed = events()
    assert set(uids_in(listed)) == {series, moved}
    assert "EXDATE:20530801T210000Z" in listed
    from_organizer(CANCEL_SERIES_4_4_4)
    assert uids_in(events()) == []


# As printed, the parameter lacks its name: RANGE (RFC 5545 3.2.13)
NAMED_FUTURE_4_4_5 = FUTURE_4_4_5.replace(";THISANDFUTURE:", ";RANGE=THISANDFUTURE:")


def test__4_4_5_the_dates_from_one_on_are_not_changed() -> None:
    """docs/protocols.md, D29: a VEVENT with RANGE=THISANDFUTURE is not read"""
    from_organizer(SERIES_4_4_2)
    before = stored()
    from_organizer(NAMED_FUTURE_4_4_5)
    assert stored() == before


def vevent_in(text: str) -> str:
    """The one VEVENT of an example, with its indent"""
    start = text.index("    BEGIN:VEVENT")
    end = text.index("    END:VEVENT\n") + len("    END:VEVENT\n")
    return text[start:end]


def test__4_4_5_the_rest_of_its_message_is_read() -> None:
    """docs/protocols.md, D29: the whole event that comes with a VEVENT with
    RANGE=THISANDFUTURE changes the calendar"""
    from_organizer(SERIES_4_4_2)
    whole = SERIES_4_4_2.replace("SEQUENCE:0", "SEQUENCE:3").replace(
        "SUMMARY:IETF Calendaring Working Group Meeting", "SUMMARY:Renamed"
    )
    future = vevent_in(NAMED_FUTURE_4_4_5)
    from_organizer(whole.replace("    END:VCALENDAR", future + "    END:VCALENDAR"))
    (lines,) = stored()
    assert {"SEQUENCE:3", "SUMMARY:Renamed"} <= set(lines)


ADD_4_4_6 = """
    BEGIN:VCALENDAR
    METHOD:ADD
    PRODID:-//Example/ExampleCalendarClient//EN
    VERSION:2.0
    BEGIN:VEVENT
    UID:123456789@example.com
    SEQUENCE:4
    ORGANIZER:mailto:a@example.com
    ATTENDEE;ROLE=CHAIR;PARTSTAT=ACCEPTED:mailto:a@example.com
    ATTENDEE;RSVP=TRUE:mailto:b@example.com
    ATTENDEE;RSVP=TRUE:mailto:c@example.com
    ATTENDEE;RSVP=TRUE:mailto:d@example.com
    DESCRIPTION:IETF-C&S Conference Call
    CLASS:PUBLIC
    SUMMARY:IETF Calendaring Working Group Meeting
    DTSTART:19970715T210000Z
    DTEND:19970715T220000Z
    LOCATION:Conference Call
    DTSTAMP:19970629T093000Z
    STATUS:CONFIRMED
    END:VEVENT
    END:VCALENDAR
"""
SERIES_4_4_7 = """
    BEGIN:VCALENDAR
    METHOD:REQUEST
    PRODID:-//Example/ExampleCalendarClient//EN
    VERSION:2.0
    BEGIN:VEVENT
    UID:123456789@example.com
    SEQUENCE:0
    RRULE:WKST=SU;BYDAY=TU;FREQ=WEEKLY
    ORGANIZER:mailto:a@example.com
    ATTENDEE;ROLE=CHAIR;PARTSTAT=ACCEPTED:mailto:a@example.com
    ATTENDEE;RSVP=TRUE:mailto:b@example.com
    SUMMARY:Review Accounts
    DTSTART:19980303T210000Z
    DTEND:19980303T220000Z
    LOCATION:The White Room
    DTSTAMP:19980301T093000Z
    STATUS:CONFIRMED
    END:VEVENT
    END:VCALENDAR
"""
MORE_4_4_7 = """
    BEGIN:VCALENDAR
    METHOD:REQUEST
    PRODID:-//Example/ExampleCalendarClient//EN
    VERSION:2.0
    BEGIN:VEVENT
    UID:123456789@example.com
    SEQUENCE:7
    RRULE:WKST=SU;BYDAY=TU,TH;FREQ=WEEKLY
    ORGANIZER:mailto:a@example.com
    ATTENDEE;ROLE=CHAIR;PARTSTAT=ACCEPTED:mailto:a@example.com
    ATTENDEE;RSVP=TRUE:mailto:b@example.com
    SUMMARY:Review Accounts
    DTSTART:19980303T210000Z
    DTEND:19980303T220000Z
    DTSTAMP:19980303T193000Z
    LOCATION:The White Room
    STATUS:CONFIRMED
    END:VEVENT
    END:VCALENDAR
"""


def test__4_4_6_and_4_4_7_dates_are_added_by_a_new_rule_not_by_add() -> None:
    """ADD is not read (docs/protocols.md, the RFC 5546 table); a REQUEST
    with a later SEQUENCE and a new RRULE adds the dates"""
    from_organizer(SERIES_4_4_7)
    uid = only_event()
    before = stored()
    from_organizer(ADD_4_4_6)
    assert stored() == before
    from_organizer(MORE_4_4_7)
    assert only_event() == uid
    (lines,) = stored()
    # FREQ first, though the RFC's example puts it last (RFC 5545 3.3.10)
    assert [line for line in lines if line.startswith("RRULE:FREQ=WEEKLY;")]
    assert rule_parts(lines) == ["BYDAY=TU,TH", "FREQ=WEEKLY", "WKST=SU"]


# What the mailbox sends and serves: a member's event, its REQUEST and its
# CANCELs


def ical_js_folded(line: str) -> str:
    """An ASCII line as ical.js folds it: 75 octets, then a space and 75 more
    on each continuation line (docs/protocols.md, D6)"""
    return "\r\n ".join(line[at : at + 75] for at in range(0, len(line), 75))


def test__what_the_mailbox_sends_and_serves_meets_the_rfcs() -> None:
    token = address()
    notes = "DESCRIPTION:" + "x" * 300
    put_with_guests(extra=[ical_js_folded(notes)])
    # Stored as its writer folded it; served and sent folded anew at 75
    # octets (RFC 5545 3.1), which checked() asserts
    (lines,) = stored()
    assert notes in lines
    (served,) = checked(feed(token))
    assert served.one("DESCRIPTION") == "x" * 300
    _, invite = sent_calendar(to_guests("party", GUESTS))
    (event,) = checked(invite, "REQUEST")
    assert event.one("DESCRIPTION") == "x" * 300
    # One guest taken off is told so, without STATUS (RFC 5546 4.2.10)
    put_with_guests(sequence=1, guests=GUESTS[:1], extra=[ical_js_folded(notes)])
    _, removed = sent_calendar(to_guests("party", GUESTS[1:], cancel=True))
    (event,) = checked(removed, "CANCEL")
    assert not event.all("STATUS") and event.one("SEQUENCE") == "2"
    # The one left is told the event is called off
    _, whole = sent_calendar(to_guests("party", GUESTS[:1], cancel=True))
    (event,) = checked(whole, "CANCEL")
    assert event.one("STATUS") == "CANCELLED"


def test__an_event_names_no_zone_it_does_not_send() -> None:
    """RFC 5545 3.2.19; docs/protocols.md, D26"""
    why = "sends no VTIMEZONE for: Europe/Amsterdam"
    assert why in put("zoneless", zones=[])
    other = vevent("other", extra="EXDATE;TZID=America/New_York:20261125T093000")
    assert "sends no VTIMEZONE for: America/New_York" in put("other", other)
    quoted = vevent("quoted").replace(
        "TZID=Europe/Amsterdam:", 'TZID="Europe/Amsterdam":'
    )
    assert put("quoted", quoted) == "()"
    assert uids_in(events()) == ["quoted"]


@pytest.mark.parametrize(
    "line,why",
    [
        ("DTSTAMP:20261123T120000Z", "one DTSTAMP"),
        ("DTSTART;TZID=Europe/Amsterdam:20261124T093000", "one DTSTART"),
    ],
)
def test__an_event_has_one_dtstamp_and_one_dtstart(line: str, why: str) -> None:
    """A calendar without METHOD, as the feed, needs both (RFC 5545 3.6.1);
    docs/protocols.md, D27"""
    block = vevent("one")
    assert line in block
    assert why in put("one", block.replace(line + "\r\n", ""))
    assert why in put("one", vevent("one", extra=line))
    assert uids_in(events()) == []


# The edge cases of each method. A REQUEST and a CANCEL come from
# org@sender.example, as ics() writes them.

NO_ORGANIZER = r'ORGANIZER;CN="Org: anizer":[^\r]*\r\n'


def test__request_without_organizer_is_kept_unanswerable() -> None:
    """docs/protocols.md, D8"""
    send(re.sub(NO_ORGANIZER, "", ics("bare@sender.example")))
    uid = only_event()
    assert "organizer = null" in events()
    assert "cannot be answered by mail" in answer(uid)


def test__request_for_one_date_alone_is_added() -> None:
    """A date of a repeat that is not here (RFC 5545 3.8.4.4)"""
    send(
        ics(
            "lone@sender.example",
            times=["DTSTART:20261203T230000Z", "DTEND:20261203T233000Z"],
            extra=["RECURRENCE-ID:20261203T210000Z"],
        )
    )
    only_event()
    assert "DTSTART:20261203T230000Z" in events()


def test__request_with_a_lower_sequence_changes_nothing() -> None:
    """SEQUENCE first, whatever the DTSTAMP (RFC 5546 2.1.5)"""
    send(ics("seq@sender.example", "Two", sequence=2))
    send(ics("seq@sender.example", "One", sequence=1, stamp="20261203T000000Z"))
    listed = events()
    assert "SUMMARY:Two" in listed and "SUMMARY:One" not in listed


def test__request_with_an_equal_dtstamp_changes_nothing() -> None:
    """The same SEQUENCE and DTSTAMP is the same version (RFC 5546 2.1.5);
    a later DTSTAMP is a later one"""
    send(ics("stamp@sender.example", "First"))
    send(ics("stamp@sender.example", "Again"))
    listed = events()
    assert "SUMMARY:First" in listed and "SUMMARY:Again" not in listed
    send(ics("stamp@sender.example", "Later", stamp="20261202T152401Z"))
    assert "SUMMARY:Later" in events()


def test__request_without_the_mailbox_as_attendee_still_updates() -> None:
    """docs/protocols.md, D16: the ATTENDEE lines are not read"""
    send(ics("gone@sender.example", "Before"))
    later = ics("gone@sender.example", "After", sequence=1)
    send(later.replace(f"mailto:{ALICE}", "mailto:other@sender.example"))
    assert "SUMMARY:After" in events()


def test__request_with_a_tzid_but_no_vtimezone_is_not_added() -> None:
    """RFC 5545 3.2.19: the time cannot be read"""
    send(ics("nozone@sender.example", times=ZONED))
    assert uids_in(events()) == []


def test__request_folded_inside_characters_is_read_whole() -> None:
    """RFC 5545 3.1: unfolded byte by byte"""
    title = "Caf\u00e9 \u20ac \U0001f600"
    send(folded_inside_characters(ics("utf@sender.example", title)))
    (lines,) = stored()
    assert f"SUMMARY:{title}" in lines


def test__cancel_without_organizer_changes_nothing() -> None:
    """It names another invitation than the one that has an ORGANIZER"""
    send(ics("keep@sender.example"))
    uid = only_event()
    cancel = ics("keep@sender.example", method="CANCEL", sequence=1)
    send(re.sub(NO_ORGANIZER, "", cancel))
    assert only_event() == uid


def test__cancel_of_a_date_of_no_event_adds_nothing() -> None:
    send(
        ics(
            "nothing@sender.example",
            method="CANCEL",
            sequence=1,
            extra=["RECURRENCE-ID:20261203T210000Z"],
        )
    )
    assert uids_in(events()) == []


def test__cancel_with_a_lower_sequence_changes_nothing() -> None:
    send(ics("low@sender.example", sequence=2))
    uid = only_event()
    send(ics("low@sender.example", method="CANCEL", sequence=1))
    assert only_event() == uid


def test__cancel_with_an_equal_version_changes_nothing() -> None:
    """docs/protocols.md, D30: RFC 5546 3.2.5 asks the organizer to raise the
    SEQUENCE; a cancel of the version the calendar has calls nothing off. A
    later DTSTAMP is a later version (2.1.5)."""
    send(ics("same@sender.example", sequence=1))
    uid = only_event()
    send(ics("same@sender.example", method="CANCEL", sequence=1))
    assert only_event() == uid
    later = ics("same@sender.example", method="CANCEL", sequence=1)
    send(later.replace("DTSTAMP:20261202T152400Z", "DTSTAMP:20261202T152401Z"))
    assert uids_in(events()) == []


def test__cancel_with_an_equal_version_calls_off_none_of_its_dates() -> None:
    """docs/protocols.md, D30: nor the dates of a repeat it lists"""
    send(ics("dates@sender.example", sequence=1, extra=DAILY))
    uid = only_event()
    date = one_date("dates@sender.example", 21, method="CANCEL")
    lone = date[date.index("BEGIN:VEVENT") : date.index("END:VCALENDAR")]
    cancel = ics("dates@sender.example", method="CANCEL", sequence=1)
    send(cancel.replace("END:VCALENDAR", lone + "END:VCALENDAR"))
    assert only_event() == uid and "EXDATE" not in events()


def test__cancel_naming_another_attendee_is_applied() -> None:
    """docs/protocols.md, D16"""
    send(ics("other@sender.example"))
    cancel = ics("other@sender.example", method="CANCEL", sequence=1)
    send(cancel.replace(f"mailto:{ALICE}", "mailto:other@sender.example"))
    assert uids_in(events()) == []


def test__cancel_with_a_tzid_but_no_vtimezone_is_applied() -> None:
    """A CANCEL's times are not read"""
    send(ics("tz@sender.example"))
    send(ics("tz@sender.example", method="CANCEL", sequence=1, times=ZONED))
    assert uids_in(events()) == []


def test__cancel_folded_inside_characters_names_its_event() -> None:
    uid = "caf\u00e9-\u20ac@sender.example"
    send(ics(uid))
    only_event()
    send(folded_inside_characters(ics(uid, method="CANCEL", sequence=1)))
    assert uids_in(events()) == []


def test__reply_without_organizer_is_taken() -> None:
    """docs/protocols.md, D11"""
    put_with_guests()
    answer_from(reply().replace(f"ORGANIZER:mailto:{ALICE}\r\n", ""))
    assert "PARTSTAT=ACCEPTED" in guest_line()


def test__reply_for_one_date_changes_nothing() -> None:
    """docs/protocols.md, D13"""
    put_with_guests()
    answer_from(reply(extra=["RECURRENCE-ID:20261210T180000Z"]))
    assert "PARTSTAT=ACCEPTED" not in events()


def test__reply_with_a_lower_sequence_changes_nothing() -> None:
    """SEQUENCE first, then DTSTAMP (RFC 5546 2.1.5); docs/protocols.md, D7"""
    put_with_guests(sequence=1)
    answer_from(reply().replace("SEQUENCE:0", "SEQUENCE:1"))
    # An answer to the version before, written later
    answer_from(reply(partstat="DECLINED", stamp="20261203T130000Z"))
    assert "PARTSTAT=ACCEPTED" in guest_line()


def test__reply_to_a_version_the_event_never_had_holds_back_no_answer() -> None:
    """docs/protocols.md, D7: its SEQUENCE counts as the event's"""
    put_with_guests(sequence=1)
    answer_from(reply().replace("SEQUENCE:0", "SEQUENCE:5"))
    later = reply(partstat="DECLINED", stamp="20261203T130000Z")
    answer_from(later.replace("SEQUENCE:0", "SEQUENCE:1"))
    assert "PARTSTAT=DECLINED" in guest_line()


def test__reply_with_a_higher_sequence_is_taken_whatever_its_dtstamp() -> None:
    """docs/protocols.md, D7: an answer to a later version follows one to an
    earlier version, also when its DTSTAMP is earlier"""
    put_with_guests(sequence=1)
    answer_from(reply())
    later = reply(partstat="DECLINED", stamp="20261203T110000Z")
    answer_from(later.replace("SEQUENCE:0", "SEQUENCE:1"))
    assert "PARTSTAT=DECLINED" in guest_line()


def test__reply_with_an_equal_dtstamp_changes_nothing() -> None:
    put_with_guests()
    answer_from(reply())
    answer_from(reply(partstat="DECLINED"))
    assert "PARTSTAT=ACCEPTED" in guest_line()


def test__reply_from_an_attendee_removed_changes_nothing() -> None:
    put_with_guests()
    put_with_guests(sequence=1, guests=GUESTS[1:])
    answer_from(reply())
    assert "PARTSTAT=ACCEPTED" not in events()


def test__reply_with_a_tzid_but_no_vtimezone_is_taken() -> None:
    """A REPLY's times are not read"""
    put_with_guests()
    zoned = reply().replace(
        "DTSTART:20261210T180000Z", "DTSTART;TZID=Europe/Paris:20261210T190000"
    )
    answer_from(zoned)
    assert "PARTSTAT=ACCEPTED" in guest_line()


def test__reply_folded_inside_characters_is_taken() -> None:
    put_with_guests()
    named = reply().replace('CN="A Guest"', 'CN="Zo\u00eb \U0001f600"')
    answer_from(folded_inside_characters(named))
    assert "PARTSTAT=ACCEPTED" in guest_line()


def test__reply_to_an_event_organized_elsewhere_changes_nothing() -> None:
    """RFC 5546 3.2.3: a REPLY goes to the event's ORGANIZER, which must be
    the mailbox's own address, in any case; docs/protocols.md, D12"""
    put_with_guests("theirs", organizer="someone@else.example")
    answer_from(reply("theirs"))
    assert "PARTSTAT=ACCEPTED" not in events()
    put_with_guests("ours", organizer=f"Alice@{DOMAIN.upper()}")
    answer_from(reply("ours"))
    assert events().count("PARTSTAT=ACCEPTED") == 1


def test__reply_delivered_by_a_domain_under_the_guests_changes_nothing() -> None:
    """RFC 6047 3: the originator is the guest's own domain;
    docs/protocols.md, D22"""
    put_with_guests()
    answer_from(reply(), domain="mail.guest.example")
    assert "PARTSTAT=ACCEPTED" not in events()
    answer_from(reply())
    assert "PARTSTAT=ACCEPTED" in guest_line()


def test__request_of_an_event_without_summary_has_an_empty_one() -> None:
    """RFC 5546 3.2.2: a REQUEST has one SUMMARY, which may be empty;
    docs/protocols.md, D31"""
    put_with_guests(summary=None)
    (lines,) = stored()
    assert not [line for line in lines if line.startswith("SUMMARY")]
    _, invite = sent_calendar(to_guests("party", GUESTS))
    (event,) = checked(invite, "REQUEST")
    assert event.one("SUMMARY") == ""
