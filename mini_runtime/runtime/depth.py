"""How many calls and brackets may be one inside another."""
import sys

# Before Python 3.11 each call takes memory of the system, which may not be enough for many of them.
LIGHT_CALLS = sys.version_info >= (3, 11)
MAX_DEPTH = 3000 if LIGHT_CALLS else 200  # Calls of functions.
PYTHON_CALLS = 40_000  # What that many calls need in Python, where one that map makes inside a try takes a dozen.


def allow_depth():
    """Let Python make the calls that the limits of the language accept."""
    if LIGHT_CALLS and sys.getrecursionlimit() < PYTHON_CALLS:
        sys.setrecursionlimit(PYTHON_CALLS)
