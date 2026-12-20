"""Compatibility launcher for tools.sandbox_smoke."""
if __name__ == "__main__":
    import runpy
    runpy.run_module("tools.sandbox_smoke", run_name="__main__")
else:
    from tools.sandbox_smoke import *
