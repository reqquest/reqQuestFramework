# -*- coding: utf-8 -*-
"""
reqq_toolkit_body.py — the descriptions written by the GitLab toolkit update
(REQQF-ADR-TOOLKIT-100 D5, D7, D9): the upgrade merge request from `upgrade --format json`
and the tracking issue from `check --format json`.

The text mirrors what the GitHub workflow `requirements-toolkit-update.yml` builds inline;
only the template named in the footer differs. `tests/test_toolkit_body.py`
(`test_body_matches_the_github_builder`) pins the merge request text to that workflow.
"""
from typing import Any, Dict, List

import reqq_toolkit_align as AL
import reqq_toolkit_upgrade as UP

TEMPLATE = ".gitlab/ci/requirements-toolkit-update.yml"

Doc = Dict[str, Any]


def _is_fallback(doc: Doc) -> bool:
    return doc.get("mode") == "full_alignment_fallback"


def _intro(doc: Doc) -> List[str]:
    lines = [f"Upgrade to toolkit v{doc['to_version']} (from v{doc['from_version']}, "
             f"channel: {doc['channel']}).", ""]
    if _is_fallback(doc):
        lines += [f"⚠ merge base v{doc['from_version']} was unavailable "
                  f"({doc['fallback_reason']}) — fell back to a full alignment against "
                  f"v{doc['to_version']} instead of a 3-way merge.", ""]
    return lines


def _migration(doc: Doc) -> List[str]:
    """ADR D7: a MAJOR upgrade breaks the contract, so the description leads with migration."""
    if not doc["major"]:
        return []
    source = doc["source"].rstrip("/").removesuffix(".git")
    release = (f"[release page of v{doc['to_version']}]"
               f"({source}/releases/tag/toolkit-v{doc['to_version']})")
    # Real notes start with a version heading; a stand-in in parentheses says they could not be read.
    has_notes = (doc.get("changelog_delta") or "").startswith("### v")
    notes = f"the CHANGELOG section below or the {release}" if has_notes else f"the {release}"
    return ["## Migration", "",
            f"⚠ **MAJOR upgrade** (v{doc['from_version']} → v{doc['to_version']}): it "
            "breaks backward compatibility — do not merge it unreviewed. Follow the "
            f"migration notes in {notes} before merging.", ""]


def _file_lists(doc: Doc) -> List[str]:
    """One list per state; a fallback has the `align` actions, so it takes their labels."""
    by_action: Dict[str, List[str]] = {}
    for f in doc["files"]:
        by_action.setdefault(f["action"], []).append(f["path"])
    labels = AL._ALIGN_ACTION_LABELS if _is_fallback(doc) else UP._UPGRADE_STATE_LABELS
    lines: List[str] = []
    for action, label in labels:
        paths = by_action.get(action)
        if paths:
            lines += [f"**{label}**: {len(paths)}", *(f"- `{p}`" for p in sorted(paths)), ""]
    return lines


def _fallback_summary(doc: Doc) -> List[str]:
    s = doc["summary"]
    lines = [f"Added: {s['added']} · Overwritten: {s['overwritten']} · "
             f"Kept: {s['kept']} · Local-only: {s['local_only']} · "
             f"Collisions: {s['collisions']}"]
    if not doc["lock_written"]:
        lines += ["", f"**`.reqq/toolkit.lock` NOT written** — {s['collisions']} unresolved "
                      "file/directory collision(s); resolve them and re-run the upgrade."]
    return lines


def _upgrade_summary(doc: Doc) -> List[str]:
    s = doc["summary"]
    lines = [f"Conflicts: {s['conflicts']} · Overwritten local changes: "
             f"{s['overwritten_changes']} · Merge failed: {s['merge_failed']} · "
             f"Collisions: {s['collisions']} · Removal blocked: {s['removal_blocked']}"]
    if doc.get("lock_written") is False:
        lines += ["", "**`.reqq/toolkit.lock` NOT written** — a release path is blocked by a "
                      "local directory, a file above it or a symlink; resolve it and re-run "
                      "the upgrade."]
    return lines


def _footer(doc: Doc) -> List[str]:
    lines = ["", "## CHANGELOG", "", doc.get("changelog_delta") or "(no changelog delta)", ""]
    note = f"_Opened/updated automatically by `{TEMPLATE}`."
    if doc["needs_attention"]:
        return lines + [f"{note} Marked as a draft because this run needs a human — resolve "
                        "conflicts / review overwritten changes before merging._"]
    return lines + [f"{note}_"]


def build_body(doc: Doc) -> str:
    """The merge request description for an `upgrade --format json` document."""
    summary = _fallback_summary(doc) if _is_fallback(doc) else _upgrade_summary(doc)
    return "\n".join(_intro(doc) + _migration(doc) + _file_lists(doc) + summary + _footer(doc))


def build_issue_body(check: Doc) -> str:
    """The tracking issue description for a `check --format json` document with an update."""
    current, latest = check["toolkit_version"], check["latest_version"]
    return "\n".join([
        "A newer reqQuest Framework toolkit release is available.", "",
        "| | |", "|---|---|", f"| Current | `{current}` |", f"| Latest | `{latest}` |", "",
        "Upgrade with:", "```", check["upgrade_command"], "```", "",
        "## CHANGELOG", "", check["changelog_delta"], "",
        f"_Kept in sync by `{TEMPLATE}` — closes automatically once `.reqq/toolkit.lock` "
        f"reaches {latest}._", ""])
