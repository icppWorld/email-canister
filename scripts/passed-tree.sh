#!/usr/bin/env bash
# Whether a run can skip its build and tests because a pull request's run
# already passed the tree it tests. Run with GITHUB_REPOSITORY and GH_TOKEN set.
# Prints run-tests=true or run-tests=false.
# Usage:
#   passed-tree.sh <tree>                  a push to main, on main's checkout
#   passed-tree.sh --pull-request <tree>   a pull request, on its merge commit
#
# A push to main skips when the pull request it merges passed this tree, in a
# run against main. A pull request skips when the run of an earlier head of it
# passed this tree outside docs/ and .md files: its last push changed only
# those, such as a release's notes. Such a run, too, counts as this tree passed.
#
# This keeps a marker from any other branch's run from skipping main's tests.
# It does not guard against someone who can push: they can push to main
# directly, and the push that merges their change runs their copy of this
# script. Reviews and branch protection guard that.
set -uo pipefail
scripts=$(dirname "$0")
pull_request=false
if [ "${1-}" = --pull-request ]; then
  pull_request=true
  shift
fi
tree=$1

# Whether a run of a pull request whose head was $1 passed tree $2. Returns 2
# when an API call failed, also part way, which runs the tests
passed_run() {
  local head=$1 tree=$2 ids id run_of
  # Only a run of that head counts: any other branch's run could upload a
  # marker for a tree it never tested, and so could a run against another
  # branch than main, whose workflow that branch's pushers wrote. A run lists
  # only open pull requests: once merged, it lists none. From this repository
  # only: a fork's run could upload any marker
  ids=$(gh api --paginate "repos/$GITHUB_REPOSITORY/actions/artifacts?name=passed-tree-$tree&per_page=100" \
    --jq ".artifacts[] | select(.name == \"passed-tree-$tree\") | select(.expired | not) | select(.workflow_run.head_repository_id == .workflow_run.repository_id) | select(.workflow_run.head_sha == \"$head\") | .workflow_run.id") || return 2
  for id in $ids; do
    run_of=$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$id" \
      --jq '[.path, .event, .conclusion, .head_sha, all(.pull_requests[]; .base.ref == "main")] | map(tostring) | join(" ")') || return 2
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
  # diff that cannot be read. Paths unquoted: git quotes unusual ones
  files=$(git diff --no-renames --name-only -z 'HEAD^1' HEAD | tr '\0' '\n') || return 1
  if grep -qE '^(\.github/|scripts/passed-tree\.sh$)' <<<"$files"; then
    echo "The merge changes .github/ or this script" >&2
    return 1
  fi
  passed_run "$pr_head" "$tree"
}

# The tree an earlier head $2 of the pull request, whose head is now $1, makes
# with the base: this one, with that head's docs. GitHub's merge gives another tree when the base
# changed those docs too, and then nothing matches
earlier_tree() {
  local head=$1 earlier=$2 dir tree_out
  dir=$(mktemp -d) || return 1
  # diff-tree's raw lines, :<mode> <mode> <sha> <sha> <status>, the path after
  # each, become the index's lines, <mode> <sha>\t<path>. A deleted path has
  # mode 0, which removes it
  GIT_INDEX_FILE=$dir/index git read-tree "$tree" &&
    git diff-tree -r --no-renames -z "$head" "$earlier" | {
      while IFS= read -r -d '' meta && IFS= read -r -d '' path; do
        read -r _ mode _ sha _ <<<"$meta"
        printf '%s %s\t%s\0' "$mode" "$sha" "$path"
      done
    } | GIT_INDEX_FILE=$dir/index git update-index -z --index-info &&
    tree_out=$(GIT_INDEX_FILE=$dir/index git write-tree --missing-ok)
  local code=$?
  rm -rf "$dir"
  [ "$code" -eq 0 ] && echo "$tree_out"
}

decide_pull_request() {
  # GitHub's merge commit: the base, then the pull request's head
  local base head earlier files asks tree_then code
  base=$(git rev-parse -q --verify 'HEAD^1') && head=$(git rev-parse -q --verify 'HEAD^2') || {
    echo "Not a pull request's merge commit" >&2
    return 1
  }
  # Its earlier heads, newest first
  for earlier in $(git rev-list --max-count=20 "$head" "^$base"); do
    [ "$earlier" != "$head" ] || continue
    # Only docs between them. Unusual names stay quoted, so they count as code
    files=$(git -c core.quotePath=false diff-tree -r --no-renames --name-only "$head" "$earlier") || return 1
    asks=$("$scripts/pr-changes.sh" <<<"$files") || return 1
    if [ -n "$files" ] && grep -q '=true$' <<<"$asks"; then continue; fi
    tree_then=$(earlier_tree "$head" "$earlier") || return 1
    passed_run "$earlier" "$tree_then"
    code=$?
    if [ "$code" -ne 1 ]; then return "$code"; fi
  done
  return 1
}

if [ "$pull_request" = true ]; then
  decide_pull_request
else
  decide_push
fi
if [ $? -eq 0 ]; then echo "run-tests=false"; else echo "run-tests=true"; fi
