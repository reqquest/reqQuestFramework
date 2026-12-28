# -*- coding: utf-8 -*-
"""
reqq_owners_gitlab.py — GitLab REST client, protected branch probe and handle checks for rule V6
of reqq_owners.py (REQQF-ADR-GOV-100 D13.5–D13.8). HTTP through `urllib`; plain data, no
findings: reqq_owners_gitlab_verify turns the results into findings and configuration errors.

Facts from the probe of 2026-12-03 (self-managed GitLab CE 19.6.2, plan Free):
  - the rules of `GET /projects/:id/protected_branches` carry no `code_owner_approval_required`
    key, on `main` or on a wildcard rule, also after setting it: CE ignores the setting;
  - the list answers 200 to a Maintainer, a Developer, a Reporter and a member through a shared
    group; `protected_branches/:name` answers 404 for a branch protected by a wildcard rule.
Facts from the probe of 2026-12-04 (the same instance; Reporter tokens with `read_api`):
  - `read_api` reads the project, the rules list, the branch, the raw CODEOWNERS,
    `users?username=` and `members/all`, for a project and a group access token;
  - `members/all/:user_id` answers a project token 404 for a member of a group invited to an
    ancestor of the project's group, as for a user who is not a member;
  - `state=awaiting` of `members/all?user_ids=` still lists an active member: CE ignores it;
  - list answers carry `Link` with `rel="next"`, `x-next-page` and `x-total`.
Facts from the EE trial of 2026-12-15 (self-managed GitLab EE 19.6.2, Ultimate trial licence):
  - merge requests opened on CE got their code owner rules after a push to the source branch,
    not when the licence started; `approval_state` listed them about when the new merge request
    pipeline appeared;
  - `eligible_approvers` can list members whose approval GitLab rejects, and leaves out the
    author (author approval off) and a Minimal Access member; only an approval shows who can
    approve. Guest, Planner and Reporter members of the project's group or of a group
    invited to the project get 403; Developer approves. A Minimal Access member of the project's
    group gets 404 from `members/all/:user_id` and cannot approve;
  - a member of a group invited to the project's own group is reported by `members/all/:user_id`
    and approves, and such a group is an eligible group handle; an inherited member of a
    subgroup invited to the project approves when named as a user, but not through the
    subgroup's handle, which counts only direct members;
  - a Guest or a Reporter with a custom role that grants `admin_merge_request` approves as a code
    owner; `members/all/:user_id` reports it as `access_level` 10 or 20 with
    `member_role.admin_merge_request`.
    On a merge request opened before the role was granted, its approval (HTTP 201) satisfied no
    code owner rule until a push to the source branch refreshed the rules;
  - `membership_state: awaiting` is reported by `members/all/:user_id`, and `state=active` of
    `members/all?user_ids=` leaves such a member out;
  - a rule whose `eligible_approvers` count falls below the approvals it requires reads
    approved: with author approval off, a `[N]` section whose author is one of N owners, or a
    single-owner section whose author is its owner, needs no approval, and the merge request is
    mergeable;
  - a section whose only owner is an ordinary Reporter stays required and blocks the merge
    request: GitLab counts the Reporter in `eligible_approvers` but rejects its approval;
  - "code owner approval required" does not stop a direct push by a user the rule allows to push;
  - `validateCodeownerFile` reports `owner_without_permission` and `inaccessible_owner` per line,
    without naming the owner, and accepts a hand-written section with a generated name, which
    GitLab combines with the generated one.
From the documentation (reserved names, 19.6): a username or a group path never ends in `.git`
or `.atom`.
"""
import functools
import http.client
import json
import os
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, Iterator, List, NamedTuple, Optional, Tuple

import reqq_http as H

ENFORCED, NOT_ENFORCED, UNKNOWN = "enforced", "not_enforced", "unknown"
PUSH_ALLOWED = "push_allowed"
DEVELOPER, GUEST, MINIMAL_ACCESS = 30, 10, 5


class Response(NamedTuple):
    """An API answer; status 0 = no HTTP response, body None = not JSON, next_url = the
    `rel="next"` link or None."""
    status: int
    body: Any
    text: str
    next_url: Optional[str]


NO_ANSWER = Response(0, None, "", None)


def _json(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return None


def _next_url(link: Optional[str]) -> Optional[str]:
    """The `rel="next"` URL of a Link header that lists prev, next, first and last."""
    for part in (link or "").split(","):
        url, _, params = part.partition(";")
        if 'rel="next"' in params:
            return url.strip().strip("<>")
    return None


# Numeric only: a name such as localhost goes through the resolver, which may map it elsewhere.
LOOPBACK = ("127.0.0.1", "::1")


def carries_token(url: str) -> bool:
    """Whether a token may be sent to `url`: a URL with a host and a valid port, over https, or over
    plain http only on the loopback, which no network carries."""
    try:
        parts = urllib.parse.urlsplit(url)
        parts.port
    except ValueError:
        return False
    return bool(parts.hostname) and (
        parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in LOOPBACK))


