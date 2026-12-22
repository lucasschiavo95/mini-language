"""Linux Docker smoke tests. Build mini-sandbox:2.0 before running."""
import subprocess
from pathlib import Path

from tools.sandbox_run import docker_command, sandbox_flags

ROOT = Path(__file__).resolve().parents[1]


def main():
    good = subprocess.run(docker_command(ROOT / "sandbox/examples/hello.mini"),
                          capture_output=True, text=True, timeout=60)
    if good.returncode or "Mini isolado" not in good.stdout:
        raise RuntimeError(f"Falha no script permitido: {good.stderr}")
    denied = subprocess.run(docker_command(ROOT / "sandbox/examples/forbidden.mini"),
                            capture_output=True, text=True, timeout=60)
    if denied.returncode == 0 or "Permissão" not in denied.stderr:
        raise RuntimeError(f"Política não negou rede: {denied.stdout} {denied.stderr}")
    probe = """import os, socket
assert os.getuid() != 0
assert os.statvfs('/').f_flag & os.ST_RDONLY
assert {name for _, name in socket.if_nameindex()} <= {'lo'}
try:
    open('/etc/mini-write-test', 'w')
except OSError:
    pass
else:
    raise AssertionError('root filesystem gravável')
with open('/tmp/mini-write-test', 'w') as f:
    f.write('ok')
"""
    subprocess.run(["docker", "run", *sandbox_flags(), "--entrypoint", "python",
                    "mini-sandbox:2.0", "-I", "-c", probe], check=True, timeout=60)
    print("Isolamento Linux verificado")


if __name__ == "__main__":
    main()
