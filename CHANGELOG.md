# Changelog

All notable changes to the **reqQuest Framework toolkit** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0/).

Toolkit releases are tagged `toolkit-vX.Y.Z`. The tarball boundary is defined by
[`toolkit-manifest.json`](https://github.com/reqquest/reqQuestFramework/blob/main/toolkit-manifest.json).
The upgrade notes of a release, such as the migration steps of a MAJOR version, are part of its section.

## [toolkit-v2.1.1]

Two fixes: `upgrade` no longer replaces or removes your own changes without a warning, and the
CI jobs no longer pick up a `pip.py` from the root of your project.

### Before you upgrade to 2.1.1

The upgrade is run by the version already in your repository, so the upgrade **to** 2.1.1 still
has the first of these problems. It concerns you when one of these is true:

- a toolkit file already had your own changes at the time you ran `adopt` without `--align`;
- an upgrade run by a version before 2.0.0, the upgrade to 2.0.0 included, merged a changed file
  or kept your file on a collision.

If that may be so, first commit your changes, and copy aside any changed toolkit file that Git
ignores: the upgrade keeps no copy of the text it replaces. Then do one of these:

- **Upgrade as usual and read the diff** before you commit it or merge the pull request. Restore
  your text wherever the upgrade removed it, and list each such file in `local_overrides` in
  `.reqq/toolkit.lock`: otherwise `check` reports it as drift and the next upgrade replaces it.
- **Run the upgrade with the new version.** Download `raac-toolkit-2.1.1.tar.gz` from the GitHub
  release `toolkit-v2.1.1`, compare its SHA-256 with the `SHA256SUMS` block on the release page,
  unpack it outside your repository and run in the root of your repository, in a virtual
  environment:

  ```bash
  pip install -r /path/to/raac-toolkit-2.1.1/.reqq/validator/requirements.txt
  python3 /path/to/raac-toolkit-2.1.1/.reqq/validator/reqq_validate.py upgrade --version 2.1.1
  ```

  A changed file listed in `local_overrides` is merged. Any other changed file is replaced, and
  the output names it. Add `--dry-run` to see the plan first.

The toolkit update jobs (`toolkit.update_check: pr`) also run the version in your repository:
read the diff of their pull request or merge request. On GitHub this release changes
`.github/workflows/requirements-*.yml`, which the default `GITHUB_TOKEN` cannot push, so the job
needs the secret `TOOLKIT_UPDATE_TOKEN`: a fine-grained PAT with contents, pull-requests and
workflows write.

### Fixes

- **`upgrade` compares your files with the installed release**, not with the hashes in
  `.reqq/toolkit.lock`. `adopt` without `--align` and upgrades run by a version before 2.0.0
  recorded your changed files there, so these files looked untouched, even when they were listed
  in `local_overrides`. Now a listed file is merged, any other changed file is replaced with a
  warning, and a changed file that the new release no longer has is kept.
- **More runs can end with exit code `2`**, because more changes are reported. A toolkit file
  whose line endings the checkout converted to CRLF counts as changed.
- **The validation and toolkit check jobs no longer pick up a `pip.py` from the root of your
  project** in place of `pip`, on GitHub and on GitLab; the toolkit update jobs already did not.
  All these jobs need Python 3.11 or later for that: with Python 3.10 such a `pip.py` still runs.
  That concerns a GitLab runner with the shell executor, which uses the Python of its host; update
  it there.

## [toolkit-v2.1.0]

GitLab support: ownership governance at the `generate` and `enforce` levels, and GitLab CI
templates for the requirements validation, the toolkit check and the toolkit update. Adopters
on GitHub need to change nothing.

### GitLab CI templates

Set `toolkit.host: gitlab` in `.reqq/validator/config.yaml` and include the three templates from the root
`.gitlab-ci.yml`, after every other include. Protect every other local included file with a
hand-written CODEOWNERS section and pin every external include to an immutable revision: an
included file can change a job of the templates, and neither the generated block nor V6 covers
it. A `workflow:` that admits merge requests,
schedules and protected branches is optional for the templates and recommended for the project,
because without one a push to a branch with an open merge request also runs a branch pipeline; a
project with its own `workflow:` keeps its rules and adds these three. The root file needs a job
outside the `.pre` and `.post` stages, such as the example's `pipeline-anchor`: GitLab runs no
pipeline that holds only `.pre` and `.post` jobs. A project needs no such job only when one of its own jobs in another stage
runs in every merge request pipeline, every pipeline of a protected branch and every scheduled
pipeline. The full example, the schedules, the tokens and the
project settings are in
[`.reqq/README.md`](https://github.com/reqquest/reqQuestFramework/blob/main/.reqq/README.md),
section "CI on GitLab".

- **`.gitlab/ci/requirements-validate.yml`** runs two jobs in merge request pipelines and on
  pushes to protected branches: `requirements-validate` (`reqq_validate.py --all`) and
  `requirements-owners-host` (rule V6). On a merge request both check the result of the merge.
  Turn **Pipelines must succeed** on and **Skipped pipelines are considered successful** off in
  the merge checks; otherwise a failed or skipped pipeline does not stop the merge.
- **`.gitlab/ci/requirements-toolkit-check.yml`** runs `check --ci` in a pipeline schedule with
  the description `reqq toolkit check` (GitLab 17.8 or later). Set `toolkit.update_check` to
  `notify` or `pr`: without the key it is `off`, and the job passes without checking anything.
- **`.gitlab/ci/requirements-toolkit-update.yml`** runs in a second schedule with the
  description `reqq toolkit update`, on a protected branch. With `toolkit.update_check: notify`
  it keeps a tracking issue, with `pr` an upgrade merge request. It needs the CI/CD variable
  `TOOLKIT_UPDATE_TOKEN`: a project access token with the Developer role and the scope `api`,
  **Protected** and **Masked**, with the environment scope `reqq-toolkit-update`. GitLab.com
  offers project access tokens only on Premium and Ultimate. The jobs end with code `3` when
  `CI_API_V4_URL` is not an `https://` URL with a host and a valid port (plain `http://` is
  accepted only for `127.0.0.1` and `::1`). In the issue and merge request
  descriptions, a changelog line that starts with `/` is indented by one space, so GitLab never
  runs it as a quick action.
- **Both schedules also run the project's own jobs** whose rules match a pipeline of the target
  branch, e.g. a deployment gated on `$CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH`. Exclude both
  schedules from such jobs as `.reqq/README.md` shows under "Toolkit check".

### Ownership governance on GitLab

- **`generate`** writes the block to the root `CODEOWNERS`, in section syntax: a required
  section `[role-x]` per role, `[role-x][N]` with `min_approvals`, and the section
  `[governance-self-protection]`. GitLab reads Code Owners only on Premium and Ultimate; on Free
  and CE choose `catalog`. GitLab does not count the author of a merge request while author
  approval is off, so the sole owner of a role merges their own merge request without any
  approval: a role that needs a second person needs more owners who can approve than
  `min_approvals`. A role without a group handle whose `min_approvals` is 2 or more and not below
  the number of its user handles gives a warning.
- **`enforce`** checks in CI (rule V6) that the host requires the approval. It needs:
  - GitLab Premium or Ultimate: on Free and CE V6 ends with an error;
  - "Code Owner approval" on a protected branch rule that matches every branch receiving
    changes, and "Allowed to push and merge" set to No one on every rule that matches it:
    whoever may push skips the approval, and V6 only warns about such a rule;
  - at least two people who can approve as code owners, and the same for every user `handle`:
    the Developer role or higher, also inherited from a group, or, on Ultimate, a custom role
    that grants the permission to approve merge requests, given on the direct project
    membership;
  - for every group `handle`: the project's group or an ancestor, or a group shared with the
    project as Developer or higher, with an active direct member who can approve. A group
    shared, again as Developer or higher, with the project's group or an ancestor counts from
    GitLab 18.6 on (on an older
    instance, share it with the project itself), and V6 does not read such a share, so it gives
    a warning;
  - the CI/CD variable `OWNERS_VERIFY_TOKEN`, **Masked** and **not Protected**, so that it
    reaches merge request pipelines: a project access token, or a group access token of the
    project's group, either with the Reporter role and the scope `read_api`. The job code of every pipeline
    of the project can read it; where forks are not trusted, turn off fork pipelines in the
    parent project. A merge request from a fork then runs its pipeline in the fork, without the
    token, so V6 there ends with code `3` and, with **Pipelines must succeed**, the merge
    request cannot be merged;
  - the project's CI configuration in the root `.gitlab-ci.yml`, which the block protects.
- **V6 warnings are visible.** The `requirements-owners-host` job runs with
  `--exit-on-warnings` and `allow_failure: exit_codes: [4]`, so a warning (for example a token
  that cannot read the protected branches, or a rule that lets someone push past the approval)
  shows the job as passed with warnings on the merge request, and the pipeline still succeeds.
- **V6 stops with a configuration error** (exit code `3`) before any request when
  `OWNERS_VERIFY_TOKEN` contains whitespace, when `CI_API_V4_URL` is not an `https://` URL with a
  host and a valid port (plain `http://` is accepted only for `127.0.0.1` and `::1`), or when the runner CA (`CI_SERVER_TLS_CA_FILE`) cannot be loaded.

The full list of conditions is in
[`.reqq/README.md`](https://github.com/reqquest/reqQuestFramework/blob/main/.reqq/README.md),
section "Ownership governance", step 6, and in
[`docs/framework/conventions.md`](https://github.com/reqquest/reqQuestFramework/blob/main/docs/framework/conventions.md),
section "Ownership governance".

### On both hosts

- **`reqq_validate.py --exit-on-warnings`**: a run with warnings and no errors ends with exit
  code `4`. Without the flag the exit codes stay `0`, `2` and `3`.
- **The warning of a schema `min_toolkit_version`** in a repository without
  `.reqq/toolkit.lock` is a record of the report, `toolkit.not-adopted` (text report, GitHub
  annotation, JSON `warnings`), no longer a line on stderr before the report.
- **The CODEOWNERS file lookup is stricter.** `generate` and `--check` end with code `3`, and
  write nothing, when the CODEOWNERS file or a directory on its path is a symbolic link or a
  submodule, when the file exists only under another letter case, or when git refuses the
  repository (for example dubious ownership in a CI container). `generate` also ends with code
  `3` when a sparse checkout left a tracked CODEOWNERS file out of the working tree. The
  generated block does not change.

### On GitHub

- **Nothing to do.** `toolkit.host` defaults to `github`.
- **`.gitlab/ci/requirements-*.yml` arrive with the upgrade.** GitHub never reads them; leave
  them in place, because they are part of the package and a deleted one is drift for `check`
  (exit code `2`).
- **V6 never follows a redirect** of the GitHub API: it counts as an unreadable answer, and V6
  warns when the other answers cannot confirm the code owner review requirement.
- **`adopt`, `check` and `upgrade` send `GITHUB_TOKEN` with the first request only**, not
  along redirects. A token with a trailing newline now works.
- **The tracking issue of the toolkit update** is opened with the Issue Type `Task`. When the
  organisation lacks the type or the token cannot set it, the issue still opens, untyped, and
  the log says so.
- **The toolkit update stops when `.gitignore` excludes a toolkit file** and names the file.
  Before, with `toolkit.update_check: pr`, it opened a pull request without that file.
- **`upgrade` from a private `--source`** downloads the release asset through its API address,
  which accepts the token.

## [toolkit-v2.0.0]

The first release of the 2.x line: a new validator, new checks, ownership governance and a
rewritten methodology. It is a MAJOR release without backward compatibility; read
"Migration from 1.3.0" before you upgrade.

### What 2.0.0 brings since 1.3.0

- **One validator entry point**, `.reqq/validator/reqq_validate.py`, split into `reqq_*.py`
  modules. It runs every check with one report and one exit code, in the pre-commit hook and
  in CI; `--check NAME` runs only the named checks.
- **Front matter checked against the JSON Schemas** in `.reqq/schema/`, YAML read strictly, and
  a fix hint with every error. In GitHub Actions the findings appear as annotations on the file
  and line.
- **New checks**: Markdown link integrity (`links`), integrity of the requirements graph
  (`graph`), the life cycle of the `conflict` field, documents due for review when a source
  they link with `ID@major.minor` bumps its version, and OpenAPI fragments embedded in
  requirements (`openapi`).
- **Optional conventions** in `config.yaml`: the language of requirements (`language`), a
  repository prefix in IDs (`id_prefix`), a short title in file names (`short_title`) and a
  checked folder layout (`enforce_layout`).
- **Ownership governance**: a role catalog (`requirements/00-context/roles.yaml`), a generated
  `CODEOWNERS` block and the levels `off`, `catalog`, `generate` and `enforce`, checked by
  `reqq_owners.py` and the `owners` and `owners-host` checks.
- **Toolkit management**: installation from the release asset with `adopt`; starting
  templates (example requirements, context files, `AGENTS.project.md`) are adopter-owned
  `seed` files that `upgrade` never touches; `upgrade` keeps local content on a collision or a
  merge, never writes through a symlink, and leaves `.reqq/toolkit.lock` unchanged when a release
  file cannot be installed because a local directory, a file above its path or a symlink is in
  the way, so the next run retries it; the adopter's own file behind a symlink is kept instead
  and does not hold the lock back. `check` lists a changed file declared in
  `local_overrides` instead of reporting it as drift. The scheduled
  `requirements-toolkit-update.yml` fails when the validator returns no result, instead of
  ending green without a check, and opens the PR of a later MAJOR upgrade with the `breaking`
  label and a migration section (the upgrade to 2.0.0 itself runs your current workflow).
- **Starter kit**: example requirements in a fictional domain (meeting room booking),
  instructions for AI agents in `requirements/` (`AGENTS.md`, `CLAUDE.md`,
  `AGENTS.project.md`), and the Apache-2.0 licence and NOTICE in `LICENSES/`.
- **Methodology** rewritten in English and moved to `docs/framework/`, with
  `docs/starter-kit.md` as the installation guide.

### Migration from 1.3.0

The full guide, with every breaking change, is in
[`.reqq/README.md`, section "Moving to the release with `reqq_validate.py`"](https://github.com/reqquest/reqQuestFramework/blob/main/.reqq/README.md#moving-to-the-release-with-reqq_validatepy).
In short:

1. **Save local changes to `reqq_validate_stdlib.py` first.** The upgrade does not carry local
   edits over. When `.reqq/toolkit.lock` holds the hash of your edited file, the upgrade removes
   it without a warning. When the lock holds the release hash, the upgrade exits with code 2,
   keeps the file and warns that it was dropped upstream but modified locally; delete it by
   hand. Move the changes to the new `reqq_*.py` modules afterwards.
2. **Upgrade with the 1.3.0 script**, the one your repository has, or let
   `requirements-toolkit-update.yml` open the upgrade PR. The upgrade rewrites
   `.github/workflows/requirements-*.yml`, which the default `GITHUB_TOKEN` cannot push, so the
   workflow then needs the optional secret `TOOLKIT_UPDATE_TOKEN` (a fine-grained PAT or GitHub
   App installation token with contents, pull-requests and workflows write):

   ```bash
   python3 .reqq/validator/reqq_validate_stdlib.py upgrade --version 2.0.0
   ```

3. **Review what the upgrade added or replaced.** The 1.3.0 script does not know adopter-owned
   files: it adds the example requirements (`requirements/**/REQQF-*.md`) and the starting
   templates, and replaces a locally changed `objectives-and-scope.md` or `stakeholders.md`
   with a warning. Delete the examples you do not want and restore your own context files
   before you commit. From 2.0.0 on, `upgrade` leaves these files alone.
4. **Install Python >= 3.10 and the validator libraries** (PyYAML, jsonschema, referencing),
   in a virtual environment; without them the validator exits with code 3:

   ```bash
   python3 -m venv .venv && source .venv/bin/activate
   python3 -m pip install -r .reqq/validator/requirements.txt
   ```

5. **Call the new entry point.** Replace every call of `reqq_validate_stdlib.py` (scripts, CI)
   with `reqq_validate.py`; there is no shim under the old name. One call runs the validation,
   the link check and the ownership check.
6. **Take the new workflows.** The `requirements-*.yml` workflows are replaced: they install the
   libraries and call `reqq_validate.py`. A workflow you kept as a local override must be taken
   in full; renaming the call is not enough.
7. **Update links to the methodology.** In the public repository it moved from `docs/` to
   `docs/framework/`, and the old pages `docs/<page>.md` are gone. Files shipped in a 1.3.0
   package link to those old pages with relative `docs/<page>.md` paths, so their links stay
   broken until you upgrade; the 2.0.0 files link to the new pages with absolute URLs. Point
   your own links to `docs/framework/<page>.md` too.
8. **Validate and fix the findings**: `python3 .reqq/validator/reqq_validate.py --all`. Among
   other things, `status: accepted` is now an error (use `approved`).
9. **Commit requirement files whole.** The pre-commit hook validates the files as they are on
   disk, so it now stops with code 3 when a staged requirement file also has unstaged changes.
   Stage the whole file, or set the rest aside with `git stash --keep-index` before you commit.

Later upgrades use the new entry point:
`python3 .reqq/validator/reqq_validate.py upgrade --version X.Y.Z`.

## [toolkit-v1.3.0]() (2026-09-20)

### Added

* feat(toolkit): reqqf#16 — &quot;approved&quot; as canonical requirement status, &quot;accepted&quot; as deprecated alias (#17) - mkarwasz-reqquest-dev
