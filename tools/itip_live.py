"""Live iTIP checks between two deployments, on mainnet: the deployment under
test, which runs the new release, and a guest deployment. Each check uses the
deployments' test mailbox, as a member of it, and cleans up its own events at
the start and at the end, also after a failure.

  D31  a REQUEST of an event without SUMMARY carries an empty SUMMARY, and
       reaches the guest
  D30  an equal-version CANCEL leaves the invitation; a real one, with a
       raised SEQUENCE, removes it
  D22  the guest's answer, which the gateway's domain delivers, counts by its
       DKIM signature (D34)
  D7   answers are ordered by SEQUENCE, then DTSTAMP
  D12  an answer to an event the mailbox does not organize changes nothing

A deployment is named as <backend id>=<address>, or by its deployment
repository, listed in ~/.config/email-canister/deployments: the backend and
domain come from its deploy.env, and its mailboxes.txt must list the mailbox.

$ python tools/itip_live.py <under test> <guest> [--identity claude-mail-test]

Every wait has a limit (--wait, 180 s), and all of them together another
(--total, 1200 s). Exit 0 when every check passed, 1 when one failed or could
not finish, 2 on a usage error.
"""

import argparse
import json
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
DID = ROOT / "src" / "email-canister.did"
DEPLOYMENTS = Path.home() / ".config" / "email-canister" / "deployments"
UID_PREFIX = "itip-live-"
# Every test event starts this many seconds into a minute, the minute its
# run began: an invitation the guest stores under a uid of its own is found by
# its start and organizer, and no other run's has the same start
MARK = 37
POLL_S = 10.0
SETTLE_S = 30.0  # after a message is in the Inbox, for what it changes


class CheckError(Exception):
    """A check that could not finish: a call that failed, or a wait that
    timed out"""


# Candid values, as icp prints them


