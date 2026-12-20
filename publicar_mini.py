"""Compatibility launcher for tools.publicar_mini."""
if __name__ == "__main__":
    import runpy
    runpy.run_module("tools.publicar_mini", run_name="__main__")
else:
    from tools.publicar_mini import *
