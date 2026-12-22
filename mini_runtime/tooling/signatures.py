"""Optional Ed25519 package attestations. Requires the cryptography package."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path

from mini_runtime.tooling.package_metadata import CHECKSUM, validate_dependencies


def crypto():
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ed25519
        from cryptography.exceptions import InvalidSignature
    except ImportError:
        raise ValueError("Assinaturas exigem o pacote Python cryptography") from None
    return serialization, ed25519, InvalidSignature


def key_id(public):
    serialization, _, _ = crypto()
    raw = public.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return hashlib.sha256(raw).hexdigest()


def payload(name, version, digest, dependencies):
    return json.dumps({"format": 1, "name": name, "version": version, "sha256": digest,
                       "dependencies": dependencies}, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("ascii")


def sign(key_path, name, version, digest, dependencies):
    serialization, ed25519, _ = crypto()
    key = serialization.load_pem_private_key(Path(key_path).read_bytes(), password=None)
    if not isinstance(key, ed25519.Ed25519PrivateKey):
        raise ValueError("A chave deve ser Ed25519")
    signature = key.sign(payload(name, version, digest, dependencies))
    return {"key_id": key_id(key.public_key()), "signature": base64.b64encode(signature).decode("ascii"),
            "dependencies": dependencies}


def validate_attestation(attestation):
    if not isinstance(attestation, dict) or set(attestation) != {"key_id", "signature", "dependencies"}:
        raise ValueError("Assinatura de pacote inválida")
    if not isinstance(attestation["key_id"], str) or not CHECKSUM.fullmatch(attestation["key_id"]):
        raise ValueError("Identificador de chave inválido")
    try:
        raw = base64.b64decode(attestation["signature"], validate=True)
    except (ValueError, TypeError):
        raise ValueError("Assinatura de pacote inválida") from None
    if len(raw) != 64:
        raise ValueError("Assinatura de pacote inválida")
    validate_dependencies(attestation["dependencies"])
    return raw


def verify(root, name, version, digest, attestation):
    raw = validate_attestation(attestation)
    root = Path(root).resolve()
    trust = json.loads((root / "mini.trust.json").read_text(encoding="utf-8-sig"))
    if not isinstance(trust, dict) or not isinstance(trust.get(attestation["key_id"]), str):
        raise ValueError("Chave de assinatura não confiável")
    path = (root / trust[attestation["key_id"]]).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Chave pública deve estar dentro do projeto")
    serialization, ed25519, invalid = crypto()
    public = serialization.load_pem_public_key(path.read_bytes())
    if not isinstance(public, ed25519.Ed25519PublicKey) or key_id(public) != attestation["key_id"]:
        raise ValueError("Chave pública inválida")
    try:
        public.verify(raw, payload(name, version, digest, attestation["dependencies"]))
    except invalid:
        raise ValueError("Assinatura do pacote não confere") from None


def generate(private_path, public_path):
    """Create a key pair without replacing existing files and return its identifier."""
    if public_path.exists():
        raise FileExistsError(f"A chave pública já existe: {public_path}")
    serialization, ed25519, _ = crypto()
    key = ed25519.Ed25519PrivateKey.generate()
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    public = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    fd = os.open(private_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(private)
    with public_path.open("xb") as stream:
        stream.write(public)
    return key_id(key.public_key())


def main():
    cli = argparse.ArgumentParser(description="Gerar chaves Ed25519 para pacotes Mini")
    cli.add_argument("private_key", type=Path)
    cli.add_argument("public_key", type=Path)
    args = cli.parse_args()
    try:
        print(generate(args.private_key, args.public_key))
    except (ValueError, OSError) as error:
        cli.exit(1, f"Erro: {error}\n")


if __name__ == "__main__":
    main()
