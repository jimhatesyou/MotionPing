import threading, time
from urllib.parse import urlsplit,urlunsplit,parse_qsl,urlencode

def candidates(url, allow_plain=False):
    parts=urlsplit(url)
    out=[(url,'Original stream')]
    if parts.scheme.lower()=='rtsps':
        query=urlencode([(k,v) for k,v in parse_qsl(parts.query,keep_blank_values=True) if k.lower()!='enablesrtp'])
        clean=urlunsplit(parts._replace(query=query))
        if clean!=url: out.append((clean,'TLS stream (TCP)'))
        if allow_plain and parts.port==7441 and not parts.username:
            host=parts.hostname or ''
            if ':' in host: host='['+host+']'
            out.append((urlunsplit(parts._replace(scheme='rtsp',netloc=host+':7447',query=query)),'Local RTSP (unencrypted)'))
    return out

class Stream:
    def __init__(self,url,allow_plain=False):
        self.url=url; self.allow_plain=allow_plain
        self.stop=threading.Event(); self.lock=threading.Lock()
        self.latest=None; self.seq=0; self.status='Connecting…'; self.mode=''
        self.thread=threading.Thread(target=self.run,daemon=True); self.thread.start()
    def set_status(self,status,mode=''):
        with self.lock: self.status=status; self.mode=mode
    def snapshot(self):
        with self.lock: return self.latest,self.seq,self.status,self.mode
    def run(self):
        import av
        av.logging.set_level(av.logging.PANIC)
        while not self.stop.is_set():
            for url,mode in candidates(self.url,self.allow_plain):
                if self.stop.is_set(): return
                self.set_status('Connecting…',mode)
                try:
                    with av.open(url,mode='r',options={'rtsp_transport':'tcp'},timeout=(6.,6.)) as src:
                        video=src.streams.video[0]
                        video.thread_type='AUTO'
                        last=0.
                        for frame in src.decode(video):
                            if self.stop.is_set(): return
                            now=time.monotonic()
                            if now-last<.065: continue
                            img=frame.to_ndarray(format='bgr24'); last=now
                            with self.lock:
                                self.latest=(img,now); self.seq+=1; self.status='Live'; self.mode=mode
                except Exception:
                    # Decoder errors can contain the private stream URL; do not log them.
                    pass
                with self.lock: self.latest=None
            self.set_status('Reconnecting…')
            self.stop.wait(3)
    def close(self): self.stop.set()

# Optional event capture, using the same decoded frames as motion detection.
# No continuous disk recording, no extra stream or camera credentials.
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from bisect import bisect_right
import hashlib, math, re, uuid, os, shutil
import cv2
import numpy as np

CAPTURE_FPS=8
CLIP_LIMIT=10.0
MAX_CLIP_LIMIT=60
MAX_TRAILING_CLIPS=4

def normalize_clip_limit(value):
    try: return max(1,min(MAX_CLIP_LIMIT,int(value)))
    except (TypeError,ValueError,OverflowError): return int(CLIP_LIMIT)
MAX_SNAPSHOT_SAMPLES=128

def legacy_capture_folder(root,camera_id):
    return Path(root)/hashlib.sha256(str(camera_id).encode('utf8')).hexdigest()[:16]

def safe_folder_name(name):
    # Windows-invalid characters, reserved device names, trailing dots/spaces.
    safe=re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(name)).strip(' .')[:120].rstrip(' .') or 'Camera'
    if safe.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in '123456789¹²³'),*(f'LPT{i}' for i in '123456789¹²³')}: safe='_'+safe
    return safe

def capture_folder(root,name):
    return Path(root)/safe_folder_name(name)

def capture_subfolder(folder,kind):
    """Keep event media in separate, non-symlink directories."""
    if kind not in ('Snapshot','Video'): raise ValueError('Invalid capture type')
    folder=Path(folder)
    path=folder/kind
    if folder.is_symlink() or path.is_symlink(): raise OSError('Capture folder is a symbolic link')
    return path


