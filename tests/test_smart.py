import unittest, tempfile, hashlib, io
from concurrent.futures import CancelledError
from pathlib import Path
from threading import Event
from unittest.mock import patch
import numpy as np
import motion
from motion import area_points, moving_kinds, matches_mode, SmartGate, MotionDetector, ObjectModel

class SmartTests(unittest.TestCase):
    def test_full_frame_preserves_polygon_and_demo_isolation(self):
        c={'zone':[[.1,.1],[.2,.1],[.2,.2]],'area':'full'}
        old=[p[:] for p in c['zone']]
        self.assertEqual(area_points(c),motion.FULL_FRAME)
        self.assertEqual(area_points(c,True,[],'custom'),[])
        self.assertEqual(area_points(c,True,[],'full'),motion.FULL_FRAME)
        c['area']='custom'; self.assertEqual(area_points(c),old)
    def test_mode_matrix(self):
        for kinds, expected in [(set(),[1,0,0,0,1]),({'vehicle'},[1,1,0,1,0]),({'person'},[1,0,1,1,0]),({'vehicle','person'},[1,1,1,1,0])]:
            self.assertEqual([matches_mode(m,kinds) for m in motion.MODES],expected)
    def test_moving_object_association(self):
        zone=np.zeros((100,100),np.uint8); zone[:,:50]=255
        changed=np.zeros_like(zone); changed[30:60,10:30]=255; changed[30:60,65:85]=255
        person=(.1,.3,.3,.6,0); outside_vehicle=(.65,.3,.85,.6,2); stationary_truck=(.1,.7,.3,.9,7)
        self.assertEqual(moving_kinds([person,outside_vehicle,stationary_truck],changed,zone),{'person'})
        self.assertEqual(moving_kinds([(.1,.3,.3,.6,2)],changed,zone),{'vehicle'})
        self.assertEqual(moving_kinds([(.1,.3,.3,.6,1)],changed,zone),set())
    def test_rejected_motion_does_not_consume_cooldown(self):
        gate=SmartGate(); gate.observe(True,1)
        self.assertFalse(gate.accept('vehicles',{'person'},1,12))
        self.assertTrue(gate.accept('vehicles',{'vehicle'},1.1,12))
        self.assertFalse(gate.accept('vehicles',{'vehicle'},2,12))
        gate.observe(False,3); gate.observe(False,4.6)
        self.assertFalse(gate.accept('vehicles',{'vehicle'},5,12))
        self.assertTrue(gate.accept('vehicles',{'vehicle'},14,12))
    def test_full_frame_motion(self):
        d=MotionDetector(); count=0
        for i in range(45):
            f=np.zeros((200,300,3),np.uint8)
            if i>=15: f[50:150,20+i:130+i]=255
            count+=d.update(f,area_points({'area':'full'}),80,.2,12,i*.1)[2]
        self.assertEqual(count,1)
    def test_model_download_checksum(self):
        payload=b'test model'; digest=hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as td, patch.object(motion,'MODEL_HASH',digest), patch.object(motion.urllib.request,'urlopen',return_value=io.BytesIO(payload)) as download:
            path=motion.model_file(td); self.assertEqual(path.read_bytes(),payload); self.assertEqual(motion.model_file(td),path); self.assertEqual(download.call_count,1)
            path.unlink(); download.return_value=io.BytesIO(b'bad')
            with self.assertRaises(ValueError): motion.model_file(td)
            self.assertFalse(path.exists()); self.assertFalse(path.with_suffix('.part').exists())
    def test_closing_smart_service_cancels_active_download(self):
        reading=Event()
        resume=Event()

        class SlowDownload(io.BytesIO):
            def read1(self, size):
                reading.set()
                if not resume.wait(5): raise TimeoutError('Test did not release download')
                return super().read1(size)

        with tempfile.TemporaryDirectory() as td, patch.object(motion.urllib.request,'urlopen',return_value=SlowDownload(b'partial model')):
            service=motion.SmartService(td)
            service.ensure()
            try:
                self.assertTrue(reading.wait(5))
                service.close()
                resume.set()
                with self.assertRaises(CancelledError):
                    service.loading.result(timeout=5)
                self.assertEqual(list(Path(td).iterdir()),[])
            finally:
                resume.set()
                service.close()
    def test_mock_model_decoding(self):
        from unittest.mock import Mock
        net=Mock(); raw=np.zeros((1,8400,85),np.float32); raw[0,0,:4]=[40,40,np.log(2),np.log(2)]; raw[0,0,4]=.9; raw[0,0,7]=.9; net.forward.return_value=raw
        with patch.object(motion.cv2.dnn,'readNetFromONNX',return_value=net):
            model=ObjectModel('dummy'); out=model.infer(np.zeros((640,640,3),np.uint8))
        self.assertEqual(len(out),1); self.assertEqual(out[0][-1],2); self.assertAlmostEqual(out[0][0],312/640)
