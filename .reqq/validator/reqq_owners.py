#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
reqq_owners.py — ownership governance of the reqQuest Framework (REQQF-ADR-GOV-100).

Roles in requirements/00-context/roles.yaml own areas of requirements/. The level comes
from `ownership.mode` in .reqq/validator/config.yaml: off | catalog | generate | enforce;
without the key the state is `undetected`. Configuration, exclusions, YAML loading and
the front matter come from the validator modules `reqq_common` and `reqq_yaml`; the catalog is
checked by `reqq_check_schema`.

Usage:
  python3 .reqq/validator/reqq_owners.py --check   # offline rules of the level
  python3 .reqq/validator/reqq_owners.py generate  # write the reqq block to the CODEOWNERS of toolkit.host
  python3 .reqq/validator/reqq_owners.py --verify-handles  # rule V6 online (enforce)

The validator entry point `reqq_validate.py` runs `--check` as its `owners` check (pre-commit,
CI) and `--verify-handles` as its `owners-host` check (CI only: `--check owners-host`), and
reports the findings as `owners.<rule>` records. `generate` exists only here.

Rules: roles (roles.schema.json), V1, V4, V5, V8, io (a requirement file that is not UTF-8
text, so its owner is unknown) from level catalog; V2, V3, V7 from
generate. Level enforce adds the online rule V6 (`--verify-handles`, CI only: GitHub Actions or
GitLab CI).
Exit codes: 0 OK, 2 rule violation (drift), 3 configuration error.
"""
import argparse
import functools
import os
import re
import subprocess
import sys
import urllib.parse
from itertools import combinations
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

sys.dont_write_bytecode = True  # importing the validator must not leave __pycache__ in adopter repos
import reqq_owners_github as G
import reqq_owners_gitlab_block as GB
import reqq_owners_gitlab_verify as GV
from reqq_owners_block import BEGIN_MARKER, END_MARKER, ROLES_REL, handles_of, rule_line
from reqq_owners_core import (CONFIG_REL, GITHUB, GITLAB, CiContext, ConfigError, Finding, HostSpec,
                              block_line_range, check_catalog, markers, spec_of)
import reqq_yaml as Y
import reqq_common as C

STAKEHOLDERS_REL = "requirements/00-context/stakeholders.md"

MODES = ("off", "catalog", "generate", "enforce")
CODEOWNERS_MODES = ("generate", "enforce")
HOSTS = ("github", "gitlab")


# The GitHub path, read directly by the GitHub V6 code: run_verify, check_owner_errors.
CODEOWNERS_REL = GITHUB.codeowners_rel


# --- Level and host ------------------------------------------------------------------
def ownership_mode(cfg: Dict[str, Any]) -> str:
    """Return the ownership level from config.yaml, or `undetected` without the key."""
    if "ownership" not in cfg:
        return "undetected"
    ownership = cfg["ownership"]
    if not isinstance(ownership, dict):
        raise ConfigError("config.yaml: `ownership` must be a mapping with `mode`")
    mode = ownership.get("mode")
    if mode not in MODES:
        raise ConfigError(f"config.yaml: ownership.mode {mode!r} is not one of "
                          "off, catalog, generate, enforce")
    if mode == "off" and not (ownership.get("decided") and ownership.get("decided_by")):
        raise ConfigError("config.yaml: ownership.mode off needs `decided` and `decided_by` "
                          "— record when and by whom it was decided")
    return mode


def host_of(cfg: Dict[str, Any]) -> str:
    """Return `toolkit.host` (default github); every level works on both hosts (D9, D13)."""
    host = (cfg.get("toolkit") or {}).get("host", "github")
    if host not in HOSTS:
        raise ConfigError(f"config.yaml: toolkit.host {host!r} is not github or gitlab")
    return host


# --- Role catalog: roles.schema.json, V4, V5 ------------------------------------------


def check_handles(roles: Dict[str, Any], host: str) -> List[Finding]:
    """V4: every handle has the format of the host; min_approvals warns on GitHub (D12) and, on
    GitLab, when the role cannot collect it (D13.2)."""
    spec = spec_of(host)
    out = []
    for key, role in roles.items():
        out += [Finding("V4", ROLES_REL, f"{key}: handle {h!r} is not {spec.handle_form}")
                for h in handles_of(role) if not re.match(spec.handle_pattern, h)]
        if "min_approvals" not in role:
            continue
        if host == "github":
            out.append(Finding("min_approvals", ROLES_REL,
                               f"{key}: min_approvals is ignored on GitHub", "warning"))
        else:
            out += _unreachable_approvals(key, role)
    return out


def _unreachable_approvals(key: str, role: Dict[str, Any]) -> List[Finding]:
    """D13.2: at least 2 approvals and at least as many as distinct user handles of a role without
    a group handle. GitLab does not count the author, so with N owners an owner-author leaves N - 1, and
    GitLab reads the section as approved. Plain int(): the refusal above 100 belongs to writing
    the block, not to level catalog."""
    handles = handles_of(role)
    if any("/" in h for h in handles):
        return []
    n, users = int(role["min_approvals"]), len({h.lower() for h in handles})
    if n < users or n == users == 1:
        return []
    if n > users:
        message = f"{key}: min_approvals {n} exceeds the {users} user handle(s) of the role"
    else:
        message = (f"{key}: min_approvals {n} equals the {users} user handle(s) of the role, so while "
                   "author approval is off a merge request authored by one of them needs no "
                   "approval of the section")
    return [Finding("min_approvals", ROLES_REL, message, "warning", GITLAB_MIN_APPROVALS_HINT)]


def _overlap(a: str, b: str) -> bool:
    return "*" in (a, b) or a == b or a.startswith(b + "/") or b.startswith(a + "/")


def check_responsible_for(roles: Dict[str, Any], requirements_dir: Path) -> List[Finding]:
    """V5: responsible_for names existing directories; two roles never share one.

    On GitHub the last matching CODEOWNERS rule wins, so of two roles claiming the same
    directory (or a parent and its subdirectory) one silently loses it (D5).
    """
    claims = [(p, key) for key, role in roles.items() for p in role["responsible_for"]]
    out = [Finding("V5", ROLES_REL, f"{key}: responsible_for {p!r} is not a directory "
                                    "in requirements/")
           for p, key in claims if p != "*" and not (requirements_dir / p).is_dir()]
    out += [Finding("V5", ROLES_REL, f"{k1} ({p1}) and {k2} ({p2}) claim the same directory")
            for (p1, k1), (p2, k2) in combinations(claims, 2) if k1 != k2 and _overlap(p1, p2)]
    return out


# --- Requirements side: V1, V8, V3 ---------------------------------------------------
STAKEHOLDER_ROLE_RE = re.compile(r"(?<![\w-])role-[a-z0-9-]+")


def check_owners(roles: Dict[str, Any], front_matters: Dict[str, Dict[str, Any]]) -> List[Finding]:
    """V1: `owner` of every requirement is a role key; a missing owner is the validator's."""
    return [Finding("V1", path, f"owner {fm['owner']!r} is not a role key in {ROLES_REL}")
            for path, fm in front_matters.items()
            if "owner" in fm and str(fm["owner"]) not in roles]


