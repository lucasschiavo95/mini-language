"""Local package registry and client for single-file Mini modules."""
import argparse
import hashlib
import hmac
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, HTTPRedirectHandler, build_opener


NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
VERSION = re.compile(r"\d+\.\d+\.\d+")
MAX_PACKAGE = 1_000_000


def validate(name, version):
    if (not isinstance(name, str) or not isinstance(version, str)
            or not NAME.fullmatch(name) or not VERSION.fullmatch(version)):
        raise ValueError("Nome ou versão inválidos; use nome e versão como 1.2.3")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_registry(request, timeout=15):
    # Never forward publication credentials to a redirect target.
    return build_opener(NoRedirect()).open(request, timeout=timeout)


def digest(data):
    return hashlib.sha256(data).hexdigest()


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

        def respond(self, status, body, content_type="application/json", checksum=None, dependencies=None, attestation=None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            if checksum:
                self.send_header("X-Mini-SHA256", checksum)
            if dependencies is not None:
                self.send_header("X-Mini-Dependencies", json.dumps(dependencies, ensure_ascii=True))
            if attestation is not None:
                self.send_header("X-Mini-Attestation", json.dumps(attestation, ensure_ascii=True))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            try:
                directory = self.route()
                data = (directory / "package.mini").read_bytes()
                from mini_runtime.tooling.package_metadata import parse_dependencies
                metadata = directory / "dependencies.json"
                deps = parse_dependencies(metadata.read_text(encoding="utf-8")) if metadata.exists() else {}
                signature = directory / "attestation.json"
                attestation = json.loads(signature.read_text(encoding="utf-8")) if signature.exists() else None
                self.respond(200, data, "text/plain; charset=utf-8", digest(data), deps, attestation)
            except (ValueError, OSError):
                self.respond(404, b'{"error":"not found"}')

        def do_PUT(self):
            supplied = self.headers.get("Authorization", "")
            if not token or not hmac.compare_digest(supplied, "Bearer " + token):
                self.respond(403, b'{"error":"forbidden"}')
                return
            try:
                directory = self.route()
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_PACKAGE:
                    raise ValueError("Tamanho inválido")
                from mini_runtime.tooling.package_metadata import parse_dependencies
                deps = parse_dependencies(self.headers.get("X-Mini-Dependencies", "{}"))
                signature = self.headers.get("X-Mini-Attestation")
                attestation = json.loads(signature) if signature else None
                if attestation is not None:
                    from mini_runtime.tooling.signatures import validate_attestation
                    validate_attestation(attestation)
                    if attestation["dependencies"] != deps:
                        raise ValueError("Dependências da assinatura divergem")
                data = self.rfile.read(length)
                if len(data) != length:
                    raise ValueError("Download incompleto")
                from mini_runtime.frontend.compiler import parse_source
                from mini_runtime.frontend.parser import Function, Import
                nodes = parse_source(data.decode("utf-8-sig"))
                if any(not isinstance(n, (Function, Import)) for n in nodes):
                    raise ValueError("Pacote deve exportar funções")
                directory.mkdir(parents=True, exist_ok=False)
                (directory / "package.mini").write_bytes(data)
                (directory / "sha256").write_text(digest(data), encoding="ascii")
                (directory / "dependencies.json").write_text(json.dumps(deps), encoding="utf-8")
                if attestation:
                    (directory / "attestation.json").write_text(json.dumps(attestation), encoding="utf-8")
                self.respond(201, json.dumps({"sha256": digest(data)}).encode())
            except FileExistsError:
                self.respond(409, b'{"error":"version exists"}')
            except (ValueError, OSError, UnicodeError):
                self.respond(400, b'{"error":"invalid package"}')

    return Handler


def publish(base, source, version, token, signing_key=None):
    source = Path(source)
    url = address(base, source.stem, version)
    data = source.read_bytes()
    if not token:
        raise ValueError("Defina MINI_REGISTRY_TOKEN para publicar")
    if len(data) > MAX_PACKAGE:
        raise ValueError("Pacote excede 1 MB")
    from mini_runtime.tooling.package_metadata import parse_dependencies
    metadata = source.with_suffix(".mini.json")
    deps = parse_dependencies(metadata.read_text(encoding="utf-8-sig")) if metadata.exists() else {}
    headers = {"Authorization": "Bearer " + token, "X-Mini-Dependencies": json.dumps(deps, ensure_ascii=True)}
    if signing_key:
        from mini_runtime.tooling.signatures import sign
        headers["X-Mini-Attestation"] = json.dumps(sign(signing_key, source.stem, version, digest(data), deps))
    request = Request(url, data=data, method="PUT", headers=headers)
    with open_registry(request) as response:
        return json.loads(response.read())


def install(base, name, version, root, allow_unsigned=False):
    from mini_runtime.cli import package_add
    from mini_runtime.tooling.package_lock import read_manifest, write_lock
    from mini_runtime.tooling.package_metadata import parse_dependencies
    import tempfile
    root = Path(root)
    existing = read_manifest(root)
    pending, visiting, ordered = {}, set(), []

    def visit(package, requested, depth):
        validate(package, requested)
        if depth > 32 or len(pending) >= 128:
            raise ValueError("Limite de dependências atingido")
        if package in visiting:
            raise ValueError(f"Dependência circular: {package}")
        if package in pending:
            if pending[package][0] != requested:
                raise ValueError(f"Conflito de versões: {package}")
            return
        if package in existing:
            dep = existing[package]
            if dep.get("version") != requested or dep.get("registry") != base:
                raise ValueError(f"Conflito de dependência instalada: {package}")
        visiting.add(package)
        with open_registry(address(base, package, requested)) as response:
            expected = response.headers.get("X-Mini-SHA256", "")
            dependencies = parse_dependencies(response.headers.get("X-Mini-Dependencies", "{}"))
            signature = response.headers.get("X-Mini-Attestation")
            attestation = json.loads(signature) if signature else None
            data = response.read(MAX_PACKAGE + 1)
        if len(data) > MAX_PACKAGE or not hmac.compare_digest(digest(data), expected):
            raise ValueError("Hash do pacote baixado não confere")
        if attestation is not None:
            from mini_runtime.tooling.signatures import verify
            verify(root, package, requested, expected, attestation)
            if attestation["dependencies"] != dependencies:
                raise ValueError("Dependências da assinatura divergem")
        elif not allow_unsigned:
            raise ValueError("Pacote sem assinatura; use --allow-unsigned somente para registros confiáveis")
        if package in existing and existing[package]["sha256"] != expected:
            raise ValueError(f"Hash do pacote {package} diverge")
        pending[package] = (requested, data, expected, attestation)
        for child, child_version in dependencies.items():
            visit(child, child_version, depth + 1)
        visiting.remove(package)
        ordered.append(package)

    visit(name, version, 0)
    with tempfile.TemporaryDirectory() as temp:
        for package in ordered:
            requested, data, checksum, _ = pending[package]
            if package not in existing:
                source = Path(temp) / (package + ".mini")
                source.write_bytes(data)
                package_add(source, root)
    manifest = root / "mini.json"
    data_manifest = json.loads(manifest.read_text(encoding="utf-8-sig"))
    for package, (requested, _, checksum, attestation) in pending.items():
        data_manifest["dependencies"][package].update({"version": requested, "registry": base})
        if attestation:
            data_manifest["dependencies"][package]["attestation"] = attestation
        else:
            data_manifest["dependencies"][package]["unsigned"] = True
    manifest.write_text(json.dumps(data_manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    write_lock(root)
    return pending[name][2]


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
            server.serve_forever()
        elif args.command == "publish":
            print(publish(args.registry, args.source, args.version, os.environ.get("MINI_REGISTRY_TOKEN"), args.signing_key))
        else:
            print(install(args.registry, args.name, args.version, Path.cwd(), args.allow_unsigned))
    except (ValueError, OSError, URLError, HTTPError) as error:
        cli.exit(1, f"Erro: {error}\n")


if __name__ == "__main__":
    main()





