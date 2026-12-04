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
        self.assertEqual(app.initial_window_size(800,600),(app.dashboard_window_min_width(),552))
        self.assertEqual(app.initial_window_size(1920,1080,1100),(1100,660))
        self.assertEqual(app.dashboard_grid_min_width(),544)
        self.assertEqual(app.dashboard_window_min_width(),992)
        self.assertEqual(app.dashboard_window_min_width(280,16),1036)
    def test_system_status_fits_both_cameras_on_first_show(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from PySide6.QtTest import QTest

        with TemporaryDirectory() as td:
            root=Path(td)
            config=root/'settings.json'
            config.write_text('{"cameras":[{"id":"dock","name":"Dock"},{"id":"gate","name":"Gate"}]}',encoding='utf8')
            style=self.qt.styleSheet()
            self.qt.setStyleSheet(app.STYLE)
            with patch.object(app,'DATA',root), patch.object(app,'CFG',config):
                win=app.Window()
                try:
                    win.resize(1100,1100)
                    win.show()
                    QTest.qWait(300)
                    self.assertIs(win.stack.currentWidget(),win.system_status)
                    self.assertEqual(win.sidebar.y(),win.home.y())
                    self.assertEqual(win.sidebar.height(),win.sidebar.maximumHeight())
                    self.assertLess(win.sidebar.height(),win.home.height())
                    self.assertEqual(win.system_status.scroll.verticalScrollBar().maximum(),0)
                finally:
                    win.shutdown()
                    win.hide()
                    self.qt.removeEventFilter(win)
                    win.deleteLater()
                    self.qt.setStyleSheet(style)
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
        self.assertEqual(app.dashboard_rows([260]*5,800),((0,1),(2,3),(4,)))
        self.assertEqual(app.dashboard_rows([260]*5,804),((0,1,2),(3,4)))
        self.assertEqual(app.dashboard_rows([260]*5,1076),((0,1,2,3),(4,)))
        self.assertEqual(app.dashboard_rows([260]*6,1348),((0,1,2,3,4),(5,)))
        self.assertEqual(app.dashboard_rows([260]*3,1800),((0,1,2),))
        self.assertEqual(app.dashboard_rows([260]*3,531),((0,1),(2,)))
        self.assertEqual(app.dashboard_rows([260]*3,532),((0,1),(2,)))
        self.assertEqual(app.dashboard_rows([260],100),((0,),))
        self.assertEqual(app.dashboard_rows([],800),())
    def test_reflow_enforces_window_and_grid_minimum(self):
        outer=app.QMainWindow(); home=app.QWidget(); scroll=app.QScrollArea()
        scroll.setFrameShape(app.QFrame.NoFrame); scroll.resize(1500,600)
        host=app.QWidget(); grid=app.QVBoxLayout(host); scroll.setWidget(host)
        cards=[app.QFrame() for _ in range(6)]
        for card in cards: card.preferred_width=260
        win=SimpleNamespace(cards=cards,home=home,scroll=scroll,grid=grid,row_signature=None,
                            minimumWidth=outer.minimumWidth,setMinimumWidth=outer.setMinimumWidth)
        win.clear_dashboard_rows=lambda:app.Window.clear_dashboard_rows(win)
        app.Window.reflow_dashboard(win)
        gutter=max(app.DASHBOARD_SCROLL_GUTTER,scroll.verticalScrollBar().sizeHint().width())
        self.assertEqual(home.minimumWidth(),app.dashboard_grid_min_width(260,gutter))
        self.assertEqual(outer.minimumWidth(),app.dashboard_window_min_width(260,gutter))
        self.assertEqual(win.row_signature[0],((0,1,2,3,4),(5,)))
        scroll.resize(500,600); app.Window.reflow_dashboard(win)
        self.assertEqual(win.row_signature[0],((0,1),(2,3),(4,5)))
        cards[0].preferred_width=280; app.Window.reflow_dashboard(win)
        self.assertEqual(outer.minimumWidth(),app.dashboard_window_min_width(280,gutter))
        self.assertTrue(all(card.width()==280 for card in cards))
        outer.close(); scroll.close(); home.close()
    def test_move_slots(self):
        self.assertEqual(app.move_slot(['A','B','C','D'],0,3),['B','C','D','A'])
        self.assertEqual(app.move_slot(['A','B','C','D'],3,0),['D','A','B','C'])
        self.assertEqual(app.move_slot(['A','B'],1,1),['A','B'])
        self.assertEqual(app.move_slot(['A','B'],-1,0),['A','B'])
    def test_move_camera_saves_without_rebuilding(self):
        from unittest.mock import Mock
        cams=[SimpleNamespace(c={'id':str(i)}) for i in range(4)]
        cards=[object() for _ in cams]
        saved=[]
        win=SimpleNamespace(cameras=cams[:],cards=cards[:],cfg={},row_signature=(),
                            reflow_dashboard=Mock(),system_status=Mock(),select_cards=Mock())
        win.save=lambda:saved.append([c.c['id'] for c in win.cameras])
        self.assertTrue(app.Window.move_camera(win,cams[3],cams[0]))
        self.assertEqual(win.cameras,[cams[3],cams[0],cams[1],cams[2]])
        self.assertEqual(win.cards,[cards[3],cards[0],cards[1],cards[2]])
        self.assertEqual(saved,[['3','0','1','2']])
        win.reflow_dashboard.assert_called_once()
        self.assertFalse(app.Window.move_camera(win,cams[0],cams[0]))
    def test_drop_targets_only_accept_same_dashboard(self):
        from unittest.mock import Mock
        win=SimpleNamespace(cfg={'dashboard_zones':True},cards=[])
        cam=lambda i:SimpleNamespace(c={'name':'Test','id':str(i),'zone':[]},status='Monitoring')
        a=app.CameraCard(win,cam(0)); b=app.CameraCard(win,cam(1)); win.cards=[a,b]
        mime=app.QMimeData(); mime.setData(app.CAMERA_DRAG_MIME,b'0')
        event=Mock(); event.source.return_value=a; event.mimeData.return_value=mime
        self.assertTrue(b.valid_drop(event)); self.assertFalse(a.valid_drop(event))
        win.move_camera=Mock(return_value=True); b.dragEnterEvent(event)
        self.assertTrue(b.property('dropTarget')); b.dropEvent(event)
        self.assertFalse(b.property('dropTarget')); win.move_camera.assert_called_once_with(a.cam,b.cam)
    def test_overlay_setting(self):
        win=SimpleNamespace(cfg={'dashboard_zones':True}); cam=SimpleNamespace(c={'name':'Test','zone':[[0,0],[1,0],[1,1]]},status='Monitoring',count=0,last_alert='',active=False,frame=None,demo=False,connection_stats=app.ConnectionStats())
        cam.points=lambda:cam.c['zone']; card=app.CameraCard(win,cam); card.refresh(); self.assertEqual(card.image.points,cam.c['zone']); win.cfg['dashboard_zones']=False; card.refresh(); self.assertEqual(card.image.points,[])
    def test_studio_link_opens_and_releases_focus(self):
        from unittest.mock import patch
        from PySide6.QtTest import QTest
        host=app.QWidget(); layout=app.QVBoxLayout(host)
        link=app.StudioLink(); layout.addWidget(link)
        host.show(); host.activateWindow(); link.setFocus(); self.qt.processEvents()
        self.assertEqual(link.focusPolicy(),app.Qt.TabFocus)
        self.assertFalse(link.openExternalLinks())
        url='https://buymeacoffee.com/jimhatesyou'
        with patch.object(app.QDesktopServices,'openUrl',return_value=True) as opened:
            link.linkActivated.emit(url); QTest.qWait(20)
            opened.assert_called_once_with(app.QUrl(url))
            self.assertFalse(link.hasFocus())
        host.close()
    def test_settings_footer_opens_motionping_repository(self):
        from unittest.mock import patch
        from PySide6.QtTest import QTest
        host=app.QWidget()
        host.cfg={'autostart':False}
        dialog=app.Preferences(host)
        link=dialog.findChild(app.FooterLink)
        dialog.show()
        try:
            self.assertIn('MotionPing on GitHub',link.text())
            with patch.object(app.QDesktopServices,'openUrl',return_value=True) as opened:
                QTest.mouseClick(link,app.Qt.LeftButton)
                opened.assert_called_once_with(app.QUrl('https://github.com/jimhatesyou/MotionPing'))
                self.assertTrue(dialog.isVisible())
        finally:
            dialog.close()
    def test_update_progress_and_failure(self):
        host=app.QWidget()
        dialog=app.UpdateProgress(host,'v1.0.7')
        dialog.receive(('download','Downloading installer',50,100))
        self.assertEqual(dialog.progress.value(),50)
        self.assertEqual(dialog.percent.text(),'50%')
        dialog.receive(('verify','Verifying SHA-256',100,100))
        self.assertEqual(dialog.progress.maximum(),0)
        dialog.receive(('ready','Windows installer validated.',0,0))
        self.assertEqual(dialog.progress.value(),100)
        self.assertIn('Windows installer validated.',dialog.log.toPlainText())
        dialog.handoff()
        self.assertIn('Launching verified update',dialog.log.toPlainText())
        dialog.fail(ValueError('checksum mismatch'))
        self.assertFalse(dialog.busy)
        self.assertIn('ERROR: checksum mismatch',dialog.log.toPlainText())
        dialog.close(); host.close()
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