def _last_cell(row: str) -> str:
    """The last cell of a Markdown table row; `\\|` is a pipe inside a cell."""
    cells = re.split(r"(?<!\\)\|", row.strip())[1:]
    if cells and not cells[-1].strip():
        cells.pop()
    return cells[-1] if cells else ""


def check_stakeholders(roles: Dict[str, Any], text: Optional[str]) -> List[Finding]:
    """V8: the last column of the stakeholders.md tables names every role and no unknown one.

    The column is found by position, not by name, so the check does not depend on the
    language of the repository (FR-GOV-100 story 6, ADR D2).
    """
    if text is None:
        return [Finding("V8", STAKEHOLDERS_REL, "file missing; every role in roles.yaml must be "
                                                "assigned to a stakeholder")]
    named = {key for line in text.splitlines() if line.lstrip().startswith("|")
             for key in STAKEHOLDER_ROLE_RE.findall(_last_cell(line))}
    out = [Finding("V8", STAKEHOLDERS_REL, f"{key} is not assigned to any stakeholder")
           for key in roles if key not in named]
    out += [Finding("V8", STAKEHOLDERS_REL, f"{key} is not a role in {ROLES_REL}")
            for key in sorted(named) if key not in roles]
    return out


def _covered(directory: str, paths: List[str]) -> bool:
    return any(p == "*" or directory == p or directory.startswith(p + "/") for p in paths)


def check_orphans(roles: Dict[str, Any], requirement_paths: List[str]) -> List[Finding]:
    """V3: the directory of every requirement (relative to requirements/) has an owner."""
    paths = [p for role in roles.values() for p in role["responsible_for"]]
    dirs = dict.fromkeys(str(PurePosixPath(p).parent) for p in requirement_paths)
    return [Finding("V3", "requirements" if d == "." else f"requirements/{d}",
                    "no role in roles.yaml is responsible for this directory")
            for d in dirs if not _covered(d, paths)]


# --- CODEOWNERS block: render, merge, V2, V7 -------------------------------------------
def _area(path: str) -> str:
    return "/requirements/**" if path == "*" else f"/requirements/{path}/**"


