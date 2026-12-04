#!/usr/bin/env bash
# Whether a run can skip its build and tests because a pull request's run
# already passed the tree it tests. Run with GITHUB_REPOSITORY and GH_TOKEN set.
# Exits 0 when it can; any other exit, a failure included, runs the tests.
# Usage:
#   passed-tree.sh <tree>                  a push to main, on main's checkout
#   passed-tree.sh --pull-request <tree>   a pull request, on its merge commit,
#                                          with its history
#
# A push to main skips when the pull request it merges passed this tree. A pull
# request skips when the run of an earlier head of it passed a tree that
# differs from this one only in docs/ and .md files: its last pushes changed
# only those, such as a release's notes. Such a run, too, counts as this tree
# passed.
#
# This keeps a marker from any other branch's run from skipping main's tests.
# It does not guard against someone who can push: they can push to main
# directly, and the push that merges their change runs their copy of this
# script. Reviews guard that: main has no branch protection.
set -uo pipefail
scripts=$(dirname "$0")

# Whether a run of a pull request whose head was $1 passed tree $2
passed_run() {
  local head=$1 tree=$2 ids id run_of
  # Only a run of that head counts: any other branch's run could upload a
  # marker for a tree it never tested. A run lists the open pull requests of
  # its head, none once merged: one that lists a pull request against another
  # branch than main ran that branch's workflow, which does not count. From
  # this repository only: a fork's run could upload any marker. An API call
  # that fails runs the tests, also when it failed part way
  ids=$(gh api --paginate "repos/$GITHUB_REPOSITORY/actions/artifacts?name=passed-tree-$tree&per_page=100" \
    --jq ".artifacts[] | select(.expired | not) | select(.workflow_run.head_repository_id == .workflow_run.repository_id) | select(.workflow_run.head_sha == \"$head\") | .workflow_run.id") || return 1
  for id in $ids; do
    run_of=$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$id" \
      --jq '[.path, .event, .conclusion, .head_sha, all(.pull_requests[]; .base.ref == "main")] | map(tostring) | join(" ")') || return 1
    if [ "$run_of" = ".github/workflows/cicd.yml pull_request success $head true" ]; then
      echo "Run $id passed tree $tree" >&2
      return 0
    fi
  done
  return 1
}

decide_push() {
  # A merge commit's second parent is the head of the pull request it merges
  local pr_head files
  pr_head=$(git rev-parse -q --verify 'HEAD^2') || {
    echo "Not a merge of a pull request" >&2
    return 1
  }
  # A merge that changes how this is decided runs the tests, and so does a
  # diff that cannot be read: pr-changes.sh decides, in the pull request's
  # run, that a push changed only docs. Paths unquoted: git quotes unusual ones
  files=$(git diff --no-renames --name-only -z 'HEAD^1' HEAD | tr '\0' '\n') || return 1
  if grep -qE '^(\.github/|scripts/(passed-tree|pr-changes)\.sh$)' <<<"$files"; then
    echo "The merge changes .github/, this script or pr-changes.sh" >&2
    return 1
  fi
  passed_run "$pr_head" "$tree"
}

decide_pull_request() {
  # GitHub's merge commit: the base, then the pull request's head
  local base head earlier tree_then asks
  base=$(git rev-parse -q --verify 'HEAD^1') && head=$(git rev-parse -q --verify 'HEAD^2') || {
    echo "Not a pull request's merge commit" >&2
    return 1
  }
  # Its earlier heads, newest first, each merged into this base as GitHub
  # merges it. That is the tree a run of that head tested, unless the base
  # moved since, and then no marker names it. A lookup that fails rules out
  # only that head: another head's run is checked in full
  for earlier in $(git rev-list --max-count=20 "$head^@" "^$base"); do
    tree_then=$(git merge-tree --write-tree "$base" "$earlier") || continue
    asks=$("$scripts/pr-changes.sh" "$tree_then" "$tree") || return 1
    # Docs only between them, or nothing
    if [ "$tree_then" = "$tree" ] || ! grep -q '=true$' <<<"$asks"; then
      passed_run "$earlier" "$tree_then" && return 0
    fi
  done
  return 1
}

decide=decide_push
if [ "${1-}" = --pull-request ]; then
  decide=decide_pull_request
  shift
fi
tree=$1
"$decide"
