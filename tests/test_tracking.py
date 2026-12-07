import unittest
import numpy as np
from motion import ObjectTracker, SceneGuard, close_person, MotionDetector, FULL_FRAME, SmartGate

class TrackingTests(unittest.TestCase):
    def setUp(self):
        self.zone=np.full((300,400),255,np.uint8)
        self.changed=self.zone.copy()
        self.truck=(.22,.4,.60,.8,7)
        self.tracker=ObjectTracker()
    def observe(self,boxes,t): return self.tracker.update(boxes,self.changed,self.zone,t)
    def test_parked_truck_never_confirms_even_with_broad_changed_mask(self):
        for i in range(12): self.assertIsNone(self.observe([self.truck],i*.5))
    def test_box_jitter_does_not_confirm(self):
        for i in range(12):
            jitter=.001*(-1)**i; b=self.truck
            self.assertIsNone(self.observe([(b[0]+jitter,b[1],b[2]+jitter,b[3],7)],i*.5))
    def test_slow_reversing_truck_confirms(self):
        confirmed=False
        for i in range(12):
            x=.003*i; b=self.truck
            result=self.observe([(b[0]+x,b[1],b[2]+x,b[3],7)],i*.5)
            if result and 'vehicle' in result: confirmed=True
        self.assertTrue(confirmed)
    def test_vehicle_approaching_scale_change(self):
        results=[]
        for i in range(6):
            d=i*.006; b=self.truck
            results.append(self.observe([(b[0]-d,b[1]-d,b[2]+d,b[3]+d,7)],i*.5))
        self.assertIn({'vehicle'},results)
    def test_vehicle_alert_matches_the_drawn_direction(self):
        for dx,dy in ((.02,0),(-.02,0),(0,.02),(0,-.02),(.02,.02)):
            with self.subTest(dx=dx,dy=dy):
                tail=[.5,.5]; tip=[.5+5*dx,.5+5*dy]
                accepted=ObjectTracker(); rejected=ObjectTracker()
                for i in range(5):
                    x=dx*i; y=dy*i
                    box=(.3+x,.4+y,.55+x,.7+y,2)
                    match=accepted.update([box],self.changed,self.zone,i*.4,[tail,tip])
                    reverse=rejected.update([box],self.changed,self.zone,i*.4,[tip,tail])
                    self.assertNotIn('vehicle',reverse or set())
                self.assertEqual(match,{'vehicle'})
    def test_direction_allows_up_to_45_degrees_on_either_side(self):
        for degrees in (-46,-45,-44,44,45,46):
            with self.subTest(degrees=degrees):
                angle=np.deg2rad(degrees)
                dx,dy=10*np.cos(angle)/400,10*np.sin(angle)/300
                tracker=ObjectTracker()
                for i in range(5):
                    box=(.3+dx*i,.4+dy*i,.55+dx*i,.7+dy*i,2)
                    result=tracker.update([box],self.changed,self.zone,i*.4,[[.2,.5],[.8,.5]])
                self.assertEqual(result=={'vehicle'},abs(degrees)<=45)
    def test_pedestrian_occludes_parked_truck_then_clears(self):
        for i in range(6):
            x=.25+i*.035
            # Artificially shift the truck box due to occlusion.
            b=(.22+i*.006,.4,.60,.8,7)
            result=self.observe([b,(x,.3,x+.13,.9,0)],i*.5)
            self.assertNotIn('vehicle',result or set())
        for i in range(6,12): self.assertNotIn('vehicle',self.observe([self.truck],i*.5) or set())
    def test_disappearance_reappearance_is_not_movement(self):
        self.observe([self.truck],0); self.observe([self.truck],.5)
        self.observe([],1)
        for i in range(3,9): self.assertIsNone(self.observe([(.3,.4,.68,.8,7)],i*.5))
    def test_outside_zone_does_not_alert(self):
        self.zone[:,200:]=0
        for i in range(6): self.assertNotIn('vehicle',self.observe([(.65+i*.02,.3,.8+i*.02,.7,2)],i*.5) or set())
    def test_people_class_separate(self):
        results=[self.observe([(.1+i*.02,.4,.18+i*.02,.8,0),self.truck],i*.5) for i in range(6)]
        self.assertIn({'person'},results)
        self.assertTrue(all('vehicle' not in (r or set()) for r in results))
    def test_unknown_requires_repeated_observations(self):
        self.assertIsNone(self.observe([],0)); self.assertIsNone(self.observe([],.5)); self.assertEqual(self.observe([],1),set())
    def test_reset_discards_preobstruction_evidence(self):
        self.observe([self.truck],0); self.observe([(.23,.4,.61,.8,7)],.5)
        self.tracker.reset()
        for i in range(3,8): self.assertIsNone(self.observe([(.3,.4,.68,.8,7)],i*.5))
    def test_close_person(self):
        self.assertTrue(close_person([(.01,.01,.99,.99,0)])); self.assertFalse(close_person([(.01,.01,.99,.99,7)]))
        self.assertFalse(close_person([(.3,.3,.4,.9,0)]))
    def test_guard_full_frame_obstruction_and_reveal(self):
        guard=SceneGuard(); scene=np.full((300,400,3),150,np.uint8); cover=np.full_like(scene,30)
        self.assertFalse(guard.update(scene,0)); self.assertFalse(guard.update(scene,.25))
        self.assertTrue(guard.update(cover,.5)); self.assertTrue(guard.update(cover,.8))
        self.assertTrue(guard.update(scene,1.1)); self.assertTrue(guard.update(scene,1.5))
        self.assertTrue(guard.update(scene,2.0)); self.assertFalse(guard.update(scene,3.0))
    def test_guard_ignores_large_vehicle_in_lower_frame(self):
        guard=SceneGuard(); scene=np.full((300,400,3),150,np.uint8); truck=scene.copy(); truck[140:,:]=20
        guard.update(scene,0); guard.update(scene,.25)
        self.assertFalse(guard.update(truck,.5))
    def test_guard_clears_old_reference_and_keeps_cooldown(self):
        d=MotionDetector(); gate=SmartGate(); gate.accept('vehicles',{'vehicle'},0,15)
        d.update(np.zeros((100,100,3),np.uint8),FULL_FRAME,85,.2,15,0,3)
        d.reset(); gate.observe(False,1); gate.observe(False,3)
        self.assertEqual(d.update(np.full((100,100,3),255,np.uint8),FULL_FRAME,85,.2,15,3,3),(0.,False,False))
        self.assertFalse(gate.accept('vehicles',{'vehicle'},4,15))

if __name__=='__main__': unittest.main()
