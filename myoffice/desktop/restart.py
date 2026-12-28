"""Restart helper: wait until the old host has released files and its mutex."""
import ctypes
import os
import subprocess
import sys
import time

def wait_process(pid):
    if os.name=='nt':
        kernel=ctypes.WinDLL('kernel32',use_last_error=True);kernel.OpenProcess.restype=ctypes.c_void_p;kernel.CloseHandle.argtypes=[ctypes.c_void_p];kernel.WaitForSingleObject.argtypes=[ctypes.c_void_p,ctypes.c_uint32]
        handle=kernel.OpenProcess(0x00100000,False,int(pid))
        if handle:
            try:kernel.WaitForSingleObject(handle,120000)
            finally:kernel.CloseHandle(handle)
    else:
        for _ in range(120):
            try:os.kill(int(pid),0)
            except OSError:break
            time.sleep(1)

if __name__=='__main__':
    wait_process(sys.argv[1]);subprocess.Popen(sys.argv[2:],close_fds=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
