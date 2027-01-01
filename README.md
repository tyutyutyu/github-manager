# github-manager

Validates the GitHub repositories of several owners (users and organizations, listed in
`owners`) against central rules and fixes them through pull requests.

- Rules live in [github-manager.toml](github-manager.toml); the shared Renovate preset in
  [renovate/default.json](renovate/default.json), which waits 3 days after a release
  before proposing or automerging it (`minimumReleaseAge`).
- `check` only reports. `fix` opens **one pull request per repository** from the
  `github-manager/compliance` branch, as a single verified commit, and applies
  repository settings directly.
- Idempotent: an up-to-date pull request is left alone, a stale one is rebuilt on the
  current default branch, and an obsolete one (repo fixed by hand) is closed. The rebuild
  briefly uses a `<branch>-staging` branch, so the open pull request keeps its number.
- A repository whose default branch equals the configured `branch` or its
  `<branch>-staging` branch is reported as `error` and left untouched, because both
  branches are force-updated and deleted.
- A repository whose file rules cannot all be satisfied together (e.g. two `file_sync`
  rules with different templates for one path) is reported as `error`, naming the paths and
  the rule ids, and nothing is written to it. A rule conflicts when, on the content left
  after all rules ran, it would still change a file.
- Archived repositories and forks are skipped; anything else can be excluded globally or
  per rule with shell globs (`exclude = ["old-*"]`).
- Files and repository settings go through the GitHub REST/GraphQL API (standard library).

## Usage

```bash
task                                     # list business tasks
task repos:list                          # repositories in scope
task repos:check -- --diff               # report violations and show planned changes
task repos:check -- -r owner/my-repo     # one repository (bare name if unambiguous)
task repos:check -- -o tyutyutyu-org     # one owner only
task repos:fix                           # open or refresh pull requests
task repos:check -- -v                   # also list compliant repositories
uv run github-manager owners             # configured owners as a JSON array
uv run github-manager owners -r OWNER/my-repo   # only the owner of this repository
```

`task repos:check` and `task repos:fix` first run `git pull --ff-only origin main`, so they use
the current rules. On any branch other than `main`, or when the pull fails, they stop with an
error and analyse nothing. To try out a change on a branch, run the CLI directly, without the
pull: `uv run github-manager check`.

`owners` needs no token and calls no API; the `enforce` workflow builds its job matrix from
it. `-r` / `--repo` here takes exactly one `OWNER/NAME` with a configured owner in any case,
and the output spells the owner as `owners` does. A bare name, an empty part, a second `/`
or an owner that is not configured exits with `2`. It does not check that the repository
exists.

Output: one line per repository with a symbol and its result, then its findings aligned
in columns (`fix` or `manual`, rule id, message). Compliant repositories are hidden unless
`-v` / `--verbose` is given; the closing summary always counts every result:

```text
✖ tyutyutyu-org/ph_toolbox  needs fix
    fix     gitignore-baseline  .gitignore: managed block is outdated
    manual  repo-visibility     visibility is "public", expected "private" ...

42 repositories  ✔ 41 compliant  ✖ 1 needs fix
```

