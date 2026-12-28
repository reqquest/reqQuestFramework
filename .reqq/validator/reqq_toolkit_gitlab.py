# -*- coding: utf-8 -*-
"""
reqq_toolkit_gitlab.py — the GitLab side of the toolkit update (REQQF-ADR-TOOLKIT-100 D5, D7,
D9): find, open, update and close the tracking issue, and open or update the upgrade merge
request. A GitLab runner has no `gh`, so these calls are Python code through `urllib`.

The token goes only into the `PRIVATE-TOKEN` header of requests under the API URL; redirects are
not followed (they would carry it to their target) and no message prints it. GitLab 19.6
documents what this relies on: `labels` on creation creates a missing label, and a `Draft: `
title prefix marks a merge request as a draft, its removal as ready.

The CLI (`issue`, `branch`, `mr`; see --help) serves `.gitlab/ci/requirements-toolkit-update.yml`
and reads the JSON itself, so the job needs no `jq`. `issue` and `branch` act only for
`toolkit.host: gitlab` and their own `toolkit.update_check` level; then, as `mr` always, they
need CI_API_V4_URL, CI_PROJECT_ID and TOOLKIT_UPDATE_TOKEN, also without an update (ADR D9).
Exit codes: 0 done or nothing to do, 1 a GitLab API error or no JSON result from `check`
(`--check-exit` gives the exit code of `check` for the message), 3 a missing variable or one
with whitespace.
"""
import argparse
import http.client
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Sequence

sys.dont_write_bytecode = True  # importing the validator must not leave __pycache__ in adopter repos

import reqq_owners_gitlab as OG  # noqa: E402
import reqq_toolkit_body as B  # noqa: E402

TRACKING_LABEL = "toolkit-update"
DRAFT = "Draft: "

Call = Callable[..., Any]


class GitLabError(Exception):
    """A GitLab answer outside 2xx or not JSON; `status` is its HTTP status, 0 when the
    connection failed or the answer broke off."""

    def __init__(self, method: str, path: str, status: int, message: str):
        super().__init__(f"GitLab API {method} {path}: {status} {message}")
        self.status = status


def _message(text: str) -> str:
    """GitLab's `message` (or `error`) of a JSON error body, else the start of the body."""
    try:
        doc = json.loads(text)
    except ValueError:
        doc = None
    if isinstance(doc, dict) and ("message" in doc or "error" in doc):
        return str(doc.get("message", doc.get("error")))
    return text[:200]


def _error_text(e: urllib.error.HTTPError) -> str:
    """The body of an error answer; one cut short by a proxy still keeps its status."""
    try:
        return e.read().decode("utf-8", errors="replace")
    except (OSError, http.client.HTTPException):
        return ""
    finally:
        e.close()


def api(api_url: str, token: str, method: str, path: str, body: Optional[dict] = None) -> Any:
    """<method> <api_url>/<path> with PRIVATE-TOKEN and a JSON body: the parsed JSON answer, or
    None for an empty one. Any answer outside 2xx, a redirect included, a body that is not JSON,
    a failed connection and a broken answer (status 0) raise GitLabError."""
    headers = {"PRIVATE-TOKEN": token}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(f"{api_url}/{path}", data=data, headers=headers, method=method)
    try:
        with OG.opener_for(request.full_url).open(request, timeout=30) as r:
            status, text = r.status, r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        raise GitLabError(method, path, e.code, _message(_error_text(e)))
    except (OSError, http.client.HTTPException) as e:
        raise GitLabError(method, path, 0, str(e))
    try:
        return json.loads(text) if text else None
    except ValueError:
        raise GitLabError(method, path, status, text[:200])


def client(api_url: str, token: str, project_id: str) -> Call:
    """call(method, path, body=None) for the API paths under projects/<project_id>/."""
    def call(method: str, path: str, body: Optional[dict] = None) -> Any:
        return api(api_url, token, method, f"projects/{project_id}/{path}", body)
    return call


def _first_iid(items: List[dict]) -> Optional[int]:
    return items[0]["iid"] if items else None


