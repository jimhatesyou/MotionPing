"""Exercise the preview's actual mouse handlers on a synthetic camera frame."""
import os, unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import numpy as np
try:
    from PySide6.QtCore import Qt, QPoint
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    from app import Preview
except ModuleNotFoundError as e:
    if e.name != 'PySide6': raise
    Preview=None

@unittest.skipIf(Preview is None,'PySide6 required for zone editor tests')
class ZoneEditor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt=QApplication.instance() or QApplication([])
    def setUp(self):
        self.p=Preview(); self.p.resize(400,400); self.p.set_frame(np.zeros((400,400,3),np.uint8)); self.p.show(); self.qt.processEvents()
        self.p.start_edit()
    def tearDown(self):
        self.p.close(); self.qt.processEvents()
    def click(self,x,y):
        QTest.mouseClick(self.p,Qt.LeftButton,pos=QPoint(x,y))
    def drag(self,x,y,xx,yy):
        QTest.mousePress(self.p,Qt.LeftButton,pos=QPoint(x,y)); QTest.mouseMove(self.p,QPoint(xx,yy)); QTest.mouseRelease(self.p,Qt.LeftButton,pos=QPoint(xx,yy))
    def draw(self):
        for point in ((80,80),(320,80),(320,320),(80,320)): self.click(*point)
    def test_close_and_ignore_new_points(self):
        self.draw(); self.assertFalse(self.p.closed); self.click(82,81); self.assertTrue(self.p.closed); self.click(200,200); self.assertEqual(len(self.p.points),4)
        self.assertTrue(self.p.finish())
    def test_drag_first_point_does_not_close_open_zone(self):
        self.draw(); self.drag(80,80,100,110); self.assertFalse(self.p.closed); self.assertEqual(len(self.p.points),4); self.assertAlmostEqual(self.p.points[0][0],.25,places=2)
    def test_edit_saved_zone_by_drag_and_cancel(self):
        self.draw(); self.click(80,80); self.assertTrue(self.p.finish()); original=[q[:] for q in self.p.points]
        self.p.edit_requested.connect(self.p.start_edit); self.drag(320,80,280,120); self.assertTrue(self.p.edit); self.assertTrue(self.p.closed); self.assertEqual(len(self.p.points),4); self.assertNotEqual(self.p.points,original)
        self.p.cancel(); self.assertEqual(self.p.points,original)
    def test_redraw_and_cancel(self):
        self.draw(); self.click(80,80); self.p.finish(); original=[q[:] for q in self.p.points]; self.p.start_edit(); self.p.redraw(); self.assertFalse(self.p.closed); self.assertEqual(self.p.points,[]); self.p.cancel(); self.assertEqual(self.p.points,original)
    def test_drag_direction_arrow_on_full_frame(self):
        self.p.cancel()
        self.p.full=True
        arrows=[]
        self.p.direction_changed.connect(arrows.append)
        self.p.set_direction_editor(True)
        self.click(200,200)
        self.assertEqual(arrows,[])
        self.drag(320,200,80,200)
        self.assertEqual(arrows,[[[.8,.5],[.2,.5]]])
        self.assertEqual(self.p.points,[])
        self.p.direction=arrows[0]; self.p.set_direction_editor(False)
        self.assertFalse(self.p.grab().isNull())
    def test_drag_closed_and_save(self):
        self.draw(); self.click(80,80); self.drag(320,320,290,270); self.assertTrue(self.p.closed); self.assertEqual(len(self.p.points),4); self.assertAlmostEqual(self.p.points[2][0],.725,places=2); self.assertTrue(self.p.finish())
