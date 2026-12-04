"""A push to main skips its tests only when the run of the pull request it
merges passed its tree, and a pull request only when the run of an earlier
head of it passed its tree outside docs: scripts/passed-tree.sh, against a git
merge and a stand-in for gh that answers from JSON files with jq. The release
workflow's check takes such a run, too, while the push run has not ended.

$ pytest test/test_passed_tree.py
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

# pylint: disable=missing-function-docstring,redefined-outer-name


ROOT = Path(__file__).parent.parent
SCRIPT = ROOT / "scripts" / "passed-tree.sh"
WORKFLOW = ".github/workflows/cicd.yml"

# Answers `gh api [--paginate] <url> --jq <filter>` from $FAKE_GH/<file>.json,
# the artifacts of the name the url asks for
FAKE_GH = """#!/usr/bin/env python3
import json, os, re, subprocess, sys
# `gh run list ... --jq ...`: the conclusion of the push run, from push-run.txt
if sys.argv[1] == "run":
    path = os.path.join(os.environ["FAKE_GH"], "push-run.txt")
    print(open(path).read() if os.path.exists(path) else "")
    sys.exit(0)
args = [a for a in sys.argv[1:] if a not in ("api", "--paginate")]
url, jq = args[0], args[args.index("--jq") + 1]
run = re.search(r"actions/runs/([0-9]+)$", url)
name = "run-" + run.group(1) if run else "artifacts"
path = os.path.join(os.environ["FAKE_GH"], name + ".json")
if not os.path.exists(path):
    sys.exit("gh: not found")
answer = json.load(open(path))
asked = re.search(r"[?&]name=([^&]+)", url)
if asked:
    answer["artifacts"] = [a for a in answer["artifacts"] if a["name"] == asked.group(1)]
code = subprocess.run(["jq", "-r", jq], input=json.dumps(answer), text=True).returncode
# A listing that answers its first page and then fails
sys.exit(code or os.path.exists(path + ".fails"))
"""


# Without the caller's repository: git would use it instead of cwd
ENV = {
    k: v
    for k, v in os.environ.items()
    if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR")
}


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, env=ENV, check=True, capture_output=True, text=True
    ).stdout.strip()


def write(repo: Path, name: str, text: str | None) -> None:
    """Stages `name` with `text`, or None to delete it"""
    if text is None:
        git(repo, "rm", "-q", name)
        return
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    git(repo, "add", name)


def commit(repo: Path, name: str) -> str:
    write(repo, name, name)
    git(repo, "commit", "-qm", name)
    return git(repo, "rev-parse", "HEAD")


def merged(
    tmp_path: Path, changed: str = "src/code.cpp", padding: int = 0
) -> tuple[Path, str]:
    """A repo whose HEAD merges a pull request that changed `changed`, and
    `padding` more files after it; and that pull request's head"""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "user.name", "test")
    # Whatever the global configuration signs or hooks
    git(repo, "config", "commit.gpgsign", "false")
    git(repo, "config", "core.hooksPath", "/dev/null")
    commit(repo, "README.md")
    git(repo, "switch", "-qc", "pr")
    commit(repo, changed)
    if padding:
        for i in range(padding):
            (repo / "pad" / f"{i:06}-{'x' * 40}.txt").parent.mkdir(exist_ok=True)
            (repo / "pad" / f"{i:06}-{'x' * 40}.txt").write_text(str(i))
        git(repo, "add", "pad")
        git(repo, "commit", "-qm", "padding")
    pr_head = git(repo, "rev-parse", "HEAD")
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", "Merge pull request", "pr")
    return repo, pr_head


