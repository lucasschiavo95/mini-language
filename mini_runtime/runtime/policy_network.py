from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener


class NetworkPermissions:
    def url(self, url):
        parsed = urlsplit(url)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username
                or parsed.password or parsed.hostname.lower() not in self.hosts):
            raise ValueError("Permissão de rede negada")


class CheckedRedirect(HTTPRedirectHandler):
    def __init__(self, policy):
        self.policy = policy

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.policy.url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_url(url, policy=None, timeout=5):
    from urllib.request import urlopen
    if not policy:
        return urlopen(url, timeout=timeout)
    policy.url(url)
    return build_opener(CheckedRedirect(policy)).open(url, timeout=min(timeout, policy.timeout))