def tls_context(ca_file: Optional[str]) -> ssl.SSLContext:
    """The system trust store plus `ca_file`, the CA the runner trusts for the GitLab server
    (CI_SERVER_TLS_CA_FILE): a private CA is unknown to the job image."""
    context = ssl.create_default_context()
    if ca_file:
        context.load_verify_locations(cafile=ca_file)
    return context


@functools.lru_cache(maxsize=None)
def opener(direct: bool = False) -> urllib.request.OpenerDirector:
    """The opener of every GitLab API client of the validator, built at the first request: it
    never follows a redirect and trusts the runner's CA for the GitLab server. A CA file that
    cannot be loaded raises OSError naming the variable, for the command that needs the API only.
    A `direct` one ignores the proxies of the environment."""
    ca_file = os.environ.get("CI_SERVER_TLS_CA_FILE")
    try:
        context = tls_context(ca_file)
    except OSError as e:
        raise OSError(f"CI_SERVER_TLS_CA_FILE {ca_file}: {e}") from e
    handlers = [H.NoRedirect, urllib.request.HTTPSHandler(context=context)]
    return urllib.request.build_opener(*handlers, *([urllib.request.ProxyHandler({})] if direct else []))


def opener_for(url: str) -> urllib.request.OpenerDirector:
    """The opener for a request to `url`: plain http, which `carries_token` allows only on the
    loopback, goes there directly, because a proxy would carry the token over the network in
    clear text; https keeps the proxies of the environment."""
    return opener(direct=urllib.parse.urlsplit(url).scheme == "http")


def api_get(api_url: str, token: str, path: str) -> Response:
    """GET <api_url>/<path> with PRIVATE-TOKEN; HTTP errors and redirects are answers too, a
    failed connection or a broken HTTP answer is status 0."""
    request = urllib.request.Request(f"{api_url}/{path}", headers={"PRIVATE-TOKEN": token})
    try:
        with opener_for(request.full_url).open(request, timeout=30) as r:
            text = r.read().decode("utf-8", errors="replace")
            return Response(r.status, _json(text), text, _next_url(r.headers.get("Link")))
    except urllib.error.HTTPError as e:
        e.close()  # the body is never needed, and reading it could fail after the status arrived
        return Response(e.code, None, "", None)
    except (OSError, http.client.HTTPException):
        return NO_ANSWER


def _readable_list(r: Response) -> bool:
    return r.status == 200 and isinstance(r.body, list)


def _typed(item: Any, fields: Dict[str, type]) -> bool:
    """An object whose `fields` hold values of the given types."""
    return isinstance(item, dict) and all(isinstance(item.get(k), t) for k, t in fields.items())


def _object(r: Response, **fields: type) -> Optional[Dict[str, Any]]:
    """The body of a 200 object answer that has `fields` of the given types, else None."""
    return r.body if r.status == 200 and _typed(r.body, fields) else None


def _items(r: Response, **fields: type) -> Optional[List[Dict[str, Any]]]:
    """The items of a 200 list answer when every one has `fields` of the given types, else None."""
    return r.body if _readable_list(r) and all(_typed(i, fields) for i in r.body) else None


def _same_url(link: urllib.parse.SplitResult, url: str) -> bool:
    """`link` names `url`, percent-encoding aside."""
    unquote = urllib.parse.unquote
    return unquote(urllib.parse.urlunsplit(link)) == unquote(url)


def pages(get: Callable[[str], Response], api_url: str, path: str) -> Iterator[Response]:
    """Each page of the list at `path`, following `rel="next"`; stops after a page that is not
    a 200 list. Only the query of a next link is used, at the list's own path: a link to another
    URL (another host or endpoint, dot segments), or back to a page already read, is never
    requested and yields NO_ANSWER."""
    endpoint = path.split("?")[0]
    page, seen = get(path), {path}
    yield page
    while _readable_list(page) and page.next_url:
        try:
            link = urllib.parse.urlsplit(page.next_url)
        except ValueError:
            link = None
        if link is None or not _same_url(link._replace(query=""), f"{api_url}/{endpoint}"):
            yield NO_ANSWER
            return
        path = f"{endpoint}?{link.query}"
        if path in seen:
            yield NO_ANSWER
            return
        page = get(path)
        seen.add(path)
        yield page


