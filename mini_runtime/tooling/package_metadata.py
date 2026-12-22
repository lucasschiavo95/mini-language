"""Package names, exact versions, checksums and dependency metadata."""
import hashlib
import json
import re

NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
VERSION = re.compile(r"\d+\.\d+\.\d+")
CHECKSUM = re.compile(r"[0-9a-f]{64}")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def valid_release(name, version):
    return (isinstance(name, str) and isinstance(version, str)
            and NAME.fullmatch(name) is not None and VERSION.fullmatch(version) is not None)


def validate_dependencies(data):
    if not isinstance(data, dict) or len(data) > 128:
        raise ValueError("Dependências de pacote inválidas")
    if not all(valid_release(name, version) for name, version in data.items()):
        raise ValueError("Dependência exige nome e versão exata")
    return data


def parse_dependencies(text):
    if len(text) > 16384:
        raise ValueError("Metadados de dependências excedem o limite")
    return validate_dependencies(json.loads(text))
