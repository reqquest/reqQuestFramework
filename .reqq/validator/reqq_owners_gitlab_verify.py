# -*- coding: utf-8 -*-
"""
reqq_owners_gitlab_verify.py — rule V6 on GitLab (REQQF-ADR-GOV-100 D13.5–D13.8): the CI context,
the protected branch verdict, the CODEOWNERS of the target branch and the handles, as findings.
The API calls and their plain answers are in reqq_owners_gitlab.py.
"""
import functools
import urllib.parse
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

import reqq_common as C
import reqq_owners_gitlab as GL
import reqq_owners_gitlab_block as GB
import reqq_yaml as Y
from reqq_owners_block import ROLES_REL
from reqq_owners_core import (CONFIG_REL, GITLAB, CiContext, ConfigError, Finding, block_handles,
                              block_line_range, check_catalog, markers)

GITLAB_CI_CONFIG = ".gitlab-ci.yml"

GITLAB_V6_HOST_HINT = ("Require Code Owner approval on the protected branch rule that matches the "
                       "branch (GitLab Premium or Ultimate), or set ownership.mode to generate.")


GITLAB_V6_UNKNOWN_HINT = ("Store a project access token with the Reporter role and read_api as the "
                          "masked CI/CD variable OWNERS_VERIFY_TOKEN, check that the API answers, and "
                          "run again.")


GITLAB_PUSH_HINT = ("Set Allowed to push and merge to No one on every protected branch rule that "
                    "matches the branch: whoever may push skips the Code Owner approval.")


GITLAB_TARGET_BLOCK_HINT = ("GitLab applies the CODEOWNERS of the target branch: merge the change that "
                            "adds or repairs the reqq block (generate from roles.yaml); if the block is "
                            "there, check that OWNERS_VERIFY_TOKEN reads the repository.")


GITLAB_HANDLE_HINT = ("Give the user the Developer role or higher in the project with an active "
                      "membership, or on Ultimate, from Guest up, a custom role that grants "
                      "the permission to approve merge requests that the project's members API "
                      "reports for the user (if another membership hides it, give the role on "
                      "the direct project membership); a group needs an active direct member who "
                      "can approve.")


GITLAB_TARGET_HANDLE_HINT = ("GitLab evaluates the owners of the target branch's CODEOWNERS for this "
                             "change: give the handle approval rights, or merge the change that "
                             "replaces it.")


GITLAB_UNCONFIRMED_HINT = ("Check the handle in GitLab: the token does not see every member or group. A "
                           "group access token (Reporter, read_api) of the project's group sees more.")


def ci_context(env: Mapping[str, str]) -> CiContext:
    """The context from GitLab CI variables (D13.7): in a merge request pipeline its target project
    and branch, otherwise the project and the pushed branch. The token is required (D13.6) and goes
    only over https (plain http on the loopback), and the CI configuration must be the root
    .gitlab-ci.yml, which the reqq block protects (D13.3). Errors never print the token."""
    target = env.get("CI_MERGE_REQUEST_TARGET_BRANCH_NAME")
    project = "CI_MERGE_REQUEST_PROJECT_ID" if target else "CI_PROJECT_ID"
    branch = target or env.get("CI_COMMIT_BRANCH")
    names = ("OWNERS_VERIFY_TOKEN", "CI_API_V4_URL", "CI_COMMIT_SHA", "CI_CONFIG_PATH", project)
    missing = [k for k in names if not env.get(k)]
    missing += [] if branch else ["CI_MERGE_REQUEST_TARGET_BRANCH_NAME or CI_COMMIT_BRANCH"]
    if missing:
        raise ConfigError("the host check (--check owners-host, --verify-handles) runs in "
                          f"GitLab CI; missing: {', '.join(missing)}")
    if env["CI_CONFIG_PATH"] != GITLAB_CI_CONFIG:
        raise ConfigError(f"CI_CONFIG_PATH is {env['CI_CONFIG_PATH']!r}; ownership.mode enforce on "
                          f"GitLab needs the project's CI configuration in the root {GITLAB_CI_CONFIG}, "
                          "which the reqq block protects")
    if any(c.isspace() for c in env["OWNERS_VERIFY_TOKEN"]):
        raise ConfigError("OWNERS_VERIFY_TOKEN contains whitespace")
    if not GL.carries_token(env["CI_API_V4_URL"]):
        parts = urllib.parse.urlsplit(env["CI_API_V4_URL"])
        raise ConfigError("CI_API_V4_URL must be an https:// URL with a host — refusing to send "
                          f"OWNERS_VERIFY_TOKEN to {C.printable(parts.scheme)}://"
                          f"{C.printable(parts.hostname)}")
    return CiContext(env["CI_API_V4_URL"], env["OWNERS_VERIFY_TOKEN"], env[project], branch,
                     env["CI_COMMIT_SHA"])


