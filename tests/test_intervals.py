import unittest
import numpy as np
from motion import MotionDetector, FULL_FRAME, DETECTION_INTERVALS, DEFAULT_INTERVAL, normalize_interval

class Intervals(unittest.TestCase):
    def test_stops_and_migration_default(self):
        self.assertEqual(DETECTION_INTERVALS,(.25,.5,.65,1.,2.,3.,5.,7.5,10.))
        for v in (None,'bad',4,100,float('nan')): self.assertEqual(normalize_interval(v),DEFAULT_INTERVAL)
        for v in DETECTION_INTERVALS: self.assertEqual(normalize_interval(str(v)),v)
    def test_slow_motion_benefits_from_long_interval(self):
        results=[]
        for interval in (.65,5.,10.):
            d=MotionDetector(); hits=0
            for i in range(250):
                f=np.zeros((120,200,3),np.uint8)
                x=10+max(0,min(100,(i-110)//3)); f[20:100,x:x+45]=220
                hits+=d.update(f,FULL_FRAME,70,.3,12,i*.1,interval)[2]
            results.append(hits)
            self.assertLessEqual(d.history[-1][0]-d.history[0][0],interval+.101)
        self.assertEqual(results,[0,1,1])
    def test_long_interval_still_detects_fast_motion(self):
        d=MotionDetector(); hits=0
        for i in range(250):
            f=np.zeros((120,200,3),np.uint8)
            if 110<=i<130:
                x=(i-110)*8; f[20:100,x:x+45]=220
            hits+=d.update(f,FULL_FRAME,70,.3,12,i*.1,10)[2]
        self.assertEqual(hits,1)
    def test_history_reset_on_interval_change_and_stream_gap(self):
        d=MotionDetector(); f=np.zeros((100,100,3),np.uint8)
        for i in range(120): d.update(f,FULL_FRAME,65,.3,12,i*.1,10)
        self.assertGreater(len(d.history),90)
        self.assertEqual(d.update(f,FULL_FRAME,65,.3,12,12,5),(0.,False,False)); self.assertEqual(len(d.history),1)
        d.update(f,FULL_FRAME,65,.3,12,15,5); self.assertEqual(len(d.history),1)
