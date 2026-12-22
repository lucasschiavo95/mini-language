"""Network permissions of a policy."""
from urllib.parse import urlsplit


class NetworkPermissions:
    def url(self, url):
        parsed = urlsplit(url)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username
                or parsed.password or parsed.hostname.lower() not in self.hosts):
            raise ValueError("Permissão de rede negada")