def check_gitlab_host(verdict: str, branch: str, pushing: List[str]) -> List[Finding]:
    """V6 on GitLab: a protected branch rule matching `branch` requires Code Owner approval and none
    allows a direct push (D13.5); unproven is a warning (D10), a proven absence an error (D11)."""
    if verdict == GL.NOT_ENFORCED:
        return [Finding("V6-host", CONFIG_REL, "ownership.mode enforce is declared, but no protected "
                        f"branch rule matching {branch} requires Code Owner approval — enable it, or "
                        "set ownership.mode to generate", hint=GITLAB_V6_HOST_HINT)]
    if verdict == GL.UNKNOWN:
        return [Finding("V6-host", CONFIG_REL, f"could not confirm that branch {branch} requires Code "
                        "Owner approval: the protected branches list is unreadable for "
                        "OWNERS_VERIFY_TOKEN or the API did not answer", "warning",
                        GITLAB_V6_UNKNOWN_HINT)]
    if verdict == GL.PUSH_ALLOWED:
        return [Finding("V6-host", CONFIG_REL, f"branch {branch} requires Code Owner approval, but "
                        f"protected branch rule(s) {', '.join(pushing)} allow a direct push, which "
                        "skips the approval", "warning", GITLAB_PUSH_HINT)]
    return []


def _has_block(text: str) -> bool:
    """Balanced markers with at least one owned rule between them."""
    try:
        lines = block_line_range(text)
    except ValueError:
        return False
    return lines is not None and bool(block_handles(text, lines))


def _lf_parts(text: str) -> Tuple[str, List[str], str]:
    """(the text outside the block, the block's lines, the text below the block), split on LF only,
    as GitLab reads CODEOWNERS."""
    lines = text.split("\n")
    begin, end = markers(lines, GITLAB)
    return "\n".join(lines[:begin] + lines[end + 1:]), lines[begin:end + 1], "\n".join(lines[end + 1:])


def _generated_block(roles_text: Optional[str]) -> Optional[str]:
    """The GitLab block of a roles.yaml text; None when it is missing or not a valid catalog."""
    if roles_text is None:
        return None
    try:
        doc = Y.load(roles_text)
        return None if check_catalog(doc, roles_text) else GB.render_block_gitlab(doc["roles"], GITLAB.self_protected)
    except (Y.YamlError, ValueError):
        return None


def _target_problems(text: str, expected: Optional[str]) -> List[str]:
    """What makes the CODEOWNERS of the target branch apply less than the block generated from the
    same commit's roles.yaml (`expected`): another block, a hand-written section GitLab combines
    with a generated one, a rule below the block that joins its last section (D13.1)."""
    outside, current, below = _lf_parts(text)
    block = "\n".join(line.rstrip("\r") for line in current) + "\n"
    if expected is None:
        problems = ["its roles.yaml is missing or not a valid catalog, so the block was not compared"]
    else:
        problems = ([] if block == expected else
                    ["the reqq block differs from the block generated from its roles.yaml"])
    return (problems
            + [f"section [{name}] outside the block has the name of a generated section"
               for name in GB.foreign_sections(outside, block)]
            + [f"rule {rule!r} below the block joins its last section"
               for rule in GB.rules_below_block(below)])


