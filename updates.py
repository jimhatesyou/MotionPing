"""GitHub release updates. No credentials, no git checkout, exact asset and digest."""
import hashlib, json, re, tempfile, urllib.request, zipfile, subprocess, sys, os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from version import VERSION, DEFAULT_REPOSITORY
ASSET='MotionPing.zip'
INSTALLER_LIMIT=600*1024*1024
# Keep in sync with SetupMutex in installer.iss.
INSTALLER_MUTEX='MotionPing.Setup.CAAC4902-6F23-4F9F-9836-A90AC45BFA76'

def installer_is_running():
    if sys.platform!='win32': return False
    import ctypes
    from ctypes import wintypes
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.OpenMutexW.argtypes=(wintypes.DWORD,wintypes.BOOL,wintypes.LPCWSTR)
    kernel.OpenMutexW.restype=wintypes.HANDLE
    kernel.CloseHandle.argtypes=(wintypes.HANDLE,)
    kernel.CloseHandle.restype=wintypes.BOOL
    handle=kernel.OpenMutexW(0x00100000,False,INSTALLER_MUTEX)
    if not handle:
        return ctypes.get_last_error()==5  # Setup may be running with different privileges.
    kernel.CloseHandle(handle)
    return True

def installer_name(tag):
    return 'MotionPing_Setup_v'+'.'.join(map(str,version_tuple(tag)))+'.exe'

MANAGED=('app.py','motion.py','stream.py','media.py','updates.py','update_helper.py','version.py','requirements.txt','Setup.cmd','Launch.vbs','Troubleshoot.cmd','chime.wav','README.md','LICENSE')

def version_tuple(s):
    m=re.fullmatch(r'v?(\d+)\.(\d+)\.(\d+)',s)
    if not m: raise ValueError('Only stable vMAJOR.MINOR.PATCH releases are supported.')
    return tuple(map(int,m.groups()))

def repo_name(s):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',s) or any(p in ('.','..') for p in s.split('/')): raise ValueError('Enter GitHub owner/repository.')
    return s

def fetch(url, limit):
    request=urllib.request.Request(url,headers={'User-Agent':'MotionPing-Updater','Accept':'application/vnd.github+json' if 'api.github.com' in url else 'application/octet-stream'})
    with urllib.request.urlopen(request,timeout=20) as r:
        data=r.read(limit+1)
        if len(data)>limit: raise ValueError('Release download is too large.')
        return data

def check():
    repo=DEFAULT_REPOSITORY
    release=json.loads(fetch(f'https://api.github.com/repos/{repo}/releases/latest',2*1024*1024))
    tag=release['tag_name']
    if release.get('draft') or release.get('prerelease') or version_tuple(tag)<=version_tuple(VERSION): return None
    asset=installer_name(tag) if getattr(sys,'frozen',False) else ASSET
    a=next((a for a in release['assets'] if a['name']==asset),None)
    if not a: raise ValueError(f'Release is missing {asset}.')
    digest=a.get('digest') or ''
    if not re.fullmatch('sha256:[a-fA-F0-9]{64}',digest): raise ValueError('Release does not provide a SHA-256 digest.')
    url=a['browser_download_url']
    if not url.startswith(f'https://github.com/{repo}/releases/download/'): # case-insensitive owner/name
        if not url.lower().startswith(f'https://github.com/{repo.lower()}/releases/download/'): raise ValueError('Unexpected asset URL.')
    return (tag,url,digest.split(':')[1].lower())

def validate_archive(path,stage,tag):
    with zipfile.ZipFile(path) as z:
        names=z.namelist()
        if len(names)!=len(set(names)) or set(names)!=set(MANAGED): raise ValueError('Unexpected files in release archive.')
        if sum(i.file_size for i in z.infolist())>32*1024*1024: raise ValueError('Release exceeds unpacked size limit.')
        for name in MANAGED:
            (stage/name).write_bytes(z.read(name))
    match=re.search(r"^VERSION\s*=\s*['\"]([^'\"]+)['\"]",(stage/'version.py').read_text(),re.M)
    if not match or version_tuple(match.group(1))!=version_tuple(tag): raise ValueError('Release version mismatch.')

