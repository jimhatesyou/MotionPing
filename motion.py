"""Motion-only detector; normalized polygon and timestamp-based alert gating."""
from collections import deque
from concurrent.futures import CancelledError
from math import sqrt
from threading import Event
import cv2
import numpy as np

DETECTION_INTERVALS = (.25, .5, .65, 1., 2., 3., 5., 7.5, 10.)
DEFAULT_INTERVAL = .65

def normalize_interval(value):
    try: value = float(value)
    except (TypeError, ValueError): return DEFAULT_INTERVAL
    return value if value in DETECTION_INTERVALS else DEFAULT_INTERVAL

class MotionDetector:
    def __init__(self):
        self.reset()
    def reset(self):
        self.history = deque()
        self.mask = None
        self.changed = None
        self.key = None
        self.motion_since = None
        self.quiet_since = None
        self.latched = False
        self.last_alert = float('-inf')
    def update(self, frame, points, sensitivity, duration, cooldown, now, interval=DEFAULT_INTERVAL):
        interval=normalize_interval(interval)
        if len(points) < 3:
            return 0., False, False
        h, w = frame.shape[:2]
        scale = min(1., 400 / max(h,w))
        w,h = max(2,round(w*scale)),max(2,round(h*scale))
        key = (w,h,tuple(tuple(p) for p in points),interval)
        if key != self.key:
            self.reset(); self.key = key
            self.mask = np.zeros((h,w),np.uint8)
            xy = np.array([(round(x*(w-1)),round(y*(h-1))) for x,y in points], np.int32)
            cv2.fillPoly(self.mask,[xy],255)
        count = cv2.countNonZero(self.mask)
        if count < 25:
            return 0., False, False
        gray = cv2.cvtColor(cv2.resize(frame,(w,h),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray,(5,5),0)
        if self.history and now-self.history[-1][0]>2:
            self.history.clear(); self.motion_since=None; self.quiet_since=None; self.latched=False
        self.history.append((now,gray))
        while len(self.history)>1 and now-self.history[1][0]>=interval:
            self.history.popleft()
        if now-self.history[0][0]<min(.30,interval):
            return 0.,False,False
        delta = gray.astype(np.int16)-self.history[0][1].astype(np.int16)
        # Remove common brightness drift, not localized object changes.
        vals=delta[self.mask>0]
        median=float(np.median(vals))
        if np.mean(np.abs(vals-median)<10) > .72:
            delta = delta-median
        diff = np.abs(delta)
        pixel_threshold = 36 - .24*float(sensitivity)
        changed = np.uint8(diff >= pixel_threshold)*255
        changed = cv2.bitwise_and(changed,self.mask)
        changed = cv2.morphologyEx(changed,cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
        self.changed=changed
        score=100*cv2.countNonZero(changed)/count
        threshold=8.0-0.065*float(sensitivity) # 1.5–7.94% of zone
        active=score>=threshold
        fire=False
        if active:
            self.quiet_since=None
            if self.motion_since is None: self.motion_since=now
            if not self.latched and now-self.motion_since>=duration and now-self.last_alert>=cooldown:
                self.latched=True; self.last_alert=now; fire=True
        else:
            self.motion_since=None
            if self.quiet_since is None: self.quiet_since=now
            if now-self.quiet_since>=1.5: self.latched=False
        return score,active,fire

# Optional CPU-only smart detection. Model and model cache are separate from source releases.
# YOLOX-s ONNX from OpenCV Zoo (Apache-2.0); see README for provenance.
import hashlib
import urllib.request
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

FULL_FRAME = [[0.,0.],[1.,0.],[1.,1.],[0.,1.]]
MODES = ('all','vehicles','people','both','unknown')
DIRECTION_MODES = ('vehicles','people','both')
DIRECTION_MIN_COSINE = sqrt(.5)  # 45 degrees on either side of the arrow.

def normalize_direction(arrow):
    try:
        points=np.asarray(arrow,dtype=float)
    except (TypeError,ValueError):
        return []
    if (points.shape!=(2,2) or not np.isfinite(points).all()
            or (points<0).any() or (points>1).any()
            or np.linalg.norm(points[1]-points[0])<.03):
        return []
    return points.tolist()
# Recommended starting points, not camera-specific calibration. Timing remains editable when unlocked.
DETECTION_PRESETS = {
    'all': (65, .65, .4, 12),
    'vehicles': (85, 3., .2, 15),
    'people': (85, 1., .2, 10),
    'both': (85, 2., .2, 12),
    'unknown': (65, 1., .4, 12),
}
TUNING_KEYS = ('sensitivity','detection_interval','duration','cooldown')

def apply_detection_preset(camera, mode=None):
    mode = mode if mode in MODES else camera.get('detection_mode','all')
    if mode not in MODES: mode='all'
    camera.update(dict(zip(TUNING_KEYS,DETECTION_PRESETS[mode])))
    camera.update(detection_mode=mode, tuning_locked=True)
    return camera

def normalize_detection_settings(camera):
    if camera.get('detection_mode') not in MODES: camera['detection_mode']='all'
    if camera.get('tuning_locked',True): apply_detection_preset(camera)
    else: camera['tuning_locked']=False
    return camera

MODEL_URL = 'https://huggingface.co/opencv/opencv_zoo/resolve/main/models/object_detection_yolox/object_detection_yolox_2022nov.onnx'
MODEL_HASH = 'c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063'
MODEL_NAME = 'object_detection_yolox_2022nov.onnx'


def area_points(camera, demo=False, demo_zone=None, demo_area='custom'):
    area = demo_area if demo else camera.get('area','custom')
    return [p[:] for p in FULL_FRAME] if area=='full' else (demo_zone or [] if demo else camera.get('zone',[]))


def matches_mode(mode, kinds):
    if mode=='all': return True
    if mode=='vehicles': return 'vehicle' in kinds
    if mode=='people': return 'person' in kinds
    if mode=='both': return bool(kinds & {'vehicle','person'})
    if mode=='unknown': return not bool(kinds & {'vehicle','person'})
    return False


def moving_kinds(boxes, changed, zone):
    """Boxes are normalized xyxy + COCO class id. Require a zone anchor and actual changed pixels.
    Test bottom-center and center to support partially visible vehicles; zone mask clips motion.
    This is spatial association, not object tracking, so overlapping subjects can be ambiguous.
    """
    h,w=changed.shape; kinds=set()
    boxes=list(boxes)
    # A pedestrian crossing in front of a parked car must not by itself
    # supply motion evidence for that car. Keep original mask for people.
    vehicle_changed=changed.copy()
    for px1,py1,px2,py2,pc in boxes:
        if pc!=0: continue
        pa=max(0,min(w,int(px1*w))); pb=max(0,min(h,int(py1*h)))
        pcx=max(0,min(w,int(np.ceil(px2*w)))); pd=max(0,min(h,int(np.ceil(py2*h))))
        vehicle_changed[pb:pd,pa:pcx]=0
    for x1,y1,x2,y2,cls in boxes:
        kind='person' if cls==0 else 'vehicle' if cls in (2,3,5,7) else None
        if kind is None: continue
        a=max(0,min(w-1,int(x1*w))); b=max(0,min(h-1,int(y1*h)))
        c=max(0,min(w,int(np.ceil(x2*w)))); d=max(0,min(h,int(np.ceil(y2*h))))
        if c<=a or d<=b: continue
        cx=(a+c-1)//2; cy=(b+d-1)//2
        if not (zone[cy,cx] or zone[d-1,cx]): continue
        roi=(vehicle_changed if kind=='vehicle' else changed)[b:d,a:c]; inside=zone[b:d,a:c]
        pixels=cv2.countNonZero(cv2.bitwise_and(roi,inside)); area=cv2.countNonZero(inside)
        if pixels>=max(12, .025*area): kinds.add(kind)
    return kinds


def model_file(folder, stop=None):
    folder=Path(folder); folder.mkdir(parents=True,exist_ok=True); path=folder/MODEL_NAME
    def digest(p):
        with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
    if path.exists() and digest(path)==MODEL_HASH: return path
    tmp=path.with_suffix('.part')
    try:
        if stop is not None and stop.is_set(): raise CancelledError()
        with urllib.request.urlopen(MODEL_URL,timeout=25) as src, tmp.open('wb') as out:
            size=0
            while True:
                if stop is not None and stop.is_set(): raise CancelledError()
                # Check for shutdown between socket reads, including a slow download.
                chunk=src.read1(1024*1024)
                if not chunk: break
                size+=len(chunk)
                if size>45*1024*1024: raise ValueError('Model exceeds expected size')
                out.write(chunk)
        if stop is not None and stop.is_set(): raise CancelledError()
        if digest(tmp)!=MODEL_HASH: raise ValueError('Model checksum mismatch')
        tmp.replace(path)
        return path
    finally: tmp.unlink(missing_ok=True)


class ObjectModel:
    def __init__(self,path):
        self.net=cv2.dnn.readNetFromONNX(str(path))
        self.net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        self.net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
        grids=[]; strides=[]
        for stride in (8,16,32):
            yy,xx=np.indices((640//stride,640//stride)); grids.append(np.stack([xx,yy],axis=-1).reshape(-1,2)); strides.append(np.full((xx.size,1),stride))
        self.grid=np.concatenate(grids); self.strides=np.concatenate(strides)
    def infer(self,frame):
        h,w=frame.shape[:2]; scale=min(640/w,640/h)
        resized=cv2.resize(frame,(max(1,int(w*scale)),max(1,int(h*scale))))
        canvas=np.full((640,640,3),114,np.uint8); canvas[:resized.shape[0],:resized.shape[1]]=resized
        self.net.setInput(cv2.dnn.blobFromImage(canvas,swapRB=True))
        raw=self.net.forward().reshape(-1,85)
        if raw.shape[0]!=self.grid.shape[0]: raise ValueError('Unexpected model output shape')
        scores=raw[:,4:5]*raw[:,5:]; cls=scores.argmax(axis=1); conf=scores.max(axis=1)
        keep=np.where((conf>=.40)&np.isin(cls,[0,2,3,5,7]))[0]
        if not len(keep): return []
        centers=(raw[keep,:2]+self.grid[keep])*self.strides[keep]; sizes=np.exp(np.clip(raw[keep,2:4],-15,15))*self.strides[keep]
        xy=centers-sizes/2; boxes=np.concatenate([xy,sizes],axis=1)
        indices=cv2.dnn.NMSBoxesBatched(boxes.tolist(),conf[keep].tolist(),cls[keep].tolist(),.40,.50)
        result=[]
        for i in np.asarray(indices).reshape(-1):
            x,y,bw,bh=boxes[i]; result.append((x/(scale*w),y/(scale*h),(x+bw)/(scale*w),(y+bh)/(scale*h),int(cls[keep[i]])))
        return result


# Smart-mode safeguards: broad scene changes invalidate historical motion and
# classification evidence. All-motion mode deliberately keeps its old behavior.
class SceneGuard:
    def __init__(self): self.reset()
    def reset(self): self.history=deque(); self.until=float('-inf')
    def hold(self,now): self.until=max(self.until,now+1.2)
    def update(self,frame,now):
        gray=cv2.cvtColor(cv2.resize(frame,(96,96),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
        gray=cv2.GaussianBlur(gray,(3,3),0)
        if self.history and now-self.history[-1][0]>2: self.reset()
        self.history.append((now,gray))
        while len(self.history)>1 and now-self.history[1][0]>=.5: self.history.popleft()
        if now-self.history[0][0]>=.15:
            diff=cv2.absdiff(gray,self.history[0][1])>=24
            tiles=diff.reshape(4,24,4,24).mean(axis=(1,3))
            # A vehicle in the bottom of the frame alone is not an obstruction.
            if diff.mean()>=.52 and (tiles>=.40).sum()>=10 and (tiles[:2]>=.40).sum()>=3:
                self.hold(now)
        return now<self.until


def _box_kind(box):
    return 'person' if box[4]==0 else 'vehicle' if box[4] in (2,3,5,7) else None


def _overlap(a,b):
    return max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))


def _area(b): return max(0,b[2]-b[0])*max(0,b[3]-b[1])


def _valid_boxes(boxes):
    result=[]
    for box in boxes:
        if len(box)!=5 or not np.all(np.isfinite(box)): continue
        b=tuple(float(np.clip(v,0,1)) for v in box[:4])+(int(box[4]),)
        if _box_kind(b) and _area(b)>0: result.append(b)
    return result


def close_person(boxes):
    return any(_box_kind(b)=='person' and (_area(b)>=.42 or (b[2]-b[0]>=.55 and b[3]-b[1]>=.65)) for b in _valid_boxes(boxes))


class ObjectTracker:
    """Lightweight box association, not ByteTrack. No model or package changes.

    Require three consecutive observations of a consistent broad class and
    measurable, directionally consistent box movement. Never count a new or
    reappearing box as motion by itself. Tracks are local to one motion episode.
    """
    def __init__(self): self.reset()
    def reset(self): self.tracks=[]; self.unknown_count=0; self.last=None
    @staticmethod
    def vector(b,w,h):
        return np.array([(b[0]+b[2])*w/2,(b[1]+b[3])*h/2,(b[2]-b[0])*w/2,(b[3]-b[1])*h/2])
    @staticmethod
    def similarity(a,b):
        if _box_kind(a)!=_box_kind(b): return -1
        overlap=_overlap(a,b); union=_area(a)+_area(b)-overlap
        iou=overlap/max(1e-9,union)
        size=min(_area(a),_area(b))/max(_area(a),_area(b))
        distance=np.hypot((a[0]+a[2]-b[0]-b[2])/2,(a[1]+a[3]-b[1]-b[3])/2)
        diag=max(np.hypot(a[2]-a[0],a[3]-a[1]),np.hypot(b[2]-b[0],b[3]-b[1]))
        if iou<.12 and (size<.4 or distance>.85*diag): return -1
        return iou+max(0,1-distance/max(diag,1e-9))*.25
    def update(self,boxes,changed,zone,now,direction=None):
        """Return None until confirmed, a kind set for confirmed motion, or
        an empty set for repeatedly unclassified motion (unknown mode)."""
        if self.last is not None and (now<=self.last or now-self.last>3): self.reset()
        self.last=now
        boxes=_valid_boxes(boxes); people=[b for b in boxes if _box_kind(b)=='person']
        # Do not bridge vehicle tracks through substantial pedestrian occlusion.
        visible=[b for b in boxes if _box_kind(b)!='vehicle' or not any(_overlap(b,p)/_area(b)>=.12 for p in people)]
        pairs=sorted(((self.similarity(t[-1][1],b),i,j) for i,t in enumerate(self.tracks) for j,b in enumerate(visible)),reverse=True)
        used=set(); matched={}
        for score,i,j in pairs:
            if score<0: break
            if i not in used and j not in matched: used.add(i); matched[j]=self.tracks[i]
        h,w=zone.shape; confirmed=set(); tracks=[]; candidate=False
        if direction:
            arrow=(np.asarray(direction[1])-direction[0])*[w,h]
            heading=arrow/np.linalg.norm(arrow)
        for j,b in enumerate(visible):
            kind=_box_kind(b)
            evidence=kind in moving_kinds([b]+(people if kind=='vehicle' else []),changed,zone)
            candidate |= evidence
            track=[s for s in matched.get(j,[]) if now-s[0]<=6]
            track.append((now,b,evidence)); track=track[-16:]; tracks.append(track)
            if not evidence or len(track)<3 or now-track[0][0]<.35 or not any(s[2] for s in track[:-1]): continue
            vectors=np.array([self.vector(s[1],w,h) for s in track]); steps=np.diff(vectors,axis=0)
            displacement=vectors[-1]-vectors[0]; length=np.linalg.norm(displacement)
            # Filter jitter, while allowing small consistent movement to build up.
            diag=np.hypot((b[2]-b[0])*w,(b[3]-b[1])*h)
            threshold=max(2.5,.055*diag)
            if length<threshold: continue
            if direction:
                travel=displacement[:2]
                forward=travel@heading
                if forward<threshold or forward+1e-9<np.linalg.norm(travel)*DIRECTION_MIN_COSINE: continue
            projected=steps@ (displacement/length)
            if (projected>.35).sum()>=2 and projected.sum()>=.70*np.abs(projected).sum(): confirmed.add(kind)
        self.tracks=tracks
        # A recognizable but not yet confirmed object is not unknown motion.
        # Suppress ambiguity where a person occludes a vehicle as well.
        candidate |= bool(moving_kinds(boxes,changed,zone))
        self.unknown_count=0 if candidate or confirmed else self.unknown_count+1
        if confirmed: return confirmed
        if self.unknown_count>=3: return set()
        return None


class SmartService:
    """One shared model, serialized CPU inference, at most one pending request per camera."""
    def __init__(self,folder):
        self.folder=Path(folder); self.pool=ThreadPoolExecutor(max_workers=1); self.model=None; self.loading=None; self.error=False
        self.stop=Event()
    def _load(self):
        path=model_file(self.folder,self.stop)
        if not self.stop.is_set(): self.model=ObjectModel(path)
    def ensure(self):
        if self.model is None and self.loading is None and not self.error: self.loading=self.pool.submit(self._load)
    def status(self):
        if self.loading is not None:
            if not self.loading.done(): return 'Loading AI…'
            try: self.loading.result()
            except Exception: self.error=True
            self.loading=None
        return 'AI unavailable' if self.error else 'Ready' if self.model is not None else 'AI not loaded'
    def retry(self): self.error=False; self.ensure()
    def submit(self,frame):
        if self.status()!='Ready': return None
        return self.pool.submit(self.model.infer,frame)
    def close(self):
        self.stop.set()
        self.pool.shutdown(wait=False,cancel_futures=True)


class SmartGate:
    """Latch only accepted classifications; rejected motion never consumes cooldown."""
    def __init__(self): self.reset()
    def reset(self): self.last_alert=float('-inf'); self.latched=False; self.quiet_since=None
    def observe(self,active,now):
        if active: self.quiet_since=None
        else:
            if self.quiet_since is None: self.quiet_since=now
            if now-self.quiet_since>=1.5: self.latched=False
    def accept(self,mode,kinds,now,cooldown):
        if self.latched or now-self.last_alert<cooldown or not matches_mode(mode,kinds): return False
        self.latched=True; self.last_alert=now; return True

# Observed connection metrics are session-local; today counts survive restarts.
from datetime import date

def today_count(config, day=None):
    day=day or date.today().isoformat()
    if config.get('alert_day')!=day: return 0
    try: return max(0,int(config.get('alerts_today',0)))
    except (ValueError,TypeError): return 0

def record_today(config, day=None):
    day=day or date.today().isoformat()
    config.update(alert_day=day,alerts_today=today_count(config,day)+1)

def format_elapsed(seconds):
    s=max(0,int(seconds)); h,s=divmod(s,3600); m,s=divmod(s,60)
    return f'{h}h {m:02d}m' if h else f'{m}m {s:02d}s'

class ConnectionStats:
    def __init__(self):
        self.last=None; self.enabled=False; self.live=False; self.total=0.; self.online=0.; self.since=None; self.drops=0
    def observe(self,now,enabled,live):
        live=enabled and live
        if self.last is not None and self.enabled:
            # Long gaps (sleep/blocked event loop) are not observable connection time.
            dt=max(0,now-self.last)
            if dt<=5:
                self.total+=dt
                if self.live: self.online+=dt
            else: self.since=None
        if enabled and self.enabled and self.live and not live: self.drops+=1
        if live:
            if not self.live or self.since is None: self.since=now
        else: self.since=None
        self.last=now; self.enabled=enabled; self.live=live
    @property
    def stability(self): return 100*self.online/self.total if self.total>0 else None
    def connected_for(self,now): return max(0,now-self.since) if self.since is not None else 0