def find_tracking_issue(call: Call) -> Optional[int]:
    """The iid of an open issue with the tracking label, or None."""
    query = urllib.parse.urlencode({"labels": TRACKING_LABEL, "state": "opened"})
    return _first_iid(call("GET", f"issues?{query}"))


def inert(text: str) -> str:
    """`text` with a space before each line that starts with `/`. GitLab runs such a line in a
    description created or updated through the API as a quick action, also in what only looks like
    a code block, but never an indented one, and it deletes every CR before it looks, so the CRs go
    first; the space renders the same outside a code block and as one more space inside it (EE
    probes of 2026-12-19)."""
    lines = text.replace("\r", "").split("\n")
    return "\n".join(" " + line if line.startswith("/") else line for line in lines)


def upsert_issue(call: Call, title: str, body: str) -> int:
    """Update the open tracking issue, or open one with the tracking label; its iid. The body is
    sent `inert`."""
    fields = {"title": title, "description": inert(body)}
    iid = find_tracking_issue(call)
    if iid is not None:
        call("PUT", f"issues/{iid}", fields)
        return iid
    return call("POST", "issues", {**fields, "labels": TRACKING_LABEL})["iid"]


def close_issue(call: Call, iid: int, comment: str) -> None:
    """Comment on the issue, then close it."""
    call("POST", f"issues/{iid}/notes", {"body": comment})
    call("PUT", f"issues/{iid}", {"state_event": "close"})


def find_mr(call: Call, branch: str, base: str) -> Optional[int]:
    """The iid of an open merge request from branch into base, or None. A merge request from a
    fork, which may use the same branch name, is not one: its source project differs."""
    query = urllib.parse.urlencode({"source_branch": branch, "target_branch": base,
                                    "state": "opened"})
    return _first_iid([mr for mr in call("GET", f"merge_requests?{query}")
                       if mr["source_project_id"] == mr["target_project_id"]])


def upsert_mr(call: Call, branch: str, base: str, title: str, body: str, draft: bool,
              labels: Sequence[str] = ()) -> int:
    """Update the open merge request from branch into base, or open one; its iid. The title is
    rebuilt each time, so `draft` flips the state both ways. An update only adds labels, so a
    label a human added stays. A new one deletes its branch on merge: the branch names a
    release and is never reused. The body is sent `inert`."""
    fields = {"title": f"{DRAFT}{title}" if draft else title, "description": inert(body)}
    iid = find_mr(call, branch, base)
    if iid is not None:
        if labels:
            fields["add_labels"] = ",".join(labels)
        call("PUT", f"merge_requests/{iid}", fields)
        return iid
    if labels:
        fields["labels"] = ",".join(labels)
    return call("POST", "merge_requests", {"source_branch": branch, "target_branch": base,
                                           **fields, "remove_source_branch": True})["iid"]


# --- CLI --------------------------------------------------------------------------------
_UNSET_HINT = {"TOOLKIT_UPDATE_TOKEN": " — it is Protected with the environment scope "
                                       "reqq-toolkit-update, so the schedule must target a "
                                       "protected branch"}


def _variable(name: str) -> str:
    """A CI variable. A missing one, or one with whitespace (it would break the request header,
    and the error would echo the value), ends the run with exit 3 without printing the value."""
    value = os.environ.get(name, "")
    if not value or any(c.isspace() for c in value):
        reason = "contains whitespace" if value else "is not set" + _UNSET_HINT.get(name, "")
        print(f"error: {name} {reason}", file=sys.stderr)
        raise SystemExit(3)
    return value


def _project() -> Call:
    """The client of the CI project (ADR D9: the job needs it on its own host and level)."""
    return client(_api_url(), _variable("TOOLKIT_UPDATE_TOKEN"), _variable("CI_PROJECT_ID"))