def report(progress,phase,message='',received=0,total=0):
    if progress is not None: progress((phase,message,received,total))

def download_asset(url,target,limit,digest,progress=None):
    report(progress,'connecting','Connecting to official GitHub release…')
    req=urllib.request.Request(url,headers={'User-Agent':'MotionPing-Updater','Accept':'application/octet-stream'})
    h=hashlib.sha256(); received=0
    with urllib.request.urlopen(req,timeout=30) as response, target.open('wb') as out:
        try: total=max(0,int(getattr(response,'headers',{}).get('Content-Length',0)))
        except (TypeError,ValueError): total=0
        if total>limit: raise ValueError('Release exceeds download limit.')
        report(progress,'download','Downloading '+target.name,0,total)
        while True:
            block=response.read(1024*1024)
            if not block: break
            received+=len(block)
            if received>limit: raise ValueError('Release exceeds download limit.')
            h.update(block); out.write(block)
            report(progress,'download','',received,total)
        if total and received!=total: raise ValueError('Incomplete release download.')
    report(progress,'verify',f'Download complete ({received/1048576:.1f} MiB). Verifying SHA-256…',received,total)
    if h.hexdigest()!=digest: raise ValueError('Release checksum mismatch.')
    report(progress,'verify','SHA-256 checksum verified.')

def prepare(release,progress=None):
    tag,url,digest=release
    if getattr(sys,'frozen',False):
        return prepare_installer(tag,url,digest,progress)
    import shutil
    root=Path(tempfile.mkdtemp(prefix='MotionPing-update-'))
    try:
        archive=root/'release.zip'
        download_asset(url,archive,32*1024*1024,digest,progress)
        report(progress,'verify','Extracting and validating update files…')
        stage=root/'payload'; stage.mkdir(); validate_archive(archive,stage,tag)
        report(progress,'ready','Package and version validated.')
        return root
    except Exception:
        shutil.rmtree(root,ignore_errors=True)
        raise

def prepare_installer(tag,url,digest,progress=None):
    # Download to disk with a bounded size; never execute a partial or unverified file.
    import shutil
    root=Path(tempfile.mkdtemp(prefix='MotionPing-update-'))
    target=root/installer_name(tag)
    try:
        download_asset(url,target,INSTALLER_LIMIT,digest,progress)
        with target.open('rb') as f:
            if f.read(2)!=b'MZ': raise ValueError('Release is not a Windows executable.')
        report(progress,'ready','Windows installer validated.')
        return root
    except Exception:
        shutil.rmtree(root,ignore_errors=True)
        raise

def launch_installer(root,logpath):
    import ctypes
    installers=list(root.glob('MotionPing_Setup_v*.exe'))
    if len(installers)!=1: raise ValueError('Expected exactly one verified installer.')
    args=[str(installers[0]),'/SILENT','/NORESTART','/SP-',
          '/MOTIONPINGUPDATEPID='+str(os.getpid()),'/DIR='+str(Path(sys.executable).parent),
          '/LOG='+str(logpath)]
    # Restore system DLL lookup for an external, non-frozen executable.
    kernel=ctypes.windll.kernel32
    kernel.SetDllDirectoryW(None)
    # The installer and the relaunched application must not inherit the
    # running frozen app's bootloader session.
    env={**os.environ,'PYINSTALLER_RESET_ENVIRONMENT':'1'}
    try: subprocess.Popen(args,cwd=root,env=env)
    finally: kernel.SetDllDirectoryW(str(sys._MEIPASS))

class UpdateClient:
    def __init__(self): self.pool=ThreadPoolExecutor(max_workers=1)
    def check(self): return self.pool.submit(check)
    def prepare(self,release,progress=None): return self.pool.submit(prepare,release,progress)
    def close(self): self.pool.shutdown(wait=False,cancel_futures=True)