def check_target_block(text: Optional[str], roles_text: Optional[str], branch: str) -> List[Finding]:
    """GitLab applies the CODEOWNERS of the target branch, so it must hold the block generated from
    that branch's roles.yaml and nothing that weakens it (D13.5); a warning, because the change that
    repairs it must be able to merge."""
    if text is None:
        message = f"could not read CODEOWNERS of branch {branch}"
    elif not _has_block(text):
        message = (f"CODEOWNERS of branch {branch} has no reqq block, so GitLab applies the roles "
                   "only after this change merges")
    elif problems := _target_problems(text, _generated_block(roles_text)):
        message = (f"CODEOWNERS of branch {branch}: {'; '.join(problems)}; GitLab applies that file "
                   "to this change")
    else:
        return []
    return [Finding("V6", GITLAB.codeowners_rel, message, "warning", GITLAB_TARGET_BLOCK_HINT)]


def _member_finding(problem: GL.MemberProblem, handles: Dict[str, int]) -> Finding:
    hint = GITLAB_HANDLE_HINT if problem.severity == "error" else GITLAB_UNCONFIRMED_HINT
    return Finding("V6", GITLAB.codeowners_rel, problem.message, problem.severity, hint,
                   handles[problem.handle])


def _gitlab_project(ctx: CiContext, get: Callable[[str], GL.Response]) -> GL.Response:
    """The project answer; a token the host refuses is a configuration error (D13.8)."""
    project = get(f"projects/{ctx.repo}")
    if project.status in (401, 403, 404):
        raise ConfigError(f"the host refused OWNERS_VERIFY_TOKEN access to project {ctx.repo} "
                          f"(HTTP {project.status}); check the token and CI_PROJECT_ID")
    return project


def _target_member_findings(target: Optional[str], checked: Dict[str, int], project: Dict[str, Any],
                            get: Callable[[str], GL.Response], ctx: CiContext) -> List[Finding]:
    """Handles only the target branch's block names: GitLab evaluates them for this change, and
    one that cannot approve may make its rule optional; warnings, so the repair can merge."""
    if target is None or not _has_block(target):
        return []
    others = [h for h in block_handles(target, block_line_range(target)) if h not in checked]
    return [Finding("V6", GITLAB.codeowners_rel, f"CODEOWNERS of branch {ctx.branch}: {p.message}",
                    "warning", GITLAB_TARGET_HANDLE_HINT)
            for p in GL.check_members(others, project, get, ctx.api_url)]


def run_verify_gitlab(ctx: CiContext, codeowners: Optional[str],
                      get: Callable[[str], GL.Response]) -> List[Finding]:
    """V6 on GitLab: the project, the protected branch rules, the target branch's CODEOWNERS, then
    every handle of the block (D13.5, D13.8)."""
    rel = GITLAB.codeowners_rel
    lines = block_line_range(codeowners) if codeowners else None
    if lines is None:
        return [Finding("V2", rel, f"no reqq block in {rel} to verify; run generate")]
    project = _gitlab_project(ctx, get)
    rules = GL.read_list(get, ctx.api_url, f"projects/{ctx.repo}/protected_branches?per_page=100")
    verdict = GL.probe_verdict(rules, ctx.branch)
    pushing = (GL.pushing_rules(GL.matching_rules(rules, ctx.branch))
               if verdict == GL.PUSH_ALLOWED else [])
    out, target = check_gitlab_host(verdict, ctx.branch, pushing), None
    if verdict in (GL.ENFORCED, GL.PUSH_ALLOWED):
        target, roles_text = GL.branch_files(get, ctx.repo, ctx.branch, (rel, ROLES_REL))
        out += check_target_block(target, roles_text, ctx.branch)
    if not (project.status == 200 and GL.valid_project(project.body)):
        return out + [Finding("V6", rel, f"could not read project {ctx.repo} (HTTP {project.status}); "
                              "handles not checked", "warning", GITLAB_V6_UNKNOWN_HINT)]
    handles = block_handles(codeowners, lines)
    problems = GL.check_members(list(handles), project.body, get, ctx.api_url)
    return (out + [_member_finding(p, handles) for p in problems]
            + _target_member_findings(target, handles, project.body, get, ctx))


def verify(env: Mapping[str, str], codeowners: Optional[str]) -> List[Finding]:
    """V6 on GitLab in the CI context of `env` for the working tree's `codeowners`; a runner CA
    that cannot be loaded is a configuration error before any request."""
    ctx = ci_context(env)
    try:
        GL.opener()
    except OSError as e:
        raise ConfigError(str(e)) from e
    return run_verify_gitlab(ctx, codeowners, functools.partial(GL.api_get, ctx.api_url, ctx.token))
