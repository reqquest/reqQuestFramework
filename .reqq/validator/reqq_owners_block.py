# -*- coding: utf-8 -*-
"""
reqq_owners_block.py — what the CODEOWNERS blocks of every host share (REQQF-ADR-GOV-100 D5):
the path of the role catalog, the block markers, the handles of a role and the guard of one rule
line.

A module of its own so that the host renderers and reqq_owners.py import it without importing
each other.
"""
import re
from typing import Any, Dict, List

ROLES_REL = "requirements/00-context/roles.yaml"
BEGIN_MARKER = (f"# reqq:begin - generated from {ROLES_REL} "
                "by .reqq/validator/reqq_owners.py, do not edit")
END_MARKER = "# reqq:end"
_TOKEN_RE = re.compile(r"[\x21-\x7e]+")


def handles_of(role: Dict[str, Any]) -> List[str]:
    """The role's handles as a list (`handle` is one handle or a list)."""
    handle = role["handle"]
    return handle if isinstance(handle, list) else [handle]


def rule_line(pattern: str, handles: List[str]) -> str:
    """One CODEOWNERS rule; a space or control character would split or forge a rule."""
    for token in (pattern, *handles):
        if not _TOKEN_RE.fullmatch(token):
            raise ValueError(f"refusing to write CODEOWNERS: {token!r} contains a space, "
                             "a control character or a non-ASCII character")
    return f"{pattern} {' '.join(handles)}"
