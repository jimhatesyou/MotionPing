import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import Future
import cv2
import numpy as np
from stream import EventCapture, write_clip, write_snapshot, encode_sample, capture_folder, CAPTURE_FPS, normalize_clip_limit

class InlineWriter:
    def __init__(self): self.calls=[]
    def submit(self,fn,*args):
        self.calls.append((fn,args)); f=Future(); f.set_result(args[0]); return f

class Captures(unittest.TestCase):
    def setUp(self):
        self.writer=InlineWriter(); self.c=EventCapture(self.writer); self.folder=Path('not-written')
    def observe(self,t,active=True,accepted=False,snapshot=True,video=True,limit=10,stop_on_quiet=True):
        f=np.full((20,20,3),int(t*10)%255,np.uint8)
        self.c.observe(f,t,active,accepted,snapshot,video,self.folder,'Gate',limit,stop_on_quiet)
    def test_delayed_acceptance_includes_onset_and_midpoint(self):
        for i in range(32): self.observe(i/8,accepted=i==16)
        self.observe(4,False); self.observe(5.5,False)
        clip,snap=self.writer.calls
        self.assertIs(clip[0],write_clip); self.assertEqual(clip[1][1][0][0],0); self.assertEqual(clip[1][2],4)
        self.assertIs(snap[0],write_snapshot); self.assertEqual(clip[1][0].stem,snap[1][0].stem)
        self.assertEqual(clip[1][0].parent,self.folder/'Video'); self.assertEqual(snap[1][0].parent,self.folder/'Snapshot')
        decoded=cv2.imdecode(np.frombuffer(snap[1][1],np.uint8),cv2.IMREAD_COLOR)
        self.assertEqual(int(decoded[0,0,0]),20)
    def test_long_event_video_cap_and_full_event_midpoint(self):
        for i in range(160): self.observe(i/8,accepted=i==2)
        self.assertEqual(len(self.writer.calls),1)
        clip=self.writer.calls[0][1]; self.assertEqual(clip[2],10); self.assertLessEqual(len(clip[1]),80)
        self.observe(20,False); self.observe(21.5,False)
        snap=self.writer.calls[1][1]; decoded=cv2.imdecode(np.frombuffer(snap[1],np.uint8),cv2.IMREAD_COLOR)
        self.assertAlmostEqual(int(decoded[0,0,0]),100,delta=4)
    def test_rejected_and_disabled_events(self):
        for i in range(100): self.observe(i/8)
        self.observe(13,False); self.observe(14.5,False)
        self.observe(15,accepted=True,snapshot=False,video=False); self.c.finish()
        self.assertEqual(self.writer.calls,[])
    def test_snapshot_only_and_late_acceptance(self):
        self.observe(0,video=False); self.observe(.25,False,accepted=True,video=False); self.observe(2,False,video=False)
        self.assertEqual(len(self.writer.calls),1); self.assertIs(self.writer.calls[0][0],write_snapshot)
    def test_video_only_and_reset(self):
        self.observe(0,accepted=True,snapshot=False); self.observe(.5,snapshot=False); self.c.finish()
        self.assertEqual(len(self.writer.calls),1); self.assertIs(self.writer.calls[0][0],write_clip)
    def test_configurable_cap(self):
        for i in range(64): self.observe(i/8,accepted=i==3,limit=3,snapshot=False)
        clip=self.writer.calls[0][1]; self.assertEqual(clip[2:],(3,3)); self.assertLessEqual(len(clip[1]),24)
        self.assertEqual(len(self.writer.calls),1)
    def test_fixed_duration_after_quiet(self):
        for i in range(40): self.observe(i/8,active=i<8,accepted=i==2,limit=4,stop_on_quiet=False,snapshot=False)
        self.assertEqual(len(self.writer.calls),1)
        clip=self.writer.calls[0][1]; self.assertEqual(clip[2:],(4,4)); self.assertGreater(clip[1][-1][0],3.5)
        self.assertEqual(len(self.c.trailing),0)
    def test_stop_early_with_long_limit(self):
        for i in range(40): self.observe(i/8,active=i<16,accepted=i==2,limit=30,snapshot=False)
        self.assertEqual(self.writer.calls[0][1][2:],(2,30))
    def test_fixed_duration_rejected_not_saved(self):
        for i in range(80): self.observe(i/8,active=i<8,limit=5,stop_on_quiet=False)
        self.assertEqual(self.writer.calls,[])
    def test_limit_normalization(self):
        self.assertEqual([normalize_clip_limit(v) for v in (None,'bad',0,1,40,100)],[10,10,1,1,40,60])
    def test_safe_folder(self):
        self.assertEqual(capture_folder('/tmp','../../foo').parent,Path('/tmp'))
    def test_real_mp4_and_jpeg(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); f=np.zeros((64,96,3),np.uint8); f[:,20:40]=255
            jpeg=encode_sample(f); write_snapshot(p/'a.jpg',jpeg)
            self.assertEqual(cv2.imread(str(p/'a.jpg')).shape,(64,96,3))
            write_clip(p/'a.mp4',[(0,jpeg),(.5,jpeg)],1.0)
            cap=cv2.VideoCapture(str(p/'a.mp4'))
            try:
                self.assertTrue(cap.isOpened()); self.assertEqual(int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),CAPTURE_FPS); self.assertTrue(cap.read()[0])
            finally: cap.release()
            write_clip(p/'long.mp4',[(0,jpeg)],99)
            cap=cv2.VideoCapture(str(p/'long.mp4'))
            try: self.assertEqual(int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),80)
            finally: cap.release()

if __name__=='__main__': unittest.main()