def render_block(roles: Dict[str, Any], spec: HostSpec = GITHUB) -> str:
    """The generated block: one rule per responsible_for path, then the self-protection of
    `spec` owned by every handle of the catalog; GitLab's in section syntax (D13.1)."""
    if spec.name == "gitlab":
        return GB.render_block_gitlab(roles, spec.self_protected)
    everyone = list(dict.fromkeys(h for role in roles.values() for h in handles_of(role)))
    lines = [BEGIN_MARKER, "# requirements: responsible_for in roles.yaml"]
    lines += [rule_line(_area(p), handles_of(role))
              for role in roles.values() for p in role["responsible_for"]]
    lines.append("# governance self-protection")
    lines += [rule_line(p, everyone) for p in spec.self_protected]
    lines.append(END_MARKER)
    return "\n".join(lines) + "\n"


def _split(text: str, spec: HostSpec = GITHUB) -> Tuple[List[str], List[str]]:
    """(lines outside the block, lines of the block); ValueError on unbalanced markers."""
    lines = text.splitlines(keepends=True)
    found = markers(lines, spec)
    if found is None:
        return lines, []
    begin, end = found
    return lines[:begin] + lines[end + 1:], lines[begin:end + 1]


def merge_codeowners(existing: str, block: str, spec: HostSpec = GITHUB) -> str:
    """Existing CODEOWNERS with the block removed and appended at the end (D5, D7).

    Lines outside the markers stay byte for byte, except trailing blank lines.
    """
    outside, _ = _split(existing, spec)
    while outside and not outside[-1].strip():
        outside.pop()
    if not outside:
        return block
    if not outside[-1].endswith("\n"):
        outside[-1] += "\n"
    return "".join(outside) + "\n" + block


def check_codeowners(existing: Optional[str], block: str, spec: HostSpec = GITHUB) -> List[Finding]:
    """V2: CODEOWNERS ends with the freshly generated block; V7: self-protection complete.

    Line endings are compared normalized: a CRLF checkout is not drift.
    """
    if existing is None:
        return [Finding("V2", spec.codeowners_rel, "file missing; run `reqq_owners.py generate`")]
    text = existing.replace("\r\n", "\n")
    outside, current = _split(text, spec)
    out = []
    if merge_codeowners(text, block, spec) != text:
        out.append(Finding("V2", spec.codeowners_rel, "the reqq block is missing, differs from "
                                                      "roles.yaml or is not at the end of the file"))
    if spec.name == "gitlab":
        out += [Finding("V2", spec.codeowners_rel, f"section [{name}] outside the reqq block has "
                        "the name of a generated section; GitLab would combine them",
                        hint=FOREIGN_SECTION_HINT)
                for name in GB.foreign_sections("".join(outside), block)]
    if current:
        present = {line.rstrip("\n") for line in current}
        missing = [line.split(" ")[0] for line in block.splitlines()
                   if line.split(" ")[0] in spec.self_protected and line not in present]
        if missing:
            out.append(Finding("V7", spec.codeowners_rel, "self-protection incomplete, missing: "
                                                          + ", ".join(missing)))
    return out


# --- Host: V6 (online, CI only) --------------------------------------------------------
def ci_context(env: Mapping[str, str], host: str = "github") -> CiContext:
    """The context from GitHub Actions variables; the branch is the PR base or the pushed one.
    GitLab CI has its own variables (`reqq_owners_gitlab_verify.ci_context`)."""
    if host == "gitlab":
        return GV.ci_context(env)
    branch = env.get("GITHUB_BASE_REF") or env.get("GITHUB_REF_NAME")
    missing = [k for k in ("GITHUB_TOKEN", "GITHUB_REPOSITORY", "GITHUB_SHA") if not env.get(k)]
    missing += [] if branch else ["GITHUB_BASE_REF or GITHUB_REF_NAME"]
    if missing:
        raise ConfigError("the host check (--check owners-host, --verify-handles) runs in "
                          f"GitHub Actions; missing: {', '.join(missing)}")
    return CiContext(env.get("GITHUB_API_URL") or "https://api.github.com", env["GITHUB_TOKEN"],
                     env["GITHUB_REPOSITORY"], branch, env["GITHUB_SHA"])


def check_host(verdict: str, branch: str) -> List[Finding]:
    """V6: the branch requires review from code owners; unproven is a warning (D10, D11)."""
    if verdict == G.NOT_ENFORCED:
        return [Finding("V6-host", CONFIG_REL, f"ownership.mode enforce is declared, but branch "
                        f"{branch} does not require review from code owners — enable it in branch "
                        "protection or a ruleset, or set ownership.mode to generate")]
    if verdict == G.UNKNOWN:
        return [Finding("V6-host", CONFIG_REL, f"could not confirm that branch {branch} requires "
                        "review from code owners: branch protection is unreadable for this token "
                        "or the API did not answer", "warning", V6_HOST_UNKNOWN_HINT)]
    return []


