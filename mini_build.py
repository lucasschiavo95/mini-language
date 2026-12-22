"""Dependency-free PEP 517 backend for the Mini package."""
import base64
import csv
import hashlib
import io
import re
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAME = "mini_script_runtime"
VERSION = re.search(r'(?m)^__version__ = "([^"]+)"', (ROOT / "mini_runtime/__init__.py").read_text(encoding="utf-8"))[1]
DIST = f"{NAME}-{VERSION}.dist-info"
METADATA = (
    "Metadata-Version: 2.1\n"
    "Name: mini-script-runtime\n"
    f"Version: {VERSION}\n"
    "Summary: Compilador e máquina virtual Mini para automação\n"
    "License: MIT\n"
    "Requires-Python: >=3.10\n"
    "Provides-Extra: signatures\n"
    'Requires-Dist: cryptography>=41; extra == "signatures"\n'
    "Description-Content-Type: text/markdown\n\n"
)
WHEEL = "Wheel-Version: 1.0\nGenerator: mini_build\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
ENTRY = "[console_scripts]\nmini = mini_runtime.cli:main\n"


def metadata_files():
    return {f"{DIST}/METADATA": (METADATA + (ROOT / "README.md").read_text(encoding="utf-8-sig")).encode(),
            f"{DIST}/WHEEL": WHEEL.encode(), f"{DIST}/entry_points.txt": ENTRY.encode(),
            f"{DIST}/top_level.txt": b"mini_runtime\n"}


def package_files():
    return sorted(p for p in (ROOT / "mini_runtime").rglob("*.py") if "__pycache__" not in p.parts)


def resources():
    patterns = ("*.md", "docs/**/*.md", "examples/**/*.md", "examples/**/*.mini", "examples/**/*.c", "reports/README.md",
                "vscode/*.json", "vscode/*.js", "vscode/syntaxes/*.json")
    return sorted({p for pattern in patterns for p in ROOT.glob(pattern) if p.is_file()})


def prepare_metadata_for_build_wheel(metadata_directory, config_settings=None):
    root = Path(metadata_directory)
    for name, data in metadata_files().items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return DIST


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    entries = metadata_files()
    for path in package_files():
        entries[path.relative_to(ROOT).as_posix()] = path.read_bytes()
    entries[f"{DIST}/licenses/LICENSE"] = (ROOT / "LICENSE").read_bytes()
    for path in resources():
        entries["mini_runtime/resources/" + path.relative_to(ROOT).as_posix()] = path.read_bytes()
    record_name = f"{DIST}/RECORD"
    record = io.StringIO(newline="")
    writer = csv.writer(record, lineterminator="\n")
    for name, data in sorted(entries.items()):
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        writer.writerow((name, "sha256=" + digest, len(data)))
    writer.writerow((record_name, "", ""))
    entries[record_name] = record.getvalue().encode()
    filename = f"{NAME}-{VERSION}-py3-none-any.whl"
    destination = Path(wheel_directory)
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination / filename, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(entries.items()):
            info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)
    return filename


def build_sdist(sdist_directory, config_settings=None):
    filename = f"{NAME}-{VERSION}.tar.gz"
    destination = Path(sdist_directory)
    destination.mkdir(parents=True, exist_ok=True)
    files = set(package_files() + resources())
    for pattern in ("*.py", "*.toml", "*.cmd",
                    "LICENSE", ".gitignore", ".gitattributes", ".dockerignore", ".coveragerc", ".github/workflows/*.yml",
                    "tools/*.py", "tests/**/*.py", "tests/**/*.js", "tests/fixtures/**/*.md", "tests/fixtures/**/*.mini", "tests/fixtures/**/*.mbc", "sandbox/Dockerfile", "sandbox/*.*", "sandbox/examples/*.mini",
                    "reports/benchmarks/*.json", "reports/history/*.json"):
        files.update(ROOT.glob(pattern))
    prefix = f"{NAME}-{VERSION}"
    with tarfile.open(destination / filename, "w:gz") as archive:
        for path in sorted(p for p in files if p.is_file()):
            archive.add(path, arcname=f"{prefix}/{path.relative_to(ROOT).as_posix()}")
        data = METADATA.encode()
        info = tarfile.TarInfo(f"{prefix}/PKG-INFO")
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))
    return filename
