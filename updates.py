"""GitHub release updates. No credentials, no git checkout, exact asset and digest."""
import hashlib, json, re, tempfile, urllib.request, zipfile, subprocess, sys, os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from version import VERSION, DEFAULT_REPOSITORY
ASSET='MotionPing.zip'
INSTALLER_LIMIT=600*1024*1024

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

def check(repo):
    repo=repo_name(repo)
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

def prepare(release):
    tag,url,digest=release
    if getattr(sys,'frozen',False):
        return prepare_installer(tag,url,digest)
    raw=fetch(url,32*1024*1024)
    if hashlib.sha256(raw).hexdigest()!=digest: raise ValueError('Release checksum mismatch.')
    root=Path(tempfile.mkdtemp(prefix='MotionPing-update-')); archive=root/'release.zip'; archive.write_bytes(raw)
    stage=root/'payload'; stage.mkdir(); validate_archive(archive,stage,tag)
    return root

def prepare_installer(tag,url,digest):
    # Download to disk with a bounded size; never execute a partial or unverified file.
    import shutil
    root=Path(tempfile.mkdtemp(prefix='MotionPing-update-'))
    target=root/installer_name(tag)
    try:
        req=urllib.request.Request(url,headers={'User-Agent':'MotionPing-Updater','Accept':'application/octet-stream'})
        h=hashlib.sha256(); total=0
        with urllib.request.urlopen(req,timeout=30) as response, target.open('wb') as out:
            while True:
                block=response.read(1024*1024)
                if not block: break
                total+=len(block)
                if total>INSTALLER_LIMIT: raise ValueError('Installer exceeds download limit.')
                h.update(block); out.write(block)
        if h.hexdigest()!=digest: raise ValueError('Release checksum mismatch.')
        with target.open('rb') as f:
            if f.read(2)!=b'MZ': raise ValueError('Release is not a Windows executable.')
        return root
    except Exception:
        shutil.rmtree(root,ignore_errors=True)
        raise

def launch_installer(root,logpath):
    import ctypes
    installers=list(root.glob('MotionPing_Setup_v*.exe'))
    if len(installers)!=1: raise ValueError('Expected exactly one verified installer.')
    args=[str(installers[0]),'/VERYSILENT','/NORESTART','/SP-',
          '/MOTIONPINGUPDATEPID='+str(os.getpid()),'/DIR='+str(Path(sys.executable).parent),
          '/LOG='+str(logpath)]
    # Restore system DLL lookup for an external, non-frozen executable.
    kernel=ctypes.windll.kernel32
    kernel.SetDllDirectoryW(None)
    try: subprocess.Popen(args,cwd=root)
    finally: kernel.SetDllDirectoryW(str(sys._MEIPASS))

class UpdateClient:
    def __init__(self): self.pool=ThreadPoolExecutor(max_workers=1)
    def check(self,repo): return self.pool.submit(check,repo)
    def prepare(self,release): return self.pool.submit(prepare,release)
    def close(self): self.pool.shutdown(wait=False,cancel_futures=True)
