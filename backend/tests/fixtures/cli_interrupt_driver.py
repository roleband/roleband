"""Send Ctrl+C in an isolated console after the CLI reaches its stalled peer."""

import ctypes
import json
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

from tracker.platform.windows_process import enter_job

enter_job()

kernel = ctypes.WinDLL("kernel32", use_last_error=True)
user = ctypes.WinDLL("user32", use_last_error=True)
handler_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)
kernel.SetConsoleCtrlHandler.argtypes = [handler_type, wintypes.BOOL]
kernel.GetConsoleWindow.restype = wintypes.HWND
user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
kernel.FreeConsole()
if not kernel.AllocConsole():
    raise ctypes.WinError(ctypes.get_last_error())
user.ShowWindow(kernel.GetConsoleWindow(), 0)
handler = handler_type(lambda _: True)
if not kernel.SetConsoleCtrlHandler(handler, True):
    raise ctypes.WinError(ctypes.get_last_error())
process = subprocess.Popen([sys.executable, "-m", "tracker.cli", "status", "--json", "--timeout", "30s"],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
try:
    deadline = time.monotonic() + 10
    while not Path(sys.argv[1]).exists() and process.poll() is None and time.monotonic() < deadline:
        time.sleep(0.01)
    if not Path(sys.argv[1]).exists():
        raise RuntimeError("The CLI did not reach its peer")
    time.sleep(0.15)
    began = time.monotonic()
    if not kernel.GenerateConsoleCtrlEvent(0, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    output, error = process.communicate(timeout=3)
    print(json.dumps({"code": process.returncode, "stdout": output.decode("utf-8"),
                      "stderr": error.decode("utf-8"), "seconds": time.monotonic() - began}))
finally:
    if process.poll() is None:
        process.kill()
        process.wait(timeout=10)
