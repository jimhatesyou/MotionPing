import os, unittest
from types import SimpleNamespace
from unittest.mock import Mock
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
try:
    import app
    from PySide6.QtTest import QTest
    from PySide6.QtCore import QPoint,QRect
except ModuleNotFoundError as e:
    if e.name!='PySide6': raise
    app=None

@unittest.skipIf(app is None,'PySide6 required')
class AlertPreview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt=app.QApplication.instance() or app.QApplication([])
    def test_toggle_switch_keyboard_and_mouse(self):
        switch=app.ToggleSwitch('Show preview'); switch.resize(switch.sizeHint()); switch.show()
        QTest.mouseClick(switch,app.Qt.LeftButton,pos=QPoint(16,13))
        self.assertTrue(switch.isChecked())
        QTest.keyClick(switch,app.Qt.Key_Space); self.assertFalse(switch.isChecked())
        switch.grab(); switch.close()
    def test_preview_hidden_main_window_click_replace_and_expire(self):
        import numpy as np
        win=app.QWidget()
        win.quitting=False; win.paused=False; win.cfg={'alert_popover':True,'dashboard_zones':True}
        win.tray=Mock(); win.tray.geometry.return_value=QRect()
        win.restore=Mock(); win.open_camera=Mock()
        def camera(name):
            return SimpleNamespace(c={'id':name,'name':name,'enabled':True,'zone':[]},
                frame=np.zeros((400,300,3),np.uint8),demo=False,active=True,status='Motion',
                connection_stats=app.ConnectionStats(),points=lambda:[])
        a,b=camera('Gate'),camera('Dock'); win.cameras=[a,b]
        pop=app.AlertPopover(win)
        try:
            pop.show_camera(a)
            self.assertFalse(win.isVisible()); self.assertTrue(pop.card.isVisible())
            self.assertIs(pop.card.cam,a); self.assertIsNotNone(pop.card.image.img)
            self.assertTrue(pop.card.testAttribute(app.Qt.WA_ShowWithoutActivating))
            self.assertEqual(pop.timer.interval(),7000)
            pop.show_camera(b); self.assertIs(pop.card.cam,b)
            QTest.mouseClick(pop.card,app.Qt.LeftButton,pos=QPoint(12,12))
            win.restore.assert_called_once(); win.open_camera.assert_called_once_with(b)
            self.assertIsNone(pop.card)
            pop.show_camera(a); pop.timer.start(20); QTest.qWait(100)
            self.assertIsNone(pop.card)
            pop.show_camera(a); win.cfg['alert_popover']=False; pop.refresh()
            self.assertIsNone(pop.card)
        finally: pop.dismiss(); win.deleteLater(); self.qt.processEvents()
