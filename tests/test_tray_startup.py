"""Regression: decoded frames and motion alerts must progress without showing the window."""
import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
try:
    import app
    from PySide6.QtTest import QTest
except ModuleNotFoundError as exc:
    if exc.name != 'PySide6': raise
    app=None

@unittest.skipIf(app is None,'PySide6 required for tray startup tests')
class TrayStartup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt=app.QApplication.instance() or app.QApplication([])

    def test_installer_handoff_exits_process_with_stalled_ai(self):
        with tempfile.TemporaryDirectory() as td:
            script=r"""
import sys, time
from concurrent.futures import Future
from threading import Event
from unittest.mock import patch
import app

make_window=app.Window
def launch_installer(*_):
    assert (app.DATA/'capture-finished').is_file()
    (app.DATA/'installer-started').touch()

def window_with_pending_update():
    win=make_window()
    started=Event()
    stalled=Event()
    release_capture=Event()

    def infer():
        started.set()
        stalled.wait()

    def finish_capture():
        assert release_capture.wait(5)
        (app.DATA/'capture-finished').touch()

    win.smart.pool.submit(infer)
    assert started.wait(5)
    win.capture_writer.submit(finish_capture)
    win.update_dialog=app.UpdateProgress(win,'v9.0.0')
    win.update_dialog.show()
    win.update_phase='download'
    win.update_future=Future()
    win.update_future.set_result(app.DATA)

    def handoff():
        with patch.object(sys,'frozen',True,create=True):
            win.update_tick()
        if (app.DATA/'installer-started').exists() or win.shutdown_started:
            app.QApplication.exit(2)
        release_capture.set()

    app.QTimer.singleShot(0,handoff)
    return win

with patch.object(app,'Window',side_effect=window_with_pending_update), patch.object(app,'installer_is_running',return_value=False), patch.object(app,'launch_installer',side_effect=launch_installer):
    app.main()
"""
            result=subprocess.run([sys.executable,'-c',script],cwd=app.BASE,
                                  env={**os.environ,'LOCALAPPDATA':td},
                                  capture_output=True,text=True,timeout=15)
            self.assertEqual(result.returncode,0,result.stderr)
            data=Path(td)/'MotionPing'
            self.assertTrue((data/'installer-started').is_file())
            self.assertTrue((data/'capture-finished').is_file())
            self.assertFalse((data/'instance.lock').exists())

    def test_stalled_capture_defers_update_without_exiting(self):
        win=Mock(pending_install=(Path('verified'),10))
        win.capture_writer.has_pending.return_value=True
        with patch.object(app.time,'monotonic',return_value=11), patch.object(app,'launch_installer') as launch:
            app.Window.install_when_captures_finish(win)
        launch.assert_not_called()
        win.quit.assert_not_called()
        self.assertIsNone(win.pending_install)
        self.assertIsInstance(win.update_dialog.fail.call_args.args[0],TimeoutError)

    def test_update_modal_cannot_block_shutdown_and_relaunch(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); config=root/'settings.json'
            config.write_text(json.dumps({'autostart':False,'cameras':[]}),encoding='utf8')
            lock=app.QLockFile(str(root/'instance.lock')); self.assertTrue(lock.tryLock(0))
            old_quit=self.qt.quitOnLastWindowClosed(); self.qt.setQuitOnLastWindowClosed(False)
            with patch.object(app,'DATA',root),patch.object(app,'CFG',config),patch.object(app,'Alerts',return_value=Mock()):
                win=app.Window(); watchdog=app.QTimer(); watchdog.setSingleShot(True)
                watchdog.timeout.connect(lambda:self.qt.exit(99))
                try:
                    win.show(); win.update_dialog=app.UpdateProgress(win,'v9.0.0'); win.update_dialog.show()
                    self.qt.processEvents()
                    self.assertTrue(win.update_dialog.busy); self.assertTrue(win.update_dialog.isVisible())
                    win.update_dialog.handoff()
                    app.QTimer.singleShot(0,win.quit); watchdog.start(3000)
                    self.assertEqual(self.qt.exec(),0)
                    self.assertFalse(win.update_dialog.busy); self.assertFalse(win.update_dialog.isVisible())
                    self.assertFalse(win.monitor_timer.isActive()); self.assertFalse(win.dashboard_timer.isActive())
                    self.assertFalse(win.tray.isVisible()); self.assertFalse(win.isVisible())
                    win.shutdown(); win.alerts.close.assert_called_once()
                finally:
                    watchdog.stop(); win.shutdown(); win.hide()
                    self.qt.removeEventFilter(win); win.deleteLater(); self.qt.processEvents()
                    lock.unlock(); self.qt.setQuitOnLastWindowClosed(old_quit)
                # The next instance can acquire the same lock and show its dashboard.
                next_lock=app.QLockFile(str(root/'instance.lock')); self.assertTrue(next_lock.tryLock(0))
                replacement=app.Window()
                try:
                    replacement.show(); self.qt.processEvents()
                    self.assertTrue(replacement.isVisible()); self.assertTrue(replacement.monitor_timer.isActive())
                finally:
                    replacement.shutdown(); replacement.hide()
                    self.qt.removeEventFilter(replacement); replacement.deleteLater(); self.qt.processEvents()
                    next_lock.unlock()
    def test_hidden_window_monitors_and_alerts(self):
        import numpy as np

        class SyntheticStream:
            def __init__(self,url,allow_plain=False):
                self.seq=0
            def snapshot(self):
                self.seq+=1
                frame=np.zeros((200,400,3),np.uint8)
                if self.seq>=12:
                    x=10+min(200,(self.seq-12)*5)
                    frame[50:150,x:x+110]=230
                return (frame,time.monotonic()),self.seq,'Live','Synthetic'
            def close(self):
                pass

        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            config=root/'settings.json'
            config.write_text(json.dumps({'autostart':True,'cameras':[{
                'id':'test-camera','name':'Test','url_secret':'test',
                'enabled':True,'area':'full','detection_mode':'all',
                'tuning_locked':False,'sensitivity':80,'duration':.2,
                'detection_interval':.65,'cooldown':12
            }]}),encoding='utf8')
            alerts=Mock()
            old_quit=self.qt.quitOnLastWindowClosed()
            self.qt.setQuitOnLastWindowClosed(False)
            with patch.object(app,'DATA',root),patch.object(app,'CFG',config), \
                 patch.object(app,'protect',return_value='rtsp://test.invalid/stream'), \
                 patch.object(app,'Stream',SyntheticStream),patch.object(app,'Alerts',return_value=alerts), \
                 patch.object(app.Window,'set_startup') as startup:
                win=app.Window()
                try:
                    # The same path used by --tray: never call show() or restore().
                    self.assertFalse(win.isVisible())
                    self.assertTrue(win.monitor_timer.isActive())
                    startup.assert_called_once_with(True)
                    deadline=time.monotonic()+8
                    while not alerts.enqueue.called and time.monotonic()<deadline:
                        QTest.qWait(100)
                    self.assertFalse(win.isVisible())
                    self.assertTrue(win.cameras[0].live)
                    self.assertIsNotNone(win.cameras[0].frame)
                    self.assertGreater(win.cameras[0].connection_stats.connected_for(time.monotonic()),0)
                    alerts.enqueue.assert_called_once_with(win.cameras[0],motion=True)
                    self.assertGreater(alerts.tick.call_count,1)
                    self.assertIn('1/1 cameras live',win.tray.toolTip())
                    self.assertIn('1 motion alerts today',win.tray.toolTip())
                    self.assertEqual(app.today_count(win.cameras[0].c),1)
                    # No dashboard rendering was necessary to get the alert.
                    self.assertIsNone(win.cards[0].image.img)
                    win.show(); QTest.qWait(250)
                    self.assertIsNotNone(win.cards[0].image.img)
                    self.assertTrue(win.monitor_timer.isActive())
                finally:
                    win.quitting=True
                    win.close()
                    self.qt.removeEventFilter(win)
                    win.deleteLater()
                    self.qt.processEvents()
                    self.qt.setQuitOnLastWindowClosed(old_quit)

if __name__=='__main__': unittest.main()