class CandidParser:  # pylint: disable=too-few-public-methods
    """Reads Candid's text format into Python values: a record as a dict, a
    vec as a list, opt as the value or None, text as str and blob as bytes"""

    def __init__(self, source: str) -> None:
        self.s = source
        self.i = 0

    def parse(self) -> Any:
        """The whole text: one value, or a tuple of them as a list"""
        value = self.value()
        self.space()
        if self.i != len(self.s):
            raise ValueError(f"Candid: unexpected {self.s[self.i:self.i + 20]!r}")
        return value

    def space(self) -> None:
        """Skips white space"""
        while self.i < len(self.s) and self.s[self.i].isspace():
            self.i += 1

    def peek_word(self) -> str:
        """The word at the cursor, if any"""
        found = re.compile(r"[A-Za-z_][A-Za-z0-9_]*").match(self.s, self.i)
        return found.group(0) if found else ""

    def expect(self, token: str) -> None:
        """Reads the token, or fails"""
        self.space()
        if not self.s.startswith(token, self.i):
            raise ValueError(
                f"Candid: expected {token!r} at {self.s[self.i:self.i + 20]!r}"
            )
        self.i += len(token)

    def at(self, token: str) -> bool:
        """Reads the token if it is next"""
        self.space()
        if self.s.startswith(token, self.i):
            self.i += len(token)
            return True
        return False

    def value(self) -> Any:  # pylint: disable=too-many-return-statements
        """One value"""
        self.space()
        if self.at("("):
            items: List[Any] = []
            while not self.at(")"):
                items.append(self.value())
                self.at(",")
            return items
        if self.s.startswith('"', self.i):
            return self.text_bytes().decode("utf-8", errors="replace")
        word = self.peek_word()
        if word in ("record", "variant"):
            self.i += len(word)
            return self.fields(word)
        if word == "vec":
            self.i += len(word)
            self.expect("{")
            items = []
            while not self.at("}"):
                items.append(self.value())
                self.at(";")
            return items
        if word == "blob":
            self.i += len(word)
            self.space()
            return self.text_bytes()
        if word == "opt":
            self.i += len(word)
            # Its value may be in parentheses, as in opt (5 : nat64)
            if self.at("("):
                inner = self.value()
                self.expect(")")
                return inner
            return self.value()
        if word == "principal":
            self.i += len(word)
            self.space()
            return self.text_bytes().decode()
        if word in ("null", "true", "false"):
            self.i += len(word)
            return {"null": None, "true": True, "false": False}[word]
        return self.number()

    def fields(self, kind: str) -> Dict[str, Any]:
        """A record's or a variant's fields, by name"""
        self.expect("{")
        out: Dict[str, Any] = {}
        while not self.at("}"):
            self.space()
            if self.s.startswith('"', self.i):
                key = self.text_bytes().decode()
            else:
                found = re.compile(r"[A-Za-z0-9_]+").match(self.s, self.i)
                if not found:
                    raise ValueError(
                        f"Candid: a field name at {self.s[self.i:self.i + 20]!r}"
                    )
                key = found.group(0)
                self.i = found.end()
            out[key] = self.value() if self.at("=") else None
            self.at(";")
        if kind == "variant" and len(out) != 1:
            raise ValueError("Candid: a variant has one field")
        return out

    def number(self) -> Any:
        """A number, and the type after it, if any"""
        found = re.compile(r"[+-]?[0-9][0-9_]*(\.[0-9_]+)?").match(self.s, self.i)
        if not found:
            raise ValueError(f"Candid: unexpected {self.s[self.i:self.i + 20]!r}")
        self.i = found.end()
        digits = found.group(0).replace("_", "")
        # A type, such as `: nat64`, may follow
        typed = re.compile(r"\s*:\s*[a-z0-9]+").match(self.s, self.i)
        if typed:
            self.i = typed.end()
        return float(digits) if found.group(1) else int(digits)

    def text_bytes(self) -> bytes:
        """A quoted literal, with Candid's escapes, as its bytes"""
        self.expect('"')
        out = bytearray()
        simple = {"n": b"\n", "r": b"\r", "t": b"\t", "\\": b"\\", '"': b'"', "'": b"'"}
        while True:
            if self.i >= len(self.s):
                raise ValueError("Candid: an unterminated text")
            c = self.s[self.i]
            self.i += 1
            if c == '"':
                return bytes(out)
            if c != "\\":
                out += c.encode()
                continue
            e = self.s[self.i : self.i + 1]
            if e in simple:
                out += simple[e]
                self.i += 1
            elif e == "u":
                end = self.s.index("}", self.i)
                out += chr(int(self.s[self.i + 2 : end], 16)).encode()
                self.i = end + 1
            else:
                out.append(int(self.s[self.i : self.i + 2], 16))
                self.i += 2


def parse_candid(source: str) -> Any:
    """Candid's text format as Python values"""
    return CandidParser(source).parse()


def candid_text(s: str) -> str:
    """A Candid text literal"""
    escaped = s.replace("\\", "\\\\").replace('"', '\\"')
    return (
        '"'
        + escaped.replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t")
        + '"'
    )


def candid_blob(data: bytes) -> str:
    """A Candid blob literal"""
    return 'blob "' + "".join(f"\\{b:02x}" for b in data) + '"'


# iCalendar


def stamp(t: int) -> str:
    """An iCalendar UTC time"""
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(t))


# pylint: disable-next=too-many-arguments,too-many-positional-arguments
def vevent(
    uid: str,
    organizer: str,
    attendees: List[str],
    sequence: int,
    dtstamp: int,
    start: int,
    summary: Optional[str] = None,
    extra: Tuple[str, ...] = (),
) -> str:
    """A VEVENT of one hour, its lines joined by CRLF, with none after the
    last: mail_cal_put refuses a trailing CRLF"""
    lines = [
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{stamp(dtstamp)}",
        f"DTSTART:{stamp(start)}",
        f"DTEND:{stamp(start + 3600)}",
        f"SEQUENCE:{sequence}",
        f"ORGANIZER:mailto:{organizer}",
    ]
    lines += [f"ATTENDEE;PARTSTAT=NEEDS-ACTION;RSVP=TRUE:mailto:{a}" for a in attendees]
    if summary is not None:
        lines.append(f"SUMMARY:{summary}")
    lines += list(extra)
    lines.append("END:VEVENT")
    return "\r\n".join(lines)