def organize_capture_folder(folder):
    """Move existing loose media once, retaining both files on name collisions."""
    folder=Path(folder)
    targets={kind:capture_subfolder(folder,kind) for kind in ('Snapshot','Video')}
    for path in targets.values(): path.mkdir(parents=True,exist_ok=True)
    for source in sorted(folder.iterdir()):
        if source.is_symlink() or not source.is_file(): continue
        if source.name.lower().endswith(('.part.jpg','.part.mp4')): continue
        kind={'.jpg':'Snapshot','.jpeg':'Snapshot','.png':'Snapshot','.mp4':'Video'}.get(source.suffix.lower())
        if kind is None: continue
        target_dir=targets[kind]
        occupied={p.name.casefold() for p in target_dir.iterdir()}
        target=target_dir/source.name; i=2
        while True:
            if target.name.casefold() in occupied:
                target=target_dir/f'{source.stem} ({i}){source.suffix}'; i+=1; continue
            try:
                # Atomic no-overwrite move on filesystems supporting hard links.
                os.link(source,target)
            except FileExistsError:
                occupied.add(target.name.casefold()); continue
            except OSError:
                # Some removable/Windows filesystems lack hard links. Reserve the
                # destination exclusively before copying; keep source on failure.
                try: dst=target.open('xb')
                except FileExistsError:
                    occupied.add(target.name.casefold()); continue
                try:
                    with dst, source.open('rb') as src: shutil.copyfileobj(src,dst)
                    shutil.copystat(source,target)
                except Exception:
                    target.unlink(missing_ok=True); raise
            source.unlink()
            break
    return folder


def assign_capture_folder(root,camera):
    """Move this camera's own legacy/named folder, never merge another camera's files.
    Call at startup or after its pending writes have finished. Persist capture_dir.
    """
    root=Path(root); root.mkdir(parents=True,exist_ok=True)
    previous=camera.get('capture_dir')
    old=root/previous if isinstance(previous,str) and previous==safe_folder_name(previous) else legacy_capture_folder(root,camera['id'])
    if not old.exists():
        legacy=legacy_capture_folder(root,camera['id'])
        if legacy.is_dir(): old=legacy
    if old.is_symlink(): raise OSError('Capture folder is a symbolic link')
    desired=safe_folder_name(camera.get('name','Camera'))[:100].rstrip(' .') or 'Camera'
    # Preserve an allocated suffix for duplicate camera names on restart.
    if old.is_dir() and previous and (previous==desired or camera.get('capture_requested')==desired):
        camera.update(capture_dir=old.name,capture_requested=desired); return organize_capture_folder(old)
    occupied={x.name.casefold():x for x in root.iterdir()}
    target=root/desired; i=2
    while target.name.casefold() in occupied and occupied[target.name.casefold()]!=old:
        target=root/f'{desired} ({i})'; i+=1
    if old.is_dir() and old!=target:
        if old.name.casefold()==target.name.casefold():
            # Case-only rename on case-insensitive filesystems.
            tmp=root/('rename-'+uuid.uuid4().hex); old.rename(tmp)
            try: tmp.rename(target)
            except OSError: tmp.rename(old); raise
        else: old.rename(target)
    elif not old.is_dir(): target.mkdir(exist_ok=False)
    camera.update(capture_dir=target.name,capture_requested=desired)
    return organize_capture_folder(target)

def capture_name(name):
    safe=re.sub(r'[^A-Za-z0-9_-]+','_',str(name)).strip('_')[:48] or 'Camera'
    return datetime.now().strftime('%Y-%m-%d_%H-%M-%S_%f')+'_'+safe+'_'+uuid.uuid4().hex[:8]

def encode_sample(frame):
    h,w=frame.shape[:2]; scale=min(1.,1280/max(h,w))
    if scale<1: frame=cv2.resize(frame,(max(2,round(w*scale)),max(2,round(h*scale))),interpolation=cv2.INTER_AREA)
    ok,buf=cv2.imencode('.jpg',frame,[cv2.IMWRITE_JPEG_QUALITY,88])
    if not ok: raise RuntimeError('Could not encode event frame')
    return buf.tobytes()

