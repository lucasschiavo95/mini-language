"""Compatibility launcher for tools.bench."""
if __name__ == "__main__":
    import runpy
    runpy.run_module("tools.bench", run_name="__main__")
else:
    from tools.bench import *