A ruleset is written directly to the repository, so `check --diff` previews its required
status checks: for every managed ruleset that `fix` would create or change it names the
ruleset, then lists the removed (`-`) and added (`+`) checks, all of them as added for a new
ruleset. When the required checks stay the same, it says so; no other ruleset field and no
repository setting is previewed. A check that the rule holds back is listed with the reason
(`kept: the workflow files cannot be listed` or
`not added: no workflow certainly runs it`). See the example under
[`repo_ruleset`](#repo_ruleset).

Colours (via [rich](https://github.com/Textualize/rich)) appear on a terminal and in
GitHub Actions (`GITHUB_ACTIONS=true`), not in a pipe; `NO_COLOR` turns them off and
`FORCE_COLOR` forces them. `--diff` lines are coloured too. Long lines are never wrapped.

Authentication: `GH_TOKEN` / `GITHUB_TOKEN`, otherwise the token of the logged-in `gh` CLI
(see [Tokens](#tokens)).

Retries: a `GET` request that fails with HTTP 500, 502, 503 or 504 or a network error is
tried up to three times, waiting 1 s and then 2 s. A rate-limit response (HTTP 429, or 403
with `Retry-After` or `X-RateLimit-Remaining: 0`) is retried for any method after the wait
GitHub asks for (`Retry-After`, the `X-RateLimit-Reset` time, or 60 s); if that wait is longer
than 120 s, the request fails at once. Writes (`POST`, `PATCH`, `PUT`, `DELETE`) are never
retried after a server or network error, and other 4xx responses are never retried. Every
wait is logged as a warning.

Exit codes: `0` compliant (or every finding has a pull request), `1` findings remain
(`check`), or findings need manual action (`fix`), `2` configuration, API or unexpected error.
With `--exit-zero` (`check` and `fix`), remaining findings exit with `0` too; errors still
exit with `2`. In GitHub Actions (`GITHUB_ACTIONS=true`), remaining findings also print one
`::warning title=github-manager::<n> repositories with unresolved findings` line, with or
without the switch.

## Rule types

| Type | Purpose | Enforced by |
| --- | --- | --- |
| [`required_lines`](#required_lines) | a managed block of lines in a file | pull request |
| [`renovate_preset`](#renovate_preset) | the Renovate config extends a preset | pull request |
| [`file_sync`](#file_sync) | a file equals a template | pull request |
| [`repo_settings`](#repo_settings) | repository settings have given values | applied directly |
| [`repo_ruleset`](#repo_ruleset) | a managed ruleset protects the default branch | applied directly |
| [`branch_strategy`](#branch_strategy) | the default branch and forbidden branches | report only |
| [`repo_visibility`](#repo_visibility) | the repository visibility per owner | report only |
| [`required_files`](#required_files) | listed files exist | report only |
| [`default_branch_push_only`](#default_branch_push_only) | a workflow runs only on pushes to the default branch | report only |
| [`self_hosted_runners`](#self_hosted_runners) | private workflows run on allowed self-hosted runners | pull request |
| [`workspace_members`](#workspace_members) | the repositories listed in `workspace.yaml` exist | report only |
| [`agent_files`](#agent_files) | `AGENTS.md` stays small and has a `CLAUDE.md` pointing to it | pull request / report only |
| [`python_version`](#python_version) | `requires-python` follows `.python-version`, Dockerfiles bring no Python | pull request / report only |

Every rule also takes these keys:

| Key | Type | Required | Default | Meaning |
| --- | --- | --- | --- | --- |
| `id` | string | yes | | rule id shown in findings |
| `exclude` | list of strings | no | `[]` | shell globs of repositories the rule skips |
| `only` | list of strings | no | none | shell globs matched like `exclude`. Absent: no restriction. Set: the rule applies only to repositories matching at least one glob, and `exclude` still skips. `[]`: the rule applies to no repository |
| `profiles` | list of strings | no | `["common"]` | [profiles](#profiles) the rule applies to; not empty, no duplicates, every name defined |

### `required_lines`

**Checks:** `path` has a managed block (between `# >>> github-manager: <id>` and
`# <<< github-manager: <id>`, comment prefix set by `comment`) holding exactly `lines`, and
no line from `remove_lines`. `lines` is one multi-line literal string (`lines = '''` …
`'''`), written into the block line by line: blank lines at the start and end and trailing
spaces are dropped, blank lines inside are kept, and an indented line is a configuration
error.

**Options:**

| Key | Type | Required | Default | Meaning |
| --- | --- | --- | --- | --- |
| `path` | string | yes | | file holding the block |
| `lines` | multi-line string | yes | | content of the managed block |
| `remove_lines` | list of strings | no | `[]` | lines that must not appear |
| `comment` | string | no | `#` | comment prefix of the block markers, without surrounding whitespace |

**Fix:** replaces or appends the block, deletes the `remove_lines`; existing lines keep
their line endings (LF or CRLF), new lines get the file's dominant one.

**Reported as manual:** `path` has malformed managed block markers (a duplicated begin or
end marker, a marker without its pair, or an end marker before the begin marker); the file
is left unchanged.

### `renovate_preset`

**Checks:** the Renovate config extends `preset`.

**Options:**

| Key | Type | Required | Default | Meaning |
| --- | --- | --- | --- | --- |
| `preset` | string | yes | | preset that must be extended |
| `remove_extends` | list of strings | no | `[]` | entries dropped from `extends` |

**Fix:** rewrites only the `extends` array (drops `remove_extends`), keeping the file's
line endings (LF or CRLF), or creates `renovate.json`.

A `.json5` config is not rewritten: it passes when the `extends` array of its root object
has `preset` as a whole string item. Only the root `extends` counts, not a nested one (e.g.
in a `packageRules` item); comments, other values and longer preset names do not count
either.

**Reported as manual:** several Renovate configs in one repo, invalid JSON, a `.json5`
config that does not extend `preset`.

### `file_sync`

**Checks:** `path` equals the template file `source`: a file of this repository, or with
`source_repo` a file on the default branch of another repository (any owner).

**Options:**

| Key | Type | Required | Default | Meaning |
| --- | --- | --- | --- | --- |
| `path` | string | yes | | file in the repository |
| `source` | string | yes | | template file, relative to the configuration file; with `source_repo`, the path in that repository (not absolute, no `..` segment) |
| `source_repo` | string | no | | `OWNER/NAME` of the repository holding the template; read through the API (token per owner, see [Tokens](#tokens)), at most once per run and source |

**Fix:** overwrites the file.

**Reported as error:** after all rules that apply to the repository ran, one of them would
still change `path` (e.g. a second `file_sync` rule with another template, or a
`required_lines` rule whose block the template does not contain). A template with malformed
block markers is not a conflict: `required_lines` reports it as manual. The detail is
`conflicting rules for <path>: <rule ids>`; make the rules agree, or keep them apart with
`profiles`, `only` or `exclude`.

**Reported as manual:** a `source_repo` source that is not readable (missing file or
repository, or no access); nothing is written then.

### `repo_settings`

**Checks:** the repository settings in `settings` (booleans accepted by
`PATCH /repos/{owner}/{repo}`, e.g. `delete_branch_on_merge`) have the given values;
optional `security_and_analysis = { secret_scanning = "enabled",
secret_scanning_push_protection = "enabled" }` (only these two keys, `"enabled"` or
`"disabled"`) is checked on **public repositories only** (private and internal ones are
skipped: the features are paid there).

**Options:** at least one of the two keys is required and they must not both be empty.

| Key | Type | Required | Default | Meaning |
| --- | --- | --- | --- | --- |
| `settings` | table of booleans | see above | `{}` | `allow_auto_merge`, `allow_forking`, `allow_merge_commit`, `allow_rebase_merge`, `allow_squash_merge`, `allow_update_branch`, `delete_branch_on_merge`, `has_discussions`, `has_issues`, `has_projects`, `has_wiki`, `use_squash_pr_title_as_default`, `web_commit_signoff_required` |
| `security_and_analysis` | table of strings | see above | `{}` | `secret_scanning`, `secret_scanning_push_protection`: `"enabled"` or `"disabled"` |

**Fix:** sets them directly on the repository, not by pull request (the security part in
one request).

**Reported as manual:** settings the token cannot read.

### `repo_ruleset`

**Checks:** the default branch has a ruleset named `github-manager: <id>` that forbids
deletion and force pushes and requires a pull request (0 approvals, conversations
resolved, squash merge only), with no bypass actors, plus the configured required status
checks.

**Options:**

| Key | Type | Required | Default | Meaning |
| --- | --- | --- | --- | --- |
| `required_status_checks` | table of glob → list of strings | no | `{}` | `{ "<glob>" = ["<check>", ...] }`: globs match the repo name or `OWNER/NAME`; a repository gets the sorted union of all matching globs' checks, none if nothing matches |
| `required_workflow_check` | string | no | none | e.g. `verify`: added to the required checks, sorted and without duplicates, only when the default branch has a workflow that certainly runs that check on pull requests (see below); otherwise reported as *manual* and left out |
| `reusable_workflow_checks` | table of string → string | no | `{}` | `{ "<owner>/<repo>/.github/workflows/<file>" = "<job>" }`: a reusable workflow (no `@ref`, not `./`) and the job of it that is the check; needs `required_workflow_check`; see *Trusted reusable workflow callers* below |
| `strict_required_status_checks` | boolean | no | `false` | branches must be up to date before merging |

**Fix:** creates or replaces that ruleset directly on the repository, not by pull
request; other (manual, organization) rulesets are never touched.

`repo_ruleset` has no bypass actors: once it is applied, nobody (including the owner)
can push to a default branch directly, only a pull request can change it. Check names in
`required_status_checks` must be checks that report on the default branch, otherwise
no pull request can be merged.

`required_workflow_check` is decided statically from the workflow files directly under
`.github/workflows/` (`.yml`/`.yaml`) of the default branch commit, never from live check
runs or from files another rule writes in the pending pull request. The check is added
only when at least one file has:

- a `pull_request` trigger (`on` as a string, list or mapping) without a `paths` or
  `paths-ignore` filter (the check would stay pending on other pull requests) and whose
  `branches`/`branches-ignore` filter still runs on the default branch, and whose `types`
  filter, if any, includes `opened`, `synchronize` and `reopened` (the defaults);
- a job whose check name is exactly the configured name (case matters): its `name:`, or its
  id when it has no `name:`; the name is not the workflow name or the file name and has no
  `${{` expression;
- that job is neither a matrix job (`verify (<value>)`) nor a reusable workflow call
  (`verify / <job>`).

Otherwise the finding `required check verify is not added: ...` names the closest cause
(no such job, matrix, reusable call, no `pull_request` trigger, types filter, path
filter, branch filter, unlistable file tree, invalid YAML) and the rest of the ruleset is
still applied.

When the file tree cannot be listed (not found, or truncated by GitHub because of its size),
nothing is known about the workflows, so a workflow check that the managed ruleset already
requires (the plain check or a trusted caller's) stays required. The finding is then
`required check verify is kept: ...`, auto-merge is not enabled in that run, and the next run
decides again. If the tree of a repository can never be listed, remove a check that is no
longer needed from the ruleset by hand.

The `branches` and `branches-ignore` filters are evaluated with GitHub's
[filter pattern syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#filter-pattern-cheat-sheet),
against the whole branch name and case-sensitively:

- `*` matches zero or more characters except `/`, `**` zero or more of any character;
- `?` matches zero or one, `+` one or more of the preceding character or bracket;
- `[...]` matches one letter or digit from a list or from `a-z`, `A-Z`, `0-9` ranges;
- `\` takes the next character literally, and a leading `!` negates: patterns are applied in
  order, so a later match wins.

A pattern outside this syntax (e.g. an unclosed or empty bracket, another character in a
bracket, a trailing `\`, or `?`/`+` at the start or after `*`) is uncertain: the file does not
count, and the finding names the filter key and the pattern.

A job skipped by `if:` is not detected; GitHub counts a skipped job as passing.

**Trusted reusable workflow callers.** A job named `required_workflow_check` that calls a
workflow listed in `reusable_workflow_checks` (`uses: <key>@<non-empty ref>`, no matrix, in a
file with the `pull_request` trigger conditions above) reports the check
`<required_workflow_check> / <job>` (e.g. `verify / verify`). Unlike the plain check, a caller
is also looked for in the *pending* content: the default branch files together with the files
earlier rules wrote in this run (e.g. a `file_sync` that replaces a repository's own `verify`
workflow with the caller). Where at least one trusted caller exists, the required workflow
checks are the callers' checks (sorted, without duplicates) and the plain
`required_workflow_check` is not required, even if another file has a plain job of that name.
Where there is none, the decision above applies unchanged (only the default branch commit
counts). `repo_ruleset` rules are applied after all other rules, wherever they stand in the
config; the report keeps the config order.

Switching over has a cost: between the ruleset update and the merge of the compliance pull
request, the other open pull requests of the repository cannot be merged, because the new
check does not appear on them yet (the compliance pull request itself only reports the new
check). `check --diff` shows the switch before `fix` makes it:

```text
✖ owner/my-repo  needs fix  [common]
    fix     default-branch  ruleset github-manager: default-branch is outdated
      required checks of ruleset github-manager: default-branch
      - verify
      + verify / verify
```

**Reported as manual:** several rulesets with the same managed name; rulesets on a
private repository of the GitHub Free plan (it has no rulesets); a
`required_workflow_check` that cannot be added, or is kept because the workflow files cannot
be listed (see above).

### `branch_strategy`

**Checks:** the default branch is `default_branch` and none of `forbidden_branches`
exists.

**Options:**

| Key | Type | Required | Default | Meaning |
| --- | --- | --- | --- | --- |
| `default_branch` | string | no | `main` | expected default branch |
| `forbidden_branches` | list of strings | no | `["develop"]` | branches that must not exist |

**Fix:** none.

**Reported as manual:** every finding.

### `repo_visibility`

**Checks:** the repository has the visibility given for its owner (case-insensitive;
owners missing from the table are not checked, and every key must be listed in `owners`).

**Options:**

| Key | Type | Required | Default | Meaning |
| --- | --- | --- | --- | --- |
| `visibility` | table of owner → string | yes | | `{ "<owner>" = "public" \| "private" }`, not empty |

**Fix:** none.

**Reported as manual:** a repository whose visibility differs from `repo_visibility`
(changing the visibility or transferring the repository is a human decision).

### `required_files`

**Checks:** every file in `paths` exists; only the existence is checked, not the content.
The content is never read, so binary and large files are fine. A symbolic link counts as a
file; a directory or a submodule does not. A file that an earlier rule of the run writes
counts as present. When GitHub cannot list the file tree, each path is looked up on its own;
if that lookup fails, the repository is reported as `error`, not the file as missing.

**Options:**

| Key | Type | Required | Default | Meaning |
| --- | --- | --- | --- | --- |
| `paths` | list of strings | yes | | non-empty list of repository-relative paths, e.g. `[".github/workflows/sonarqube.yml"]`; no leading or trailing `/`, no `..` segment, no duplicates |

**Fix:** none; nothing is written.

**Reported as manual:** a file listed in `required_files` that does not exist (one
finding per missing file).

### `agent_files`

**Checks:** the root `AGENTS.md` is at most `max_bytes` bytes (UTF-8), and a root
`CLAUDE.md` next to it contains exactly `@AGENTS.md` (surrounding whitespace is ignored).
A repository without `AGENTS.md` complies; nested files are not checked.

**Options:**

| Key | Type | Required | Default | Meaning |
| --- | --- | --- | --- | --- |
| `max_bytes` | integer | yes | | largest allowed size of `AGENTS.md` in bytes, at least `1`, e.g. `16384` |

**Fix:** creates a missing `CLAUDE.md` with the line `@AGENTS.md`; an existing file is
never overwritten.

**Reported as manual:** an `AGENTS.md` over `max_bytes` (the finding names its size and the
limit) and a `CLAUDE.md` with any other content.

### `default_branch_push_only`

**Checks:** the workflow file `path` runs only on pushes to the default branch: its `on`
is a mapping whose only trigger is `push`, with a `branches` filter that is exactly the
default branch (no glob, no `!` negation, no other branch) and no `branches-ignore`,
`tags` or `tags-ignore`; `paths` and `paths-ignore` are allowed; a missing file is not
reported.

**Options:**

| Key | Type | Required | Default | Meaning |
| --- | --- | --- | --- | --- |
| `path` | string | yes | | a direct `.yml`/`.yaml` child of `.github/workflows/`, e.g. `.github/workflows/sonarqube.yml` |

**Fix:** none; nothing is written.

**Reported as manual:** a `default_branch_push_only` workflow that can run on anything
but a push to the default branch (one finding naming the first problem).

### `workspace_members`

**Checks:** every repository in the `repositories` list of the workspace manifest `path`
exists and is readable. Each item needs a `name` and an `origin`, either
`git@github.com:OWNER/NAME(.git)` or `https://github.com/OWNER/NAME(.git)`. The member may
be private and may belong to another owner: it is looked up with the read token of its
owner (see [Tokens](#tokens)), at most once per run and repository. The schema and the
internal consistency of the manifest are not checked here (the workspace verify workflow does).

**Options:**

| Key | Type | Required | Default | Meaning |
| --- | --- | --- | --- | --- |
| `path` | string | no | `workspace.yaml` | the manifest; no leading or trailing `/`, no `..` segment |

**Fix:** none; nothing is written.

**Reported as manual:** a missing manifest, invalid YAML, no `repositories` list, an item
without `name` or `origin`, an unsupported `origin` (other host or format), and a member
that does not exist or is not readable. The message names the manifest `path` and the
member. A member whose owner has no App installation is always reported as not readable.

### `self_hosted_runners`

**Checks:** in private and internal repositories (public ones are not checked), the
`runs-on` of every job in `.github/workflows/*.yml|*.yaml` equals one of the label sets
in `allowed_runs_on` (exact match as a set, case-insensitive); local `uses: ./...` calls
are skipped. Every job of a workflow whose path is a key of `workflow_runs_on` (exact
match, case matters) must instead run on exactly that label set, e.g. the jobs of
`.github/workflows/deploy.yml` on `[self-hosted, zhukov]` while every other workflow stays
on `[self-hosted]`. A job without `runs-on` that calls a reusable workflow listed in
`trusted_workflows` (the `uses` value without its `@ref`, case matters, any non-empty ref)
is accepted in every workflow file, including those in `workflow_runs_on`. The rule does
not read the called workflow, so it does not check which runner that workflow uses.

**Options:**

| Key | Type | Required | Default | Meaning |
| --- | --- | --- | --- | --- |
| `allowed_runs_on` | list of lists of strings | yes | | allowed label sets, e.g. `[["self-hosted"]]`; not empty, no duplicate sets, every set must contain `self-hosted` |
| `runs_on` | list of strings | yes | | replacement value, e.g. `["self-hosted"]`; it must equal one of the `allowed_runs_on` sets |
| `workflow_runs_on` | table of workflow path to list of strings | no | `{}` | per-workflow label set that replaces `allowed_runs_on` and `runs_on` for every job of that workflow, e.g. `{ ".github/workflows/deploy.yml" = ["self-hosted", "zhukov"] }`; every key is a `.yml`/`.yaml` file directly in `.github/workflows/`, no empty label, every set must contain `self-hosted` |
| `trusted_workflows` | list of strings | no | `[]` | reusable workflows (`OWNER/REPO/.github/workflows/FILE.yml`, no `@ref`) whose calls without `runs-on` are accepted, e.g. `["tyutyutyu/workflows/.github/workflows/verify.yml"]`; no empty item, no `@`, no `./` prefix, no duplicates |

**Fix:** rewrites the `runs-on` of a job to `runs_on` (or to its `workflow_runs_on` set) in the
pull request when it is a single `ubuntu-*` label or a label set that contains `self-hosted` but is not allowed
(e.g. `[self-hosted, Linux, X64, zhukov]`) and the value sits on the same line as the
`runs-on` key (a scalar or a one-line list); only that value changes, the rest of the
file stays byte for byte the same, and the file is re-parsed to check the result before
it is written.

**Reported as manual:** a job of a private or internal repository whose `runs-on`
`self_hosted_runners` cannot rewrite: `windows-*`, `macos-*` and other unknown labels,
expressions, matrices, mappings, external reusable workflows that are not in
`trusted_workflows`, unparsable files, and
values it cannot replace safely (a multi-line list, an alias, an anchor or a tag).

### `python_version`

**Checks:** `.python-version` is the only place with the full Python version. Every
`pyproject.toml` with a `[project]` table, at any depth, has
`requires-python = ">=X.Y,<X.(Y+1)"` (whitespace is ignored), where `X.Y` comes from the
`.python-version` in the same directory, otherwise in the nearest parent directory. A
Dockerfile has no Python version of its own: no `FROM python...` (also with the `docker.io/`
or `library/` prefix or `--platform=...`) and no `FROM ghcr.io/astral-sh/uv:...python...`.
Dockerfiles are the files whose name starts with `Dockerfile` or `Containerfile`, or ends
with `.Dockerfile` or `.Containerfile`. An image name built from an `ARG` is not resolved. A
repository without any `pyproject.toml` and `.python-version` complies.

**Options:**

| Key | Type | Required | Default | Meaning |
| --- | --- | --- | --- | --- |
| `exclude_paths` | list of strings | no | `[]` | shell globs of repository paths (case matters, `*` matches `/` too); matching `pyproject.toml` files and Dockerfiles are skipped, e.g. test fixtures or an image that stays on an older Python on purpose |

**Fix:** rewrites the quoted `requires-python` value: to `">=X.Y,<X.(Y+1)"` in
`pyproject.toml`, and to `"==X.Y.*"` in the `uv.lock` of the same directory (the form uv
writes for that range, so `uv sync --locked` keeps working); nothing else changes. `uv` is
not run.

**Reported as manual:** a `pyproject.toml` without a `.python-version` for it, a
`.python-version` that is not a single `X.Y` or `X.Y.Z`, a `[project]` table without
`requires-python`, invalid TOML or an edit that cannot be verified in either file (neither
is written then), a file that cannot be read (not a regular file, not UTF-8 or too large for
the contents API; nothing of its project is written), a file tree GitHub cannot list, and
each Dockerfile with a Python image (never written). A repository that supports several Python minor versions on purpose needs
an `exclude` entry.

A Dockerfile that follows the rule installs the interpreter from `.python-version`
(`UV_PYTHON_DOWNLOADS=never` must not be set in the builder stage):

```dockerfile
FROM ghcr.io/astral-sh/uv:0.13.16 AS uv
FROM debian:trixie-slim AS builder
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python UV_PYTHON_PREFERENCE=only-managed UV_LINK_MODE=copy
WORKDIR /app
COPY .python-version ./
RUN uv python install
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM debian:trixie-slim
COPY --from=builder /opt/python /opt/python
COPY --from=builder /app/.venv /app/.venv
```

## Profiles

Repositories fall into **profiles**: exclusive, name based groups. The top-level `profiles`
table maps a profile name to a non-empty list of shell globs, matched against the repository
name and against `OWNER/NAME`, like `exclude`:

```toml
profiles = { workspace = ["*-workspace"], backlog = ["*-backlog"] }
```

- A repository belongs to exactly one profile: the defined profile whose pattern matches it.
  When none matches, it belongs to the implicit `common` profile. `common` is reserved and
  cannot be defined in `profiles`.
- A repository matching more than one profile is reported as `error` (the detail names the
  conflicting profiles); the run continues with the other repositories.
- A rule applies only to the repositories of the profiles in its `profiles` key (default
  `["common"]`). This also holds for the auto-merge decision: only `repo_ruleset` rules of
  the repository's profile count.
- A rule listing an undefined profile is a configuration error.
- The console report and the step summary show the profile of every repository.

### Backlog profile verify workflow

Every `backlog` profile repository gets the shared `verify` workflow
`.github/workflows/backlog-verify.yml`, kept identical to
`templates/backlog/backlog-verify.yml` by the `backlog-verify-workflow` `file_sync` rule.
It needs no token or secret and runs on `self-hosted` (so `self_hosted_runners` leaves it
alone). Its `verify` job runs on pushes to `main` and on every pull request, and fails when:

- `backlog doctor` reports a duplicate task ID or a dependency cycle, or `backlog task list
  --plain` fails (non-zero exit code); the job also fails when Backlog.md skips a task file it
  cannot parse (it reports that only on stderr, so both commands run with `DEBUG=1` and the
  output is checked for `Failed to parse`);
- `yamllint` (duplicate keys and syntax errors) or `markdownlint-cli2` (broken links,
  undefined references, malformed tables) finds an error. Only syntax-level rules run, so
  the files generated by Backlog.md pass.

With this workflow the default-branch ruleset requires the `verify` check, so the
compliance pull requests are auto-merged.

**Template updates:** the managed repositories do not update the synced file: the shared
Renovate preset (`renovate/default.json`) disables updates for it with a `packageRules`
entry (`matchFileNames`; add further synced template files to the same entry). The template
itself is updated in this repository: its `renovate.json` also handles `templates/**/*.yml`
(action digests through the `github-actions` manager, tool versions through a regex
manager), and the next `fix` run delivers the new file to the managed repositories.

### Workspace profile verify workflow and schema

A `workspace` profile repository (`*-workspace`) holds only root files and a `workspace.yaml`
manifest (`kind: easy-github-workspace`, `backlog`, `repositories[].name` and `origin`). Two
`file_sync` rules, both limited to this profile, deliver the checks:

- `workspace-verify-workflow`: `.github/workflows/workspace-verify.yml`, kept identical to
  `templates/workspace/workspace-verify.yml`. It needs no token or secret, runs on
  `self-hosted` and downloads nothing from this or the easy-github repository at run time.
  Its `verify` job runs on pushes to `main` and on every pull request, and fails when:
  - `workspace.yaml` does not match `.github/schemas/workspace.schema.json`
    (`check-jsonschema`);
  - `backlog` is neither `.` (the workspace repository itself) nor one of the
    `repositories[].name` values, or a name is listed twice;
  - `.gitignore` does not exclude the `<name>/` folder of a member repository (decided by
    `git check-ignore`, not by text matching);
  - `yamllint` (duplicate keys, syntax errors) or `markdownlint-cli2` (broken links, undefined
    references, malformed tables) finds an error in the root files.
- `workspace-schema`: `.github/schemas/workspace.schema.json`, copied from
  `schemas/workspace.schema.json` on the default branch of `tyutyutyu-org/easy-github`
  (`source_repo`).

**Schema origin and updates:** the easy-github repository owns the schema; nothing is written
there. A change of the schema reaches the workspace repositories as a compliance pull request
with the next `fix` run. Reading it needs a token that sees easy-github (see
[Tokens](#tokens)); if it is not readable the rule is reported as `[manual]` and nothing is
written. The workflow file is excluded from Renovate in the managed repositories, like the
backlog one (`renovate/default.json`).

### Common profile verify workflow

The `verify-workflow` `file_sync` rule delivers `.github/workflows/verify.yml`, kept identical
to `templates/verify.yml`, to `common` profile repositories. The file is a caller: its single
`verify` job runs on every pull request and calls the shared `verify` workflow of the
`tyutyutyu/workflows` repository by its moving major tag
(`tyutyutyu/workflows/.github/workflows/verify.yml@v1`). The shared workflow runs the
repository's `task dev:verify`, so everything specific to a repository belongs in that task,
not in the caller.

- **Rollout:** the rule applies only to the repositories in its `only` list. Repositories are
  added to `only` gradually; at the end of the rollout the `only` line is deleted and the rule
  applies to every `common` repository except the excluded ones.
- **Exceptions:** the `exclude` list is the single list of the exception repositories
  (`tyutyutyu/dodu`, `tyutyutyu/maven-mcp`, `tyutyutyu-org/video-converter-cluster`), which keep
  their own matrix workflow, plus `tyutyutyu/workflows`, whose `verify.yml` is the shared
  workflow itself.
- **Required check:** the `default-branch-ruleset` rule lists the shared workflow in
  `reusable_workflow_checks`, so a repository with the caller requires `verify / verify` (see
  [`repo_ruleset`](#repo_ruleset)), also while the caller is still only in the pending
  compliance pull request.
- **Runner:** the caller has no `runs-on` (the shared workflow picks the runner), so
  `private-self-hosted-runners` lists the shared workflow in `trusted_workflows` and accepts
  the job (see [`self_hosted_runners`](#self_hosted_runners)).
- **Renovate:** the managed repositories do not update the reference: the shared Renovate
  preset (`renovate/default.json`) disables the `tyutyutyu/workflows` package with a
  `packageRules` entry. It matches by package name, not by file name, because the exception
  repositories use the same file path for their own workflow.

The workflow must be listed in the `verify-workflow` rule, `reusable_workflow_checks` and
`trusted_workflows` alike; the comments in `github-manager.toml` cross-reference them.

## Auto-merge

With `auto_merge = true` (top-level key, default `false`), `fix` turns on **squash
auto-merge** on the compliance pull request, only when all of these hold:

- the pull request was created, updated or found up to date in this run;
- a `repo_ruleset` rule applies to the repository and requires the `verify` check
  (`required_workflow_check = "verify"` and the workflow condition above is met, so the
  ruleset the run applied really contains it; a trusted reusable workflow caller, whose check
  is `verify / <job>`, also counts, even when it is only in the pull request); another required check, such as one set by a
  glob in `required_status_checks`, is not enough;
- that rule has no *manual* finding in the run (e.g. two managed rulesets with one name).

It runs after the repository settings and the ruleset are applied (a new repository has
`allow_auto_merge` off until then). The pull request branch is rebuilt on a change, so
auto-merge is turned on again whenever the pull request was updated; an untouched pull
request that already has it gets no new call. If enabling auto-merge fails and the pull request's
merge state (`mergeStateStatus`) is `CLEAN`, e.g. the `verify` check has already passed, the
pull request is squash-merged right away. Any other
error of enabling auto-merge or merging does not fail the repository: it is shown under the
repository's line (`auto-merge  failed: ...`) and in the *Auto-merge* column of the job summary,
and the rest of the fixes are kept. A repository that does not qualify, and has no request to
cancel, shows `auto-merge  not enabled: verify is not required`.

**Cancellation.** A request made earlier must not outlive the `verify` requirement, so `fix` can
turn auto-merge off on the open compliance pull request, before it writes the settings and the
ruleset of the repository. A request stays when a managed ruleset, as it will be after the run,
requires the check `verify`, or `verify / <job>` of a trusted caller (a `<job>` listed in
`reusable_workflow_checks`; any other `verify / ...` name does not count). When managed rulesets
require the check now, one of those must still require it after the run, so moving the requirement
to another ruleset cancels the request. Otherwise:

- with `auto_merge = true` it is cancelled, also when the requirement was lost in an earlier run
  or the repository has no ruleset (no `repo_ruleset` rule, or rulesets are not available). This
  also cancels a request that a person made;
- with `auto_merge = false` it is cancelled only when the ruleset change of this run removes a
  `verify` check that the ruleset requires now. A request on a pull request whose check was not
  required before the run is **not** cancelled, whoever made it.

A check that is kept because the files cannot be listed counts as required. When several managed
rulesets share one name, the run writes none of them and leaves the request alone (unless it
removes `verify` from another managed ruleset and no ruleset requires it both now and after the
run). A cancellation is shown as `auto-merge  cancelled: the ruleset does not require verify`.
If it fails, or GitHub still returns an auto-merge request, neither the settings nor the rulesets
of the repository are written and the repository is reported as `error` with its findings and the
cause (the pull request branch may already be updated); the next run tries again. `check` never
enables or cancels auto-merge.

## Scheduled run

[.github/workflows/enforce.yml](.github/workflows/enforce.yml) runs `fix` daily and can
be started by hand (`check` or `fix`, optionally one repository). It runs one job per
owner, and each job issues that owner's token (see [Tokens](#tokens)).

A first job, without secrets or tokens, runs `github-manager owners` with the repository
input (see [Usage](#usage)). Without an input, as in the scheduled run, every configured owner
gets a job; with `OWNER/NAME`, only that owner does. An invalid input fails the run before any
`enforce` job starts; a repository that does not exist fails in the `enforce` job.

The scheduled run passes `--exit-zero`, so a red run means an error (exit code `2`: a
configuration, API, installation or unexpected error), not remaining findings. Findings
show up in the job summary table and as a warning annotation on the run page.

The job runs with `uv run --locked --no-dev`, so the `dev` dependency group is not
installed next to the fleet tokens. For the same reason, this repository's
[renovate.json](renovate.json) turns off auto-merge for updates of the runtime
dependencies (`[project].dependencies`), the build backend (`[build-system].requires`) and
the GitHub Actions: those need a manual merge. `dev` group updates still auto-merge.

## Tokens

Repository listing depends on the token kind, recognised by its prefix: a token starting
with `ghs_` is a GitHub App installation token, and the repositories come from
`GET /installation/repositories` (paginated, filtered to the owner, no `GET /user` call).
Every other token (personal access token, `gh` CLI) lists through `GET /user/repos` or
`GET /orgs/{owner}/repos`. An installation token can be supplied as `GH_TOKEN`.

The `enforce` workflow uses one public GitHub App with one installation per owner
(`tyutyutyu` user, `tyutyutyu-org` organization). Every job issues a short-lived
installation token (valid for one hour, revoked at the end of the job) with
`actions/create-github-app-token` and passes it as `GH_TOKEN`. No token has to be renewed.

Reading other repositories (`file_sync` with `source_repo`): a repository of another owner
is read with that owner's optional read-only token, otherwise with the main token. The
token comes from the variable `GH_READ_TOKEN_<OWNER>`: the owner name in upper case, `-`
written as `_` (`tyutyutyu-org` → `GH_READ_TOKEN_TYUTYUTYU_ORG`); empty values are ignored.
In `enforce`, every job also issues an installation token with only `contents: read` for the
other owners (`actions/create-github-app-token` with `owner` and `permission-contents:
read`) and passes it in these variables; no new secret or variable is needed. Tokens are
never printed.

App repository permissions:

| Permission | Access | Needed for |
| --- | --- | --- |
| Contents | Read and write | reading files, creating the compliance branch and commit |
| Pull requests | Read and write | opening, updating and closing the pull request |
| Administration | Read and write | `repo_settings` (e.g. `delete_branch_on_merge`) and `repo_ruleset` (reading and writing repository rulesets) |
| Metadata | Read-only | always required (selected automatically) |
| Workflows | Read and write | `self_hosted_runners` (rewriting the files under `.github/workflows`) |

Installation: install the App on every owner with *All repositories* (new repositories
are covered automatically). The App is public, so it can be installed on both the user
and the organization; the private key never leaves the secret.

Configuration of this repository (the client ID is not a secret):

```bash
gh variable set GH_MANAGER_APP_CLIENT_ID --repo tyutyutyu/github-manager --body <client-id>
gh secret set GH_MANAGER_APP_PRIVATE_KEY --repo tyutyutyu/github-manager < private-key.pem
```

The compliance pull requests opened after the switch are authored by the App bot
(`<app>[bot]`); already open pull requests keep their author.

Rolling back: the personal access token secrets have been retired, so the workflow
no longer has a fallback. If the App cannot be used, issue a new fine-grained personal
access token per owner (Contents, Pull requests, Workflows and Administration write,
Metadata read, on all repositories of that owner), store it as a repository secret and
point the `GH_TOKEN` of the `enforce` job at it instead of the App token step.

Without Administration access, a setting GitHub does not return is reported as *manual*
("not readable"); one it does return cannot be changed, and `fix` reports the repository
as an error (HTTP 403).

Adding an owner: add it to `owners`, install the App on it, and in
[.github/workflows/enforce.yml](.github/workflows/enforce.yml) add its read token step and
pass that token to "Apply rules" as `GH_READ_TOKEN_<OWNER>`. The job matrix follows `owners`.

Running locally: `GH_TOKEN` can hold an installation token or a personal access token
(then use `-o` to limit the run to its owner), or the `gh` CLI login is used, which works when your account has admin
rights on the repositories.

## Development

```bash
task verify                              # run every quality gate (same as CI)
task dev:format                          # format and apply safe lint fixes
task version-bump -- patch|minor|major   # bump the version via uv
```

`task verify` starts with a smoke test (`task dev:smoke`) of the start command that `enforce.yml`
uses, `uv run --locked --no-dev github-manager --help`, before the development dependencies are
installed.

### Integration test

`tests/test_integration_github.py` runs the compliance pull request lifecycle (created, updated
after the default branch moves, up to date, closed) against the real GitHub API. It is skipped
unless `GITHUB_MANAGER_SANDBOX_REPO` is set, so `task verify` and CI never run it.

Prerequisites:

- a dedicated sandbox repository whose name contains `sandbox` (the test refuses any other name);
- its default branch accepts direct pushes, because the test commits to it;
- it is outside the scope of the real rules: either not under the configured `owners`, or listed in
  the global `exclude`;
- a token, as for normal runs, with write access to that repository.

The test uses its own synthetic configuration, never `github-manager.toml`, and closes its pull
request and deletes its branches afterwards, even on failure.

```bash
GITHUB_MANAGER_SANDBOX_REPO=<owner>/<name> task dev:test-integration
```

## Releases

Every released version has a `v<version>` git tag and a GitHub Release with generated release
notes. The notes are built by GitHub from the titles of the merged pull requests; dependency updates
by Renovate are listed in their own category (`.github/release.yml`).

To release:

1. In a pull request, run `task version-bump -- <scope>` and merge it.
2. The `release` workflow runs when `pyproject.toml` changes on `main`. If the version has no
   release yet, it creates the tag on that commit and the release. If it already exists, the
   workflow does nothing. It can also be started manually (`workflow_dispatch`), for example for
   the first release.

Versioning follows SemVer:

- `patch`: bug fixes;
- `minor`: a new rule type or command-line option;
- `major`: an incompatible change in the configuration or the command line.

The `enforce` workflow always runs from the tip of `main`, not from a tag.

## License

This project is licensed under the MIT License; see [LICENSE](LICENSE).
