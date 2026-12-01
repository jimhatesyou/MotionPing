"""Run from outside the application folder after GUI exit; restore old code on failure."""
import sys, os, shutil, subprocess, time, ctypes, traceback
from pathlib import Path

def main():
    root, payload, oldpid, logpath = Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]),Path(sys.argv[4])
    logpath.parent.mkdir(parents=True,exist_ok=True)
    with logpath.open('w',encoding='utf8') as log:
        if sys.platform=='win32':
            k=ctypes.windll.kernel32; k.OpenProcess.restype=ctypes.c_void_p; k.OpenProcess.argtypes=[ctypes.c_ulong,ctypes.c_int,ctypes.c_ulong]; k.WaitForSingleObject.argtypes=[ctypes.c_void_p,ctypes.c_ulong]; k.CloseHandle.argtypes=[ctypes.c_void_p]
            h=k.OpenProcess(0x00100000,False,oldpid)
            if h:
                status=k.WaitForSingleObject(h,30000); k.CloseHandle(h)
                if status!=0: log.write('Application did not exit; update cancelled.\n'); return
        backup=payload.parent/'backup'; backup.mkdir(exist_ok=True)
        py=root/'.venv'/'Scripts'/'python.exe'; pyw=py.with_name('pythonw.exe')
        names=[p.name for p in payload.iterdir() if p.is_file()]; installed=[]
        try:
            for name in names:
                if (root/name).exists(): shutil.copy2(root/name,backup/name)
            for name in names:
                installed.append(name); shutil.copy2(payload/name,root/name)
            if not (backup/'requirements.txt').exists() or (backup/'requirements.txt').read_bytes()!=(root/'requirements.txt').read_bytes():
                subprocess.run([str(py),'-m','pip','install','-r',str(root/'requirements.txt')],stdout=log,stderr=subprocess.STDOUT,check=True,timeout=600)
            subprocess.run([str(py),'-m','compileall','-q',*[str(root/name) for name in names if name.endswith('.py')]],stdout=log,stderr=subprocess.STDOUT,check=True)
            subprocess.run([str(py),'-c','import PySide6.QtWidgets, PySide6.QtMultimedia, cv2, av, winrt.windows.media.control'],stdout=log,stderr=subprocess.STDOUT,check=True,timeout=60)
            log.write('Update installed.\n')
        except Exception:
            log.write(traceback.format_exc()); log.write('Restoring previous source files.\n')
            for name in installed:
                if (backup/name).exists(): shutil.copy2(backup/name,root/name)
                else: (root/name).unlink(missing_ok=True)
            if (backup/'requirements.txt').exists():
                try: subprocess.run([str(py),'-m','pip','install','-r',str(root/'requirements.txt')],stdout=log,stderr=subprocess.STDOUT,timeout=600)
                except Exception: log.write('Dependency restore incomplete; rerun Setup.cmd.\n')
        subprocess.Popen([str(pyw),str(root/'app.py')],cwd=root)
if __name__=='__main__': main()