def read_list(get: Callable[[str], Response], api_url: str, path: str) -> Optional[List[Any]]:
    """The items of every page of the list at `path`, or None when a page is unreadable."""
    items: List[Any] = []
    for page in pages(get, api_url, path):
        if not _readable_list(page):
            return None
        items += page.body
    return items


def _matches(name: str, branch: str) -> bool:
    """A protected branch name matches with `*` as any characters, `/` included; the rest is
    literal and case-sensitive."""
    pattern = ".*".join(re.escape(piece) for piece in name.split("*"))
    return re.fullmatch(pattern, branch, re.DOTALL) is not None


def matching_rules(rules: List[Dict[str, Any]], branch: str) -> List[Dict[str, Any]]:
    """The rules whose name matches `branch`."""
    return [r for r in rules if _matches(r["name"], branch)]


def _no_push(rule: Dict[str, Any]) -> bool:
    levels = rule.get("push_access_levels")
    return isinstance(levels, list) and bool(levels) and all(
        isinstance(level, dict) and level.get("access_level") == 0 for level in levels)


def pushing_rules(rules: List[Dict[str, Any]]) -> List[str]:
    """Names of the rules that allow a direct push: only a non-empty list of No one (0) proves
    that nobody pushes."""
    return [r["name"] for r in rules if not _no_push(r)]


def _valid_rule(rule: Any) -> bool:
    """A rule with a name and, when present, a boolean approval field (a missing one is false)."""
    return _typed(rule, {"name": str}) and isinstance(
        rule.get("code_owner_approval_required", False), bool)


def probe_verdict(rules: Optional[List[Dict[str, Any]]], branch: str) -> str:
    """ENFORCED when a matching rule requires code owner approval and none allows a direct push;
    PUSH_ALLOWED when one does; NOT_ENFORCED when the whole list proves no requirement (a missing
    key is no requirement, D13.5); UNKNOWN when the list is unreadable or a rule lacks the fields
    the verdict reads (D10)."""
    if rules is None or not all(_valid_rule(r) for r in rules):
        return UNKNOWN
    matching = matching_rules(rules, branch)
    if not any(r.get("code_owner_approval_required") is True for r in matching):
        return NOT_ENFORCED
    return PUSH_ALLOWED if pushing_rules(matching) else ENFORCED


# --- Handles (D13.8) --------------------------------------------------------------------
class MemberProblem(NamedTuple):
    """Why a handle of the block is not confirmed to approve: an error proves it cannot, a
    warning means the host's answers do not settle it."""
    handle: str
    severity: str
    message: str


def _warning(handle: str, message: str) -> MemberProblem:
    return MemberProblem(handle, "warning", message)


def _error(handle: str, message: str) -> MemberProblem:
    return MemberProblem(handle, "error", message)


def _quote(name: str) -> str:
    return urllib.parse.quote(name, safe="")


def _forbidden_suffix(name: str) -> bool:
    """GitLab forbids `.git` and `.atom` at the end of a username or a group path."""
    return any(part.lower().endswith((".git", ".atom")) for part in name.split("/"))


def _approves_by_custom_role(member: Dict[str, Any]) -> bool:
    """A custom role (Ultimate) that grants the permission to approve merge requests, which makes
    a member from Guest up an eligible code owner (EE trials of 2026-12-15 and 2026-12-17, tested
    with Guest, Planner and Reporter as base roles; GitLab EE 19.6.2 refused a Minimal Access base)."""
    role = member.get("member_role")
    return (member["access_level"] >= GUEST and isinstance(role, dict)
            and role.get("admin_merge_request") is True)


def user_problem(handle: str, user_id: int, project_id: Any,
                 get: Callable[[str], Response]) -> Optional[MemberProblem]:
    """None when user `user_id` can approve in the project: Developer or higher, or a custom role
    that grants `admin_merge_request`, an active account and an active membership."""
    member = get(f"projects/{project_id}/members/all/{user_id}")
    if member.status == 404:
        return _warning(handle, f"{handle} is not shown as a member of the project (HTTP 404); "
                                "the token may not see every member")
    body = _object(member, access_level=int, state=str)
    if body is None:
        return _warning(handle, f"could not read the membership of {handle} (HTTP {member.status})")
    level, state = body["access_level"], body["state"]
    if level < DEVELOPER and not _approves_by_custom_role(body):
        return _error(handle, f"{handle} has access level {level}, below Developer ({DEVELOPER}), "
                              "and has no custom role from Guest up that approves (Ultimate), so it "
                              "cannot approve as a code owner")
    if state != "active":
        return _error(handle, f"{handle}: the account state is {state!r}, not active")
    answer = get(f"projects/{project_id}/members/all?user_ids={user_id}&state=active")
    active = _items(answer, id=int)
    if active is None:
        return _warning(handle, f"could not read the active memberships of {handle} "
                                f"(HTTP {answer.status})")
    if user_id not in [m["id"] for m in active]:
        return _error(handle, f"{handle}: the membership in the project is not active")
    return None


