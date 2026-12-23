"""Run commands with the C compiler of an installed Visual Studio."""
import os
from pathlib import Path
import subprocess


def run_with_msvc(command):
    """Run a command line in the developer environment and return its status, or None if there is no compiler."""
    installer = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Visual Studio/Installer/vswhere.exe"
    if os.name != "nt" or not installer.is_file():
        return None
    folder = subprocess.run([str(installer), "-latest", "-products", "*", "-requires",
                             "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"],
                            capture_output=True, text=True, check=True).stdout.strip()
    script = Path(folder) / "Common7/Tools/VsDevCmd.bat"
    if not folder or not script.is_file():
        return None
    return subprocess.call(f'call "{script}" -arch=x64 && {command}', shell=True, executable=os.environ.get("COMSPEC", "cmd.exe"))
