# -*- coding: utf-8 -*-
"""
reqq_owners_core.py — what the ownership rules of every host share (REQQF-ADR-GOV-100): the host
specs, the finding and configuration error types, the CI context of V6, the role catalog check and
the block markers.

A module of its own so that reqq_owners.py and the host modules of V6 import it without importing
each other.
"""
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

import reqq_check_schema as SC
import reqq_yaml as Y
from reqq_owners_block import END_MARKER, ROLES_REL

CONFIG_REL = ".reqq/validator/config.yaml"
# The `handle` format of roles.schema.json; `(?![\s\S])` rejects a trailing newline, `$` would not.
HANDLE_PATTERN = r"^@[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?(?:/[A-Za-z0-9._-]+)*(?![\s\S])"
GITLAB_HANDLE_FORM = "@user or @group/subgroup/..."


class HostSpec(NamedTuple):
    """What differs per code host in ownership governance: the CODEOWNERS path, the paths
    that protect the governance itself, the format of a handle, and the CODEOWNERS files the
    host would ignore once `codeowners_rel` exists."""
    name: str
    title: str
    codeowners_rel: str
    self_protected: Tuple[str, ...]
    handle_pattern: str
    handle_form: str
    other_codeowners: Tuple[str, ...]


GITHUB = HostSpec(
    name="github",
    title="GitHub",
    codeowners_rel=".github/CODEOWNERS",
    # Governance input and machinery: editing any of them could switch the protection off (D5).
    self_protected=("/.reqq/**", "/.github/CODEOWNERS", "/.github/workflows/requirements-*.yml",
                    "/requirements/00-context/roles.yaml", "/.reqqignore"),
    # HANDLE_PATTERN with at most one "/": GitHub has @user and @org/team, no nested groups (D12).
    handle_pattern=r"^@[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?(?:/[A-Za-z0-9._-]+)?(?![\s\S])",
    handle_form="@user or @org/team",
    other_codeowners=("CODEOWNERS", "docs/CODEOWNERS"))
GITLAB = HostSpec(
    name="gitlab",
    title="GitLab",
    codeowners_rel="CODEOWNERS",
    # D13.3: .gitlab-ci.yml holds the include of the templates, so removing it switches V6 off.
    self_protected=("/.reqq/", "/CODEOWNERS", "/.gitlab/ci/requirements-*.yml", "/.gitlab-ci.yml",
                    "/requirements/00-context/roles.yaml", "/.reqqignore"),
    handle_pattern=HANDLE_PATTERN,
    handle_form=GITLAB_HANDLE_FORM,
    other_codeowners=("docs/CODEOWNERS", ".gitlab/CODEOWNERS"))
HOST_SPECS: Dict[str, HostSpec] = {"github": GITHUB, "gitlab": GITLAB}


def spec_of(host: str) -> HostSpec:
    """The spec of `host` (a key of HOST_SPECS)."""
    return HOST_SPECS[host]


class ConfigError(Exception):
    """A configuration the script cannot run with; exit code 3."""


class Finding(NamedTuple):
    """One rule violation (or warning) reported by --check; `hint` replaces the rule's own,
    `line` is the line of `file` when the rule knows it."""
    rule: str
    file: str
    message: str
    severity: str = "error"
    hint: Optional[str] = None
    line: Optional[int] = None


def catalog_error(message: str) -> Finding:
    return Finding("roles", ROLES_REL, message)


def _duplicate_keys(text: str) -> List[Finding]:
    """Keys written twice in any mapping of roles.yaml, in any spelling (plain, quoted,
    escaped, flow): the YAML loader keeps only the last one, silently, so a role, a whole
    `roles` block or a field would vanish."""
    return [catalog_error(f"key {key!r} appears more than once" + (f" in {path!r}" if path else ""))
            for path, key in Y.duplicate_keys(text)]


def check_catalog(doc: Any, text: str) -> List[Finding]:
    """Check the parsed roles.yaml `doc` against roles.schema.json, and its `text` for repeated
    keys (rule `roles`). The format of a handle is V4 (`check_handles`), not the schema's."""
    return [catalog_error(message) for message in SC.validate_catalog(doc)] + _duplicate_keys(text)


def markers(lines: List[str], spec: HostSpec = GITHUB) -> Optional[Tuple[int, int]]:
    """Indexes of the begin and end markers, None without a block; ValueError when unbalanced."""
    begins = [i for i, line in enumerate(lines) if line.rstrip("\r\n").startswith("# reqq:begin")]
    ends = [i for i, line in enumerate(lines) if line.rstrip("\r\n") == END_MARKER]
    if not begins and not ends:
        return None
    if len(begins) != 1 or len(ends) != 1 or ends[0] < begins[0]:
        raise ValueError(f"{spec.codeowners_rel}: unbalanced '# reqq:begin' / '# reqq:end' markers "
                         "— fix them by hand")
    return begins[0], ends[0]


def block_line_range(text: str) -> Optional[Tuple[int, int]]:
    """Line numbers (from 1, inclusive) of the block markers, counted by "\\n" as GitHub
    does; None without a block."""
    found = markers(text.split("\n"))
    return None if found is None else (found[0] + 1, found[1] + 1)


class CiContext(NamedTuple):
    """Where --verify-handles looks: the API, the repository, the target branch, the commit."""
    api_url: str
    token: str
    repo: str
    branch: str
    ref: str


def block_handles(codeowners: str, lines: Tuple[int, int]) -> Dict[str, int]:
    """Every handle of the block's rule lines, with the first line (counted by "\\n") holding it."""
    first, last = lines
    found: Dict[str, int] = {}
    for number, line in enumerate(codeowners.split("\n")[first - 1:last], first):
        if line.lstrip().startswith("#"):
            continue
        for token in line.split()[1:]:
            if token.startswith("@"):
                found.setdefault(token, number)
    return found