def check_owner_errors(errors: G.Response, lines: Tuple[int, int], ref: str,
                       sees_repo: bool) -> List[Finding]:
    """V6: the host reports no owner of the reqq block at commit `ref`; lines outside it are the
    adopter's. One error per problem lists its lines: a bad handle of a role also stands in every
    self-protection line. A 404 is the commit when the token `sees_repo`, otherwise the token."""
    if errors.status == 404:
        return [_not_found(ref) if sees_repo else _no_repo_access()]
    if not (errors.status == 200 and isinstance(errors.body, dict)):
        return [Finding("V6", CODEOWNERS_REL, f"could not read CODEOWNERS errors "
                                              f"(HTTP {errors.status})", "warning",
                        V6_UNANSWERED_HINT)]
    first, last = lines
    grouped: Dict[Tuple[str, str], List[int]] = {}
    for e in errors.body["errors"]:
        if e.get("path") == CODEOWNERS_REL and first <= e["line"] <= last:
            grouped.setdefault((e["kind"], e.get("suggestion") or e["message"]), []).append(e["line"])
    return [Finding("V6", CODEOWNERS_REL, f"{_lines(numbers)} ({kind}): {text}", line=numbers[0])
            for (kind, text), numbers in grouped.items()]


def _not_found(ref: str) -> Finding:
    return Finding("V6", CODEOWNERS_REL, f"the host has no CODEOWNERS at commit {ref}, although "
                   "the checked-out copy has the reqq block", "warning", V6_MISSING_AT_COMMIT_HINT)


def _no_repo_access() -> Finding:
    return Finding("V6", CODEOWNERS_REL, "the token has no access to this repository (HTTP 404)",
                   "warning", V6_NO_REPO_ACCESS_HINT)


def _lines(numbers: List[int]) -> str:
    return ("line " if len(numbers) == 1 else "lines ") + ", ".join(map(str, numbers))


def run_verify(ctx: CiContext, codeowners: Optional[str],
               get: Callable[[str], G.Response]) -> List[Finding]:
    """V6 on GitHub: the host probe of the branch, then CODEOWNERS errors at the commit."""
    lines = block_line_range(codeowners) if codeowners else None
    if lines is None:
        return [Finding("V2", CODEOWNERS_REL, f"no reqq block in {CODEOWNERS_REL} to verify; "
                                              "run generate")]
    name = urllib.parse.quote(ctx.branch, safe="/")
    branch_path = f"repos/{ctx.repo}/branches/{name}"
    rules = get(f"repos/{ctx.repo}/rules/branches/{name}?per_page=100")
    verdict = G.probe_verdict(rules, get(f"{branch_path}/protection"), get(branch_path))
    errors = get(f"repos/{ctx.repo}/codeowners/errors?ref={ctx.ref}")
    return check_host(verdict, ctx.branch) + check_owner_errors(errors, lines, ctx.ref,
                                                                G.sees_repository(rules))


# --- CLI -------------------------------------------------------------------------------
HINTS = {
    "roles": "Shape roles.yaml as in .reqq/schema/roles.schema.json: roles -> role-<name> -> "
             "title, handle, responsible_for.",
    "V1": "Set `owner` to a role key from requirements/00-context/roles.yaml, e.g. role-architect.",
    "V2": "Run `python3 .reqq/validator/reqq_owners.py generate` and commit {file}; "
          "never edit the reqq block by hand.",
    "V3": "Add the directory, or a parent of it, to `responsible_for` of one role in roles.yaml.",
    "V4": "Use @user or @org/team on GitHub, @user or @group/subgroup/... on GitLab.",
    "V5": "Point responsible_for at existing directories under requirements/ and give each "
          "directory to one role only.",
    "V7": "Run `python3 .reqq/validator/reqq_owners.py generate`; the block always carries the "
          "self-protection rules.",
    "V8": "Put each role key from roles.yaml in the last column of the stakeholders.md table, "
          "and only keys from roles.yaml.",
    "min_approvals": "GitHub counts approvals per branch rule, not per path; keep min_approvals "
                     "only for GitLab.",
    "V6": "Give every handle write access to the repository; a team must also be visible.",
    "V6-host": "Require review from Code Owners on the branch (branch protection or a ruleset), "
               "or set ownership.mode to generate.",
    "io": "Save the requirement file as UTF-8 text; its `owner` is read from the front matter.",
    "undetected": "Set `ownership.mode` in .reqq/validator/config.yaml to off, catalog, generate or "
                  "enforce; off also needs `decided` and `decided_by`.",
}
OWNERS_TOKEN = ("OWNERS_VERIFY_TOKEN needs Administration: read and Contents: read on this "
                "repository")
V6_UNANSWERED_HINT = (f"The host did not answer as expected: {OWNERS_TOKEN}; check the token and "
                      "run again.")
V6_MISSING_AT_COMMIT_HINT = ("Check that commit GITHUB_SHA is on the host and that the checkout "
                             "fetches it (actions/checkout without `ref`).")