def calendar(method: str, event: str) -> str:
    """A VCALENDAR with one event, as a mail attachment carries it"""
    return (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//email-canister//itip-live//EN\r\n"
        f"METHOD:{method}\r\n{event}\r\nEND:VCALENDAR\r\n"
    )


def unfolded_lines(ics: str) -> List[str]:
    """Its content lines, unfolded (RFC 5545, section 3.1)"""
    return re.sub(r"\r?\n[ \t]", "", ics).replace("\r\n", "\n").split("\n")


def has_empty_summary(ics: str) -> bool:
    """Whether the calendar has an empty SUMMARY line"""
    return any(line.upper() == "SUMMARY:" for line in unfolded_lines(ics))


def partstat_of(event: str, guest: str) -> Optional[str]:
    """The PARTSTAT of the guest's ATTENDEE line, in upper case, or None"""
    for line in unfolded_lines(event):
        # The name and parameters end at the first colon outside quotes, and
        # each parameter at a semicolon outside them (RFC 5545 3.1)
        parts: List[str] = re.findall(r'(?:"[^"]*"|[^";:])+|[;:]', line)
        if ":" not in parts:
            continue
        colon = parts.index(":")
        value = "".join(parts[colon + 1 :])
        params = [p for p in parts[:colon] if p != ";"]
        if (
            not params
            or params[0].upper() != "ATTENDEE"
            or (value.lower().removeprefix("mailto:") != guest.lower())
        ):
            continue
        for param in params[1:]:
            key, _, setting = param.partition("=")
            if key.upper() == "PARTSTAT":
                return setting.upper()
    return None


# pylint: disable-next=too-many-arguments,too-many-positional-arguments
def reply_event(
    uid: str,
    organizer: str,
    guest: str,
    answer: str,
    sequence: int,
    dtstamp: int,
    start: int,
) -> str:
    """A guest's answer (RFC 5546 3.2.3), as a calendar service writes it"""
    return vevent(
        uid,
        organizer,
        [],
        sequence,
        dtstamp,
        start,
        extra=(f"ATTENDEE;PARTSTAT={answer}:mailto:{guest}",),
    )


# Deployments


@dataclass(frozen=True)
class Deployment:
    """A backend and the address of its test mailbox"""

    name: str
    backend: str
    address: str

    @property
    def local(self) -> str:
        """The mailbox's local part"""
        return self.address.split("@", 1)[0]


def read_env(path: Path) -> Dict[str, str]:
    """KEY=value lines; # comments and blank lines skipped"""
    out = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip()
    return out