def write_snapshot(path,jpeg):
    if path.parent.is_symlink() or path.parent.parent.is_symlink(): raise OSError('Capture folder is a symbolic link')
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.part.jpg')
    try: tmp.write_bytes(jpeg); tmp.replace(path)
    finally: tmp.unlink(missing_ok=True)
    return path

def write_clip(path,samples,duration,limit=CLIP_LIMIT):
    """Resample timestamps at 8 fps, preserving elapsed time (up to the configured limit)."""
    if path.parent.is_symlink() or path.parent.parent.is_symlink(): raise OSError('Capture folder is a symbolic link')
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.part.mp4')
    timestamps=[t for t,_ in samples]
    count=max(1,min(int(normalize_clip_limit(limit)*CAPTURE_FPS),math.ceil(duration*CAPTURE_FPS-1e-9)))
    first=cv2.imdecode(np.frombuffer(samples[0][1],np.uint8),cv2.IMREAD_COLOR)
    if first is None: raise RuntimeError('Invalid capture frame')
    h,w=first.shape[:2]; w=max(2,w-w%2); h=max(2,h-h%2)
    writer=None
    try:
        writer=cv2.VideoWriter(str(tmp),cv2.VideoWriter_fourcc(*'mp4v'),CAPTURE_FPS,(w,h))
        if not writer.isOpened(): raise RuntimeError('MP4 video encoder unavailable')
        last=-1; frame=None
        for i in range(count):
            j=max(0,bisect_right(timestamps,i/CAPTURE_FPS+1e-9)-1)
            if j!=last:
                frame=cv2.imdecode(np.frombuffer(samples[j][1],np.uint8),cv2.IMREAD_COLOR)
                if frame is None: raise RuntimeError('Invalid capture frame')
                if frame.shape[:2]!=(h,w): frame=cv2.resize(frame,(w,h))
                last=j
            writer.write(frame)
        writer.release(); writer=None
        if not tmp.exists() or tmp.stat().st_size==0: raise RuntimeError('MP4 file not written')
        tmp.replace(path)
    finally:
        if writer is not None: writer.release()
        tmp.unlink(missing_ok=True)
    return path

class CaptureWriter:
    """Bound outstanding disk/encoding jobs, including when disk is slow."""
    def __init__(self):
        self.pool=ThreadPoolExecutor(max_workers=2); self.slots=threading.BoundedSemaphore(8)
        self.jobs=set()
        self.jobs_lock=threading.Lock()
    def submit(self,fn,*args):
        if not self.slots.acquire(blocking=False): raise RuntimeError('Capture queue full')
        try: f=self.pool.submit(fn,*args)
        except Exception: self.slots.release(); raise
        with self.jobs_lock: self.jobs.add(f)
        def finished(future):
            with self.jobs_lock: self.jobs.discard(future)
            self.slots.release()
        f.add_done_callback(finished)
        return f
    def has_pending(self):
        with self.jobs_lock: return bool(self.jobs)
    def close(self): self.pool.shutdown(wait=True)

