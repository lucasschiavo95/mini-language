"""HTTP support loaded only when a request is made."""
from urllib.request import HTTPRedirectHandler, build_opener, urlopen


class CheckedRedirect(HTTPRedirectHandler):
    def __init__(self, policy):
        self.policy = policy

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.policy.url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_url(url, policy=None, timeout=5):
    if not policy:
        return urlopen(url, timeout=timeout)
    policy.url(url)
    return build_opener(CheckedRedirect(policy)).open(url, timeout=min(timeout, policy.timeout))