V6_NO_REPO_ACCESS_HINT = ("Issue OWNERS_VERIFY_TOKEN for this repository with Contents: read "
                          "(Administration: read only for classic branch protection).")
V6_HOST_UNKNOWN_HINT = ("Require review from Code Owners in a ruleset, which the default token "
                        "reads, or, for classic branch protection, store a fine-grained token with "
                        "Administration: read and Contents: read as the OWNERS_VERIFY_TOKEN secret.")
GITLAB_MIN_APPROVALS_HINT = ("Give the role more user handles than min_approvals, or a group handle "
                             "with more members who can approve than min_approvals, or lower "
                             "min_approvals below the number of user handles: GitLab reads a "
                             "section that cannot collect its approvals as approved, and while "
                             "author approval is off it does not count the author.")
FOREIGN_SECTION_HINT = ("Rename or remove the hand-written section; GitLab combines sections whose "
                        "names differ only in case.")
UNDETECTED = ("ownership undetected: config.yaml has no `ownership` key, so no decision is "
              "recorded. Set ownership.mode to off, catalog, generate or enforce "
              "(see conventions.md, section \"Ownership governance\").")


def hint_of(finding: Finding) -> str:
    """The fix hint of a finding: its own, or the one of its rule, with `{file}` filled in."""
    return finding.hint or HINTS[finding.rule].replace("{file}", finding.file)


class _Parser(argparse.ArgumentParser):
    """Argument errors are configuration errors (3), not drift (argparse's 2)."""

    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"✖ {message}", file=sys.stderr)
        sys.exit(3)


def _parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    ap = _Parser(description="Ownership governance of the reqQuest Framework.")
    ap.add_argument("command", nargs="?", choices=["generate"],
                    help="write the reqq block to the CODEOWNERS of toolkit.host (.github/CODEOWNERS "
                         "on GitHub, the root CODEOWNERS on GitLab)")
    ap.add_argument("--check", action="store_true",
                    help="run the offline rules of the configured level")
    ap.add_argument("--verify-handles", action="store_true",
                    help="rule V6 at level enforce: ask the host (GitHub Actions or GitLab CI only)")
    args = ap.parse_args(argv)
    if [args.command == "generate", args.check, args.verify_handles].count(True) != 1:
        ap.error("use exactly one of: --check, --verify-handles, generate")
    return args


def _read(rel: str) -> Optional[str]:
    """File content with line endings kept, or None when the file does not exist."""
    path = C.ROOT / rel
    if not path.is_file():
        return None
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def _load_catalog(mode: str) -> Tuple[Any, str]:
    text = _read(ROLES_REL)
    if text is None:
        raise ConfigError(f"{ROLES_REL} not found; ownership.mode {mode} needs the role catalog")
    try:
        return Y.load(text), text
    except Y.YamlError as e:
        raise ConfigError(f"{ROLES_REL}: {e}") from e


def _front_matter(path: Path) -> Optional[Dict[str, Any]]:
    """Front matter of a requirement file; an invalid one counts as empty, the validator reports
    it. None when the file cannot be read as UTF-8 text."""
    try:
        return C.load_yaml_front_matter(path.read_text(encoding="utf-8"))[0]
    except (OSError, UnicodeError):
        return None
    except Y.YamlError:
        return {}


def _requirement_files(cfg: Dict[str, Any]) -> List[Path]:
    """Requirement files after the validator's exclusions (config.yaml and .reqqignore); a path
    that is not a file, e.g. a folder named `x.md`, is none."""
    globs = cfg.get("exclude_globs", []) or []
    return [f for f in C.all_md_files() if f.is_file() and not C.is_excluded(f, globs)]


def _role_rules(roles: Dict[str, Any], host: str) -> List[Finding]:
    return check_handles(roles, host) + check_responsible_for(roles, C.ROOT / "requirements")


def run_check(cfg: Dict[str, Any], mode: str, host: str) -> List[Finding]:
    """All offline rules of `mode`; rules that need the roles run on a valid catalog only."""
    doc, text = _load_catalog(mode)
    out = check_catalog(doc, text)
    if out:
        return out
    roles = doc["roles"]
    files = _requirement_files(cfg)
    read = {f.relative_to(C.ROOT).as_posix(): _front_matter(f) for f in files}
    front_matters = {path: fm for path, fm in read.items() if fm is not None}
    out = _role_rules(roles, host) + check_owners(roles, front_matters)
    out += [Finding("io", path, "cannot be read as UTF-8 text, so its owner is not checked")
            for path, fm in read.items() if fm is None]
    out += check_stakeholders(roles, _read(STAKEHOLDERS_REL))
    if mode in CODEOWNERS_MODES:
        requirements = C.ROOT / "requirements"
        spec = spec_of(host)
        _refuse_unusual_codeowners_path(spec)
        out += check_orphans(roles, [f.relative_to(requirements).as_posix() for f in files])
        out += check_codeowners(_read(spec.codeowners_rel), render_block(roles, spec), spec)
    return out


