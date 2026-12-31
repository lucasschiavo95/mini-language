"""Windows Job Object with kill-on-close and suspended process assignment."""
import ctypes
from ctypes import wintypes
import os

from mini_runtime.lazy import LazyModule

subprocess = LazyModule("subprocess")


class _BasicLimits(ctypes.Structure):
    _fields_ = [("ProcessTime", ctypes.c_longlong), ("JobTime", ctypes.c_longlong),
                ("Flags", wintypes.DWORD), ("MinWorkingSet", ctypes.c_size_t),
                ("MaxWorkingSet", ctypes.c_size_t), ("ActiveProcesses", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("Priority", wintypes.DWORD), ("Scheduling", wintypes.DWORD)]


class _IoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_ulonglong) for name in
                ("ReadOps", "WriteOps", "OtherOps", "ReadBytes", "WriteBytes", "OtherBytes")]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [("Basic", _BasicLimits), ("Io", _IoCounters), ("ProcessMemory", ctypes.c_size_t),
                ("JobMemory", ctypes.c_size_t), ("PeakProcessMemory", ctypes.c_size_t),
                ("PeakJobMemory", ctypes.c_size_t)]


def _kernel():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    kernel.SetInformationJobObject.restype = wintypes.BOOL
    kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel.ResumeThread.argtypes = (wintypes.HANDLE,)
    kernel.ResumeThread.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    return kernel


class WindowsJobProcess:
    def __init__(self, argv, stdout, stderr):
        import _winapi
        import msvcrt

        self.api = _winapi
        self.kernel = kernel = _kernel()
        self.job = kernel.CreateJobObjectW(None, None)
        self.process = None
        if not self.job:
            raise ctypes.WinError(ctypes.get_last_error())
        thread = None
        duplicates = []
        try:
            limits = _ExtendedLimits()
            limits.Basic.Flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not kernel.SetInformationJobObject(self.job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise ctypes.WinError(ctypes.get_last_error())
            current = _winapi.GetCurrentProcess()
            with open(os.devnull, "rb") as stdin:
                for stream in (stdin, stdout, stderr):
                    handle = msvcrt.get_osfhandle(stream.fileno())
                    duplicates.append(_winapi.DuplicateHandle(current, handle, current, 0, True,
                                                             _winapi.DUPLICATE_SAME_ACCESS))
                startup = subprocess.STARTUPINFO()
                startup.dwFlags |= subprocess.STARTF_USESTDHANDLES
                startup.hStdInput, startup.hStdOutput, startup.hStdError = duplicates
                startup.lpAttributeList = {"handle_list": duplicates}
                self.process, thread, _, _ = _winapi.CreateProcess(
                    None, subprocess.list2cmdline(argv), None, None, True, 4, None, None, startup)
            if not kernel.AssignProcessToJobObject(self.job, self.process):
                raise ctypes.WinError(ctypes.get_last_error())
            if kernel.ResumeThread(thread) == 0xffffffff:
                raise ctypes.WinError(ctypes.get_last_error())
        except BaseException:
            if self.process is not None:
                _winapi.TerminateProcess(self.process, 1)
                _winapi.CloseHandle(self.process)
                self.process = None
            kernel.CloseHandle(self.job)
            self.job = None
            raise
        finally:
            if thread is not None:
                _winapi.CloseHandle(thread)
            for handle in duplicates:
                _winapi.CloseHandle(handle)

    def wait(self, timeout):
        result = self.api.WaitForSingleObject(self.process, max(1, int(timeout * 1000)))
        if result == self.api.WAIT_TIMEOUT:
            raise subprocess.TimeoutExpired("process", timeout)
        if result != self.api.WAIT_OBJECT_0:
            raise OSError("Falha ao aguardar processo")
        return self.api.GetExitCodeProcess(self.process)

    def close(self):
        if self.job is not None:
            self.kernel.CloseHandle(self.job)
            self.job = None
        if self.process is not None:
            self.api.WaitForSingleObject(self.process, 2000)
            self.api.CloseHandle(self.process)
            self.process = None
