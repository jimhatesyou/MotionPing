"""Regression checks for independent camera media policies (no camera/audio needed)."""
import json, tempfile, unittest
from collections import deque
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
try:
    import app
except ModuleNotFoundError as e:
    if e.name != 'PySide6': raise
    app = None

@unittest.skipIf(app is None, 'PySide6 required to import the application')
class AlertPolicy(unittest.TestCase):
    def test_short_vehicle_pass_alerts_only_after_required_motion_duration(self):
        import numpy as np

        def classify(frame):
            future=Future()
            rows,cols=np.nonzero(frame[:,:,0])
            future.set_result([(cols.min()/400,rows.min()/200,(cols.max()+1)/400,(rows.max()+1)/200,2)] if cols.size else [])
            return future

        for duration, expected_alerts in ((.2,1),(1.5,0)):
            with self.subTest(duration=duration), tempfile.TemporaryDirectory() as td, patch.object(app,'DATA',Path(td)):
                win=Mock(paused=False,editing=False)
                win.smart.status.return_value='Ready'
                win.smart.submit.side_effect=classify
                config=app.CAM_DEFAULT|{'id':'gate','name':'Gate','area':'full','detection_mode':'vehicles',
                                        'sensitivity':85,'duration':duration,'detection_interval':.25}
                cam=app.Camera(win,config)
                cam.stream=Mock()
                for i in range(25):
                    now=i/10
                    frame=np.zeros((200,400,3),np.uint8)
                    if 5<=i<=11:
                        x=30+(i-5)*15
                        frame[95:150,x:x+85]=220
                    cam.stream.snapshot.return_value=((frame,now),i,'Live',None)
                    cam.tick(now)
                self.assertEqual(win.alerts.enqueue.call_count,expected_alerts)
                self.assertEqual(cam.count,expected_alerts)

    def test_migrate_global_setting_and_preserve_overrides(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'settings.json'
            path.write_text(json.dumps({'pause_media':True,'cameras':[{'id':'a'},{'id':'b','pause_media':False}]}))
            with patch.object(app,'CFG',path): cfg=app.load()
            self.assertNotIn('pause_media',cfg)
            self.assertEqual([c['pause_media'] for c in cfg['cameras']],[True,False])
            self.assertFalse(app.CAM_DEFAULT['pause_media'])
    def test_preview_only_for_real_motion_sound(self):
        a=app.Alerts.__new__(app.Alerts)
        a.win=Mock(); a.audio=Mock(); a.player=Mock()
        a.queue=deque(); a.current=None
        cam=SimpleNamespace(c={'id':'gate','sound':'','volume':80,'pause_media':False})
        a.enqueue(cam); a.current=a.queue.popleft(); a.start(0)
        a.win.show_alert_popover.assert_not_called()
        a.current=None
        a.enqueue(cam,motion=True); a.current=a.queue.popleft(); a.start(1)
        a.win.show_alert_popover.assert_called_once_with('gate')
    def test_mixed_camera_alert_queue(self):
        a=app.Alerts.__new__(app.Alerts)
        a.current=None; a.queue=deque(); a.phase='idle'; a.held=False
        a.win=Mock(); a.media=Mock(); a.start=Mock(); a.future=None
        a.media.pause.return_value.done.return_value=True
        a.media.pause.return_value.result.return_value=1
        a.media.resume.return_value.done.return_value=True
        a.media.resume.return_value.result.return_value=0
        def cam(id,pause): return SimpleNamespace(c={'id':id,'sound':'','volume':80,'pause_media':pause})
        a.enqueue(cam('front',False)); a.enqueue(cam('rear',True)); a.enqueue(cam('front',False))
        self.assertEqual(len(a.queue),2)
        with patch.object(app.sys,'platform','win32'):
            a.tick(0); a.start.assert_called_once_with(0); a.media.pause.assert_not_called()
            a.finish(); a.start.reset_mock()
            a.tick(1); a.media.pause.assert_called_once(); a.start.assert_not_called()
            a.tick(1.1); self.assertEqual(a.phase,'pre')
            a.tick(1.59); a.start.assert_not_called()
            a.tick(1.61); a.start.assert_called_once_with(1.61)
            with patch.object(app.time,'monotonic',return_value=20): a.end()
            a.tick(20.49); a.media.resume.assert_not_called()
            a.tick(20.5); a.media.resume.assert_called_once()
            a.tick(20.6); self.assertEqual(a.phase,'idle')

if __name__=='__main__': unittest.main()