def listed_mailboxes(path: Path) -> List[str]:
    """The local parts a mailboxes.txt lists"""
    return [
        line.split()[0]
        for line in path.read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def deployment_repos(listing: Path, repos: Path) -> Dict[str, Path]:
    """The deployment repositories the deployments file lists, by name"""
    out = {}
    for n, line in enumerate(listing.read_text().splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        pair = line.split()
        if len(pair) != 2:
            raise ValueError(f"{listing}:{n}: not an <app repo> <deployment repo> pair")
        out[pair[1]] = repos / pair[1]
    return out


def resolve(spec: str, mailbox: str, listing: Path, repos: Path) -> Deployment:
    """A deployment from <backend id>=<address>, or from its repository's name"""
    if "=" in spec:
        backend, address = spec.split("=", 1)
        if not re.fullmatch(r"[a-z0-9]{5}(-[a-z0-9]{5})*-[a-z0-9]{3}", backend):
            raise ValueError(f"{spec}: {backend} is not a canister id")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", address):
            raise ValueError(f"{spec}: {address} is not an address")
        return Deployment(address.split("@", 1)[1], backend, address)
    known = deployment_repos(listing, repos)
    if spec not in known:
        raise ValueError(f"{spec} is not a deployment repository in {listing}")
    repo = known[spec]
    env = read_env(repo / "deploy.env")
    if not env.get("BACKEND") or not env.get("DOMAIN"):
        raise ValueError(f"{repo / 'deploy.env'} names no BACKEND or DOMAIN")
    if mailbox not in listed_mailboxes(repo / "mailboxes.txt"):
        raise ValueError(f"{repo / 'mailboxes.txt'} lists no {mailbox} mailbox")
    return Deployment(spec, env["BACKEND"], f"{mailbox}@{env['DOMAIN']}")


def repos_dir() -> Path:
    """The folder that holds this repository's main checkout, also from a
    worktree of it"""
    common = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return Path(common).parent.parent


# Calls


class Icp:  # pylint: disable=too-few-public-methods
    """Calls a backend on mainnet as the test identity"""

    def __init__(self, identity: str, network: str = "ic") -> None:
        self.identity = identity
        self.network = network

    def call(self, dep: Deployment, method: str, args: str, query: bool = False) -> Any:
        """The method's one result. A query is tried three times; an update
        once, as it may have happened"""
        cmd = ["icp", "canister", "call", dep.backend, method, args]
        cmd += ["--network", self.network, "--identity", self.identity]
        cmd += ["--candid", str(DID), "--json"] + (["--query"] if query else [])
        err = ""
        tries = 3 if query else 1
        for attempt in range(tries):
            try:
                done = subprocess.run(
                    cmd, capture_output=True, text=True, check=False, timeout=60
                )
            except (OSError, subprocess.TimeoutExpired) as e:
                err = str(e)
            else:
                if done.returncode == 0:
                    values = parse_candid(json.loads(done.stdout)["response_candid"])
                    return values[0] if values else None
                lines = done.stderr.strip().splitlines()
                err = (lines or [f"exit {done.returncode}"])[-1]
            if attempt + 1 < tries:
                time.sleep(3)
        raise CheckError(f"{dep.name} {method}: {err}")


@dataclass
class Event:
    """An event as mail_cal_list gives it"""

    uid: str
    vevent: str
    starts: int
    organizer: Optional[str]  # of an invitation; None for a member's own event


def to_event(item: Dict[str, Any]) -> Event:
    """An event of mail_cal_list's page"""
    invitation = item.get("invitation")
    organizer = None
    if invitation is not None:
        organizer = (
            invitation.get("organizer") or invitation.get("sender") or ""
        ).lower()
        organizer = organizer.removeprefix("mailto:")
    return Event(item["uid"], item["vevent"], int(item["starts"]), organizer)


def is_test_event(event: Event, addresses: List[str]) -> bool:
    """One of ours: a test event, or an invitation to one, by its start and
    organizer, as a guest stores it under a uid of its own"""
    if event.organizer is None:
        return event.uid.startswith(UID_PREFIX)
    return event.starts % 60 == MARK and event.organizer in addresses


class Checks:
    """The checks, between the deployment under test and a guest"""

    def __init__(
        self,
        icp: Icp,
        test: Deployment,
        guest: Deployment,
        wait_s: float,
        total_s: float,
    ) -> None:
        self.icp = icp
        self.test = test
        self.guest = guest
        self.wait_s = wait_s
        self.deadline = time.monotonic() + total_s
        self.results: List[Tuple[str, str]] = []
        self.run_id = time.strftime("%Y%m%d%H%M%S", time.gmtime())
        # Six days on, at MARK into this minute, and an hour later
        base = int(time.time()) // 60 * 60 + 6 * 86400 + MARK
        self.starts = {
            name: base + 3600 * i for i, name in enumerate(("D31", "D30", "D22", "D12"))
        }

    def log(self, msg: str) -> None:
        """Prints a line with the time"""
        print(time.strftime("%H:%M:%S"), msg, flush=True)

    def result(self, status: str, name: str) -> None:
        """Records and prints a check's result"""
        self.log(f"{status}  {name}")
        self.results.append((status, name))

    def wait(self, what: str, found: Callable[[], Any]) -> Any:
        """found()'s first true value, or CheckError once the wait's limit or
        the total limit passes"""
        end = min(time.monotonic() + self.wait_s, self.deadline)
        while True:
            value = found()
            if value:
                return value
            if time.monotonic() >= end:
                raise CheckError(f"timed out waiting for {what}")
            time.sleep(max(min(POLL_S, end - time.monotonic()), 0))

    def events(self, dep: Deployment) -> Iterator[Event]:
        """Every event of the mailbox from a year ago, also an earlier run's
        that was stopped before its cleanup, to two months on"""
        now = int(time.time())
        cursor = "null"
        while True:
            page = self.icp.call(
                dep,
                "mail_cal_list",
                f"({candid_text(dep.local)}, record {{ "
                f"from = {now - 400 * 86400} : nat64; "
                f"to = {now + 60 * 86400} : nat64; cursor = {cursor}; "
                "limit = 200 : nat64 })",
                query=True,
            )
            for item in page["items"]:
                yield to_event(item)
            if page.get("cursor") is None:
                return
            cursor = f"opt ({page['cursor']} : nat64)"

    def invitation(
        self, dep: Deployment, start: int, organizer: str
    ) -> Optional[Event]:
        """The invitation from organizer that starts at start, if any"""
        for event in self.events(dep):
            if event.starts == start and event.organizer == organizer.lower():
                return event
        return None

    def cleanup(self) -> None:
        """Deletes every test event and invitation in both test mailboxes"""
        addresses = [self.test.address.lower(), self.guest.address.lower()]
        for dep in (self.test, self.guest):
            for event in list(self.events(dep)):
                if is_test_event(event, addresses):
                    self.icp.call(
                        dep,
                        "mail_cal_delete",
                        f"({candid_text(dep.local)}, {candid_text(event.uid)})",
                    )
                    self.log(f"cleaned up {event.uid} in {dep.name}")

    def put(self, dep: Deployment, uid: str, event: str, start: int) -> None:
        """Adds or replaces a member's event"""
        self.icp.call(
            dep,
            "mail_cal_put",
            f"({candid_text(dep.local)}, record {{ uid = {candid_text(uid)}; "
            f"vevent = {candid_text(event)}; starts = {start} : nat64; "
            f"ends = {start + 3600} : nat64; vtimezones = vec {{}} }})",
        )

    def invite(
        self, dep: Deployment, uid: str, guest: str, method: str = "mail_cal_invite"
    ) -> int:
        """Invites, or uninvites, the guest; replies the message's id"""
        return int(
            self.icp.call(
                dep,
                method,
                f"({candid_text(dep.local)}, {candid_text(uid)}, "
                f"vec {{ {candid_text(guest)} }})",
            )
        )

    def send(self, dep: Deployment, to: Deployment, what: str, ics: str) -> None:
        """Mails the calendar from dep's test mailbox to to's, as an attachment,
        and waits until to's Inbox has it, parsed, and what it changes is done"""
        # Its own client_id: the canister sends one message per client_id
        subject = f"itip-live {self.run_id} {what}"
        self.icp.call(
            dep,
            "mail_send",
            f"({candid_text(dep.local)}, record {{ "
            f"client_id = {candid_text(subject)}; "
            f"to = vec {{ {candid_text(to.address)} }}; "
            "cc = vec {}; bcc = vec {}; "
            f"subject = {candid_text(subject)}; "
            'html_body = "<p>A live iTIP check between test mailboxes.</p>"; '
            f'attachments = vec {{ record {{ filename = "invite.ics"; '
            f"content = {candid_blob(ics.encode())} }} }} }})",
        )
        self.wait(
            f"the {what} in {to.name}'s Inbox", lambda: self.in_inbox(to, subject)
        )
        time.sleep(max(min(SETTLE_S, self.deadline - time.monotonic()), 0))

    def answer_of(self, dep: Deployment, uid: str, guest: str) -> Optional[str]:
        """The guest's PARTSTAT in dep's event uid"""
        for event in self.events(dep):
            if event.uid == uid:
                return partstat_of(event.vevent, guest)
        return None

    def in_inbox(self, dep: Deployment, subject: str) -> bool:
        """Whether the Inbox has the message, parsed"""
        page = self.icp.call(
            dep,
            "mail_list",
            f"({candid_text(dep.local)}, record {{ folder = 0 : nat64; cursor = null; "
            "limit = 50 : nat64 })",
            query=True,
        )
        return any(
            m["subject"] == subject and int(m["state"]) == 1 for m in page["items"]
        )

    def event_of(self, name: str) -> Tuple[int, str]:
        """The start and the uid of this run's event for check `name`"""
        return self.starts[name], f"{UID_PREFIX}{self.run_id}-{name.lower()}"

    def d31(self) -> None:
        """The deployment under test invites the guest to an event without
        SUMMARY"""
        start, uid = self.event_of("D31")
        test, guest = self.test, self.guest
        self.put(
            test,
            uid,
            vevent(uid, test.address, [guest.address], 0, int(time.time()), start),
            start,
        )
        msg = self.invite(test, uid, guest.address)
        sent = self.icp.call(
            test,
            "mail_outbox_get",
            f"({candid_text(test.local)}, {msg} : nat64)",
            query=True,
        )
        ics = "".join(
            a["content"].decode("utf-8", "replace") for a in sent["attachments"]
        )
        self.result(
            "PASS" if has_empty_summary(ics) else "FAIL",
            "D31 a REQUEST without SUMMARY carries an empty SUMMARY",
        )
        self.wait(
            f"the D31 invitation at {guest.name}",
            lambda: self.invitation(guest, start, test.address),
        )
        self.result("PASS", "D31 the invitation reaches the guest")

    def d30(self) -> None:
        """The deployment under test is a guest of the guest deployment's event"""
        start, uid = self.event_of("D30")
        test, guest = self.test, self.guest
        dtstamp = int(time.time())
        summary = "D30 equal-version cancel"
        self.put(
            guest,
            uid,
            vevent(uid, guest.address, [test.address], 0, dtstamp, start, summary),
            start,
        )
        self.invite(guest, uid, test.address)
        self.wait(
            f"the D30 invitation at {test.name}",
            lambda: self.invitation(test, start, guest.address),
        )
        cancel = vevent(
            uid,
            guest.address,
            [test.address],
            0,
            dtstamp,
            start,
            summary,
            ("STATUS:CANCELLED",),
        )
        self.send(guest, test, "D30 equal-version cancel", calendar("CANCEL", cancel))
        kept = self.invitation(test, start, guest.address) is not None
        self.result(
            "PASS" if kept else "FAIL",
            "D30 an equal-version CANCEL leaves the invitation",
        )
        self.invite(guest, uid, test.address, method="mail_cal_uninvite")
        self.wait(
            f"the D30 invitation to leave {test.name}",
            lambda: self.invitation(test, start, guest.address) is None,
        )
        self.result(
            "PASS", "D30 a CANCEL with a raised SEQUENCE removes the invitation"
        )

    def d22_d7(self) -> None:
        """The guest answers the deployment under test's invitation, from
        another deployment, then sends answers of its own making"""
        start, uid = self.event_of("D22")
        test, guest = self.test, self.guest
        dtstamp = int(time.time())
        self.put(
            test,
            uid,
            vevent(uid, test.address, [guest.address], 0, dtstamp, start, "D22"),
            start,
        )
        self.invite(test, uid, guest.address)
        invitation = self.wait(
            f"the D22 invitation at {guest.name}",
            lambda: self.invitation(guest, start, test.address),
        )
        self.icp.call(
            guest,
            "mail_cal_answer",
            f"({candid_text(guest.local)}, {candid_text(invitation.uid)}, true)",
        )
        self.wait(
            f"the D22 answer at {test.name}",
            lambda: self.answer_of(test, uid, guest.address) == "ACCEPTED",
        )
        self.result("PASS", "D22 an answer between deployments counts by its DKIM")
        # The event's next version, and an answer to it stamped before the
        # first: SEQUENCE orders it after that one
        self.put(
            test,
            uid,
            vevent(uid, test.address, [guest.address], 1, dtstamp, start, "D22"),
            start,
        )
        before = dtstamp - 3600
        later = reply_event(
            uid, test.address, guest.address, "DECLINED", 1, before, start
        )
        self.send(guest, test, "D7 later version", calendar("REPLY", later))
        declined = self.answer_of(test, uid, guest.address) == "DECLINED"
        # An answer to the earlier version, stamped after both, changes nothing
        newer = int(time.time()) + 60
        earlier = reply_event(
            uid, test.address, guest.address, "TENTATIVE", 0, newer, start
        )
        self.send(guest, test, "D7 earlier version", calendar("REPLY", earlier))
        kept = self.answer_of(test, uid, guest.address) == "DECLINED"
        self.result(
            "PASS" if declined and kept and self.control("D7") else "FAIL",
            "D7 answers are ordered by SEQUENCE, then DTSTAMP",
        )

    def control(self, what: str) -> bool:
        """Whether a later answer to the D22 event, sent after an answer that
        should change nothing, changes it: that one was read, not dropped"""
        start, uid = self.event_of("D22")
        test, guest = self.test, self.guest
        before = self.answer_of(test, uid, guest.address)
        answer = "ACCEPTED" if before != "ACCEPTED" else "DECLINED"
        stamped = int(time.time()) + 120
        later = reply_event(uid, test.address, guest.address, answer, 1, stamped, start)
        self.send(guest, test, f"{what} control", calendar("REPLY", later))
        return self.answer_of(test, uid, guest.address) == answer

    def d12(self) -> None:
        """The guest answers an event of the deployment under test that names
        another organizer"""
        start, uid = self.event_of("D12")
        test, guest = self.test, self.guest
        other = "organizer@" + test.address.split("@", 1)[1]
        dtstamp = int(time.time())
        self.put(
            test,
            uid,
            vevent(uid, other, [guest.address], 0, dtstamp, start, "D12"),
            start,
        )
        answer = reply_event(
            uid, test.address, guest.address, "ACCEPTED", 0, dtstamp, start
        )
        self.send(guest, test, "D12 answer", calendar("REPLY", answer))
        unchanged = self.answer_of(test, uid, guest.address) == "NEEDS-ACTION"
        self.result(
            "PASS" if unchanged and self.control("D12") else "FAIL",
            "D12 an answer to an event the mailbox does not organize changes nothing",
        )

    def run(self) -> bool:
        """Every check, with cleanup before and after; true when none failed"""
        try:
            self.cleanup()
            for check in (self.d31, self.d30, self.d22_d7, self.d12):
                check()
        except CheckError as e:
            self.result("FAIL", str(e))
        finally:
            try:
                self.cleanup()
            except CheckError as e:
                self.result("FAIL", f"cleanup: {e}")
        return all(status != "FAIL" for status, _ in self.results)


def main(argv: Optional[List[str]] = None) -> int:
    """Runs the checks; the exit code"""
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("test", help="the deployment under test, on the new release")
    p.add_argument("guest", help="another deployment, whose test mailbox is the guest")
    p.add_argument("--identity", default="claude-mail-test")
    p.add_argument("--mailbox", default="claude", help="the test mailbox's local part")
    p.add_argument("--wait", type=float, default=180, help="seconds, for each wait")
    p.add_argument("--total", type=float, default=1200, help="seconds, for all waits")
    p.add_argument("--deployments", type=Path, default=DEPLOYMENTS)
    p.add_argument(
        "--repos", type=Path, help="the folder of the deployment repositories"
    )
    args = p.parse_args(argv)
    try:
        repos = args.repos or repos_dir()
        test, guest = (
            resolve(s, args.mailbox, args.deployments, repos)
            for s in (args.test, args.guest)
        )
    except (OSError, ValueError, subprocess.CalledProcessError) as e:
        p.error(str(e))
    if test.backend == guest.backend:
        p.error("the guest must be another deployment")
    checks = Checks(Icp(args.identity), test, guest, args.wait, args.total)
    checks.log(
        f"{test.name} ({test.address}) under test, "
        f"{guest.name} ({guest.address}) its guest"
    )
    return 0 if checks.run() else 1


if __name__ == "__main__":
    sys.exit(main())