def _entries(directory: Path) -> List[str]:
    """The names in `directory`; a ConfigError when it cannot be listed, because the exact
    spelling of a CODEOWNERS path then cannot be verified."""
    try:
        return os.listdir(directory)
    except OSError as e:
        shown = directory.relative_to(C.ROOT).as_posix()
        raise ConfigError(f"cannot list {shown} ({e.strerror}), so the exact spelling of the "
                          "CODEOWNERS path cannot be verified; allow reading it, then try again")


def _path_problem(rel: str, title: str) -> Optional[str]:
    """Why the host would not read the file at `rel`: a symbolic link on its path, or an entry
    missing under its exact name while one differing only in letter case exists. None when the
    path is clean or simply missing."""
    parts = rel.split("/")
    parent = C.ROOT
    for i, name in enumerate(parts):
        path, expected = parent / name, "/".join(parts[:i + 1])
        if path.is_symlink():
            kind = "a regular file" if i == len(parts) - 1 else "a real directory"
            return (f"{expected} is a symbolic link; {title} reads the committed link, not its "
                    f"target. Replace it with {kind}, then run generate again")
        entries = _entries(parent) if parent.is_dir() else []
        if name not in entries:
            variant = next((e for e in entries if e.lower() == name.lower()), None)
            if variant is None:
                return None
            found = "/".join(parts[:i] + [variant])
            return (f"{found} differs in letter case from {expected}, the name {title} reads; "
                    f"rename it to {expected}, then run generate again")
        parent = path
    return None


SYMLINK_MODE = "120000"
GITLINK_MODE = "160000"
FILE_MODES = ("100644", "100755")


def _index(pathspecs: Sequence[str]) -> Dict[str, str]:
    """The index paths that `pathspecs` match, spelled as in the index, with their git mode; none
    without git or outside a repository, where the working tree alone decides. Any other refusal
    of git (an unreadable index, dubious ownership) is a ConfigError. Messages in the C locale tell
    "not a git repository" apart; GIT_LITERAL_PATHSPECS is dropped: it would read `:(icase)` as a
    file name."""
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_LITERAL_PATHSPECS", "LANGUAGE")}
    env["LC_ALL"] = "C"
    unknown = "so whether a CODEOWNERS file is tracked is unknown"
    try:
        p = subprocess.run(["git", "ls-files", "-s", "-z", "--", *pathspecs], cwd=C.ROOT,
                           capture_output=True, env=env)
    except FileNotFoundError:
        return {}
    except OSError as e:
        raise ConfigError(f"cannot run git ({e.strerror}), {unknown}; repair git, then try again")
    if p.returncode != 0:
        error = p.stderr.decode(errors="replace").strip()
        if "not a git repository" in error:
            return {}
        raise ConfigError(f"git refused to list the index ({error}), {unknown}; repair the "
                          "repository, then try again")
    entries = (record.split("\t", 1) for record in C._nul_separated(p.stdout))
    return {path: meta.split()[0] for meta, path in entries}


def _refuse_unusual_codeowners_path(spec: HostSpec) -> None:
    """The host reads `spec.codeowners_rel` by its exact name and never follows a symlink, also
    one the index holds whatever the working tree has, nor reads a file inside a submodule."""
    problem = _path_problem(spec.codeowners_rel, spec.title)
    if problem:
        raise ConfigError(problem)
    parts = spec.codeowners_rel.split("/")
    prefixes = ["/".join(parts[:i + 1]) for i in range(len(parts))]
    index = _index(prefixes)
    for i, prefix in enumerate(prefixes):
        kind = "a regular file" if i == len(parts) - 1 else "a real directory"
        if index.get(prefix) == SYMLINK_MODE:
            raise ConfigError(f"{prefix} is a symbolic link in the git index; {spec.title} reads "
                              f"the committed link, not its target. Commit {kind} in its place, "
                              "then try again")
        if index.get(prefix) == GITLINK_MODE:
            raise ConfigError(f"{prefix} is a submodule in the git index; {spec.title} does not "
                              f"read files inside it. Commit {kind} in its place, then try again")


def _exists_exactly(rel: str) -> bool:
    """`rel` is a regular file whose every path entry is spelled exactly so and none of them is a
    symlink, which the host does not follow."""
    parent = C.ROOT
    for name in rel.split("/"):
        if not parent.is_dir() or name not in _entries(parent):
            return False
        parent = parent / name
        if parent.is_symlink():
            return False
    return parent.is_file()


