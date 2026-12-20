"""Compatibility launcher for tools.sandbox_run."""
if __name__ == "__main__":
    import runpy
    runpy.run_module("tools.sandbox_run", run_name="__main__")
else:
    from tools.sandbox_run import *
