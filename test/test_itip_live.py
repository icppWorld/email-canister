"""The helpers of the live iTIP checks, tools/itip_live.py: reading Candid,
building events, finding the deployments, and cleaning up also after a failure.
The checks themselves run against live deployments, at a release.

$ pytest test/test_itip_live.py
"""

# pylint: disable=missing-function-docstring,redefined-outer-name,protected-access

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any, Dict, List, Optional, Tuple

import pytest

SCRIPT = Path(__file__).parent.parent / "tools" / "itip_live.py"


@pytest.fixture(scope="module")
def live() -> ModuleType:
    spec = importlib.util.spec_from_file_location("itip_live", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Candid


def test__candid_records_vecs_opts_and_numbers(live: ModuleType) -> None:
    printed = """(
  record {
    cursor = opt (1_234 : nat64);
    items = vec {
      record {
        uid = "itip-live-1-d31";
        starts = 1_765_000_000 : nat64;
        invitation = null;
      };
      record {
        "uid" = "invitation-ab12";
        starts = 5 : nat64;
        invitation = opt record { sender = "a@b.c"; accepted = false; organizer = opt "a@b.c" };
      };
    };
  },
)"""
    page = live.parse_candid(printed)[0]
    assert page["cursor"] == 1234
    assert page["items"][0] == {
        "uid": "itip-live-1-d31",
        "starts": 1765000000,
        "invitation": None,
    }
    assert page["items"][1]["invitation"] == {
        "sender": "a@b.c",
        "accepted": False,
        "organizer": "a@b.c",
    }


def test__candid_text_and_blob_escapes(live: ModuleType) -> None:
    printed = (
        r'("a\"b\\c\r\n\t\u{e9}\c3\a9", blob "\00\ffAB", variant { Ok }, '
        r'principal "aaaaa-aa", -3, 1.5)'
    )
    text, blob, variant, principal, negative, real = live.parse_candid(printed)
    assert text == 'a"b\\c\r\n\téé'
    assert blob == b"\x00\xffAB"
    assert variant == {"Ok": None}
    assert principal == "aaaaa-aa"
    assert (negative, real) == (-3, 1.5)


@pytest.mark.parametrize(
    "bad", ['("unterminated)', "(record { = 1 })", "(1) 2", "(variant { a; b })"]
)
def test__candid_errors(live: ModuleType, bad: str) -> None:
    with pytest.raises(ValueError):
        live.parse_candid(bad)


def test__candid_literals_read_back(live: ModuleType) -> None:
    text = 'BEGIN:VEVENT\r\nSUMMARY:"quoted" \\ back\tslash é\r\nEND:VEVENT'
    data = bytes(range(256))
    assert live.parse_candid(
        f"({live.candid_text(text)}, {live.candid_blob(data)})"
    ) == [text, data]


# Events


def test__vevent_has_no_trailing_crlf(live: ModuleType) -> None:
    # mail_cal_put refuses a VEVENT that ends in CRLF
    event = live.vevent(
        "u", "o@x.y", ["g@x.y"], 2, 0, 3600, extra=("STATUS:CANCELLED",)
    )
    assert not event.endswith("\r\n")
    assert event.split("\r\n") == [
        "BEGIN:VEVENT",
        "UID:u",
        "DTSTAMP:19700101T000000Z",
        "DTSTART:19700101T010000Z",
        "DTEND:19700101T020000Z",
        "SEQUENCE:2",
        "ORGANIZER:mailto:o@x.y",
        "ATTENDEE;PARTSTAT=NEEDS-ACTION;RSVP=TRUE:mailto:g@x.y",
        "STATUS:CANCELLED",
        "END:VEVENT",
    ]
    assert "SUMMARY" not in event
    assert "SUMMARY:Lunch\r\n" in live.vevent("u", "o@x.y", [], 0, 0, 0, "Lunch")


def test__calendar_wraps_one_event(live: ModuleType) -> None:
    ics = live.calendar("CANCEL", live.vevent("u", "o@x.y", [], 0, 0, 0))
    lines = ics.split("\r\n")
    assert lines[:4] == ["BEGIN:VCALENDAR", "VERSION:2.0", lines[2], "METHOD:CANCEL"]
    assert lines[4] == "BEGIN:VEVENT" and lines[-3:] == [
        "END:VEVENT",
        "END:VCALENDAR",
        "",
    ]


@pytest.mark.parametrize(
    "ics, empty",
    [
        ("BEGIN:VEVENT\r\nSUMMARY:\r\nEND:VEVENT\r\n", True),
        ("BEGIN:VEVENT\r\nsummary:\r\nEND:VEVENT\r\n", True),
        ("BEGIN:VEVENT\r\nSUMMARY:Lunch\r\nEND:VEVENT\r\n", False),
        ("BEGIN:VEVENT\r\nSUMMARY:\r\n Lunch\r\nEND:VEVENT\r\n", False),  # folded
        ("BEGIN:VEVENT\r\nEND:VEVENT\r\n", False),
    ],
)
def test__empty_summary(live: ModuleType, ics: str, empty: bool) -> None:
    assert live.has_empty_summary(ics) is empty


@pytest.mark.parametrize(
    "line,guest,answer",
    [
        (
            "ATTENDEE;RSVP=TRUE;PARTSTAT=accepted:mailto:Two@B.example",
            "two@b.example",
            "ACCEPTED",
        ),
        ("ATTENDEE;PARTSTAT=DECLINED:mailto:one@b.example", "two@b.example", None),
        ("ATTENDEE:mailto:two@b.example", "two@b.example", None),
        # A colon and a semicolon inside a quoted value (RFC 5545 3.1)
        (
            'ATTENDEE;CN="Doe: J; x";PARTSTAT=TENTATIVE:mailto:two@b.example',
            "two@b.example",
            "TENTATIVE",
        ),
        ("ORGANIZER;PARTSTAT=ACCEPTED:mailto:two@b.example", "two@b.example", None),
        # No name before the colon: skipped, not a crash
        (";:mailto:two@b.example", "two@b.example", None),
    ],
)
def test__a_guest_s_answer_in_an_event(
    live: ModuleType, line: str, guest: str, answer: Optional[str]
) -> None:
    event = "BEGIN:VEVENT\r\nUID:x\r\n" + line[:40] + "\r\n " + line[40:]
    assert live.partstat_of(event + "\r\nEND:VEVENT", guest) == answer


def test__a_reply_names_its_organizer_and_one_guest(live: ModuleType) -> None:
    ics = live.calendar(
        "REPLY",
        live.reply_event("u", "a@one.example", "b@two.example", "DECLINED", 1, 0, 60),
    )
    lines = live.unfolded_lines(ics)
    assert "METHOD:REPLY" in lines and "SEQUENCE:1" in lines
    assert "ORGANIZER:mailto:a@one.example" in lines
    assert [l for l in lines if l.startswith("ATTENDEE")] == [
        "ATTENDEE;PARTSTAT=DECLINED:mailto:b@two.example"
    ]
    assert live.partstat_of(ics, "b@two.example") == "DECLINED"


def test__which_events_are_ours(live: ModuleType) -> None:
    ours = ["claude@a.example", "claude@b.example"]
    marked = 1_765_000_000 // 60 * 60 + live.MARK

    def event(uid: str, starts: int, organizer: Optional[str]) -> Any:
        invitation = (
            None if organizer is None else {"organizer": organizer, "sender": "x@y.z"}
        )
        return live.to_event(
            {"uid": uid, "vevent": "", "starts": starts, "invitation": invitation}
        )

    assert live.is_test_event(event("itip-live-1-d30", 5, None), ours)
    assert not live.is_test_event(event("lunch", marked, None), ours)
    assert live.is_test_event(
        event("invitation-1", marked, "MAILTO:Claude@B.example"), ours
    )
    assert not live.is_test_event(
        event("invitation-2", marked + 1, "claude@b.example"), ours
    )
    assert not live.is_test_event(
        event("invitation-3", marked, "someone@b.example"), ours
    )
    # The sender stands in when the invitation names no organizer
    sent = live.to_event(
        {
            "uid": "i",
            "vevent": "",
            "starts": marked,
            "invitation": {"organizer": None, "sender": "claude@a.example"},
        }
    )
    assert live.is_test_event(sent, ours)


# Deployments


def write_deployment(repos: Path, name: str, env: str, mailboxes: str) -> None:
    (repos / name).mkdir(parents=True)
    (repos / name / "deploy.env").write_text(env)
    (repos / name / "mailboxes.txt").write_text(mailboxes)


@pytest.fixture
def listing(tmp_path: Path) -> Tuple[Path, Path]:
    repos = tmp_path / "repos"
    write_deployment(
        repos,
        "one-mail",
        "# A deployment\nBACKEND=aaaaa-bbbbb-ccccc-ddddd-cai\nDOMAIN=one.example\n",
        "# mailboxes\nadmin  p1\nclaude p2 p3\n",
    )
    write_deployment(
        repos,
        "two-mail",
        "BACKEND=eeeee-fffff-ggggg-hhhhh-cai\nDOMAIN=two.example\n",
        "admin p1\n",
    )
    deployments = tmp_path / "deployments"
    deployments.write_text(
        "# app repo, deployment repo\n\none-app one-mail\ntwo-app two-mail\n"
    )
    return deployments, repos


def test__a_deployment_from_its_repository(
    live: ModuleType, listing: Tuple[Path, Path]
) -> None:
    dep = live.resolve("one-mail", "claude", *listing)
    assert (dep.name, dep.backend, dep.address, dep.local) == (
        "one-mail",
        "aaaaa-bbbbb-ccccc-ddddd-cai",
        "claude@one.example",
        "claude",
    )


def test__a_deployment_from_arguments(live: ModuleType, tmp_path: Path) -> None:
    dep = live.resolve(
        "aaaaa-bbbbb-ccccc-ddddd-cai=claude@x.example",
        "claude",
        tmp_path / "none",
        tmp_path,
    )
    assert (dep.backend, dep.address) == (
        "aaaaa-bbbbb-ccccc-ddddd-cai",
        "claude@x.example",
    )


@pytest.mark.parametrize(
    "spec, error",
    [
        ("two-mail", "lists no claude mailbox"),
        ("three-mail", "is not a deployment repository"),
        ("not-an-id=claude@x.example", "is not a canister id"),
        ("aaaaa-bbbbb-ccccc-ddddd-cai=claude", "is not an address"),
    ],
)
def test__deployment_errors(
    live: ModuleType, listing: Tuple[Path, Path], spec: str, error: str
) -> None:
    with pytest.raises(ValueError, match=error):
        live.resolve(spec, "claude", *listing)


def test__a_listing_line_that_is_not_a_pair(
    live: ModuleType, listing: Tuple[Path, Path]
) -> None:
    deployments, repos = listing
    deployments.write_text("one-app one-mail extra\n")
    with pytest.raises(ValueError, match="not an <app repo> <deployment repo> pair"):
        live.resolve("one-mail", "claude", deployments, repos)


# The run: waits and cleanup


class FakeIcp:  # pylint: disable=too-few-public-methods
    """Two calendars in memory; a method listed in `fails` raises CheckError"""

    def __init__(self, live: ModuleType, fails: Tuple[str, ...] = ()) -> None:
        self.live = live
        self.fails = fails
        self.calendars: Dict[str, List[Dict[str, Any]]] = {}
        self.calls: List[Tuple[str, str]] = []
        self.sent: List[Dict[str, Any]] = []

    def call(self, dep: Any, method: str, args: str, query: bool = False) -> Any:
        del query
        self.calls.append((dep.name, method))
        if method in self.fails:
            raise self.live.CheckError(f"{dep.name} {method}: refused")
        items = self.calendars.setdefault(dep.name, [])
        if method == "mail_cal_list":
            return {"items": list(items), "cursor": None}
        if method == "mail_cal_delete":
            uid = self.live.parse_candid(args)[1]
            self.calendars[dep.name] = [i for i in items if i["uid"] != uid]
            return True
        if method == "mail_send":
            request = self.live.parse_candid(args)[1]
            self.sent.append(request)
            return len(self.sent)
        if method == "mail_list":
            return {
                "items": [{"subject": m["subject"], "state": 1} for m in self.sent],
                "cursor": None,
            }
        if method == "mail_cal_put":
            request = self.live.parse_candid(args)[1]
            items.append(
                {
                    "uid": request["uid"],
                    "vevent": request["vevent"],
                    "starts": request["starts"],
                }
            )
            return None
        raise AssertionError(f"unexpected {method}")


def checks(live: ModuleType, icp: FakeIcp) -> Any:
    test = live.Deployment(
        "one-mail", "aaaaa-bbbbb-ccccc-ddddd-cai", "claude@one.example"
    )
    guest = live.Deployment(
        "two-mail", "eeeee-fffff-ggggg-hhhhh-cai", "claude@two.example"
    )
    return live.Checks(icp, test, guest, wait_s=0.2, total_s=1)


def test__cleanup_before_and_after_a_failed_check(
    live: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    icp = FakeIcp(live, fails=("mail_cal_invite",))
    marked = 1_765_000_000 // 60 * 60 + live.MARK
    icp.calendars["one-mail"] = [
        {"uid": "itip-live-old-d31", "vevent": "", "starts": 1},  # an earlier run's
        {"uid": "lunch", "vevent": "", "starts": marked},
    ]
    icp.calendars["two-mail"] = [
        {
            "uid": "invitation-9",
            "vevent": "",
            "starts": marked,
            "invitation": {"organizer": "claude@one.example"},
        },
        {
            "uid": "invitation-8",
            "vevent": "",
            "starts": marked,
            "invitation": {"organizer": "boss@two.example"},
        },
    ]
    c = checks(live, icp)
    assert c.run() is False
    # The earlier run's event and invitation went first, and the D31 event the
    # failed check left behind went at the end
    assert [i["uid"] for i in icp.calendars["one-mail"]] == ["lunch"]
    assert [i["uid"] for i in icp.calendars["two-mail"]] == ["invitation-8"]
    assert icp.calls[-1] == ("two-mail", "mail_cal_list")
    out = capsys.readouterr().out
    assert "FAIL  one-mail mail_cal_invite: refused" in out
    # D7, D12 and D22 run, as answers between deployments count (D34)
    assert "SKIP" not in out


def test__a_wait_ends_at_its_limit(
    live: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live, "POLL_S", 0.05)
    c = checks(live, FakeIcp(live))
    asked: List[int] = []
    with pytest.raises(live.CheckError, match="timed out waiting for the thing"):
        c.wait("the thing", lambda: asked.append(1))
    assert len(asked) >= 2
    assert c.wait("another", lambda: "yes") == "yes"


def test__a_failed_cleanup_is_reported(
    live: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    c = checks(live, FakeIcp(live, fails=("mail_cal_list",)))
    assert c.run() is False
    assert "FAIL  cleanup: one-mail mail_cal_list: refused" in capsys.readouterr().out


def test__a_call_that_hangs_or_cannot_start_is_a_check_error(
    live: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    slept: List[float] = []
    monkeypatch.setattr(live.time, "sleep", slept.append)
    dep = live.Deployment(
        "one-mail", "aaaaa-bbbbb-ccccc-ddddd-cai", "claude@one.example"
    )

    def hangs(*args: Any, **kwargs: Any) -> Any:
        raise live.subprocess.TimeoutExpired(args[0], 60)

    monkeypatch.setattr(live.subprocess, "run", hangs)
    with pytest.raises(live.CheckError, match="one-mail mail_list: Command"):
        live.Icp("claude-mail-test").call(dep, "mail_list", "()", query=True)
    # Three tries, with a pause between them, none after the last
    assert slept == [3, 3]

    def missing(*args: Any, **kwargs: Any) -> Any:
        raise FileNotFoundError("icp")

    monkeypatch.setattr(live.subprocess, "run", missing)
    with pytest.raises(live.CheckError, match="one-mail mail_send: icp"):
        live.Icp("claude-mail-test").call(dep, "mail_send", "()")


def test__each_run_starts_its_events_in_a_minute_of_its_own(
    live: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    starts = []
    for now in (1_765_000_000, 1_765_000_060):
        monkeypatch.setattr(live.time, "time", lambda now=now: float(now))
        c = checks(live, FakeIcp(live))
        starts.append(c.starts)
        assert all(start % 60 == live.MARK for start in c.starts.values())
    assert not set(starts[0].values()) & set(starts[1].values())


def test__each_message_sent_has_a_client_id_of_its_own(
    live: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The canister sends one message per client_id: a second send under the
    first's would never leave"""
    monkeypatch.setattr(live, "SETTLE_S", 0)
    icp = FakeIcp(live)
    c = checks(live, icp)
    for what in ("D30 cancel", "D7 later version"):
        c.send(c.guest, c.test, what, live.calendar("REPLY", "BEGIN:VEVENT"))
    ids = [m["client_id"] for m in icp.sent]
    assert len(set(ids)) == 2
