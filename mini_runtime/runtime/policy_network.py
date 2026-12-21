from urllib.parse import urlsplit


class NetworkPermissions:
    def url(self, url):
        parsed = urlsplit(url)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username
                or parsed.password or parsed.hostname.lower() not in self.hosts):
            raise ValueError("Permissão de rede negada")


def open_url(url, policy=None, timeout=5):
    from mini_runtime.runtime.policy_http import open_url as request
    return request(url, policy, timeout)


def __getattr__(name):
    if name == "CheckedRedirect":
        from mini_runtime.runtime.policy_http import CheckedRedirect
        return CheckedRedirect
    raise AttributeError(name)
