"""Registry dependency metadata with exact semantic versions."""
import json
import re

NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
VERSION = re.compile(r"\d+\.\d+\.\d+")


def validate_dependencies(data):
    if not isinstance(data, dict) or len(data) > 128:
        raise ValueError("Dependências de pacote inválidas")
    for name, version in data.items():
        if not isinstance(name, str) or not NAME.fullmatch(name) or not isinstance(version, str) or not VERSION.fullmatch(version):
            raise ValueError("Dependência exige nome e versão exata")
    return data


def parse_dependencies(text):
    if len(text) > 16384:
        raise ValueError("Metadados de dependências excedem o limite")
    return validate_dependencies(json.loads(text))

