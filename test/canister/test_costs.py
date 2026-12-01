"""The instructions of the calls that carry the most bytes, on a local replica.

$ make build-test
$ make build-relay-stub
$ icp network start -d
$ pytest --network=local --identity=$TEST_IDENTITY test/canister/test_costs.py

Prints one table, also into the run summary on CI, so that a toolchain or
build change can be measured against the run before it. A query cannot keep a
count, so each query is measured through its dev_cost_ twin: an update that
does the same, its reply included.

Reinstalls the email-canister-test and relay_stub canisters, which erases
their state.
"""

# pylint: disable=missing-function-docstring, redefined-outer-name, unused-argument

import os
import re
from typing import Dict, List, Tuple

import pytest

from .support import (
    CANISTER_NAME,
    DOMAIN,
    OK,
    add_mailbox,
    call,
    deliver,
    icp,
    mail,
    number,
    search,
    wait_until_drained,
)
from .test_export import freeze, thaw
from .test_mailbox import USER_A, principal_of, seed
from .test_outbox import STUB, send
from .test_storage import cost

KB = 1_000
CHUNK = 1_900_000  # the largest chunk mail_export_chunk gives


@pytest.fixture(scope="module", autouse=True)
def canister(network: str, identity: str) -> None:
    icp(
        "deploy", CANISTER_NAME, STUB, "--mode", "reinstall", "--yes", identity=identity
    )
    call("admin_set_domain", f'("{DOMAIN}")')
    add_mailbox("alice", principal_of(USER_A))
    stub_id = icp("canister", "status", STUB, "--id-only", identity=identity).strip()
    call("admin_set_bridge", f'(principal "{stub_id}")')


def received(subject: str, size: int) -> Tuple[int, int]:
    """Delivers a message with a body of `size` bytes to alice, and returns
    the cost of smtp_request and the message's uid"""
    output = deliver(
        subject, f"<{subject}@sender.example>", to="alice", body=b"x" * size
    )
    assert re.search(OK, output), output
    spent = cost("smtp_request")
    wait_until_drained()
    hits = search(subject)
    assert len(hits) == 1, hits
    return spent, hits[0][1]


def read(uid: int) -> int:
    output = mail("dev_cost_mail_get", "alice", f"({uid} : nat64)", USER_A)
    assert "raw" in output, output[:500]
    return cost("dev_cost_mail_get")


def test__the_costs_of_the_largest_calls(capsys: object) -> None:
    rows: List[Tuple[str, int]] = []

    uids: Dict[str, int] = {}
    for size, label in ((2 * KB, "2 KB"), (100 * KB, "100 KB"), (1_900 * KB, "1.9 MB")):
        spent, uids[label] = received(f"costof{size}", size)
        rows.append((f"smtp_request of {label}", spent))

    first = send(USER_A, cid="cost-retry")
    rows.append(("mail_send, no attachment", cost("mail_send")))
    send(USER_A, attachment=b"a" * 1_000_000)
    attached = cost("mail_send")
    rows.append(("mail_send with 1 MB attached", attached))
    # A retry is answered with the first message, and counted as its own call
    assert send(USER_A, cid="cost-retry") == first
    retried = cost("mail_send")
    assert 0 < retried < attached, f"{retried:,} after {attached:,}"
    rows.append(("mail_send, a retry", retried))

    for label in ("100 KB", "1.9 MB"):
        rows.append((f"mail_get of {label}", read(uids[label])))

    seed("alice", 200)
    output = mail(
        "dev_cost_mail_list",
        "alice",
        "(record { folder = 0 : nat64; cursor = null; limit = 100 : nat64 })",
        USER_A,
    )
    assert len(re.findall(r"\buid = ", output)) == 100, output[:500]
    rows.append(("mail_list of 100", cost("dev_cost_mail_list")))

    size, started, _ = freeze(USER_A)
    try:
        assert size >= CHUNK, size
        output = mail(
            "dev_cost_mail_export_chunk",
            "alice",
            f"(record {{ offset = 0 : nat64; length = {CHUNK} : nat64 }})",
            USER_A,
        )
        assert number(output, "started_ns") == started, output[-500:]
    finally:
        thaw(USER_A, started)
    rows.append(("mail_export_chunk of 1.9 MB", cost("dev_cost_mail_export_chunk")))

    table = "| Call | Instructions |\n|---|---:|\n" + "".join(
        f"| {label} | {spent:,} |\n" for label, spent in rows
    )
    with capsys.disabled():  # type: ignore[attr-defined]
        print("\n" + table)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write("\n" + table)

    # Loose bounds, a guard against a large slowdown only. A 1.9 MB reply alone
    # counts about 95M instructions: the IC charges each byte appended to a
    # reply as 50 instructions, in the count the canister reads.
    bounds = {
        "mail_send, no attachment": 50_000_000,
        "mail_send with 1 MB attached": 300_000_000,
        "mail_get of 100 KB": 60_000_000,
        "mail_get of 1.9 MB": 500_000_000,
        "mail_list of 100": 100_000_000,
        "mail_export_chunk of 1.9 MB": 500_000_000,
    }
    for label, spent in rows:
        if label in bounds:
            assert 0 < spent < bounds[label], f"{label}: {spent:,} instructions"
