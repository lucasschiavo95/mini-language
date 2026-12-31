"""Capability policies and built-in permission dispatch."""
from dataclasses import dataclass
from mini_runtime.runtime.policy.access import AccessPermissions
from mini_runtime.runtime.policy.config import load_policy_values
from mini_runtime.runtime.policy.files import FilePermissions, real_path
from mini_runtime.runtime.policy.network import NetworkPermissions


def __getattr__(name):
    if name == "CheckedRedirect":
        from mini_runtime.runtime.policy.http import CheckedRedirect
        return CheckedRedirect
    raise AttributeError(name)


@dataclass(frozen=True)
class Policy(FilePermissions, AccessPermissions, NetworkPermissions):
    read: tuple = ()
    write: tuple = ()
    hosts: tuple = ()
    commands: tuple = ()
    libraries: tuple = ()
    env: tuple = ()
    timeout: float = 30.0

    def __post_init__(self):
        # Pin allowed roots when the policy is created.
        for name in ("read", "write"):
            object.__setattr__(self, name, tuple(str(real_path(root)) for root in getattr(self, name)))

    @classmethod
    def load(cls, filename):
        return cls(**load_policy_values(filename))


READ_BUILTINS = {"read_text", "try_read_text", "file_exists", "file_is_file", "list_dir"}
WRITE_BUILTINS = {"write_text", "write_text_atomic", "make_dir"}


def check_builtin(name, args, policy):
    """Deny a built-in the policy does not allow, or return its allowed paths."""
    guarded = name in READ_BUILTINS or name in WRITE_BUILTINS or name in ("copy_file", "move_file", "delete_file", "http_get", "env")
    if not policy or not guarded:
        return None  # glob_files checks each path while it scans the directory.
    if not args or type(args[0]) is not str:
        raise ValueError(f"{name} exige string")
    if name in READ_BUILTINS:
        return policy.path(args[0], "read")
    if name in WRITE_BUILTINS:
        return policy.path(args[0], "write")
    if name == "copy_file":
        return policy.path(args[0], "read"), policy.path(args[1], "write")
    if name == "delete_file":
        return policy.entry(args[0], "write")
    if name == "move_file":
        return policy.entry(args[0], "read", "write"), policy.entry(args[1], "write")
    return policy.url(args[0]) if name == "http_get" else policy.environment(args[0])