def _api_url() -> str:
    """CI_API_V4_URL, which must be an https URL with a host: the write token never travels in plain
    text. Plain http is accepted only on the loopback, which no network carries."""
    url = _variable("CI_API_V4_URL")
    if not OG.carries_token(url):
        parts = urllib.parse.urlsplit(url)
        print("error: CI_API_V4_URL must be an https:// URL with a host — refusing to send "
              f"TOOLKIT_UPDATE_TOKEN to {parts.scheme}://{parts.hostname}", file=sys.stderr)
        raise SystemExit(3)
    return url


def _load(path: str) -> Dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _load_check(path: str, exit_code: int) -> Dict[str, Any]:
    """The JSON object `check --format json` wrote to `path`. A check that crashed leaves none (an
    empty or cut-off file): the run ends with exit 1, naming the exit code of the check."""
    try:
        with open(path, encoding="utf-8") as f:
            check = json.load(f)
    except ValueError:
        check = None
    if not isinstance(check, dict):
        print(f"error: check --format json exited {exit_code} without a JSON result", file=sys.stderr)
        raise SystemExit(1)
    return check


def _acts(check: Dict[str, Any], level: str) -> bool:
    """The job of `level` acts on this check result; otherwise it says why it does not."""
    if "error" in check:
        reason = f"check returned an error: {check['error']['message']}"
    elif check["host"] != "gitlab":
        reason = f"toolkit.host is {check['host']}, not gitlab"
    elif check["update_check"] != level:
        reason = f"toolkit.update_check is {check['update_check']}, not {level}"
    else:
        return True
    print(f"nothing to do: {reason}", file=sys.stderr)
    return False


def _close_tracking_issue(call: Call, check: Dict[str, Any]) -> None:
    iid = find_tracking_issue(call)
    if iid is not None:
        close_issue(call, iid, f"toolkit.lock is now at v{check['toolkit_version']} — "
                               "no update outstanding, closing.")
        print(f"closed tracking issue #{iid}")
    else:
        print("nothing to do: no update outstanding and no open tracking issue", file=sys.stderr)


def _issue(args: argparse.Namespace) -> None:
    check = _load_check(args.check_json, args.check_exit)
    if not _acts(check, "notify"):
        return
    call = _project()
    if check["has_update"] is None:
        print("nothing to do: the release lookup failed, the tracking issue stays as it is",
              file=sys.stderr)
    elif check["has_update"]:
        title = f"Toolkit update available: {check['toolkit_version']} → {check['latest_version']}"
        print(f"tracking issue #{upsert_issue(call, title, B.build_issue_body(check))}")
    else:
        _close_tracking_issue(call, check)


def _branch(args: argparse.Namespace) -> None:
    check = _load_check(args.check_json, args.check_exit)
    if not _acts(check, "pr"):
        return
    _project()
    if check["has_update"]:
        print(f"toolkit-update/{check['latest_version']}")
    else:
        reason = "the release lookup failed" if check["has_update"] is None else "no update available"
        print(f"nothing to do: {reason}", file=sys.stderr)


def _mr(args: argparse.Namespace) -> None:
    doc = _load(args.upgrade_json)
    iid = upsert_mr(_project(), args.branch, args.base,
                    f"chore(toolkit): upgrade to v{doc['to_version']}", B.build_body(doc),
                    doc["needs_attention"], ["breaking"] if doc["major"] else [])
    print(f"merge request !{iid}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="GitLab issue and merge request of the toolkit update.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, run, help_text in (("issue", _issue, "open, update or close the tracking issue"),
                                 ("branch", _branch, "print the update branch when the pr job acts")):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("check_json", help="output of `reqq_validate.py check --format json`")
        command.add_argument("--check-exit", type=int, default=0,
                             help="exit code of that `check`, named when it left no JSON result")
        command.set_defaults(run=run)
    mr = commands.add_parser("mr", help="open or update the upgrade merge request")
    mr.add_argument("upgrade_json", help="output of `reqq_validate.py upgrade --format json`")
    mr.add_argument("--branch", required=True, help="source branch of the merge request")
    mr.add_argument("--base", required=True, help="target branch of the merge request")
    mr.set_defaults(run=_mr)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = _parser().parse_args(argv)
    try:
        args.run(args)
    except GitLabError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
