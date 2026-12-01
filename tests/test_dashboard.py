import os, unittest
from types import SimpleNamespace
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
try:
    import app
except ModuleNotFoundError as e:
    if e.name != 'PySide6': raise
    app=None

@unittest.skipIf(app is None,'PySide6 required for dashboard tests')
class Dashboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt=app.QApplication.instance() or app.QApplication([])
    def test_portrait_fit(self):
        import numpy as np
        p=app.DashboardPreview()
        p.set_frame(np.zeros((400,300,3),np.uint8))
        r=p.image_rect(); self.assertEqual((r.width(),r.height()),(225,300)); self.assertEqual((p.width(),p.height()),(225,300))
        p.points=[[.1,.1],[.9,.1],[.9,.9],[.1,.9]]; p.grab()
        p.set_frame(None); self.assertEqual((p.width(),p.height()),(225,300))
        p.set_frame(np.zeros((1080,1920,3),np.uint8)); self.assertEqual((p.width(),p.height()),(225,127))
        r=p.image_rect(); self.assertEqual(r.width(),225); self.assertLessEqual(abs(r.height()-126.5625),1)
        p.set_frame(None); self.assertEqual((p.width(),p.height()),(225,127))
        p.set_frame(np.zeros((640,640,3),np.uint8)); self.assertEqual((p.width(),p.height()),(225,225))
        p.set_frame(np.zeros((1920,1080,3),np.uint8)); self.assertEqual((p.width(),p.height()),(225,400))
    def test_default_window_size(self):
        self.assertEqual(app.initial_window_size(1920,1080),(1000,660))
        self.assertEqual(app.initial_window_size(800,600),(784,552))
    def test_card_width_is_orientation_independent(self):
        import numpy as np
        win=SimpleNamespace(cfg={'dashboard_zones':True})
        cam=SimpleNamespace(c={'name':'Test','zone':[]},status='Monitoring',count=0,last_alert='',active=False,frame=None,demo=False,connection_stats=app.ConnectionStats())
        cam.points=lambda:[]
        card=app.CameraCard(win,cam)
        cam.frame=np.zeros((400,300,3),np.uint8); card.refresh(); width=card.width(); portrait=card.sizeHint().height()
        cam.frame=np.zeros((1080,1920,3),np.uint8); card.refresh()
        self.assertEqual(card.width(),width)
        self.assertLess(card.sizeHint().height(),portrait)
    def test_compact_rows(self):
        self.assertEqual(app.dashboard_rows([260,260,424],800),((0,1),(2,)))
        self.assertEqual(app.dashboard_rows([260,260,424],1000),((0,1,2),))
        self.assertEqual(app.dashboard_rows([424,424],800),((0,),(1,)))
    def test_overlay_setting(self):
        win=SimpleNamespace(cfg={'dashboard_zones':True}); cam=SimpleNamespace(c={'name':'Test','zone':[[0,0],[1,0],[1,1]]},status='Monitoring',count=0,last_alert='',active=False,frame=None,demo=False,connection_stats=app.ConnectionStats())
        cam.points=lambda:cam.c['zone']; card=app.CameraCard(win,cam); card.refresh(); self.assertEqual(card.image.points,cam.c['zone']); win.cfg['dashboard_zones']=False; card.refresh(); self.assertEqual(card.image.points,[])
    def test_icons(self):
        for tray in (True,False):
            i=app.icon(tray); self.assertFalse(i.isNull()); self.assertFalse(i.pixmap(16,16).isNull())
        b=app.tool_button('pause','Pause all',lambda:None); self.assertEqual(b.text(),''); self.assertEqual(b.toolTip(),'Pause all'); app.set_tool_action(b,'play','Resume all'); self.assertEqual(b.accessibleName(),'Resume all')

    def test_card_stats_and_toolbar(self):
        from datetime import date
        win=SimpleNamespace(cfg={'dashboard_zones':True})
        cs=app.ConnectionStats(); now=app.time.monotonic(); cs.observe(now-2,True,True); cs.observe(now,True,True)
        cam=SimpleNamespace(c={'name':'Test','zone':[],'alert_day':date.today().isoformat(),'alerts_today':3},status='Monitoring',count=3,last_alert='',active=False,frame=None,demo=False,connection_stats=cs)
        cam.points=lambda:[]
        card=app.CameraCard(win,cam); card.refresh()
        self.assertEqual(card.stat_labels['stability'].text(),'100.0%')
        self.assertEqual(card.stat_labels['motion'].text(),'3')
        self.assertEqual(len(card.findChildren(app.QPushButton)),0)
        b=app.tool_button('captures','Open captures',lambda:None); self.assertFalse(b.icon().isNull()); self.assertEqual(b.toolTip(),'Open captures')

    def test_wheel_does_not_change_adjustable_controls(self):
        from unittest.mock import Mock
        for control in (app.NoWheelSlider(app.Qt.Horizontal), app.NoWheelSpinBox(), app.NoWheelDoubleSpinBox()):
            control.setRange(0,10); control.setValue(5); event=Mock(); control.wheelEvent(event)
            event.ignore.assert_called_once(); self.assertEqual(control.value(),5)
    def test_interval_ruler_matches_handle(self):
        host=app.QWidget(); layout=app.QVBoxLayout(host); row=app.QHBoxLayout(); row.setContentsMargins(10,0,10,0)
        slider=app.NoWheelSlider(app.Qt.Horizontal); slider.setRange(0,8); row.addWidget(slider); layout.addLayout(row)
        ruler=app.IntervalRuler(slider); layout.addWidget(ruler); host.setStyleSheet(app.STYLE); host.resize(420,100); host.show(); self.qt.processEvents()
        expected=ruler.positions(); self.assertEqual(len(expected),9); self.assertTrue(all(a<b for a,b in zip(expected,expected[1:])))
        for i,x in enumerate(expected):
            slider.setValue(i); option=app.QStyleOptionSlider(); slider.initStyleOption(option)
            rect=slider.style().subControlRect(app.QStyle.CC_Slider,option,app.QStyle.SC_SliderHandle,slider)
            self.assertEqual(x,slider.x()-ruler.x()+rect.center().x())
        ruler.grab(); host.close()