class EventCapture:
    """Record only accepted episodes, including pre-confirmation motion frames.

    Optional fixed-duration clips continue independently after motion stops. A
    bounded number of trailing clips prevents unlimited per-camera buffering.
    Snapshots always represent the midpoint of the accepted motion episode.
    """
    def __init__(self,writer):
        self.writer=writer; self.jobs=[]; self.status='No captures yet'; self.event=None; self.trailing=[]
    def poll(self):
        for f in self.jobs[:]:
            if f.done():
                self.jobs.remove(f)
                try: self.status='Saved '+f.result().suffix.upper().lstrip('.')
                except Exception: self.status='Capture failed (check disk / encoder)'
    def submit(self,fn,*args):
        try: self.jobs.append(self.writer.submit(fn,*args)); self.status='Saving capture…'
        except Exception: self.status='Capture failed (queue busy or unavailable)'
    def sample(self,e,frame,now,active=True):
        t=max(0.,now-e['start'])
        clip=e['video'] and not e['video_done'] and t<e['limit'] and t+1e-8>=e['next_clip']
        snap=active and e['snapshot'] and t+1e-8>=e['next_snap']
        if not (clip or snap): return
        jpeg=encode_sample(frame)
        if clip:
            e['clips'].append((t,jpeg)); e['next_clip']=t+1/CAPTURE_FPS
        if snap:
            e['snaps'].append((t,jpeg))
            if len(e['snaps'])>=MAX_SNAPSHOT_SAMPLES:
                e['snaps']=e['snaps'][::2]; e['snap_step']*=2
            e['next_snap']=t+e['snap_step']
    def video(self,e,duration):
        if e['video_done'] or not e['video']: return
        e['video_done']=True
        if e['clips']:
            args=(e['path'].parent/'Video'/(e['path'].name+'.mp4'),tuple(e['clips']),min(e['limit'],max(0.,duration)))
            self.submit(write_clip,*args,*(() if e['limit']==CLIP_LIMIT else (e['limit'],)))
        e['clips'].clear()
    def finish_event(self,now=None,allow_trailing=False):
        e=self.event; self.event=None
        if e is None or not e['accepted']: return
        end=e['quiet'] if e['quiet'] is not None else e['last_active']
        duration=max(0.,end-e['start'])
        if e['snapshot'] and e['snaps']:
            # Keep the historical video-first ordering when both finish together.
            snapshot=min(e['snaps'],key=lambda s:abs(s[0]-duration/2))[1]
        else: snapshot=None
        if e['video'] and not e['video_done'] and not e['stop_on_quiet']:
            elapsed=max(0.,(now if now is not None else e['last_sample'])-e['start'])
            if allow_trailing and elapsed<e['limit']:
                if len(self.trailing)>=MAX_TRAILING_CLIPS:
                    oldest=self.trailing.pop(0); self.video(oldest,now-oldest['start'])
                self.trailing.append(e)
            else: self.video(e,elapsed)
        else: self.video(e,duration)
        if snapshot is not None: self.submit(write_snapshot,e['path'].parent/'Snapshot'/(e['path'].name+'.jpg'),snapshot)
        e['snaps'].clear(); e['snapshot']=False
    def finish(self):
        self.finish_event()
        for e in self.trailing: self.video(e,e['last_sample']-e['start'])
        self.trailing.clear()
    def observe(self,frame,now,active,accepted,snapshot,video,folder,name,limit=CLIP_LIMIT,stop_on_quiet=True):
        if not (snapshot or video): self.finish(); return
        e=self.event
        if e is not None and e['quiet'] is not None and now-e['quiet']>=1.5:
            self.finish_event(now,allow_trailing=True); e=None
        for trailing in self.trailing[:]:
            trailing['last_sample']=now
            try: self.sample(trailing,frame,now,False)
            except Exception: self.status='Capture failed (frame encoding)'
            if now-trailing['start']>=trailing['limit']:
                self.video(trailing,trailing['limit']); self.trailing.remove(trailing)
        if e is None and active:
            e={'start':now,'last_active':now,'last_sample':now,'quiet':None,'accepted':False,'snapshot':snapshot,'video':video,'video_done':False,'clips':[],'snaps':[],'next_clip':0.,'next_snap':0.,'snap_step':1/CAPTURE_FPS,'path':Path(folder)/capture_name(name),'limit':normalize_clip_limit(limit),'stop_on_quiet':bool(stop_on_quiet)}
            self.event=e
        if e is None: return
        e['last_sample']=now
        if active:
            e['quiet']=None; e['last_active']=now
        elif e['quiet'] is None: e['quiet']=now
        if active or not e['stop_on_quiet']:
            try: self.sample(e,frame,now,active)
            except Exception: self.status='Capture failed (frame encoding)'
        if accepted: e['accepted']=True
        if e['accepted'] and (active or not e['stop_on_quiet']) and now-e['start']>=e['limit']: self.video(e,e['limit'])
