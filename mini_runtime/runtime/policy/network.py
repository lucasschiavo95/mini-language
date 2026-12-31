"""Network permissions of a policy."""
from urllib.parse import urlsplit

from mini_runtime.runtime.policy.denial import PermissionDenied


class NetworkPermissions:
    def url(self, url):
        parsed = urlsplit(url)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username
                or parsed.password or parsed.hostname.lower() not in self.hosts):
            raise PermissionDenied("rede", parsed.hostname or "endereço sem servidor")
