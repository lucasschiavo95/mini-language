"""Bootstrap for the isolated Linux container."""
import runpy
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
runpy.run_path(str(root / "mini.py"), run_name="__main__")
