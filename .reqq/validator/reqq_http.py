# -*- coding: utf-8 -*-
"""
reqq_http.py — what the API clients of rule V6 share: the redirect guard. Standard library only, so
that the clients import without the validator's libraries (scripts/gitlab-e2e-fixtures.py runs
before they are installed).
"""
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is an answer: following it would send the token to its target. Its
    Location is never parsed, so a malformed one cannot break the answer."""

    def http_error_302(self, *args, **kwargs):
        return None

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302
