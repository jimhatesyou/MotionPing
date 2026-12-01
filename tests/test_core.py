import unittest, tempfile, zipfile, sys, types, asyncio
from pathlib import Path
import numpy as np
from motion import MotionDetector
from updates import version_tuple, repo_name, validate_archive, MANAGED
from media import MediaWorker

class Detector(unittest.TestCase):
    def test_independent_zones(self):
        a,b=MotionDetector(),MotionDetector(); left=[[0,0],[.48,0],[.48,1],[0,1]]; right=[[.52,0],[1,0],[1,1],[.52,1]]
        events=[0,0]
        for i in range(70):
            f=np.zeros((200,400,3),np.uint8)
            if 20<=i<60:
                x=5+(i-20)*3; f[60:140,x:x+55]=220
            for j,(det,zone) in enumerate(((a,left),(b,right))):
                events[j]+=det.update(f,zone,80,.2,8,i*.1)[2]
        self.assertEqual(events,[1,0])
    def test_uniform_light_change(self):
        d=MotionDetector(); zone=[[0,0],[1,0],[1,1],[0,1]]
        self.assertFalse(any(d.update(np.full((160,240,3),50 if i<12 else 100,np.uint8),zone,90,.2,1,i*.1)[2] for i in range(35)))
class Updater(unittest.TestCase):
    def test_versions(self):
        self.assertGreater(version_tuple('v2.10.0'),version_tuple('2.9.0'))
        for bad in ('v2.1.0-beta','2','../x','https://github.com/x/y'):
            with self.assertRaises(ValueError): version_tuple(bad)
        self.assertEqual(repo_name('name/repo'),'name/repo')
        with self.assertRaises(ValueError): repo_name('../repo')
    def test_payload(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); stage=p/'stage'; stage.mkdir(); a=p/'a.zip'
            with zipfile.ZipFile(a,'w') as z:
                for name in MANAGED: z.writestr(name,"VERSION = '2.1.0'\n" if name=='version.py' else 'data')
            validate_archive(a,stage,'v2.1.0')
            with self.assertRaises(ValueError): validate_archive(a,stage,'v2.2.0')
            with zipfile.ZipFile(a,'a') as z: z.writestr('../escape','x')
            with self.assertRaises(ValueError): validate_archive(a,stage,'v2.1.0')
class Media(unittest.TestCase):
    def test_pause_resume_only_playing(self):
        import unittest.mock as mock
        class Status: PLAYING=4; PAUSED=5
        class Session:
            def __init__(self,state): self.state=state; self.pauses=0; self.plays=0
            def get_playback_info(self): return types.SimpleNamespace(playback_status=self.state,controls=types.SimpleNamespace(is_pause_enabled=True))
            async def try_pause_async(self): self.pauses+=1; self.state=Status.PAUSED; return True
            async def try_play_async(self): self.plays+=1; self.state=Status.PLAYING; return True
        s=Session(Status.PLAYING)
        class Manager:
            @staticmethod
            async def request_async(): return types.SimpleNamespace(get_current_session=lambda:s)
        m=types.ModuleType('winrt.windows.media.control'); m.GlobalSystemMediaTransportControlsSessionManager=Manager; m.GlobalSystemMediaTransportControlsSessionPlaybackStatus=Status
        w=MediaWorker()
        try:
            with mock.patch.dict(sys.modules,{'winrt.windows.media.control':m}):
                self.assertEqual(w.pause().result(),1); self.assertEqual(w.resume().result(),0); self.assertEqual((s.pauses,s.plays),(1,1))
                s.state=Status.PAUSED; self.assertEqual(w.pause().result(),0); self.assertEqual(w.resume().result(),0); self.assertEqual((s.pauses,s.plays),(1,1))
        finally: w.pool.shutdown()
if __name__=='__main__': unittest.main()
