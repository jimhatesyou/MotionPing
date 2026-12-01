"""Build Windows x64 onedir executable and Inno Setup installer. Run on Windows."""
import importlib.metadata as md
import os, shutil, subprocess, sys
from pathlib import Path
from version import VERSION

ROOT=Path(__file__).resolve().parent

def main():
    if sys.platform!='win32' or sys.maxsize<=2**32: raise SystemExit('Use 64-bit Python on Windows.')
    os.chdir(ROOT)
    cmd=[sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onedir','--windowed','--name','MotionPing',
         '--icon','MotionPing.ico','--add-data','chime.wav:.','--collect-all','av',
         '--collect-submodules','winrt','--hidden-import','winrt.windows.media.control',
         '--hidden-import','winrt.windows.foundation','--hidden-import','winrt.windows.foundation.collections',
         '--hidden-import','winrt.windows.media','--hidden-import','winrt.windows.storage.streams','app.py']
    subprocess.run(cmd,check=True)
    bundle=ROOT/'dist'/'MotionPing'
    for name in ('LICENSE','README.md','THIRD_PARTY_NOTICES.md'): shutil.copy2(ROOT/name,bundle/name)
    notices=bundle/'third_party_licenses'; notices.mkdir(exist_ok=True)
    # Preserve available distribution notices and record exact versions for source retrieval.
    versions=[]
    for dist in md.distributions():
        name=dist.metadata.get('Name','unknown'); versions.append(f'{name}=={dist.version}')
        for f in dist.files or []:
            if any(x in f.name.lower() for x in ('license','licence','copying','notice','copyright')):
                if any('.dist-info' in x for x in f.parts):
                    src=Path(dist.locate_file(f))
                    if src.is_file():
                        dest=notices/name/Path(*f.parts[1:]); dest.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src,dest)
    (notices/'versions.txt').write_text('\n'.join(sorted(versions)),encoding='utf8')
    compiler=shutil.which('ISCC.exe') or str(Path(os.environ['ProgramFiles(x86)'])/'Inno Setup 6'/'ISCC.exe')
    subprocess.run([compiler,f'/DAppVersion={VERSION}',str(ROOT/'installer.iss')],check=True)

if __name__=='__main__': main()
