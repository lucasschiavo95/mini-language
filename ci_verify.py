"""Compatibility launcher for tools.ci_verify."""
if __name__ == "__main__":
    import runpy
    runpy.run_module("tools.ci_verify", run_name="__main__")
else:
    from tools.ci_verify import *