def _refuse_other_codeowners(spec: HostSpec = GITHUB) -> None:
    """The host reads `spec.codeowners_rel` first; creating it would disable a file elsewhere,
    also one a sparse checkout keeps out of the working tree (D13.3 for GitLab), or replace the
    committed one that a sparse checkout left out, under any letter case. A fallback counts only
    as a regular file, by its index mode when tracked: the host reads neither a symlink nor a
    submodule, also one checked out as a plain file (core.symlinks=false)."""
    own = spec.codeowners_rel
    index = _index((f":(icase){own}", *spec.other_codeowners))
    variant = next((p for p in sorted(index)
                    if p != own and p.lower() == own.lower() and not _exists_exactly(p)), None)
    if (C.ROOT / own).is_file():
        if variant:
            raise ConfigError(f"git still tracks {own} as {variant}, which {spec.title} ignores; "
                              f"stage the rename (git rm --cached {variant}; git add {own}), then "
                              "run generate again")
        return
    if own in index:
        raise ConfigError(f"{own} is tracked in git but missing from the working tree (deleted "
                          "without git rm, or left out by a sparse checkout); writing it would "
                          f"replace the committed file. Restore it (git checkout -- {own}) or stage "
                          f"its removal (git rm --cached {own}), then run generate again")
    if variant:
        raise ConfigError(f"{variant} is tracked in git but missing from the working tree, and "
                          f"differs in letter case from {own}, the name {spec.title} reads; restore "
                          f"it and rename it to {own}, or stage its removal (git rm --cached "
                          f"{variant}), then run generate again")
    for rel in spec.other_codeowners:
        mode = index.get(rel)
        if mode not in (None, *FILE_MODES):
            continue
        if _exists_exactly(rel):
            raise ConfigError(f"{rel} exists and {spec.title} reads {own} first; move {rel} to "
                              f"{own}, then run generate again")
        if mode:
            raise ConfigError(f"{rel} is tracked in git as a regular file, not checked out as one, "
                              f"and {spec.title} reads {own} first; restore it (git checkout -- "
                              f"{rel}) and move it to {own}, or stage its removal (git rm --cached "
                              f"{rel}), then run generate again")


def _refuse_gitlab_clashes(existing: str, block: str, spec: HostSpec) -> None:
    """GitLab combines a hand-written section with a generated one of the same name (D13.1), and
    gives a rule below the block to the block's last section, which moving the block would change."""
    outside, _ = _split(existing, spec)
    names = GB.foreign_sections("".join(outside), block)
    if names:
        raise ConfigError(f"{spec.codeowners_rel}: section [{names[0]}] outside the reqq block has "
                          "the name of a generated section; rename or remove it, then run generate "
                          "again")
    lines = existing.splitlines(keepends=True)
    found = markers(lines, spec)
    rules = GB.rules_below_block("".join(lines[found[1] + 1:])) if found else []
    if rules:
        raise ConfigError(f"{spec.codeowners_rel}: rule {rules[0]!r} below the reqq block belongs to "
                          f"its section [{GB.SELF_PROTECTION_SECTION}]; put it in a hand-written "
                          "section before the block, then run generate again")