def tree_of(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD^{tree}")


def artifact(
    run_id: int, head_sha: str, tree: str, fork: bool = False
) -> dict[str, object]:
    return {
        "name": f"passed-tree-{tree}",
        "expired": False,
        "workflow_run": {
            "id": run_id,
            "repository_id": 1,
            "head_repository_id": 2 if fork else 1,
            "head_sha": head_sha,
        },
    }


def passing_run(head_sha: str, base: str | None = "main") -> dict[str, object]:
    """A run lists the open pull requests of its head: none once merged"""
    return {
        "path": WORKFLOW,
        "event": "pull_request",
        "conclusion": "success",
        "head_sha": head_sha,
        "pull_requests": (
            [] if base is None else [{"base": {"ref": base}, "head": {"sha": head_sha}}]
        ),
    }


@pytest.fixture
def answers(tmp_path: Path) -> Path:
    """The directory the stand-in gh answers from"""
    # It runs the script's filters with jq, as gh itself would
    if shutil.which("jq") is None:
        pytest.fail("these tests need jq: see the README's setup")
    folder = tmp_path / "gh"
    folder.mkdir()
    (tmp_path / "bin").mkdir()
    fake = tmp_path / "bin" / "gh"
    fake.write_text(FAKE_GH)
    fake.chmod(0o755)
    return folder


def answer(
    answers: Path, artifacts: list[dict[str, object]], runs: dict[int, object]
) -> None:
    (answers / "artifacts.json").write_text(json.dumps({"artifacts": artifacts}))
    for run_id, run in runs.items():
        (answers / f"run-{run_id}.json").write_text(json.dumps(run))


def reuses(repo: Path, answers: Path, *mode: str) -> bool:
    """Whether the script finds the tree passed, so the run skips its tests"""
    env = {
        **ENV,
        "PATH": f"{answers.parent / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "FAKE_GH": str(answers),
        "GITHUB_REPOSITORY": "owner/repo",
    }
    result = subprocess.run(
        [str(SCRIPT), *mode, tree_of(repo)],
        cwd=repo,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def test__the_merged_pull_requests_run_skips_the_tests(
    tmp_path: Path, answers: Path
) -> None:
    repo, pr_head = merged(tmp_path)
    answer(answers, [artifact(7, pr_head, tree_of(repo))], {7: passing_run(pr_head)})
    assert reuses(repo, answers)


def test__a_marker_from_another_branchs_run_runs_the_tests(
    tmp_path: Path, answers: Path
) -> None:
    # Any branch's run can upload a marker named for a tree it never tested
    repo, _ = merged(tmp_path)
    other = "1" * 40
    answer(answers, [artifact(8, other, tree_of(repo))], {8: passing_run(other)})
    assert not reuses(repo, answers)


def test__a_run_that_names_another_head_runs_the_tests(
    tmp_path: Path, answers: Path
) -> None:
    repo, pr_head = merged(tmp_path)
    answer(answers, [artifact(9, pr_head, tree_of(repo))], {9: passing_run("2" * 40)})
    assert not reuses(repo, answers)


@pytest.mark.parametrize(
    "changed",
    [
        ".github/actions/x.yml",
        ".github/actions/d\u00e9ploiement.yml",
        "scripts/passed-tree.sh",
        "scripts/pr-changes.sh",
    ],
)
def test__a_merge_that_changes_the_decision_runs_the_tests(
    tmp_path: Path, answers: Path, changed: str
) -> None:
    repo, pr_head = merged(tmp_path, changed)
    answer(answers, [artifact(7, pr_head, tree_of(repo))], {7: passing_run(pr_head)})
    assert not reuses(repo, answers)


def test__a_forks_marker_runs_the_tests(tmp_path: Path, answers: Path) -> None:
    repo, pr_head = merged(tmp_path)
    answer(
        answers,
        [artifact(7, pr_head, tree_of(repo), fork=True)],
        {7: passing_run(pr_head)},
    )
    assert not reuses(repo, answers)


def test__a_push_that_merges_nothing_runs_the_tests(
    tmp_path: Path, answers: Path
) -> None:
    repo, pr_head = merged(tmp_path)
    commit(repo, "src/direct.cpp")
    answer(answers, [artifact(7, pr_head, tree_of(repo))], {7: passing_run(pr_head)})
    assert not reuses(repo, answers)


def test__an_api_call_that_fails_runs_the_tests(tmp_path: Path, answers: Path) -> None:
    repo, pr_head = merged(tmp_path)
    answer(answers, [artifact(7, pr_head, tree_of(repo))], {})  # the run cannot be read
    assert not reuses(repo, answers)


def test__a_run_against_another_branch_runs_the_tests(
    tmp_path: Path, answers: Path
) -> None:
    # That branch's workflow ran, and could upload any marker
    repo, pr_head = merged(tmp_path)
    answer(
        answers,
        [artifact(7, pr_head, tree_of(repo))],
        {7: passing_run(pr_head, base="other")},
    )
    assert not reuses(repo, answers)


def test__a_large_merge_that_changes_github_runs_the_tests(
    tmp_path: Path, answers: Path
) -> None:
    # More changed paths than a pipe holds: a check that stops reading at the
    # first match must not count as no match
    repo, pr_head = merged(tmp_path, ".github/actions/x.yml", padding=2000)
    answer(answers, [artifact(7, pr_head, tree_of(repo))], {7: passing_run(pr_head)})
    assert not reuses(repo, answers)


def test__the_script_is_executable_in_git() -> None:
    # The workflow runs it directly
    mode = git(ROOT, "ls-files", "-s", "scripts/passed-tree.sh").split()[0]
    assert mode == "100755"


def test__a_listing_that_fails_part_way_runs_the_tests(
    tmp_path: Path, answers: Path
) -> None:
    repo, pr_head = merged(tmp_path)
    answer(answers, [artifact(7, pr_head, tree_of(repo))], {7: passing_run(pr_head)})
    (answers / "artifacts.json.fails").touch()
    assert not reuses(repo, answers)


def test__a_run_that_cannot_be_read_runs_the_tests_whatever_comes_after(
    tmp_path: Path, answers: Path
) -> None:
    repo, pr_head = merged(tmp_path)
    # Run 6 cannot be read; run 7 passed
    answer(
        answers,
        [artifact(6, pr_head, tree_of(repo)), artifact(7, pr_head, tree_of(repo))],
        {7: passing_run(pr_head)},
    )
    assert not reuses(repo, answers)


def test__a_merged_pull_requests_run_that_lists_no_pull_request_counts(
    tmp_path: Path, answers: Path
) -> None:
    # A run lists only open pull requests, and the push comes once it merged
    repo, pr_head = merged(tmp_path)
    answer(
        answers,
        [artifact(7, pr_head, tree_of(repo))],
        {7: passing_run(pr_head, base=None)},
    )
    assert reuses(repo, answers)


def test__a_marker_for_another_tree_runs_the_tests(
    tmp_path: Path, answers: Path
) -> None:
    repo, pr_head = merged(tmp_path)
    answer(answers, [artifact(7, pr_head, "3" * 40)], {7: passing_run(pr_head)})
    assert not reuses(repo, answers)


# A pull request's run, on GitHub's merge commit of its head into main


def pull_request(
    tmp_path: Path, last: dict[str, str | None], base_moves: bool = False
) -> tuple[Path, str, str]:
    """A repo whose HEAD merges a pull request into main, as GitHub tests it;
    the pull request's earlier head, and the tree its run tested. Its last
    push writes `last`, a path to its text or None to delete it"""
    repo, _ = merged(tmp_path)
    for name in ("docs/notes.md", "docs/old.md"):
        commit(repo, name)
    git(repo, "switch", "-q", "pr")
    earlier = commit(repo, "docs/guide.md")
    tested = github_merge(repo)
    if base_moves:
        git(repo, "switch", "-q", "main")
        commit(repo, "src/other.cpp")
    git(repo, "switch", "-q", "pr")
    for name, text in last.items():
        write(repo, name, text)
    git(repo, "commit", "-qm", "last push")
    github_merge(repo)
    return repo, earlier, tested


def github_merge(repo: Path) -> str:
    """Checks out the merge of pr into main, as GitHub tests a pull request;
    its tree"""
    git(repo, "switch", "-q", "--detach", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", "Merge pr into main", "pr")
    return tree_of(repo)


DOCS_ONLY: dict[str, str | None] = {
    "docs/guide.md": "the release's hashes",
    "docs/new.md": "new",
    "README.md": "readme",
}


@pytest.mark.parametrize(
    "last", [DOCS_ONLY, {"docs/guide.md": None}, {"src/code.md": "notes"}]
)
def test__an_earlier_head_that_passed_the_tree_outside_docs_skips_the_tests(
    tmp_path: Path, answers: Path, last: dict[str, str | None]
) -> None:
    repo, earlier, tested = pull_request(tmp_path, last)
    answer(answers, [artifact(7, earlier, tested)], {7: passing_run(earlier)})
    assert reuses(repo, answers, "--pull-request")


@pytest.mark.parametrize(
    "last",
    [
        {**DOCS_ONLY, "src/code.cpp": "changed"},
        {"src/code.cpp": None},
        {"src/notes.mdx": "code"},
    ],
)
def test__a_last_push_that_changes_code_runs_the_tests(
    tmp_path: Path, answers: Path, last: dict[str, str | None]
) -> None:
    repo, earlier, tested = pull_request(tmp_path, last)
    answer(answers, [artifact(7, earlier, tested)], {7: passing_run(earlier)})
    assert not reuses(repo, answers, "--pull-request")


def test__a_base_that_moved_since_runs_the_tests(tmp_path: Path, answers: Path) -> None:
    # The earlier run tested the merge into the base of its time
    repo, earlier, tested = pull_request(tmp_path, DOCS_ONLY, base_moves=True)
    answer(answers, [artifact(7, earlier, tested)], {7: passing_run(earlier)})
    assert not reuses(repo, answers, "--pull-request")


@pytest.mark.parametrize(
    "fork, base, conclusion",
    [
        (True, "main", "success"),
        (False, "other", "success"),
        (False, "main", "failure"),
    ],
)
def test__an_earlier_run_that_does_not_count_runs_the_tests(
    tmp_path: Path, answers: Path, fork: bool, base: str, conclusion: str
) -> None:
    repo, earlier, tested = pull_request(tmp_path, DOCS_ONLY)
    run = {**passing_run(earlier, base), "conclusion": conclusion}
    answer(answers, [artifact(7, earlier, tested, fork)], {7: run})
    assert not reuses(repo, answers, "--pull-request")


def test__a_pull_request_reuses_only_an_earlier_head(
    tmp_path: Path, answers: Path
) -> None:
    # A run of this head that passed this tree is this run, run again
    repo, _, _ = pull_request(tmp_path, DOCS_ONLY)
    head = git(repo, "rev-parse", "HEAD^2")
    answer(answers, [artifact(7, head, tree_of(repo))], {7: passing_run(head)})
    assert not reuses(repo, answers, "--pull-request")


# The release workflow's check: the push run on the merge commit, or the
# merged pull request's run of this very tree


def release_check(repo: Path, answers: Path, push_run: str = "") -> bool:
    """Whether release.yml's "CI passed on this commit" step passes"""
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text()
    step = workflow.split("- name: CI passed on this commit", 1)[1]
    script = step.split("run: |\n", 1)[1].split("\n\n", 1)[0]
    script = script.replace("scripts/passed-tree.sh", str(SCRIPT))
    if push_run:
        (answers / "push-run.txt").write_text(push_run)
    env = {
        **ENV,
        "PATH": f"{answers.parent / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "FAKE_GH": str(answers),
        "GITHUB_REPOSITORY": "owner/repo",
        "GITHUB_SHA": git(repo, "rev-parse", "HEAD"),
    }
    result = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", script],
        cwd=repo,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def test__release_on_a_passed_push_run(tmp_path: Path, answers: Path) -> None:
    repo, _ = merged(tmp_path)
    answer(answers, [], {})
    assert release_check(repo, answers, "success")


def test__release_on_the_pull_requests_run_of_this_tree(
    tmp_path: Path, answers: Path
) -> None:
    repo, pr_head = merged(tmp_path)
    answer(
        answers, [artifact(7, pr_head, tree_of(repo))], {7: passing_run(pr_head, None)}
    )
    assert release_check(repo, answers)


def test__no_release_after_a_failed_push_run(tmp_path: Path, answers: Path) -> None:
    # Even though the pull request's run passed this tree
    repo, pr_head = merged(tmp_path)
    answer(
        answers, [artifact(7, pr_head, tree_of(repo))], {7: passing_run(pr_head, None)}
    )
    assert not release_check(repo, answers, "failure")


def test__no_release_when_the_tree_is_not_the_pull_request_heads(
    tmp_path: Path, answers: Path
) -> None:
    # main moved after the branch was made, so the merge commit's tree holds
    # more than the head's, and a run of the head that names it does not count
    repo, pr_head = merged(tmp_path)
    git(repo, "reset", "-q", "--hard", "HEAD^1")
    commit(repo, "later.txt")
    git(repo, "merge", "-q", "--no-ff", "-m", "Merge pull request", pr_head)
    answer(
        answers, [artifact(7, pr_head, tree_of(repo))], {7: passing_run(pr_head, None)}
    )
    assert not release_check(repo, answers)


@pytest.mark.parametrize("fork", [False, True])
def test__no_release_without_a_run_of_this_tree(
    tmp_path: Path, answers: Path, fork: bool
) -> None:
    repo, pr_head = merged(tmp_path)
    marker = (
        artifact(7, pr_head, tree_of(repo), fork)
        if fork
        else artifact(7, pr_head, "3" * 40)
    )
    answer(answers, [marker], {7: passing_run(pr_head, None)})
    assert not release_check(repo, answers)


def test__no_release_of_a_commit_that_merges_nothing(
    tmp_path: Path, answers: Path
) -> None:
    repo, _ = merged(tmp_path)
    commit(repo, "direct.txt")
    answer(answers, [], {})
    assert not release_check(repo, answers)