def valid_project(body: Any) -> bool:
    """A project answer with the fields the group checks read."""
    return _typed(body, {"id": int, "path_with_namespace": str, "shared_with_groups": list}) and all(
        _typed(g, {"group_full_path": str, "group_access_level": int})
        for g in body["shared_with_groups"])


def _active_member(member: Dict[str, Any]) -> bool:
    """An active account whose direct membership is active; GitLab EE reports a membership that
    awaits approval as `membership_state`, which CE does not send."""
    return member["state"] == "active" and member.get("membership_state", "active") == "active"


def _code_owner_member(member: Dict[str, Any]) -> bool:
    """A member GitLab counts among the group's users for Code Owners: EE leaves out Minimal
    Access, whatever the user's role on the project."""
    return member["access_level"] != MINIMAL_ACCESS


def _eligible(name: str, project: Dict[str, Any]) -> bool:
    """The project's group or an ancestor, or a group shared with the project as Developer or
    higher; GitLab paths compare ignoring case."""
    lowered = name.lower()
    return (project["path_with_namespace"].lower().startswith(lowered + "/")
            or any(g["group_full_path"].lower() == lowered and g["group_access_level"] >= DEVELOPER
                   for g in project["shared_with_groups"]))


def group_problem(handle: str, name: str, project: Dict[str, Any], get: Callable[[str], Response],
                  api_url: str) -> Optional[MemberProblem]:
    """None when group `name` is eligible and an active direct member can approve; the list is
    read for every group, because one without an active member supplies no approver."""
    if re.fullmatch(r"[0-9]+", name):
        return _warning(handle, f"GitLab reads the all-digit path of {handle} as a group id, so "
                                "the members of that group cannot be checked")
    eligible, seen_active = _eligible(name, project), False
    for page in pages(get, api_url, f"groups/{_quote(name)}/members?per_page=100"):
        members = _items(page, id=int, state=str, access_level=int)
        if members is None:
            return _warning(handle, f"could not read the member list of group {handle} "
                                    f"(HTTP {page.status})")
        for member in members:
            if not _active_member(member):
                continue
            seen_active = True
            if not eligible:
                return _warning(handle, f"could not confirm that group {handle} may own code in "
                                        "the project: it is neither the project's group or an "
                                        "ancestor nor shared with the project as Developer or higher")
            if _code_owner_member(member) and user_problem(handle, member["id"], project["id"],
                                                           get) is None:
                return None
    if not seen_active:
        return _error(handle, f"group {handle} has no active direct member, so it supplies no "
                              "approver")
    return _warning(handle, f"no direct member of group {handle} could be confirmed as able to "
                            "approve")


def _handle_problem(handle: str, project: Dict[str, Any], get: Callable[[str], Response],
                    api_url: str) -> Optional[MemberProblem]:
    name = handle[1:]
    if _forbidden_suffix(name):
        return _warning(handle, f"{handle} ends in .git or .atom, which GitLab does not allow in a "
                                "username or group path; GitLab may read it as another name")
    if "/" in name:
        return group_problem(handle, name, project, get, api_url)
    lookup = get(f"users?username={_quote(name)}")
    found = _items(lookup, id=int, username=str)
    if found is None:
        return _warning(handle, f"could not look up {handle} as a user (HTTP {lookup.status})")
    users = [u for u in found if u["username"].lower() == name.lower()]
    if users:
        return user_problem(handle, users[0]["id"], project["id"], get)
    return group_problem(handle, name, project, get, api_url)


def check_members(handles: List[str], project: Dict[str, Any], get: Callable[[str], Response],
                  api_url: str) -> List[MemberProblem]:
    """At most one problem per handle, in order; a handle that can approve has none (D13.8)."""
    problems = [_handle_problem(h, project, get, api_url) for h in handles]
    return [p for p in problems if p is not None]


def branch_files(get: Callable[[str], Response], project_id: Any, branch: str,
                 paths: Tuple[str, ...]) -> List[Optional[str]]:
    """The text of each of `paths` on `branch`, all read at the branch's commit id, because a bare
    name could resolve to a tag of the same name (D13.5); None for a file not read with a 200."""
    head = _object(get(f"projects/{project_id}/repository/branches/{_quote(branch)}"), commit=dict)
    if head is None or not isinstance(head["commit"].get("id"), str):
        return [None] * len(paths)
    sha = _quote(head["commit"]["id"])
    raws = [get(f"projects/{project_id}/repository/files/{_quote(p)}/raw?ref={sha}") for p in paths]
    return [raw.text if raw.status == 200 else None for raw in raws]
