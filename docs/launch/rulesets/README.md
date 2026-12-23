# Branch rulesets — drafts

`main.json` and `dev.json` define the two branch rulesets this repository
arms at the flip. They are drafts: branch rulesets are refused while the
repository is private on a free plan, so nothing here is active until the
runbook applies it.

## Arm them

```bash
gh api --method POST repos/leonardsellem/paraphe/rulesets --input docs/launch/rulesets/main.json
gh api --method POST repos/leonardsellem/paraphe/rulesets --input docs/launch/rulesets/dev.json
```

Read them back:

```bash
gh api repos/leonardsellem/paraphe/rulesets --jq '.[] | {id, name, enforcement}'
gh api repos/leonardsellem/paraphe/rulesets/<id> --jq '.rules[].type'
```

## Set the term-list secret first

The `private-terms` and `messages` jobs cannot run without the secret, and
they fail closed without it — so set it before the first run on the new
repository:

```bash
gh secret set PRIVATE_TERMS --repo leonardsellem/paraphe < "$HOME/.config/paraphe/private-terms.txt"
```

## Merge settings at the flip

The rulesets constrain the merge method per branch, and the repository settings
carry the rest: merge commits and squash merges are allowed, rebase is not, and
the head branch is not deleted automatically.

```bash
gh api --method PATCH repos/leonardsellem/paraphe \
  -f allow_merge_commit=true -f allow_squash_merge=true \
  -f allow_rebase_merge=false -f delete_branch_on_merge=false
```

Read them back:

```bash
gh api repos/leonardsellem/paraphe \
  --jq '{allow_merge_commit, allow_squash_merge, allow_rebase_merge, delete_branch_on_merge}'
```

Each ruleset's `pull_request.parameters.allowed_merge_methods` picks the one
method its branch accepts: `dev` allows `["squash"]`, so a feature pull request
is squash-merged (`gh pr merge <N> --squash --delete-branch`); `main` allows
`["merge"]`, so a promotion is a merge commit (`gh pr merge <N> --merge`,
never `--delete-branch`).

Head auto-deletion is off. It is not needed, and the old claim that the `dev`
ruleset kept `dev` alive through a promotion was wrong: #67 measured the head
deleted two seconds after the merge (`head_ref_deleted`
2026-11-13T14:22:10Z), because the live `dev` ruleset carried an owner bypass
actor with `bypass_mode: always` that overrode its `deletion` rule. Both
rulesets now carry `bypass_actors: []`, and `delete_branch_on_merge=false`
removes the automatic deletion regardless of who merges.

## What the rulesets require

| Rule | `main` | `dev` |
|---|---|---|
| Pull request before merging (no direct push) | yes | yes |
| Block force-push (`non_fast_forward`) | yes | yes |
| Block deletion | yes | yes |
| Bypass actors | none | none |
| Required approving reviews | 0 | 0 |
| Required checks | 8 | 7 |

Required checks, by their exact check names:

| Check name | Job in `.github/workflows/ci.yml` |
|---|---|
| `suite (python 3.11 on ubuntu-latest)` … `suite (python 3.13 on ubuntu-latest)` (three) | `suite` (matrix) |
| `the distribution installs and the command runs` | `distribution` |
| `the container builds and reports ready` | `container` |
| `the tracked tree carries no private term` | `private-terms` |
| `the pushed commit messages carry no private term` | `messages` |
| `main only accepts pull requests from dev` | `main-source` (`main` only) |

The check names are the job `name:` strings verbatim. A rename on either
side silently unhooks a required check: change both in the same commit.

## Choices, and why

- **No required approvals.** Self-approval is impossible on GitHub, so a
  required review would make the owner's own promotions unmergeable. The
  gate is the required checks plus the source check.
- **No bypass actors.** Nobody bypasses the ruleset, including the owner.
  "No direct push" is the `pull_request` rule: it refuses pushes to the
  branch and accepts changes only through a pull request.
- **Not strict on up-to-date branches.** Checks must be green on the pull
  request's head — which is the `dev` tip in a promotion. Strict mode would
  make every promotion leave `dev` behind `main` with no direct push to fix
  it; `strict_required_status_checks_policy` is one field away if that
  changes.
- **`main` only from `dev`.** GitHub cannot restrict a pull request's
  source branch, so the `main-source` check enforces it and the `main`
  ruleset requires that check.
- **Fork pull requests.** GitHub does not hand repository secrets to fork
  pull requests, so `private-terms` and `messages` fail closed there and a
  fork contribution needs a maintainer to re-run it from the repository:
  push the pull request's head into the repository so the push workflow can
  read the secret, delete the fork's own run (its failed checks keep gating
  the pull request even once the repository-side run is green, and approving
  the fork run cannot help), then merge and delete the helper branch. If
  `dev` has moved past the branch's base, sync the pull request branch onto
  `dev` first and use the synced head.

  ```bash
  git fetch origin refs/pull/<number>/head:refs/heads/pr-<number>-head
  git push origin pr-<number>-head
  # wait for the push run: all seven checks green
  gh api -X DELETE repos/leonardsellem/paraphe/actions/runs/<fork-run-id>
  # merge the pull request, then: git push origin --delete pr-<number>-head
  ```