def run_generate(mode: str, host: str) -> int:
    """Write the block at the end of the CODEOWNERS of `host`; nothing below level generate."""
    if mode not in CODEOWNERS_MODES:
        print(f"ownership: {mode} — the CODEOWNERS block starts at mode generate; nothing written.")
        return 0
    spec = spec_of(host)
    doc, text = _load_catalog(mode)
    findings = check_catalog(doc, text) or _role_rules(doc["roles"], host)
    if any(f.severity == "error" for f in findings):
        _report(mode, findings)
        print(f"{spec.codeowners_rel} not written.")
        return 2
    _refuse_unusual_codeowners_path(spec)
    _refuse_other_codeowners(spec)
    existing = _read(spec.codeowners_rel)
    block = render_block(doc["roles"], spec)
    if spec.name == "gitlab":
        _refuse_gitlab_clashes(existing or "", block, spec)
    for f in findings:
        _print_finding(f)
    merged = merge_codeowners(existing or "", block, spec)
    if merged == existing:
        print(f"{spec.codeowners_rel} is up to date.")
        return 0
    path = C.ROOT / spec.codeowners_rel
    path.parent.mkdir(exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(merged)
    print(f"wrote {spec.codeowners_rel}")
    return 0


def _verify_handles(host: str) -> List[Finding]:
    """Findings of V6 at level enforce, asked from `host` in its CI context."""
    if host == "gitlab":
        return GV.verify(os.environ, _read(GITLAB.codeowners_rel))
    ctx = ci_context(os.environ)
    return run_verify(ctx, _read(CODEOWNERS_REL),
                      functools.partial(G.api_get, ctx.api_url, ctx.token))


def _print_finding(f: Finding) -> None:
    """One finding: a `C.annotation` with its hint in GitHub Actions, two lines elsewhere."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(C.annotation(f.severity, f"owners.{f.rule}", f.file, f.message, hint_of(f), f.line))
        return
    text = f"[{f.rule}] {C.printable(f.file)}: {C.printable(f.message)}"
    print(f"  {'✖' if f.severity == 'error' else '⚠'} {text}")
    print(f"     ↳ hint: {hint_of(f)}")


def _report(mode: str, findings: List[Finding]) -> None:
    """Print the findings; in GitHub Actions each is a `C.annotation` with its hint, a warning
    never silent (D10)."""
    errors = [f for f in findings if f.severity == "error"]
    warnings = len(findings) - len(errors)
    print(f"reqq owners — mode: {mode}, errors: {len(errors)}, warnings: {warnings}")
    for f in findings:
        _print_finding(f)
    if not errors:
        note = f" with {warnings} warning(s)" if warnings else ""
        print(f"Ownership check passed{note} (mode: {mode}).")


def _records(findings: List[Finding]) -> List[Dict[str, Any]]:
    """The findings as validator records of kind `owners.<rule>`, each with the hint of its rule."""
    return [C._rec(C.ROOT / f.file, f.severity, f"owners.{f.rule}", "$", f.message, hint_of(f),
                   f.line) for f in findings]


def run(ctx: C.RunContext) -> List[Dict[str, Any]]:
    """The `owners` check: the offline rules of the configured level as records. Level off adds
    nothing, `undetected` one warning; a configuration error ends the run with exit 3."""
    try:
        mode = ownership_mode(ctx.cfg)
        if mode == "off":
            return []
        if mode == "undetected":
            return [C._rec(C.ROOT / CONFIG_REL, "warning", "owners.undetected", "$", UNDETECTED,
                           HINTS["undetected"])]
        return _records(run_check(ctx.cfg, mode, host_of(ctx.cfg)))
    except (ConfigError, ValueError) as e:
        C._die(3, str(e))


def run_host(ctx: C.RunContext) -> List[Dict[str, Any]]:
    """The `owners-host` check: rule V6 as records. It asks the host, so it runs only when
    requested, and only at level enforce; elsewhere it adds nothing."""
    try:
        mode = ownership_mode(ctx.cfg)
        if mode != "enforce":
            return []
        return _records(_verify_handles(host_of(ctx.cfg)))
    except (ConfigError, ValueError) as e:
        C._die(3, str(e))


def host_scope(cfg: Dict[str, Any]) -> str:
    """What the `owners-host` check covered: the target branch of rule V6 and the commit whose
    CODEOWNERS block it verified (the checkout, not a commit of that branch), nothing below level
    enforce or without the reqq block (`run_verify` then asks nothing). When the GitLab template's
    merge step checked out its own merge of that commit into the target branch, it exports
    REQQ_MERGE_RESULT and the summary names the merge. Called after `run_host`, which has already
    refused a bad configuration."""
    mode = ownership_mode(cfg)
    if mode != "enforce":
        return f"ownership: {mode} — V6 starts at mode enforce; nothing checked."
    host = host_of(cfg)
    rel = spec_of(host).codeowners_rel
    if block_line_range(_read(rel) or "") is None:
        return f"owners-host: rule V6 not run: no reqq block in {rel} (mode: enforce)"
    ctx = ci_context(os.environ, host)
    commit = f"commit {C.printable(ctx.ref)}"
    if os.environ.get("REQQ_MERGE_RESULT") == "true":
        commit += f" merged into {C.printable(ctx.branch)}"
    return (f"owners-host: rule V6 checked branch {C.printable(ctx.branch)} and the CODEOWNERS "
            f"block of {commit} (mode: enforce)")


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
    cfg = C.load_config()
    try:
        mode = ownership_mode(cfg)
        if args.verify_handles and mode != "enforce":
            print(host_scope(cfg))
            return 0
        if mode == "undetected":
            in_actions = os.environ.get("GITHUB_ACTIONS") == "true"
            print(C.annotation("warning", "owners.undetected", CONFIG_REL, UNDETECTED,
                               HINTS["undetected"]) if in_actions else f"⚠ {UNDETECTED}")
            return 0
        if mode == "off":
            own = cfg["ownership"]
            print(f"ownership: off (decided {C.printable(own['decided'])} by "
                  f"{C.printable(own['decided_by'])}) — no rules run.")
            return 0
        host = host_of(cfg)
        if args.command == "generate":
            return run_generate(mode, host)
        findings = _verify_handles(host) if args.verify_handles else run_check(cfg, mode, host)
    except (ConfigError, ValueError) as e:
        print(f"✖ {C.printable(e)}", file=sys.stderr)
        return 3
    _report(mode, findings)
    return 2 if any(f.severity == "error" for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
