"""Console entry point for installed Mini distributions."""
import runpy
import sys
from pathlib import Path


def main():
    runtime = Path(__file__).resolve().parent
    sys.path.insert(0, str(runtime))
    runpy.run_path(str(runtime / "mini.py"), run_name="__main__")

