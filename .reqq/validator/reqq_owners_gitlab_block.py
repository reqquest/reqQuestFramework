# -*- coding: utf-8 -*-
"""
reqq_owners_gitlab_block.py — the CODEOWNERS block of reqq_owners.py in GitLab section syntax
(REQQF-ADR-GOV-100 D13.1, D13.3). Pure text, no findings.

Every role is a required section named by its key, `[role-x]`, or `[role-x][N]` when the role
sets `min_approvals`; the block does not depend on `ownership.mode`. A directory is written with
a trailing slash: on GitLab a trailing `/**` matches one level only.
"""
import re
from typing import Any, Dict, List, Optional, Tuple

from reqq_owners_block import BEGIN_MARKER, END_MARKER, ROLES_REL, handles_of, rule_line

SELF_PROTECTION_SECTION = "governance-self-protection"
MAX_APPROVALS = 100
# What Ruby's String#strip removes: GitLab's CODEOWNERS parser strips every line first.
RUBY_STRIP = " \t\n\v\f\r\x00"
# A section header as GitLab's SectionParser reads it: `[name]` or `^[name]`, then `[N]` or default
# owners; the name is not stripped and may be empty.
_SECTION_RE = re.compile(r"^[ \t\v\f\r\x00]*\^?\[([^\]\r\n]*)\]", re.MULTILINE)


def approvals(key: str, role: Dict[str, Any]) -> Optional[int]:
    """The `min_approvals` of role `key` as a number (text or int), None without it; ValueError
    above GitLab's maximum of required approvals."""
    if "min_approvals" not in role:
        return None
    n = int(role["min_approvals"])
    if n > MAX_APPROVALS:
        raise ValueError(f"{ROLES_REL}: {key}: min_approvals {n} is above {MAX_APPROVALS}, "
                         "GitLab's maximum number of required approvals")
    return n


def _header(key: str, role: Dict[str, Any]) -> str:
    n = approvals(key, role)
    return f"[{key}]" if n is None else f"[{key}][{n}]"


def _area(path: str) -> str:
    return "/requirements/" if path == "*" else f"/requirements/{path}/"


def render_block_gitlab(roles: Dict[str, Any], self_protected: Tuple[str, ...]) -> str:
    """The generated block: one required section per role with a rule per responsible_for path,
    then the self-protection section owned by every handle of the catalog."""
    everyone = list(dict.fromkeys(h for role in roles.values() for h in handles_of(role)))
    lines = [BEGIN_MARKER, "# requirements: responsible_for in roles.yaml"]
    for key, role in roles.items():
        lines.append(_header(key, role))
        lines += [rule_line(_area(p), handles_of(role)) for p in role["responsible_for"]]
    lines.append(f"[{SELF_PROTECTION_SECTION}]")
    lines += [rule_line(p, everyone) for p in self_protected]
    lines.append(END_MARKER)
    return "\n".join(lines) + "\n"


def section_names(text: str) -> List[str]:
    """The names of the section headers in `text`, as written; a comment is never a header."""
    return _SECTION_RE.findall(text)


def foreign_sections(outside: str, block: str) -> List[str]:
    """Sections of the hand-written `outside` that GitLab would combine with a section of `block`:
    the same name ignoring case (D13.1). As GitLab's SectionParser: the name inside the brackets is
    not stripped, and names are compared by Unicode case folding (`casecmp?`), so `ß` meets `ss`."""
    generated = {name.casefold() for name in section_names(block)}
    return [name for name in section_names(outside) if name.casefold() in generated]


def rules_below_block(below: str) -> List[str]:
    """Rules of the text `below` the block that come before any section header: GitLab gives them
    to the last section of the block, so moving the block would change their section. Lines are
    read as GitLab's File#get_parsed_data reads them: split on LF, stripped, blank lines and
    comments skipped, and an unparsable header (`[` or `^[` without a valid header) skipped."""
    rules = []
    for raw in below.split("\n"):
        line = raw.strip(RUBY_STRIP)
        if not line.strip() or line.startswith("#"):
            continue
        if _SECTION_RE.match(line):
            break
        if not line.startswith(("[", "^[")):
            rules.append(line)
    return rules
