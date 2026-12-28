# .reqq — reqQuest Framework validator (starter kit)

A generic requirements validator for the `BR/FR/NFR/ADR/TC/POL` convention described in [`../docs/framework/conventions.md`](../docs/framework/conventions.md), with a single entry point `validator/reqq_validate.py`. It needs Python >= 3.10 and the libraries from `validator/requirements.txt` (PyYAML, jsonschema, referencing); without the libraries it exits with code `3`. The `requirements.txt` file pins the direct dependencies, and pip resolves the transitive ones.

**Installation:** download the asset `raac-toolkit-X.Y.Z.tar.gz` from the release [`toolkit-vX.Y.Z`](https://github.com/reqquest/reqQuestFramework/releases) and unpack it **in the repo's root directory**:

```bash
# The tarball content lies in the raac-toolkit-X.Y.Z/ directory — --strip-components=1 removes
# that wrapper, so the files land in the repo's root directory, not in a subdirectory.
tar xzf raac-toolkit-X.Y.Z.tar.gz --strip-components=1

# The validator configuration is local (not part of the package, `upgrade` does not touch it):
cp .reqq/validator/config.example.yaml .reqq/validator/config.yaml

# Install the validator libraries (Python >= 3.10; direct dependencies pinned
# in requirements.txt, pip resolves the transitive ones) in a virtual environment:
# the system Python refuses `pip install` (PEP 668). Add `.venv/` to .gitignore.
python3 -m venv .venv
source .venv/bin/activate   # the hook uses python3 from PATH: the environment must be active when committing
python3 -m pip install -r .reqq/validator/requirements.txt

# Record the adopted toolkit version:
python3 .reqq/validator/reqq_validate.py adopt --version X.Y.Z
```

The package boundary — a closed list of paths — is defined by [`../toolkit-manifest.json`](../toolkit-manifest.json).

## Structure

```
.reqq/
  schema/
    requirement.schema.json    # base front matter schema (common fields + references to types/*)
    types/
      BR.schema.json
      FR.schema.json            # requires `category`
      NFR.schema.json           # requires `category`
      ADR.schema.json           # requires `decisions`
      TC.schema.json             # requires `derives_from`
      POL.schema.json           # requires `category`
    roles.schema.json            # role catalog requirements/00-context/roles.yaml
    openapi/                     # official OpenAPI 3.0, 3.1 and 3.2 schemas (OAI) for the `openapi` check
  validator/
    reqq_validate.py            # the single entry point: checks, adopt/check/upgrade, one report and exit code (CI and hook)
    reqq_yaml.py                # YAML loading (PyYAML BaseLoader; OpenAPI fragments with types)
    reqq_common.py              # paths, configuration, front matter, ID patterns, TYPE_ENUM
    reqq_config.py              # configuration rules (language, ID prefix, enforce_layout, openapi)
    reqq_check_frontmatter.py   # single-file rules (validate_doc)
    reqq_check_schema.py        # front matter against schema/*.json (schema.contract warnings); role catalog
    reqq_check_graph.py         # requirements graph rules
    reqq_check_layout.py        # folder layout rule (enforce_layout)
    reqq_check_openapi.py       # OpenAPI fragments in `yaml openapi` blocks (`openapi` check)
    reqq_toolkit_*.py           # toolkit commands adopt, check and upgrade, and the GitLab update (core, github, gitlab, body, align, merge, adopt, check, upgrade)
    reqq_toolkit_gitlab.py      # GitLab update: `issue | branch | mr`, called by requirements-toolkit-update.yml
    reqq_check_links.py         # Markdown link integrity check (`links` check; also runs standalone)
    reqq_owners.py              # ownership governance (`owners`, `owners-host` checks); standalone: --check, generate (CODEOWNERS), --verify-handles
    reqq_http.py                # redirect guard of the V6 API clients (standard library only)
    reqq_owners_block.py        # markers and rule lines shared by the CODEOWNERS blocks
    reqq_owners_core.py         # host specs, findings, the role catalog check and block markers
    reqq_owners_github.py       # GitHub API client for rule V6
    reqq_owners_gitlab.py       # GitLab API client and checks for rule V6
    reqq_owners_gitlab_block.py # CODEOWNERS block in GitLab section syntax
    reqq_owners_gitlab_verify.py # rule V6 on GitLab: CI context and findings
    requirements.txt            # pinned validator libraries: PyYAML, jsonschema, referencing
    config.example.yaml         # configuration template — copy it to config.yaml
    config.yaml                 # local configuration (outside the toolkit boundary, not in the package)
  hooks/
    pre-commit                  # runs `reqq_validate.py --staged-only`
```

Front matter is checked against `schema/*.json` (`reqq_check_schema.py`). A schema violation that no other rule reports is a `schema.contract` warning; the hard rules (`validate_doc` in `reqq_check_frontmatter.py`) stay errors. Changing the requirements for a given type needs an update of the schema and the rules.

OpenAPI fragments in ` ```yaml openapi id=<ID>.<name> ` blocks are checked by the `openapi` check (`reqq_check_openapi.py`): YAML, root keys (`paths`, `components`), the identifier and the OpenAPI schema of the version from `openapi.version` in `config.yaml` (`3.0`, `3.1`, `3.2`; default `3.2`). The reporting level is set by `openapi.level`: `off`, `warning` (default) or `error`. Convention: [conventions.md, section 9](../docs/framework/conventions.md#9-openapi-fragments-in-requirements).

## Usage

```bash
# Install the hook (once per repository clone):
git config core.hooksPath .reqq/hooks

# Full validation:
python3 .reqq/validator/reqq_validate.py --all

# Validation of staged files only (the pre-commit hook does the same); a staged requirement
# file with unstaged changes stops it with code 3 (stage it or git stash --keep-index):
python3 .reqq/validator/reqq_validate.py --staged-only

# JSON output (for CI integration):
python3 .reqq/validator/reqq_validate.py --all --format json

# Only the given checks (the `--check` option, repeatable):
python3 .reqq/validator/reqq_validate.py --check links --check owners
```

With `--all` or `--staged-only` the checks `frontmatter`, `schema`, `graph`, `layout`, `openapi`, `links` and `owners` run by default, in this order; `owners-host` (rule V6, which queries the host) only with `--check owners-host`. For explicitly given files the file checks run: `frontmatter`, `schema`, `graph`, `layout` and `openapi`. An unknown name in `--check` is a configuration error.

Exit code: `0` = OK, `2` = validation errors, `3` = configuration error. With `--exit-on-warnings` a run that has warnings and no errors ends with `4`; the GitLab V6 job uses it (section "CI on GitLab").

Beyond checking each file, the validator checks the requirements graph: `traces_to`, `derives_from` (in TC) and `conflict[].with` must point to existing `id`s, unless they have another repository's prefix (`id_prefix`, below). The rule code goes into the `kind` field: `graph.dangling`, `graph.duplicate-id` and `graph.suspect-version` are errors, and `graph.status-draft`, `graph.status-deprecated` and `graph.suspect` are warnings. A link `ID@major.minor` points to the version of the source the document was last consistent with; when the source has a higher `version`, the document is due for review (`graph.suspect`). The graph is built from the whole `requirements/` also with `--staged-only`. Rules: [`../docs/framework/conventions.md`](../docs/framework/conventions.md), section 6. The graph follows only valid `id`s. The shape of the fields is checked by schema validation: `traces_to` and, in TC, `derives_from` must be a list of unique `id`s, each with an optional `@major.minor` suffix. The schema limits `derives_from` to FR/NFR, but the validator reports another `id` type only as a warning, so as not to block the CI of repositories that derive tests from ADRs.

## Link integrity — `reqq_check_links.py`

```bash
# Dead relative links to .md files (the validator's `links` check does the same, so the hook and CI do too):
python3 .reqq/validator/reqq_check_links.py
```

Every relative link `[...](<path>.md)` must point to an existing file. The anchor (`#...`) is cut off and not checked. Absolute links (`http(s)://`), `mailto:` and links in inline code and code blocks are skipped. The `.md` files in the folders from `link_check_paths` in `config.yaml` are scanned — by default only `requirements`.

Exit code: `0` = OK, `2` = dead links or files that cannot be read.

## CI on GitLab — `.gitlab/ci/`

A GitLab adopter sets `toolkit.host: gitlab` in `config.yaml` and includes three templates. The template `.gitlab/ci/requirements-validate.yml` runs the checks of the GitHub workflow `requirements-validate.yml` in two jobs of the [`.pre` stage](https://docs.gitlab.com/19.6/ci/yaml/#stage-pre), which every pipeline has, also one with its own `stages:`:

- `requirements-validate` — `reqq_validate.py --all`;
- `requirements-owners-host` — rule V6, `reqq_validate.py --check owners-host --exit-on-warnings`.

Both run in merge request pipelines and on pushes to protected branches, never on pushes to other branches. On a merge request both jobs check the result of the merge, because the source branch alone misses, for example, an ID that the target branch has taken since, or an `ownership.mode` it has raised. A [merged results pipeline](https://docs.gitlab.com/19.6/ci/pipelines/merged_results_pipelines/) checks out the merge already; in another merge request pipeline each job fetches the target branch through the remote the runner cloned from, so a runner `clone_url` applies, and merges the source into it, as GitLab does. A conflict or a failed fetch fails the job. A merge request from a fork whose pipeline runs in the target project fetches as any other. GitLab runs it there, with no one starting it, when the target project allows fork pipelines to run in it (the project setting `ci_allow_fork_pipelines_to_run_in_parent_project` of the API, on by default) and the user who creates the pipeline may create pipelines in the target project, e.g. a member with the Developer role. When the pipeline runs in the fork of a private project, the fetch succeeds only when the target project lists the fork on its [job token allowlist](https://docs.gitlab.com/19.6/ci/jobs/ci_job_token/) and the user who runs the pipeline can access the target project.

The root `.gitlab-ci.yml` of a project with no CI jobs of its own:

```yaml
workflow:
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
    - if: $CI_PIPELINE_SOURCE == "schedule"
    - if: $CI_COMMIT_REF_PROTECTED == "true"

pipeline-anchor:
  stage: test
  image: python:3
  before_script: []
  after_script: []
  variables:
    GIT_STRATEGY: none
  rules:
    - when: on_success
  script:
    - echo "GitLab runs no pipeline that holds only .pre and .post jobs"

include:
  - local: .gitlab/ci/requirements-validate.yml
  - local: .gitlab/ci/requirements-toolkit-check.yml
  - local: .gitlab/ci/requirements-toolkit-update.yml
```

1. **`workflow:`** — optional for the templates, recommended for the project. The templates' own job rules create [merge request pipelines](https://docs.gitlab.com/19.6/ci/pipelines/merge_request_pipelines/) and keep their jobs off pushes to unprotected branches, and with no `workflow:` GitLab admits every pipeline kind. Without one, though, a push to a branch with an open merge request also creates a branch pipeline, which runs a second time every job of the project that matches both pipelines. A `workflow:` in an included file counts as well.

   The `workflow:` above drops that branch pipeline for an unprotected branch, so a job limited to branch pipelines (e.g. `only: [branches]` or `if: $CI_COMMIT_BRANCH`) no longer runs before the merge: give it a rule for `merge_request_event` if it should. The three rules admit only merge request pipelines, schedules and pipelines of protected refs (the validation jobs run in those of protected branches; a protected tag runs only `pipeline-anchor` and the project's own jobs); a protected branch with an open merge request, e.g. `develop` into `main`, keeps its push pipeline beside the merge request pipeline, because the checks after a merge need it. A project with its own `workflow:` adds the three rules to it: merge requests, schedules (toolkit check and update) and protected branches (the checks after a merge). The three rules are a minimum: a project's `workflow:` may admit more pipeline kinds (e.g. every branch push, `$CI_COMMIT_BRANCH`), and the templates' own rules still keep their jobs off pushes to other branches. A `workflow:` with `rules` also drops the implicit `only: [branches, tags]` of every job without `rules`, `only` or `except`: such a job then runs in every pipeline `workflow:` admits, merge request pipelines included. Give a job that relied on that default, e.g. a deployment, `only: [branches, tags]` explicitly.
2. **A job outside `.pre` and `.post`** — GitLab [runs no pipeline](https://docs.gitlab.com/19.6/ci/yaml/#stage-pre) that holds only `.pre` and `.post` jobs, so without `pipeline-anchor` a merge request gets no pipeline and a push skips the checks. Its rule `- when: on_success` admits it, explicitly, to every pipeline that `workflow:` admits. It inherits the project's `default:`, `tags` included, so that a runner takes it, but not `before_script` and `after_script`, which may need the repository that `GIT_STRATEGY: none` does not fetch. A project needs no `pipeline-anchor` when one of its own jobs in another stage runs in every merge request pipeline, in every pipeline of a protected branch and in every scheduled pipeline. Because `.pre` runs first, a failure of either job stops the project's jobs in later stages, as a failed job of any earlier stage does; jobs with `needs:` do not wait. To run the checks beside the project's jobs instead, set `stage:` of both jobs to a stage of the project in the root `.gitlab-ci.yml`, as with `tags:` (item 5).
3. **The includes last** — included files are merged in order, and a later one wins where keys overlap. List the templates after every other include (their order between them does not matter), protect every other local included file with a hand-written CODEOWNERS section, and pin every external include to an immutable revision. The CI configuration is the root `.gitlab-ci.yml`, which the CODEOWNERS block protects.
4. **Project settings** — in the merge checks, turn **Pipelines must succeed** on and **Skipped pipelines are considered successful** off ([auto-merge](https://docs.gitlab.com/19.6/user/project/merge_requests/auto_merge/)); otherwise a failed or skipped pipeline does not stop the merge. Merged results pipelines are recommended: both jobs then check the same merge, while in another merge request pipeline each job merges the target branch as it is when the job starts. A merge request that passes on its own can still clash with another one merged meanwhile, which the pipeline of the protected branch then reports. To check before the merge, enable [merge trains](https://docs.gitlab.com/19.6/ci/pipelines/merge_trains/) with **Merge train enforcement** set to **Enforce for all users**: by default whoever may merge can bypass the train. Where forks are not trusted, turn off fork pipelines in the parent project (`ci_allow_fork_pipelines_to_run_in_parent_project: false` in the projects API): a fork's merge request then always runs its pipeline in the fork, without the project's variables, so at `ownership.mode: enforce` V6 there ends with code `3` (step 6 of "Ownership governance").
5. **Runner** — the jobs use the image `python:3` and carry no `tags`, and they inherit no `default:`, so not the project's `default: tags` either. Where the runners take only tagged jobs, add `tags:` to `requirements-validate`, `requirements-owners-host`, `requirements-toolkit-check`, `requirements-toolkit-update-notify` and `requirements-toolkit-update-pr` in the root `.gitlab-ci.yml`: a job of the same name there is [merged with the included one](https://docs.gitlab.com/19.6/ci/yaml/includes/), and the root file wins. `pipeline-anchor` takes the tags of the project's `default:` (item 2); without them, give it the same tags. Otherwise the jobs stay pending and every merge request waits. `image:` and `variables:` (a proxy, `PIP_INDEX_URL`) are overridden the same way, or the variables are set as project CI/CD variables. A runner with the shell executor ignores `image:` and runs the jobs with the host's Python, where `pip install` into the system Python is refused ([PEP 668](https://peps.python.org/pep-0668/)): add `before_script: [python3 -m venv .venv, . .venv/bin/activate]` beside `tags:`, with `python3-venv` installed on the host and `.venv` ignored by Git. With Python 3.10 on the host, a `pip.py` or a `pip/` package in the root of the project runs in place of `pip` in the toolkit update jobs; Python 3.11 or later prevents that. A project variable `GIT_DEPTH` overrides the jobs' own `GIT_DEPTH: "0"`; the validation jobs deepen a shallow clone before they merge.
6. **V6** — below `ownership.mode: enforce` V6 checks nothing and needs no token, but the `requirements-owners-host` job still builds the merge, so a conflict or a failed fetch fails it too. At `enforce` it needs the CI/CD variable `OWNERS_VERIFY_TOKEN`; see "Ownership governance" below, step 6. A V6 warning ends the job with exit code `4`, which the job is allowed to fail with: the merge request shows the job passed with warnings, and the pipeline still succeeds. Read the job log for the warning and its hint.

### Toolkit check — `requirements-toolkit-check.yml`

The job `requirements-toolkit-check` runs `reqq_validate.py check --ci` (see "Toolkit versioning" below) only in a [pipeline schedule](https://docs.gitlab.com/19.6/ci/pipelines/schedules/) whose description is `reqq toolkit check`, never in a merge request or push pipeline: a new toolkit release must not turn them red. To set it up, open **Build → Pipeline schedules → New schedule**, enter the description `reqq toolkit check` exactly (GitLab 17.8 or later: an older instance does not set `CI_PIPELINE_SCHEDULE_DESCRIPTION`, so the job never runs), and choose the default branch as the target and an interval such as `17 6 * * 1` (weekly). The schedule needs no variable, so the project setting **Minimum role to use pipeline variables** does not restrict it. In `config.yaml` set `toolkit.update_check` to `notify`, or keep `pr`: without the key it is `off`, and the job passes without checking anything. **Run** in the schedule list starts it at once. A scheduled run uses the permissions of the schedule owner, a **Run** those of the user who selects it; for a protected target branch that user also needs permission to merge into it ([scheduled pipelines](https://docs.gitlab.com/19.6/ci/pipelines/schedules/)).

- Local drift against `.reqq/toolkit.lock` fails the job (exit code `2`), and GitLab notifies about the failed pipeline. An available update is a `::warning::` line in the log of a passing job and never fails it, so on GitLab it is easy to miss: a visible notice of a new release comes from the toolkit update template. With `toolkit.update_check: off` the check does nothing, but the job still installs the validator's libraries first; to stop the job, deactivate the schedule.
- The job asks the public GitHub release API. An optional CI/CD variable `GITHUB_TOKEN` raises its rate limit: a GitHub token dedicated to this check, with read access to public repositories only, marked masked and protected. A protected variable reaches every job of a pipeline of a protected branch, where the schedule runs, and also of protected tags and of some merge request pipelines, but not of other branches. Without it a failed lookup is a warning, not a failure.
- The scheduled pipeline runs on its target branch, so it also runs every project job without `rules` and every job whose `rules` or `only` match a pipeline of that branch (e.g. `$CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH`). To keep a job out of it, e.g. a deployment, by the kind of job (the condition also matches the schedule of the toolkit update below, so one rule serves both):
  - **With `rules`:** a first rule `- if: $CI_PIPELINE_SOURCE == "schedule" && $CI_PIPELINE_SCHEDULE_DESCRIPTION =~ /^reqq toolkit (check|update)$/` with `when: never`, followed by its existing rules. GitLab applies the first rule that matches, so a negated rule added on its own would admit the job to every other pipeline.
  - **With neither `rules` nor `except:`**, with or without `only:`: `except: {variables: [$CI_PIPELINE_SOURCE == "schedule" && $CI_PIPELINE_SCHEDULE_DESCRIPTION =~ /^reqq toolkit (check|update)$/]}`, because a job cannot combine `rules` with `only` or `except`. A job with no `only:` keeps the explicit `only: [branches, tags]` of item 1 beside it.
  - **With `except:`:** convert it to `rules` first, so that its existing exclusions stay, then add the first rule above.
  - **With `needs:` naming an excluded job:** exclude it the same way, otherwise GitLab creates no pipeline. [`needs:optional`](https://docs.gitlab.com/19.6/ci/yaml/#needsoptional) suits only a job that can run without it.

  The job's other schedules, e.g. a nightly release, stay as they are. Keep `pipeline-anchor`, or another job in a stage other than `.pre` and `.post`, in it: GitLab runs no pipeline that holds only `.pre` and `.post` jobs (item 2).

### Toolkit update — `requirements-toolkit-update.yml`

The template `.gitlab/ci/requirements-toolkit-update.yml` is the counterpart of the GitHub workflow `requirements-toolkit-update.yml`. It has two jobs, and `toolkit.update_check` in `config.yaml` picks the one that acts; the other passes and does nothing:

- `notify` — `requirements-toolkit-update-notify` opens or updates an issue labelled `toolkit-update` when a newer toolkit release exists, and closes it once `.reqq/toolkit.lock` catches up;
- `pr` — `requirements-toolkit-update-pr` runs `upgrade`, pushes the branch `toolkit-update/X.Y.Z` and opens or updates a merge request from it into the schedule's target branch. The merge request is a `Draft:` when the result needs a human (merge conflicts, overwritten local changes) and carries the label `breaking` for a MAJOR release. It deletes its branch when merged. The job leaves the branch alone once anyone else has committed to it;
- `off`, or no `toolkit:` key — nothing.

The issue and the merge request carry the release's changelog. GitLab runs a line that starts with `/` in a description as a [quick action](https://docs.gitlab.com/19.6/user/project/quick_actions/), also in what only looks like a code block, so the jobs indent every such line by one space: GitLab never runs an indented line, and it renders the same outside a code block.

Both jobs run only in a [pipeline schedule](https://docs.gitlab.com/19.6/ci/pipelines/schedules/) whose description is `reqq toolkit update`, never in a merge request or push pipeline, and act only with `toolkit.host: gitlab`. A job whose target branch moved after its pipeline started does nothing and ends with a warning (exit code 75, allowed to fail): a push starts no scheduled pipeline, so run the schedule again. To set it up:

1. **A second pipeline schedule.** Open **Build → Pipeline schedules → New schedule**, enter the description `reqq toolkit update` exactly (GitLab 17.8 or later, as for the toolkit check), and choose a protected branch (usually the default) as the target and an interval such as `37 6 * * 1` (weekly). The target branch must be protected, because a pipeline of an unprotected branch does not receive the Protected variable of step 2, and the schedule owner needs permission to merge into it. What starts the jobs is the description alone, so anyone who may create a schedule on that branch can start them; the protected target and the token's Protected flag and environment scope keep the token in pipelines of protected branches, which run the branch's own CI configuration. A tag as the target runs neither job. Create one such schedule per project: the update branch `toolkit-update/X.Y.Z` names the release, not the target branch, so schedules on two branches would share it.
2. **The token `TOOLKIT_UPDATE_TOKEN`.** The update writes issues and merge requests, which the [job token](https://docs.gitlab.com/19.6/ci/jobs/ci_job_token/) cannot, and `OWNERS_VERIFY_TOKEN` is read-only. Create a [project access token](https://docs.gitlab.com/19.6/user/project/settings/project_access_tokens/) with the Developer role and the scope `api`, which also grants git push ([token scopes](https://docs.gitlab.com/19.6/user/profile/personal_access_tokens/)). GitLab Self-Managed and GitLab Dedicated offer project access tokens with any license, GitLab.com only with Premium or Ultimate. Store it as the [CI/CD variable](https://docs.gitlab.com/19.6/ci/variables/) `TOOLKIT_UPDATE_TOKEN`, **Protected** and **Masked**, with the [environment scope](https://docs.gitlab.com/19.6/ci/environments/) `reqq-toolkit-update`. A Protected variable alone also reaches jobs of protected tags and of some merge request pipelines; the environment scope keeps it from every job that does not declare that environment. Both update jobs declare it without deploying anything, so the environment `reqq-toolkit-update` shows under **Operate → Environments**. A job acts when `toolkit.host` is `gitlab` and `toolkit.update_check` names its level; it then needs the token on every run, also when there is no update, and without it fails and names the variable. Otherwise it passes without doing anything.

Both jobs send the token only over HTTPS: they refuse an `http://` API URL, and the `pr` job an `http://` push URL, so a runner whose `clone_url` uses `http://` needs an `https://` one. With a private CA, the API calls also trust the CA the runner provides in `CI_SERVER_TLS_CA_FILE`, which the job image does not have. The `pr` job commits as `reqq-toolkit-update <reqq-toolkit-update@localhost>`, which the [push rules](https://docs.gitlab.com/19.6/user/project/repository/push_rules/) **Reject unverified users**, **Check whether the commit author is a GitLab user** and a **Commit author's email** pattern that excludes it reject; with any of them on, use `notify`.

The exclusion rules under "Toolkit check" cover this schedule too: their condition matches both descriptions. The update jobs are in `.pre`, so the note on `pipeline-anchor` there applies as well.

## Toolkit versioning

Managing the toolkit version in an adopting repository:

```bash
# Initialisation — record the current toolkit state as v1.0.0
python3 .reqq/validator/reqq_validate.py adopt --version 1.0.0

# Check — is a newer version available, have the files drifted
python3 .reqq/validator/reqq_validate.py check

# The same as a CI step — respects `toolkit.update_check` from config.yaml
python3 .reqq/validator/reqq_validate.py check --ci
```

### `adopt`

Creates `.reqq/toolkit.lock` — a manifest of the version and checksums of the toolkit boundary files.
Two consecutive runs give an identical file except for the `installed_at` field.

`--local-override PATH ...` marks files that on upgrade are to go through a 3-way merge
instead of a hard replacement. Relative paths are resolved against the working directory, so
`--local-override README.md` from `requirements/` means the same as `--local-override
requirements/README.md` from the repo's root directory. A path outside the toolkit boundary is
rejected with a warning — a silently accepted override would be overwritten anyway on the first
upgrade.

### `check`

Compares the local state with `toolkit.lock` and with the latest `toolkit-v*` release in the
`stable` / `next` channel. Exit codes:

| Code | Meaning |
|---|---|
| `0` | no drift (an available newer version is reported as a warning, it is **not** an error) |
| `2` | local drift relative to `toolkit.lock` |
| `3` | missing or corrupted `toolkit.lock`, error fetching the release list |

`--ci` enables the CI step mode driven by the `toolkit:` key from `config.yaml`:

| `update_check` | Behaviour |
|---|---|
| no `toolkit:` key / `off` | no operation, exit `0` |
| `notify` | `::warning::` annotations, an available update **never** fails; the scheduled toolkit update workflow or template keeps a tracking issue |
| `pr` | as `notify` — an available update **never** fails; the scheduled toolkit update workflow or template opens or updates an upgrade pull request (GitHub) or merge request (GitLab) |

`manual`, `ci-notify` and `ci-pr` are deprecated aliases of `off`, `notify` and `pr`, accepted with a one-time warning.

A file declared in `local_overrides` that differs from `toolkit.lock` is a declared change,
not drift: `check` lists it as overridden and ends with code `0` for it. A missing declared
file is still drift. In a folder reached through a symlink, `check` reads only the files in
`toolkit.lock`: a new file there is not reported as added.

Local drift relative to `toolkit.lock` **always** ends with code `2` — identically with `--ci` and without `--ci`. An available newer version is an event outside the current commit (someone else published a release), so it never gates the pipeline — otherwise the same commit would be green today and red tomorrow only because the framework published something. For this reason the `check --ci` step itself does **not** sit in the validation workflow run on `push`/`pull_request` (`requirements-validate.yml`) — it has its own, separate workflow (`requirements-toolkit-check.yml`) triggered only by `schedule` and `workflow_dispatch`.

### `upgrade`

Downloads the `raac-toolkit-*.tar.gz` assets for the version currently recorded in `toolkit.lock` and
for the target version, verifies each against the `SHA256SUMS` block in the release body, and then
performs a per-file 3-way merge. The reference point is the first release —
[`toolkit-v1.0.0`](https://github.com/reqquest/reqQuestFramework/releases/tag/toolkit-v1.0.0).
Without `toolkit.lock` it exits with code `3` (run `adopt` first); a mismatching checksum also
aborts the upgrade instead of merging from an unverified package.

Per-file states the engine distinguishes on `vA → vB`:

| Condition | Action |
|---|---|
| unchanged locally | replaced with the version from `vB` |
| changed and listed in `local_overrides` | 3-way merge, conflicts as `<<<<<<< local` / `\|\|\|\|\|\|\| vA` / `>>>>>>> vB` markers |
| changed, outside `local_overrides` | replaced + warning |
| new in `vB` | added (or restored, if the adopter deleted it) |
| new in `vB`, but the adopter already has this file | local version kept + collision reported; the file goes into `local_overrides`, so the next upgrade merges it |
| removed in `vB`, unchanged locally | removed |
| removed in `vB`, changed locally | kept + reported for a manual decision |
| already equal to `vB` | nothing to do |

A path occupied by a directory, lying below a local file or leading through a symlink is never
written. A file there that already equals `vB` needs nothing. Your own one (declared in `local_overrides`, a starting file `vB` moves into the boundary, or on a path new in `vB`) is kept with the hash from `vB`, goes into `local_overrides` and is
reported as a collision when `vB` changed it. Any other release file there is reported as a blocked path, and
when `vB` changed it, `toolkit.lock` is then not written: clear the path, resolve the merge conflicts and re-run `upgrade`.

`--dry-run` performs the merge into a temporary file, so it reports the real number of conflicts
without touching the working tree.

`--base-payload DIR --target-payload DIR` performs the merge offline on two already unpacked
`raac-toolkit-<version>/` directories instead of downloading them — for an orchestrator that has already
downloaded both packages and verified their checksums itself and wants the merge to run without network
access or credentials. `--version` still has to be given explicitly (there is no release API from which it
could be detected); verifying the package checksums in this mode is the caller's responsibility.
The CHANGELOG delta in the report is then skipped, because fetching it also needs the network.

Running the validator from a copy outside the adopter's repository — exactly what the above assumes —
is supported, as long as all `reqq_*.py` files lie together and the libraries from `requirements.txt` are installed: `config.yaml` is resolved next to the script when the script lies inside the
repository (the usual in-repo installation), and otherwise falls back to
`ROOT/.reqq/validator/config.yaml`, so `upgrade`/`check` still respect the adopter's
`toolkit.update_channel` / `update_check` even when called as
`python3 /path/to/another/copy/reqq_validate.py upgrade` with `cwd` inside the adopter's
repository.

### Immutability of `toolkit-v*` releases

`upgrade` treats the version recorded in `toolkit.lock` (vA) as a durable, immutable reference
point for the 3-way merge — the only way for the merge to know what is the "base" and what is
the adopter's local change. This gives a hard rule for the framework:

- `toolkit-v*` releases and their assets (`raac-toolkit-<version>.tar.gz`) are **never deleted
  or re-tagged**.
- A missing public asset is restored by re-running the publication, which copies the internal
  asset of the same version: an identical asset already in place is left alone, a **different**
  one makes the publication **fail** instead of silently overwriting it.
- A packaging change that **would change the bytes** never replaces the asset of an existing
  tag — it ships as a new release (version bump).
- Deprecating a release is an entry in the release notes, not deleting the asset.

**When the base is unavailable anyway** (release/tag deleted, asset deleted, or the release body
never got a `SHA256SUMS` block) — `upgrade` does not guess which files "changed
since an unknown vA". Instead it switches to **full alignment** with the target
version (the same engine as `adopt --align`), with `local_overrides` from the existing lock as the
`--keep` set, and **always** exits with code `2` — the report (`plain` on stderr/stdout or
`"mode": "full_alignment_fallback"` in `--format json`) clearly says that the fallback
mode was used, never silently. Without vA the alignment cannot tell whether the release changed a
file: a path it cannot write (a directory, a file above it or a symlink) holds back the lock until
you clear it or declare the file in `local_overrides`. A mismatch between the base asset's checksum **and the published**
`SHA256SUMS` (`CHECKSUM_MISMATCH`) is something other than "missing" — it looks like tampering or a
corrupted transfer and always exits with code `3`, never with the fallback alignment. Fallback
alignment never applies to the **target** version (vB) — its absence always aborts the whole
upgrade with code `3`, because there is nothing to align to.

### `min_toolkit_version`

An optional key in the root of `.reqq/schema/requirement.schema.json`. When it is set,
validation exits with code `3` if `toolkit.lock.toolkit_version` is older. No
key = no constraint; a repository without `toolkit.lock` gets the warning `toolkit.not-adopted`
in the report, not an error.

The `.reqq/toolkit.lock` file is listed in `.reqqignore` and `exclude_globs`. This validator
would not touch it anyway (it scans only `requirements/**/*.md`), but the contract applies to
several copies of the validator, so the exclusion is declared, not assumed.

## Moving to the release with `reqq_validate.py`

The release with the single entry point `reqq_validate.py` is a MAJOR release without backward compatibility. The upgrade is still performed by the **old** script (`reqq_validate_stdlib.py upgrade`): it removes `reqq_validate_stdlib.py` and adds `reqq_validate.py`, the `reqq_*.py` modules and `requirements.txt`.

**Before the upgrade, copy every local change in `reqq_validate_stdlib.py` to a separate file.** The old `upgrade` compares the hash of the local file with the hash in `toolkit.lock`; it does not depend on whether and how the change was declared:

- The lock holds the hash of the local file: `upgrade` treats the file as unchanged and removes it **without a warning** — code `0`, action `REMOVE`, the `local_overrides` entry disappears. This is the case after every `adopt` without `--align` recorded after editing the file, with `--local-override` and without.
- The lock holds the release hash (`adopt` recorded before the edit, or `adopt --align --keep <file>`): `upgrade` exits with code `2`, leaves the file and warns `dropped upstream but modified locally — kept, delete by hand if intended` (action `REMOVE_KEPT`). Next: move the change to the new `reqq_*.py` modules or drop it, remove the old file (`git rm`; removing it alone gives `check` with code `2`, drift `removed`) and rewrite the lock: `reqq_validate.py adopt --align --version X.Y.Z --keep <remaining local overrides>`. Without `--keep`, `adopt --align` clears `local_overrides` and overwrites the remaining locally changed boundary files with the release version.

In both cases move the copied changes to the new modules, because the old file is no longer called. After the upgrade:

1. **Install the libraries** (PyYAML, jsonschema, referencing; they need Python >= 3.10, and pip resolves the transitive dependencies). The system Python refuses `pip install` (PEP 668), so use a virtual environment: `python3 -m venv .venv`, `source .venv/bin/activate`, `python3 -m pip install -r .reqq/validator/requirements.txt`, and add `.venv/` to `.gitignore`. The hook uses `python3` from `PATH`, so the environment must be active when committing. Without the libraries the validator exits with code `3`.
2. **Rename the calls.** The old entry point disappears without a shim under the old name: replace every call of `reqq_validate_stdlib.py` from the command line, scripts included, with `reqq_validate.py`. This does not cover imports: `reqq_validate.py` does not expose the internals of the old module. Move the import to the module where the code lies now (the `.reqq/validator` directory must be in `sys.path`): rules are in `reqq_check_*.py` (e.g. `validate_doc` in `reqq_check_frontmatter`), toolkit commands in `reqq_toolkit_*.py` (e.g. `cmd_upgrade` and `_UPGRADE_STATE_LABELS` in `reqq_toolkit_upgrade`, `_ALIGN_ACTION_LABELS` in `reqq_toolkit_align`, `_compute_upgrade_plan` in `reqq_toolkit_merge`), shared code in `reqq_common.py`, `reqq_config.py`, `reqq_yaml.py` and `reqq_toolkit_core.py`. For example, `import reqq_toolkit_align as AL` and `import reqq_toolkit_upgrade as UP` replace the former `import reqq_validate_stdlib as V` in code that reads these labels.
3. **The hook and CI** make one call instead of three (validator, link check, `reqq_owners.py --check`). `--check <name>` runs only the given checks: `frontmatter`, `schema`, `graph`, `layout`, `links`, `owners` and `owners-host` (V6, a separate step in CI).
4. **`status: accepted` is an error** — use `approved`. The value `accepted` in `conflict[].resolution` stays allowed.
5. **YAML is read strictly:** anchors and aliases are rejected, a value starting with `&` or `*` needs quotes, invalid front matter is a file error that does not stop checking the other files, and a key written twice in one mapping is a `frontmatter` error (formerly the last value won, without a trace).
6. **Schema:** violations that no other rule reports are `schema.contract` warnings.
7. **The `requirements-toolkit-update.yml` workflow.** If it was kept by a local override, take the new one in full; renaming is not enough. The old workflow calls the removed `reqq_validate_stdlib.py check` in its very first step (without the result it does not recognise the update), has no `pip install` step for the libraries, and the step with the PR body reads labels from the removed entry point.

## Ownership governance — `reqq_owners.py`

Roles from the catalog `requirements/00-context/roles.yaml` are responsible for areas of `requirements/`, and a block in the host's CODEOWNERS (`.github/CODEOWNERS` on GitHub, the root `CODEOWNERS` on GitLab) translates this into approvers at the host. The rules are described in [`conventions.md`](../docs/framework/conventions.md), section "Ownership governance".

```bash
# Standalone: offline rules of the level from config.yaml (the hook and CI do this with the validator's `owners` check):
python3 .reqq/validator/reqq_owners.py --check

# CODEOWNERS block from roles.yaml, appended at the end of .github/CODEOWNERS (GitLab: the root CODEOWNERS):
python3 .reqq/validator/reqq_owners.py generate

# Standalone: rule V6 at the enforce level, CI only (GitHub Actions or GitLab CI);
# the validator's CI step is `reqq_validate.py --check owners-host`:
python3 .reqq/validator/reqq_owners.py --verify-handles
```

The level is set by `ownership.mode` in `config.yaml`; the levels add up:

| Level | Rules | `generate` |
|---|---|---|
| no `ownership` key | none — `undetected` warning, code `0` | writes nothing |
| `off` | none; requires `decided` and `decided_by` | writes nothing |
| `catalog` | `roles`, `io`, V1, V4, V5, V8 | writes nothing |
| `generate` | as `catalog` + V2, V3, V7 | writes the block |
| `enforce` | as `generate` + V6 (`owners-host` check, CI only) | writes the block |

| Rule | What it checks |
|---|---|
| `roles` | `roles.yaml` has the shape from `.reqq/schema/roles.schema.json`, without duplicated role keys |
| `io` | the requirement file can be read as UTF-8 text; from the `catalog` level an unreadable file is a violation, because it is unknown who its `owner` is |
| V1 | the `owner` of every requirement is a role key from `roles.yaml` |
| V4 | `handle` has the format of the host from `toolkit.host` (default `github`): `@user` or `@org/team`; on GitLab also `@group/subgroup/...` |
| V5 | `responsible_for` points to existing directories, and two roles do not share a directory or its subdirectory |
| V8 | every role is assigned to a stakeholder in the last column of the table in `stakeholders.md`, and the table does not point to roles outside `roles.yaml` |
| V2 | the host's CODEOWNERS ends with a freshly generated `# reqq:begin … # reqq:end` block; on GitLab no hand-written section has, ignoring case, the name of a generated one |
| V3 | the directory of every requirement has a responsible role |
| V7 | the block contains complete self-protection |
| `min_approvals` | a warning: GitHub ignores the field; on GitLab the role sets at least 2 approvals, as many as it has distinct user handles or more, and has no group handle (while author approval is off GitLab does not count the author, and it reads a section that cannot collect its approvals as approved; a group handle helps only with more members who can approve than `min_approvals`; a top-level group written `@name` counts as a user, so the warning can be false for it) |
| V6 | the branch (`GITHUB_BASE_REF`, on push `GITHUB_REF_NAME`) requires code owner approval, and `codeowners/errors` reports no `handle` from the block. An uncertain result gives a warning. In a native PR stack `GITHUB_BASE_REF` is the base of the stack; after adding an open PR to the stack, run the workflow again. On GitLab: a protected branch rule matching the branch (`CI_MERGE_REQUEST_TARGET_BRANCH_NAME`, else `CI_COMMIT_BRANCH`; `*` is a wildcard) requires Code Owner approval and no matching rule allows a direct push (else a warning); the branch's `CODEOWNERS` holds the block generated from the same commit's `roles.yaml`, with no hand-written section of a generated name and no rule below it, and its other `handle`s can approve (else a warning); every `handle` is a user with Developer or higher (or, on Ultimate, a member from Guest up whose custom role grants the permission to approve merge requests), or a group that is the project's group, an ancestor or shared with the project as Developer or higher, with an active direct member who can approve. A group without an active direct member is an error; what the token cannot confirm is a warning |

`reqq_owners.py` takes the requirements and their exclusions from the same sources as the validator: `config.yaml` (`exclude_globs`) and `.reqqignore`.

Exit code: `0` = OK, `2` = rule violation, `3` = configuration error (e.g. no `roles.yaml` from the `catalog` level, unbalanced block markers).

**Enabling:**

1. Copy `requirements/00-context/roles.example.yaml` to `roles.yaml` in the same directory and replace the roles and `handle`s with your own; in the last column of the table in `stakeholders.md` enter the stakeholders' role keys. The toolkit ships only the example, and `roles.yaml` belongs to the repository and `upgrade` does not touch it.
2. Set `ownership.mode` in `config.yaml` (example in `config.example.yaml`).
3. At the `generate` level run `generate` and commit `.github/CODEOWNERS` (GitLab: the root `CODEOWNERS`). GitHub requests reviews according to `CODEOWNERS` from the target branch, so a PR that adds or changes the block does not show the new code owners yet; you see them on the next PR after the merge. V6, on the other hand, reads `CODEOWNERS` from the PR commit (`GITHUB_SHA`).
4. Run `--check`.
5. At the `enforce` level on GitHub you need:
   - at least 2 people with write, because GitHub does not count the PR author's approval;
   - write to the repository for every `handle`; a team must have it granted as a team and be visible (not secret). GitHub skips a `handle` that does not meet this, and V6 reports it as an error;
   - "Require review from Code Owners" in branch protection or in a ruleset. V6 checks the PR's target branch, and on push the pushed branch (in the workflow `main` and `develop`), so each of them must have the requirement; a PR to a branch without the requirement ends with an error;
   - a token that reads the branch settings. `GITHUB_TOKEN` does not read classic branch protection, so with it store as the secret `OWNERS_VERIFY_TOKEN` a fine-grained PAT limited to this repository, with the permissions Administration: read and Contents: read (with Administration: read alone GitHub refuses to read CODEOWNERS); without it V6 ends with a warning. `GITHUB_TOKEN` reads rulesets on its own;
   - a bypass for automations that push straight to the protected branch (e.g. the changelog commit in the release workflow), because a ruleset with the `pull_request` rule blocks them. `GITHUB_TOKEN` cannot be on the bypass list: add to it, in `always` mode ("Always allow"), a GitHub App with the Contents: write permission and push with its token. A bypass for the admin role or a team would exempt people from review too.
6. At the `enforce` level on GitLab you need:
   - GitLab Premium or Ultimate: on Free and CE the approval requirement cannot be set, and V6 ends with an error;
   - at least 2 people who can approve as code owners: the Developer role or higher, or a role from Guest up with a custom role (Ultimate) that grants the permission to approve merge requests (tested with Guest, Planner and Reporter as base roles);
   - "Code Owner approval" on the protected branch rule that matches every branch receiving changes, with "Allowed to push and merge" set to No one: whoever may push skips the approval, and V6 warns about such a rule;
   - the Developer role or higher for every user `handle`, or a role from Guest up with a custom role (Ultimate) that grants the permission to approve merge requests, as `projects/:id/members/all/:user_id` reports it. Give the custom role on the direct project membership: a role held only through a group invited to the project does not let the member approve, and a role in the project's group under a plain Reporter in the project lets the member approve, but V6 sees only the Reporter row and reports an error;
   - for every group `handle`: the project's group or an ancestor, or a group shared with the project, the project's group or an ancestor as Developer or higher, with an active direct member who can approve. V6 does not read a share with the project's group or an ancestor, so such a group gives a warning, not an error;
   - the CI/CD variable `OWNERS_VERIFY_TOKEN`, masked and not Protected: a Protected variable never reaches a merge request pipeline from an unprotected branch, and V6 would end with code `3` there. It holds a project access token with the Reporter role and `read_api`, or a group access token of the project's group, which confirms more members and groups but reads every project of the group. Either token also reads every project with Internal visibility on the instance, as any internal user does. `CI_JOB_TOKEN` cannot replace it. Without the token, or with a token the host refuses the project, V6 ends with code `3`;
   - care with the token's exposure: the job code of every pipeline of the project can read it (masking only hides it in logs), so anyone who can push a branch can read it. A merge request from a fork runs its pipeline in the parent project when the parent allows fork pipelines to run in it (`ci_allow_fork_pipelines_to_run_in_parent_project`, on by default) and the user who creates the pipeline, by a push to the source branch or by starting it, may create pipelines there, e.g. a member with the Developer role. The place is decided per run, so one merge request can run in both: with the fork's code and CI configuration and the parent's variables, the token included. A member's own fork adds no exposure, as a member can read the token anyway, but a member who pushes to the source branch of an outside contributor's fork (allowed commits from members) hands the token to that contributor's code. Otherwise the pipeline runs in the fork, where the token is missing and V6 ends with code `3`; a pipeline run in the parent project for it hands the token to the contributor's code, so run one only after reviewing the change, and never for an untrusted fork. Turning fork pipelines in the parent project off ("CI on GitLab", item 4) closes both paths;
   - the project's CI configuration in the root `.gitlab-ci.yml` (`CI_CONFIG_PATH`), which the block protects; another path ends with code `3`.

   A user the token does not show as a member, and a group it cannot confirm, give a warning, not an error: a project access token does not see every eligible member.

**The CODEOWNERS block** is always at the end of the file, because on GitHub the last matching rule wins. Content outside the markers stays unchanged. The block contains the self-protection `/.reqq/**`, `/.github/CODEOWNERS`, `/.github/workflows/requirements-*.yml`, `/requirements/00-context/roles.yaml` and `/.reqqignore`, owned by all `handle`s from the catalog. On GitHub, when `CODEOWNERS` lies in the root directory or in `docs/`, `generate` refuses: GitHub reads `.github/CODEOWNERS` first, so a new file would disable the existing one.

On GitLab the block goes to the root `CODEOWNERS`, in section syntax: a required section `[role-x]` per role, `[role-x][N]` with `min_approvals`, directories ending with `/`, and the section `[governance-self-protection]` with `/.reqq/`, `/CODEOWNERS`, `/.gitlab/ci/requirements-*.yml`, `/.gitlab-ci.yml`, `/requirements/00-context/roles.yaml` and `/.reqqignore`. GitLab does not count the author while author approval is off, so the sole owner of a role merges their own merge request without any approval: a role that needs a second person has more owners who can approve than `min_approvals`, by user handles or group members, so that one remains when one of them is the author. `generate` ends with code `3` and writes nothing when `docs/CODEOWNERS` or `.gitlab/CODEOWNERS` exists without the root file (GitLab would ignore it), when a hand-written section has the name of a generated one ignoring case (GitLab would combine them), when a rule stands below the block before any section header (GitLab gives it to `[governance-self-protection]`, and moving the block would change its section), or when `min_approvals` is above 100.

On both hosts `generate` and `--check` end with code `3` when the CODEOWNERS file, or a directory on its path, is a symbolic link, on disk or in the git index: the host reads the committed link, not its target, so replace it with a regular file. The same holds for a directory on its path that is a submodule in the git index: the host does not read files inside it. They also end with code `3` when the file exists only under another letter case, e.g. `.github/codeowners`: the host looks for the exact name, so rename it. `generate` also ends with code `3` after a sparse checkout that left a CODEOWNERS file out of the working tree while git still tracks it: the host's own file, which a new one would replace, or, when the host's own file exists nowhere, a file that the host reads only in its absence. Check the file out first. `generate` also ends with code `3` when git still tracks the host's file under another letter case after a rename that was not staged: stage the rename. A symbolic link or a submodule never counts as such a fallback file, because the host does not read it; for a file git tracks, its mode in the git index decides, also when git checked a symbolic link out as a plain file (`core.symlinks=false`).

## Exclusions — `.reqqignore` and `config.yaml`

Two independent mechanisms that add up:

- **`.reqqignore`** (repo root directory) — format like `.gitignore` (one glob per line, `#` comments). Portable, independent of the validator implementation — see [`../docs/framework/conventions.md`](../docs/framework/conventions.md), section 6.
- **`config.yaml`** → `exclude_globs` — exclusions specific to this validator, plus `require_full_traceability` (bool), which controls whether FR/NFR without `traces_to` block validation, or only `category`/`decisions`/`derives_from` per type. The file is **local** — it lies outside the toolkit boundary (`toolkit-manifest.json`), so `upgrade` does not overwrite it; the package carries only `config.example.yaml`. The validator also works without it (`require_full_traceability` defaults to `true`, no `toolkit:` block = `check --ci` with no operation), but the toolkit examples pass only with `id_prefix: REQQF` and `short_title: true` from `config.example.yaml` (below).

## Requirements language — `language`

The `language` key in `config.yaml` declares one requirements language in the repository: a lowercase ISO 639-1 code (`en`, `pl`, ...). The validator checks only the code itself — a value outside ISO 639-1 ends validation with code `3`, and a missing key means no check. The rule and its scope: [`../docs/framework/conventions.md`](../docs/framework/conventions.md), section 8.

## Repository prefix — `id_prefix`

The `id_prefix` key in `config.yaml` declares the prefix of requirement IDs in the repository: 2–6 uppercase letters, equal to the repository key from branch and issue names (e.g. `id_prefix: REQA` → `REQA-FR-AGENT-001`). With the key, the validator requires it in the `id` of every document and the prefix in every reference (`traces_to`, `derives_from`, `conflict[].with`). It does not check references with another repository's prefix in the graph. Without the key no ID or reference has a prefix. The `id-prefix` error also points to toolkit examples (prefix `REQQF`) left over after changing `id_prefix` to your own. An invalid value ends validation with code `3`. The `legacy_id` field keeps the document's last previous ID, without a prefix. Rules: [`../docs/framework/conventions.md`](../docs/framework/conventions.md), section 2.

## Short title — `short_title`

The `short_title: true` key in `config.yaml` requires a `short_title` field in the front matter and the file name `<id>-<short_title>.md`, e.g. `REQQF-FR-BOOKING-001-room-booking.md`. The field is 1–4 English words of lowercase letters and digits, joined by hyphens. Without the key or with `false` the file name equals the `id`, and the validator does not check the field. A missing field and a wrong pattern are a `schema` error at `short_title`, and a mismatching file name — at `id`. An invalid key value ends validation with code `3`. Rules: `conventions.md`, section 2.

## Folder layout — `enforce_layout`

The `enforce_layout: true` key in `config.yaml` requires a file in `requirements/` to lie in the folder that follows from `type` and the ID, and `category` to be consistent with them. Rule codes: `layout.path`, `layout.category`, `layout.nfr-code`. Without the key or with `false` the validator does not check the layout, and another value ends validation with code `3`. The rules are described in [`../docs/framework/conventions.md`](../docs/framework/conventions.md), section 2.

## Adding a new artifact type

1. Add the type to `TYPE_ENUM` and to the `ID_PATTERN`, `LEGACY_ID_PATTERN` and `REF_PATTERN` patterns in `reqq_common.py`, and to the same patterns in `schema/requirement.schema.json`.
2. Add `types/<TYPE>.schema.json` with the fields required for this type.
3. Register it in the `$ref` of the `allOf` block in `schema/requirement.schema.json`.
4. Add the requirements for type-specific fields in `validate_doc()` in `reqq_check_frontmatter.py` (section "Type-specific required fields").

See [`../docs/framework/conventions.md`](../docs/framework/conventions.md), section 2 ("Catalog discipline") — a new type should reflect something the repository really needs, not be imported "just in case".
