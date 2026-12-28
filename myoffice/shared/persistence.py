"""Atomic writes, retained project revisions and per-workspace instance ownership."""
import ctypes
import hashlib
import json
import os
import shutil
import tempfile
import time
from pathlib import Path


def atomic_bytes(path, data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    handle,name=tempfile.mkstemp(prefix='.'+path.name+'.',suffix='.pending',dir=path.parent)
    temp=Path(name)
    try:
        with os.fdopen(handle,'wb') as stream:
            stream.write(data);stream.flush();os.fsync(stream.fileno())
        os.replace(temp,path)
    finally:
        if temp.exists():temp.unlink()


def json_bytes(value):
    return json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf-8')


def atomic_json(path,value):
    atomic_bytes(path,json_bytes(value))


def retain_previous(path, limit=30):
    path=Path(path)
    if not path.exists():return
    data=path.read_bytes()
    try:json.loads(data)
    except (ValueError,UnicodeError):return
    backup=path.parent/'backups'/path.name
    atomic_bytes(backup,data)
    folder=path.parent/'history'/path.stem
    folder.mkdir(parents=True,exist_ok=True)
    digest=hashlib.sha256(data).hexdigest()[:16]
    if not any(p.name.endswith('-'+digest+path.suffix) for p in folder.glob('*'+path.suffix)):
        atomic_bytes(folder/(str(time.time_ns())+'-'+digest+path.suffix),data)
    history=sorted(folder.glob('*'+path.suffix),key=lambda p:p.name,reverse=True)
    # Only files created by this revision store are pruned, never user directories.
    for old in history[limit:]:
        if old.parent.resolve()==folder.resolve():old.unlink()


def revisions(folder, document_id, suffix='.melidoc'):
    result=[]
    directory=Path(folder)/'history'/document_id
    for p in sorted(directory.glob('*'+suffix),reverse=True):
        try:
            doc=json.loads(p.read_text('utf-8'))
            stamp=int(p.name.split('-',1)[0])/1_000_000_000
            result.append({'key':p.name,'title':doc['title'],'timestamp':stamp,'bytes':p.stat().st_size})
        except (ValueError,OSError,KeyError):continue
    return result


def atomic_pdf(path, renderer):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    handle,name=tempfile.mkstemp(prefix='.'+path.stem+'.',suffix='.pdf',dir=path.parent)
    os.close(handle);temp=Path(name)
    try:
        renderer(temp)
        with temp.open('r+b') as stream:os.fsync(stream.fileno())
        os.replace(temp,path)
    finally:
        if temp.exists():temp.unlink()


class WorkspaceInstance:
    def __init__(self,folder):
        self.folder=Path(folder);self.handle=None;self.owned=True
        self.state=self.folder/'.running.json'
        if os.name=='nt':
            kernel=ctypes.WinDLL('kernel32',use_last_error=True)
            kernel.CreateMutexW.restype=ctypes.c_void_p
            self.handle=kernel.CreateMutexW(None,False,'Local\\MyOffice-'+hashlib.sha256(str(self.folder.resolve()).lower().encode()).hexdigest())
            self.owned=ctypes.get_last_error()!=183
            if self.owned:atomic_json(self.state,{'pid':os.getpid()})
    def focus_existing(self):
        if os.name!='nt':return
        try:pid=json.loads(self.state.read_text('utf-8'))['pid']
        except (OSError,ValueError,KeyError):return
        user=ctypes.windll.user32
        @ctypes.WINFUNCTYPE(ctypes.c_bool,ctypes.c_void_p,ctypes.c_void_p)
        def visit(hwnd,_):
            owner=ctypes.c_ulong();user.GetWindowThreadProcessId(hwnd,ctypes.byref(owner))
            if owner.value==pid and user.IsWindowVisible(hwnd):
                if user.IsIconic(hwnd):user.ShowWindow(hwnd,9)
                user.SetForegroundWindow(hwnd);return False
            return True
        user.EnumWindows(visit,0)
    def close(self):
        if self.handle:
            kernel=ctypes.WinDLL('kernel32',use_last_error=True);kernel.CloseHandle.argtypes=[ctypes.c_void_p];kernel.CloseHandle(self.handle);self.handle=None
        if self.owned:
            try:
                if json.loads(self.state.read_text('utf-8')).get('pid')==os.getpid():self.state.unlink()
            except (OSError,ValueError):pass
