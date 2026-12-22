"""Local package registry and client for single-file Mini modules."""
import argparse
import hmac
import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.ast_nodes import Function, Import
from mini_runtime.tooling.package_lock import read_manifest, write_lock, write_manifest
from mini_runtime.tooling.package_metadata import digest, parse_dependencies, valid_release
from mini_runtime.tooling.packages import package_add

MAX_PACKAGE = 1_000_000
MAX_PACKAGES = 128
MAX_DEPTH = 32


def validate(name, version):
    if not valid_release(name, version):
        raise ValueError("Nome ou versão inválidos; use nome e versão como 1.2.3")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_registry(request, timeout=15):
    # Never forward publication credentials to a redirect target.
    return build_opener(NoRedirect()).open(request, timeout=timeout)


def address(base, name, version):
    validate(name, version)
    if not isinstance(base, str):
        raise ValueError("URL de registro inválida")
    parsed = urlparse(base)
    if parsed.scheme not in ("https", "http") or not parsed.netloc:
        raise ValueError("URL de registro inválida")
    if parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("Use HTTPS para registros remotos")
    return base.rstrip("/") + "/packages/" + quote(name) + "/" + quote(version)


def exported_dependencies(headers):
    """Read the dependencies and the optional signature sent with a package."""
    dependencies = parse_dependencies(headers.get("X-Mini-Dependencies", "{}"))
    signature = headers.get("X-Mini-Attestation")
    attestation = json.loads(signature) if signature else None
    return dependencies, attestation


def require_same_dependencies(attestation, dependencies):
    if attestation["dependencies"] != dependencies:
        raise ValueError("Dependências da assinatura divergem")


def store_package(directory, data, dependencies, attestation):
    """Save a new version in one step, so that readers never see part of it."""
    if directory.exists():
        raise FileExistsError(directory)
    directory.parent.mkdir(parents=True, exist_ok=True)
    temporary = directory.parent / f".{directory.name}-{uuid4().hex}"
    temporary.mkdir()
    try:
        (temporary / "package.mini").write_bytes(data)
        (temporary / "sha256").write_text(digest(data), encoding="ascii")
        (temporary / "dependencies.json").write_text(json.dumps(dependencies), encoding="utf-8")
        if attestation:
            (temporary / "attestation.json").write_text(json.dumps(attestation), encoding="utf-8")
        try:
            temporary.rename(directory)
        except OSError:
            if directory.exists():
                raise FileExistsError(directory) from None
            raise
    finally:
        shutil.rmtree(temporary, ignore_errors=True)


def load_package(directory):
    """Return the source and the response headers of a stored version."""
    data = (directory / "package.mini").read_bytes()
    metadata, signature = directory / "dependencies.json", directory / "attestation.json"
    dependencies = parse_dependencies(metadata.read_text(encoding="utf-8")) if metadata.exists() else {}
    headers = {"X-Mini-SHA256": digest(data), "X-Mini-Dependencies": json.dumps(dependencies)}
    if signature.exists():
        headers["X-Mini-Attestation"] = json.dumps(json.loads(signature.read_text(encoding="utf-8")))
    return data, headers


def handler(root, token):
    root = Path(root).resolve()

    class Handler(BaseHTTPRequestHandler):
        def route(self):
            parts = self.path.split("/")
            if len(parts) != 4 or parts[1] != "packages":
                raise ValueError("Rota inválida")
            name, version = parts[2:]
            validate(name, version)
            return root / name / version

        def respond(self, status, body, content_type="application/json", headers=None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            try:
                data, headers = load_package(self.route())
            except (ValueError, OSError):
                self.respond(404, b'{"error":"not found"}')
            else:
                self.respond(200, data, "text/plain; charset=utf-8", headers)

        def do_PUT(self):
            supplied = self.headers.get("Authorization", "")
            if not token or not hmac.compare_digest(supplied, "Bearer " + token):
                self.respond(403, b'{"error":"forbidden"}')
                return
            try:
                self.respond(201, json.dumps({"sha256": self.receive()}).encode())
            except FileExistsError:
                self.respond(409, b'{"error":"version exists"}')
            except (ValueError, OSError):
                self.respond(400, b'{"error":"invalid package"}')

        def receive(self):
            """Validate and store the package in the request body."""
            directory = self.route()
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_PACKAGE:
                raise ValueError("Tamanho inválido")
            dependencies, attestation = exported_dependencies(self.headers)
            if attestation is not None:
                from mini_runtime.tooling.signatures import validate_attestation
                validate_attestation(attestation)
                require_same_dependencies(attestation, dependencies)
            data = self.rfile.read(length)
            if len(data) != length:
                raise ValueError("Download incompleto")
            nodes = parse_source(data.decode("utf-8-sig"))
            if any(not isinstance(node, (Function, Import)) for node in nodes):
                raise ValueError("Pacote deve exportar funções")
            store_package(directory, data, dependencies, attestation)
            return digest(data)

    return Handler


def publish(base, source, version, token, signing_key=None):
    source = Path(source)
    url = address(base, source.stem, version)
    data = source.read_bytes()
    if not token:
        raise ValueError("Defina MINI_REGISTRY_TOKEN para publicar")
    if len(data) > MAX_PACKAGE:
        raise ValueError("Pacote excede 1 MB")
    metadata = source.with_suffix(".mini.json")
    deps = parse_dependencies(metadata.read_text(encoding="utf-8-sig")) if metadata.exists() else {}
    headers = {"Authorization": "Bearer " + token, "X-Mini-Dependencies": json.dumps(deps, ensure_ascii=True)}
    if signing_key:
        from mini_runtime.tooling.signatures import sign
        headers["X-Mini-Attestation"] = json.dumps(sign(signing_key, source.stem, version, digest(data), deps))
    request = Request(url, data=data, method="PUT", headers=headers)
    with open_registry(request) as response:
        return json.loads(response.read())


@dataclass
class Download:
    version: str
    data: bytes
    checksum: str
    dependencies: dict
    attestation: dict | None


def download(base, name, version, root, allow_unsigned):
    """Fetch a package and check its hash and signature."""
    with open_registry(address(base, name, version)) as response:
        expected = response.headers.get("X-Mini-SHA256", "")
        dependencies, attestation = exported_dependencies(response.headers)
        data = response.read(MAX_PACKAGE + 1)
    if len(data) > MAX_PACKAGE or not hmac.compare_digest(digest(data), expected):
        raise ValueError("Hash do pacote baixado não confere")
    if attestation is not None:
        from mini_runtime.tooling.signatures import verify
        verify(root, name, version, expected, attestation)
        require_same_dependencies(attestation, dependencies)
    elif not allow_unsigned:
        raise ValueError("Pacote sem assinatura; use --allow-unsigned somente para registros confiáveis")
    return Download(version, data, expected, dependencies, attestation)


def resolve(base, name, version, root, existing, allow_unsigned):
    """Download a package and its dependencies, with dependencies first."""
    found, visiting, ordered = {}, set(), {}

    def visit(package, requested, depth):
        validate(package, requested)
        if depth > MAX_DEPTH or len(found) >= MAX_PACKAGES:
            raise ValueError("Limite de dependências atingido")
        if package in visiting:
            raise ValueError(f"Dependência circular: {package}")
        if package in found:
            if found[package].version != requested:
                raise ValueError(f"Conflito de versões: {package}")
            return
        installed = existing.get(package)
        if installed and (installed.get("version") != requested or installed.get("registry") != base):
            raise ValueError(f"Conflito de dependência instalada: {package}")
        visiting.add(package)
        item = download(base, package, requested, root, allow_unsigned)
        if installed and installed["sha256"] != item.checksum:
            raise ValueError(f"Hash do pacote {package} diverge")
        found[package] = item
        for child, child_version in item.dependencies.items():
            visit(child, child_version, depth + 1)
        visiting.remove(package)
        ordered[package] = item

    visit(name, version, 0)
    return ordered


def install(base, name, version, root, allow_unsigned=False):
    root = Path(root)
    existing = read_manifest(root)
    packages = resolve(base, name, version, root, existing, allow_unsigned)
    with tempfile.TemporaryDirectory() as temp:
        for package, item in packages.items():
            if package not in existing:
                source = Path(temp) / (package + ".mini")
                source.write_bytes(item.data)
                package_add(source, root)
    manifest = json.loads((root / "mini.json").read_text(encoding="utf-8-sig"))
    for package, item in packages.items():
        proof = {"attestation": item.attestation} if item.attestation else {"unsigned": True}
        manifest["dependencies"][package].update({"version": item.version, "registry": base, **proof})
    write_manifest(root, manifest)
    write_lock(root)
    return packages[name].checksum


def main(argv=None):
    cli = argparse.ArgumentParser(description="Registro de módulos Mini")
    sub = cli.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve")
    serve.add_argument("--directory", required=True)
    serve.add_argument("--port", type=int, default=8765)
    pub = sub.add_parser("publish")
    pub.add_argument("registry")
    pub.add_argument("source")
    pub.add_argument("version")
    pub.add_argument("--signing-key", type=Path)
    get = sub.add_parser("install")
    get.add_argument("registry")
    get.add_argument("name")
    get.add_argument("version")
    get.add_argument("--allow-unsigned", action="store_true")
    args = cli.parse_args(argv)
    try:
        if args.command == "serve":
            token = os.environ.get("MINI_REGISTRY_TOKEN")
            if not token:
                raise ValueError("Defina MINI_REGISTRY_TOKEN antes de iniciar o registro")
            server = ThreadingHTTPServer(("127.0.0.1", args.port), handler(args.directory, token))
            print(f"Registro em http://127.0.0.1:{args.port}", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                server.server_close()
        elif args.command == "publish":
            print(publish(args.registry, args.source, args.version, os.environ.get("MINI_REGISTRY_TOKEN"), args.signing_key))
        else:
            print(install(args.registry, args.name, args.version, Path.cwd(), args.allow_unsigned))
    except (ValueError, OSError) as error:
        cli.exit(1, f"Erro: {error}\n")


if __name__ == "__main__":
    main()
