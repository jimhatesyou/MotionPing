import sys, os, json, time, base64, subprocess, ctypes, uuid, logging
from pathlib import Path
from collections import deque
from queue import SimpleQueue, Empty
from urllib.parse import urlsplit
import cv2
import numpy as np
from PySide6.QtCore import Qt,QTimer,QUrl,QPointF,QRectF,Signal,QLockFile,QSize,QByteArray,QEvent,QPropertyAnimation,QVariantAnimation,QEasingCurve,QMimeData
from PySide6.QtGui import QImage,QPixmap,QPainter,QColor,QPen,QPolygonF,QIcon,QDrag,QCursor,QDesktopServices
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QFrame,QSlider,QCheckBox,QDoubleSpinBox,QSpinBox,QAbstractSpinBox,QLineEdit,QDialog,QFormLayout,QFileDialog,QMessageBox,QSystemTrayIcon,QMenu,QSizePolicy,QStackedWidget,QScrollArea,QRadioButton,QButtonGroup,QGraphicsOpacityEffect,QStyle,QStyleOptionSlider,QProgressBar,QPlainTextEdit)
from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput
from PySide6.QtSvg import QSvgRenderer
from motion import MotionDetector, SmartService, SmartGate, SceneGuard, ObjectTracker, close_person, area_points, MODES, MODEL_NAME, DETECTION_INTERVALS, DEFAULT_INTERVAL, normalize_interval, apply_detection_preset, normalize_detection_settings, ConnectionStats, today_count, record_today, format_elapsed
from motion import DIRECTION_MODES, normalize_direction
from stream import Stream, CaptureWriter, EventCapture, capture_folder, legacy_capture_folder, assign_capture_folder, normalize_clip_limit
from media import MediaWorker
from updates import UpdateClient, installer_is_running, launch_installer
from version import DEFAULT_REPOSITORY, VERSION
BASE=Path(__file__).resolve().parent
DATA=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'MotionPing'
DATA.mkdir(parents=True,exist_ok=True)
CFG=DATA/'settings.json'
CAM_DEFAULT={'name':'Camera','zone':[], 'sensitivity':65,'duration':.4,'detection_interval':DEFAULT_INTERVAL,'cooldown':12,'sound':'','volume':80,'allow_plain':False,'url_secret':'','enabled':True,'pause_media':False,'area':'custom','detection_mode':'all','capture_snapshot':False,'capture_video':False,'capture_seconds':10,'capture_stop_on_quiet':True,'alert_day':'','alerts_today':0,'tuning_locked':True}
DEFAULT={'cameras':[], 'autostart':False,'dashboard_zones':True,'alert_popover':True}
def protect(s, decrypt=False):
    if not s: return ''
    if sys.platform!='win32': return ''
    from ctypes import wintypes
    class BLOB(ctypes.Structure):
        _fields_=[('cbData',wintypes.DWORD),('pbData',ctypes.POINTER(ctypes.c_ubyte))]
    data=base64.b64decode(s) if decrypt else s.encode('utf-8')
    buf=ctypes.create_string_buffer(data)
    inp=BLOB(len(data),ctypes.cast(buf,ctypes.POINTER(ctypes.c_ubyte))); out=BLOB()
    crypt=ctypes.windll.crypt32; kernel=ctypes.windll.kernel32
    kernel.LocalFree.argtypes=[ctypes.c_void_p]; kernel.LocalFree.restype=ctypes.c_void_p
    fn=crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    if not fn(ctypes.byref(inp),None,None,None,None,1,ctypes.byref(out)): raise OSError('Windows credential storage failed')
    try: result=ctypes.string_at(out.pbData,out.cbData)
    finally: kernel.LocalFree(ctypes.cast(out.pbData,ctypes.c_void_p))
    return result.decode('utf-8') if decrypt else base64.b64encode(result).decode('ascii')

# Original vector artwork inspired by the selected Zone concept.
ZONE_MARK = '<path d="M9 19V12Q9 8 13 8H21 M43 8H51Q55 8 55 12V19 M55 45V52Q55 56 51 56H43 M21 56H13Q9 56 9 52V45" fill="none" stroke="#5ce0b6" stroke-width="3.8" stroke-linecap="round"/><circle cx="19" cy="40" r="3" fill="#287d70"/><circle cx="27" cy="34" r="3.7" fill="#38a891"/><circle cx="36" cy="27" r="4.5" fill="#4cd1ae"/><circle cx="46" cy="20" r="5.5" fill="#78f3d5"/>'
APP_TILE = '<defs><linearGradient id="tile" x2="0" y2="1"><stop stop-color="#233746"/><stop offset="1" stop-color="#0c171f"/></linearGradient></defs><rect x="1.5" y="1.5" width="61" height="61" rx="15" fill="url(#tile)" stroke="#366073" stroke-width="1.5"/><rect x="10" y="9" width="44" height="46" rx="3" fill="#174238" opacity=".45"/>'
TRAY_MARK = '<path d="M7 20V10Q7 7 10 7H20 M44 7H54Q57 7 57 10V20 M57 44V54Q57 57 54 57H44 M20 57H10Q7 57 7 54V44" fill="none" stroke="#5ce0b6" stroke-width="5" stroke-linecap="round"/><circle cx="20" cy="42" r="4" fill="#329d89"/><circle cx="32" cy="32" r="5" fill="#4cd1ae"/><circle cx="45" cy="21" r="7" fill="#78f3d5"/>'
TOOL_MARKS={
    'all':'<path d="M4 8V4H8 M16 4H20V8 M20 16V20H16 M8 20H4V16 M8 12H16"/>',
    'vehicles':'<path d="M5 17H19V11L16 6H8L5 11Z M5 11H19 M5 17V20 M19 17V20 M7 14H9 M15 14H17 M2 11H5 M19 11H22"/>',
    'people':'<circle cx="12" cy="4" r="2"/><path d="M4 9L12 12 20 9 M12 7V15 M12 15L7 21 M12 15L17 21"/>',
    'both':'<circle cx="9" cy="7" r="3"/><path d="M3 21V18A6 6 0 0 1 15 18V21 M16 4A3 3 0 0 1 16 10 M21 21V18A6 6 0 0 0 17 12"/>',
    'unknown':'<path d="M4 8V4H8 M16 4H20V8 M20 16V20H16 M8 20H4V16"/>',
    'lock':'<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7A4 4 0 0 1 16 7V10"/><path d="M12 14V17"/>',
    'unlock':'<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7A4 4 0 0 1 15.5 5"/><path d="M12 14V17"/>',
    'captures':'<rect x="3" y="6" width="16" height="15" rx="2"/><path d="M7 3H19Q22 3 22 6V17 M3 17L8 12 13 17 15 15 19 19"/><circle cx="14" cy="10" r="1"/>',
    'signal':'<path d="M4 20V16 M9 20V12 M14 20V8 M19 20V4"/>',
    'clock':'<circle cx="12" cy="12" r="9"/><path d="M12 7V12L15 14"/>',
    'motion':'<path d="M4 8V4H8 M16 4H20V8 M20 16V20H16 M8 20H4V16 M5 12H9L11 8 14 16 16 12H19"/>',
    'pause':'<path d="M8 5V19 M16 5V19"/>',
    'play':'<path d="M8 5L19 12 8 19Z"/>',
    'update':'<path d="M20 11A8 8 0 1 0 18 17 M20 4V11H13"/>',
    'settings':'<path d="M10 3H14L14.7 5.7 16.5 6.7 19.2 6 21.2 9.5 19.2 11.5V13L21.2 15 19.2 18.5 16.5 17.8 14.7 18.8 14 21H10L9.3 18.8 7.5 17.8 4.8 18.5 2.8 15 4.8 13V11.5L2.8 9.5 4.8 6 7.5 6.7 9.3 5.7Z"/><circle cx="12" cy="12" r="3"/>'}

def svg_icon(mark,view=64,sizes=(16,20,24,32,48,64,128,256)):
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {view} {view}">{mark}</svg>'
    renderer=QSvgRenderer(QByteArray(svg.encode('utf-8'))); result=QIcon()
    for size in sizes:
        pix=QPixmap(size,size); pix.fill(Qt.transparent); p=QPainter(pix); renderer.render(p); p.end(); result.addPixmap(pix)
    return result

def icon(tray=False):
    return svg_icon(TRAY_MARK if tray else APP_TILE+ZONE_MARK)

def toolbar_icon(name,color="#dce7ee"):
    return svg_icon(f'<g fill="none" stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{TOOL_MARKS[name]}</g>',24,(18,20,24,32,40,48))

def set_tool_action(b,name,tip):
    b.setIcon(toolbar_icon(name)); b.setToolTip(tip); b.setAccessibleName(tip); b.setStatusTip(tip)

def tool_button(name,tip,fn):
    b=QPushButton(); b.setObjectName('toolbarButton'); b.setFixedSize(40,40); b.setIconSize(QSize(21,21)); set_tool_action(b,name,tip); b.clicked.connect(fn); return b

class Preview(QWidget):
    changed=Signal(list)
    edit_requested=Signal()
    direction_changed=Signal(list)
    def __init__(self):
        super().__init__(); self.setMinimumSize(320,400); self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
        self.img=None; self.points=[]; self.edit=False; self.active=False; self.old=[]; self.rect=QRectF(); self.setMouseTracking(True); self.hover=None
        self.full=False; self.closed=False; self.drag_index=None; self.press_pos=None; self.dragged=False
        self.direction=[]; self.drawing_direction=False; self.direction_draft=[]
    def set_direction_editor(self,enabled):
        self.drawing_direction=enabled; self.direction_draft=[]
        if enabled: self.setCursor(Qt.CrossCursor)
        else: self.unsetCursor()
        self.update()
    def set_frame(self,frame):
        if frame is None: self.img=None
        else:
            rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB); h,w=rgb.shape[:2]
            self.img=QImage(rgb.data,w,h,rgb.strides[0],QImage.Format_RGB888).copy()
        self.update()
    def reset_pointer(self):
        self.drag_index=None; self.press_pos=None; self.dragged=False; self.hover=None; self.unsetCursor()
    def start_edit(self):
        self.old=[q[:] for q in self.points]; self.edit=True; self.closed=len(self.points)>=3; self.reset_pointer(); self.update()
    def redraw(self):
        if not self.edit: return
        self.points=[]; self.closed=False; self.reset_pointer(); self.update()
    def finish(self):
        if len(self.points)<3: return False
        poly=np.asarray(self.points,np.float32)
        if abs(cv2.contourArea(poly))<.003: return False
        self.edit=False; self.closed=True; self.reset_pointer(); self.changed.emit([q[:] for q in self.points]); self.update(); return True
    def cancel(self):
        self.points=[q[:] for q in self.old]; self.edit=False; self.closed=len(self.points)>=3; self.reset_pointer(); self.update()
    def norm(self,pos,clamp=False):
        if self.rect.width()<=0 or self.rect.height()<=0 or (not clamp and not self.rect.contains(pos)): return None
        x=(pos.x()-self.rect.left())/self.rect.width(); y=(pos.y()-self.rect.top())/self.rect.height()
        return [max(0.,min(1.,x)),max(0.,min(1.,y))]
    def screen(self,pt): return QPointF(self.rect.x()+pt[0]*self.rect.width(),self.rect.y()+pt[1]*self.rect.height())
    def hit(self,pos):
        if self.rect.isEmpty() or not self.points: return None
        distances=[(self.screen(q)-pos).manhattanLength() for q in self.points]
        i=min(range(len(distances)),key=distances.__getitem__)
        return i if distances[i]<=12 else None
    def mousePressEvent(self,e):
        if self.drawing_direction:
            if self.img is not None and e.button()==Qt.LeftButton:
                point=self.norm(e.position())
                if point is not None: self.direction_draft=[point,point]
            return
        if self.img is None or (self.full and not self.edit): return
        if e.button()==Qt.RightButton and self.edit:
            self.reset_pointer()
            if self.points: self.points.pop(); self.closed=False; self.update()
        elif e.button()==Qt.LeftButton:
            i=self.hit(e.position())
            if not self.edit:
                if i is None: return
                self.edit_requested.emit()
                if not self.edit: return
            if i is not None:
                self.drag_index=i; self.press_pos=QPointF(e.position()); self.dragged=False; self.hover=None; self.setCursor(Qt.ClosedHandCursor); self.update()
            elif not self.closed:
                q=self.norm(e.position())
                if q is not None: self.points.append(q); self.hover=q; self.update()
    def move_handle(self,pos):
        if self.drag_index is None: return
        if not self.dragged and (pos-self.press_pos).manhattanLength()<4: return
        self.dragged=True
        q=self.norm(pos,clamp=True)
        if q is not None: self.points[self.drag_index]=q
    def mouseMoveEvent(self,e):
        if self.img is None: return
        if self.drawing_direction:
            if self.direction_draft:
                self.direction_draft[1]=self.norm(e.position(),clamp=True); self.update()
            return
        if self.drag_index is not None:
            self.move_handle(e.position()); self.update(); return
        i=self.hit(e.position())
        if i is not None: self.setCursor(Qt.PointingHandCursor if self.edit and not self.closed and i==0 and len(self.points)>=3 else Qt.OpenHandCursor)
        elif self.edit and not self.closed: self.setCursor(Qt.CrossCursor)
        else: self.unsetCursor()
        if self.edit:
            self.hover=self.points[0] if i==0 and len(self.points)>=3 and not self.closed else self.norm(e.position()); self.update()
    def mouseReleaseEvent(self,e):
        if self.drawing_direction:
            if e.button()==Qt.LeftButton and self.direction_draft:
                self.direction_draft[1]=self.norm(e.position(),clamp=True)
                arrow=normalize_direction(self.direction_draft)
                self.direction_draft=[]
                if arrow: self.direction_changed.emit(arrow)
                self.update()
            return
        if e.button()!=Qt.LeftButton or self.drag_index is None: return
        self.move_handle(e.position())
        if not self.dragged and self.drag_index==0 and not self.closed and len(self.points)>=3:
            self.closed=True
        self.reset_pointer(); self.update()
    def leaveEvent(self,e):
        if self.drag_index is None: self.hover=None; self.unsetCursor(); self.update()
        super().leaveEvent(e)
    def paintEvent(self,event):
        p=QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.fillRect(self.contentsRect(),QColor('#0b1016'))
        if self.img is None:
            p.setPen(QColor('#748392')); p.drawText(self.contentsRect(),Qt.AlignCenter,'No camera feed\nConnect a camera'); self.rect=QRectF(); return
        sz=self.img.size(); sz.scale(self.size(),Qt.KeepAspectRatio)
        self.rect=QRectF((self.width()-sz.width())/2,(self.height()-sz.height())/2,sz.width(),sz.height())
        p.drawImage(self.rect,self.img)
        ps=[self.screen(q) for q in (area_points({"area":"full"}) if self.full and not self.edit else self.points)]; c=QColor('#ffc15e' if self.active else '#5ce0b6'); p.setPen(QPen(c,2))
        closed=len(ps)>=3 and (not self.edit or self.closed)
        if closed:
            fill=QColor(c); fill.setAlpha(35); p.setBrush(fill); p.drawPolygon(QPolygonF(ps)); p.setBrush(Qt.NoBrush)
        elif len(ps)>=2: p.drawPolyline(QPolygonF(ps))
        if self.edit and not closed and self.drag_index is None and self.hover is not None and ps: p.drawLine(ps[-1],self.screen(self.hover))
        for i,point in enumerate([] if self.full and not self.edit else ps):
            p.setPen(QPen(c,2)); p.setBrush(c); p.drawEllipse(point,5 if self.edit else 3.5,5 if self.edit else 3.5)
            if self.edit and not closed and i==0 and len(ps)>=3:
                p.setBrush(Qt.NoBrush); p.drawEllipse(point,9,9)
        arrow=self.direction_draft or self.direction
        if arrow:
            start,tip=map(self.screen,arrow)
            delta=tip-start; length=np.hypot(delta.x(),delta.y())
            if length>=1:
                unit=delta/float(length); wing=QPointF(-unit.y(),unit.x())*6
                base=tip-unit*13
                p.setPen(QPen(QColor('#5ce0b6'),3)); p.drawLine(start,tip)
                p.drawPolyline(QPolygonF([base+wing,tip,base-wing]))
        p.end()

STYLE='''QWidget {background:transparent;color:#e0e7ee;font-family:"Segoe UI";font-size:13px;} QMainWindow{background:#101820;} QLabel#heading{font-size:25px;font-weight:650;} QLabel#section{font-size:17px;font-weight:600;} QLabel#muted{color:#96a7b6;font-size:12px;} QLabel#metric{font-size:24px;font-weight:650;color:#5ce0b6;} QFrame#panel{background:rgba(24,35,45,210);border:1px solid #2c3b48;border-radius:12px;} QFrame#panel QLabel,QFrame#panel QCheckBox {background:transparent;} QFrame#panel[selected="true"]{border:1px solid #5ce0b6;} QFrame#panel[dropTarget="true"]{border:1px solid #5ce0b6;background:rgba(42,78,76,230); } QFrame#sidebar{background:rgba(24,35,45,224);border:1px solid #40535f;border-radius:12px;} QFrame#statusCard{background:rgba(10,17,23,125);border:1px solid #354655;border-radius:8px;} QScrollArea,QStackedWidget{background:transparent;border:0;} QPushButton {background:#253340;border:1px solid #354655;border-radius:6px;padding:8px 12px;} QPushButton:hover{background:#344858;} QPushButton#toolbarButton{padding:0;border-radius:8px;} QPushButton#toolbarButton:hover{border-color:#5ce0b6;background:#304450;} QPushButton#toolbarButton:pressed{background:#426658;} QPushButton#toolbarButton:disabled{background:#18232d;border-color:#2c3b48;} QPushButton#toolbarButton:focus{border-color:#5ce0b6;} QPushButton#primary{background:#54c9a7;color:#102822;border:0;font-weight:650;} QPushButton#primary:hover{background:#78dfc1;} QLineEdit,QSpinBox,QDoubleSpinBox{background:#0d151d;border:1px solid #354655;border-radius:5px;padding:6px;selection-background-color:#357b69;} QWidget#stepper{background:transparent;} QSpinBox#stepperValue,QDoubleSpinBox#stepperValue{padding:3px 2px;border:1px solid #354655;border-radius:6px;} QSpinBox#stepperValue:focus,QDoubleSpinBox#stepperValue:focus{border-color:#5ce0b6;} QPushButton#stepperButton{background:#253340;border:1px solid #354655;border-radius:6px;padding:0;font-size:18px;font-weight:500;} QPushButton#stepperButton:hover{background:#344858;border-color:#5ce0b6;} QPushButton#stepperButton:pressed{background:#426658;} QPushButton#stepperButton:disabled{background:#18232d;color:#657583;border-color:#2c3b48;} 
QScrollBar:vertical, QScrollBar:horizontal {
    background:transparent; border:none; margin:0px;
}
QScrollBar:vertical {width:10px;}
QScrollBar:horizontal {height:10px;}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
    background:#455866; border:none; border-radius:3px;
}
QScrollBar::handle:vertical {min-height:28px; margin:2px 2px;}
QScrollBar::handle:horizontal {min-width:28px; margin:2px 2px;}
QScrollBar::handle:hover {background:#748897;}
QScrollBar::handle:pressed {background:#5ce0b6;}
QScrollBar::add-line, QScrollBar::sub-line {
    background:transparent; border:none; width:0px; height:0px;
}
QScrollBar::add-page, QScrollBar::sub-page {background:transparent; border:none;}
QAbstractScrollArea::corner {background:transparent; border:none;}
QSlider {background:transparent; border:none;}
QSlider::groove:horizontal {height:5px; background:#3b4957; border:none; border-radius:2px;}
QSlider::sub-page:horizontal, QSlider::add-page:horizontal {background:#3b4957; border:none; border-radius:2px;}
QSlider::handle:horizontal {background:#5ce0b6; border:none; width:14px; margin:-5px 0; border-radius:7px;}
QSlider::handle:horizontal:hover {background:#78dfc1;}
QSlider::handle:horizontal:pressed {background:#9cf2d8;}
QSlider::handle:horizontal:disabled {background:#657583;}
 QMenu{background:#202d38;border:1px solid #43515d;border-radius:8px;padding:5px;}
QMenu::item{padding:9px 20px;min-height:18px;border-radius:5px;margin:1px 0px;background:transparent;}
QMenu::item:selected{background:#3d5261;}
QMenu::indicator{width:15px;height:15px;margin-left:5px;}
QMenu::item:disabled{color:#748897;}
QMenu::separator{height:1px;background:#43515d;margin:5px 8px;}
QLabel#intervalTick{background:transparent;font-size:10px;color:#96a7b6;}
QLabel#intervalTickSelected{background:transparent;font-size:10px;color:#5ce0b6;}
QWidget#intervalTicks{background:transparent;}
 QRadioButton{spacing:7px;font-weight:600;background:transparent;} QRadioButton::indicator{width:13px;height:13px;border:1px solid #738797;border-radius:7px;background:#101820;} QRadioButton::indicator:checked{background:#5ce0b6;border:1px solid #5ce0b6;} QToolTip{color:#e0e7ee;background:#263440;border:1px solid #43515d;}'''


def load():
    try:
        cfg=DEFAULT|json.loads(CFG.read_text(encoding='utf8'))
    except (OSError,ValueError):
        cfg=DEFAULT.copy(); cfg['cameras']=[]
    cfg.pop('repository',None)  # Remove legacy custom update sources.
    # Preserve the old global setting for existing cameras only. Explicit per-camera values win.
    old_pause=bool(cfg.pop('pause_media',False))
    cfg['cameras']=[normalize_detection_settings(CAM_DEFAULT|{'pause_media':old_pause}|c) for c in cfg['cameras']]
    for camera in cfg['cameras']:
        camera['direction']=normalize_direction(camera.get('direction'))
    return cfg

class ToggleSwitch(QCheckBox):
    """Checkbox semantics, accessible label, keyboard support, and a painted on/off switch."""
    def __init__(self,text='',parent=None):
        super().__init__(text,parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(text)
        self.setSizePolicy(QSizePolicy.Preferred,QSizePolicy.Fixed)
    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text())+48,
                     max(26,self.fontMetrics().height()+8))
    def minimumSizeHint(self):
        return self.sizeHint()
    def hitButton(self,pos):
        return self.rect().contains(pos)
    def paintEvent(self,event):
        p=QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        checked=self.isChecked(); enabled=self.isEnabled()
        y=(self.height()-18)/2
        track=QRectF(2,y,34,18)
        p.setPen(QPen(QColor('#5ce0b6' if checked and enabled else '#526574'),1))
        p.setBrush(QColor('#54c9a7' if checked and enabled else '#344552' if enabled else '#293540'))
        p.drawRoundedRect(track,9,9)
        p.setPen(Qt.NoPen); p.setBrush(QColor('#effff9' if checked and enabled else '#a6b4c1' if enabled else '#657583'))
        p.drawEllipse(QRectF(20 if checked else 4,y+2,14,14))
        if self.hasFocus():
            p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor('#5ce0b6'),1,Qt.DotLine))
            p.drawRoundedRect(QRectF(0,y-2,38,22),11,11)
        p.setPen(QColor('#e0e7ee' if enabled else '#748392'))
        p.drawText(QRectF(44,0,max(0,self.width()-44),self.height()),Qt.AlignVCenter|Qt.AlignLeft,self.text())
        p.end()

def button(text,fn,primary=False):
    b=QPushButton(text); b.clicked.connect(fn)
    if primary: b.setObjectName('primary')
    return b

class FooterLink(QLabel):
    """Keep keyboard access to the website, but do not retain focus after activation."""
    def __init__(self,text,url,description,parent=None):
        super().__init__(f'<a href="{url}" style="color:#96a7b6;font-weight:600;text-decoration:none;">{text}</a>',parent)
        self.setObjectName('muted')
        self.setTextFormat(Qt.RichText)
        self.setTextInteractionFlags(Qt.LinksAccessibleByMouse|Qt.LinksAccessibleByKeyboard)
        self.setFocusPolicy(Qt.TabFocus)
        self.setOpenExternalLinks(False)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f'{description} (opens your browser)')
        self.setAccessibleName(description)
        self.linkActivated.connect(self.open_website)
    def open_website(self,url):
        self.clearFocus()
        QDesktopServices.openUrl(QUrl(url))
        # QLabel's internal text control finishes activation after the signal returns.
        QTimer.singleShot(0,self.clearFocus)

class StudioLink(FooterLink):
    def __init__(self,parent=None):
        super().__init__('JIMHUB STUDIOS','https://buymeacoffee.com/jimhatesyou',
                         'Support JIMHUB STUDIOS on Buy Me a Coffee',parent)

def label(text,kind=''):
    l=QLabel(text); l.setTextFormat(Qt.PlainText); l.setObjectName(kind); return l


_background_pixmap=None
def paint_background(widget):
    global _background_pixmap
    if _background_pixmap is None:
        _background_pixmap=QPixmap(); _background_pixmap.loadFromData(base64.b64decode(TOPO_JPEG))
    p=QPainter(widget); p.fillRect(widget.rect(),QColor('#0b1117'))
    if not _background_pixmap.isNull():
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        sz=_background_pixmap.size(); sz.scale(widget.size(),Qt.KeepAspectRatioByExpanding)
        target=QRectF((widget.width()-sz.width())/2,(widget.height()-sz.height())/2,sz.width(),sz.height())
        p.drawPixmap(target,_background_pixmap,QRectF(_background_pixmap.rect()))
        p.fillRect(widget.rect(),QColor(14,25,34,65))
    p.end()

class BackgroundWidget(QWidget):
    def paintEvent(self,event): paint_background(self)

class BackgroundDialog(QDialog):
    def paintEvent(self,event): paint_background(self)

class UpdateProgress(BackgroundDialog):
    """Live download progress; worker events are delivered through a thread-safe queue."""
    def __init__(self,win,tag):
        super().__init__(win); self.setWindowTitle('Updating MotionPing'); self.setMinimumWidth(490)
        self.busy=True; self.last_bucket=-1; self.setWindowModality(Qt.WindowModal)
        layout=QVBoxLayout(self); layout.setContentsMargins(20,20,20,20); layout.setSpacing(10)
        header=QHBoxLayout(); mark=QLabel(); mark.setPixmap(icon().pixmap(38,38)); header.addWidget(mark)
        titles=QVBoxLayout(); titles.addWidget(label('Updating MotionPing','section')); titles.addWidget(label(f'v{VERSION}  →  {tag}','muted')); header.addLayout(titles,1); layout.addLayout(header)
        row=QHBoxLayout(); self.stage=label('Preparing download…'); row.addWidget(self.stage,1); self.percent=label('','muted'); row.addWidget(self.percent); layout.addLayout(row)
        self.progress=QProgressBar(); self.progress.setRange(0,0); self.progress.setTextVisible(False); self.progress.setFixedHeight(12)
        self.progress.setStyleSheet('QProgressBar{background:#263541;border:0;border-radius:6px;} QProgressBar::chunk{background:#54c9a7;border-radius:6px;}')
        layout.addWidget(self.progress)
        self.transfer=label('Connecting to GitHub…','muted'); layout.addWidget(self.transfer)
        layout.addWidget(label('Activity log','section'))
        self.log=QPlainTextEdit(); self.log.setReadOnly(True); self.log.setMaximumBlockCount(300); self.log.setMinimumHeight(170)
        self.log.setStyleSheet('QPlainTextEdit{background:#0d151d;color:#a6b4c1;border:1px solid #354655;border-radius:8px;padding:8px;font-family:Consolas;font-size:12px;}')
        layout.addWidget(self.log)
        self.note=label('Your camera settings and captures will be preserved. MotionPing will restart after installation.','muted'); self.note.setWordWrap(True); layout.addWidget(self.note)
        self.close_button=button('Close',self.accept); self.close_button.hide()
        layout.addWidget(self.close_button,0,Qt.AlignRight)
        self.add_log('Update accepted. Preparing '+tag+'.')
    def add_log(self,message):
        if message: self.log.appendPlainText(f'[{time.strftime("%H:%M:%S")}] {message}')
    def receive(self,event):
        phase,message,received,total=event
        if message: self.add_log(message)
        if phase=='connecting':
            self.stage.setText('Connecting to GitHub…')
        elif phase=='download':
            self.stage.setText('Downloading update')
            if total>0:
                value=min(100,received*100//total)
                self.progress.setRange(0,100); self.progress.setValue(value); self.percent.setText(f'{value}%')
                self.transfer.setText(f'{received/1048576:.1f} / {total/1048576:.1f} MiB')
                bucket=value//10
            else:
                self.progress.setRange(0,0); self.percent.setText('')
                self.transfer.setText(f'{received/1048576:.1f} MiB downloaded')
                bucket=received//(5*1048576)
            if bucket>self.last_bucket and received:
                self.last_bucket=bucket; self.add_log(self.transfer.text())
        elif phase=='verify':
            self.stage.setText('Verifying update…'); self.progress.setRange(0,0); self.percent.setText('')
            self.transfer.setText('Checking download integrity')
        elif phase=='ready':
            self.stage.setText('Ready to install'); self.progress.setRange(0,100); self.progress.setValue(100); self.percent.setText('100%')
            self.transfer.setText('Download verified')
    def handoff(self):
        self.stage.setText('Starting installer…'); self.transfer.setText('MotionPing is closing for installation')
        self.add_log('Launching verified update. Installation progress follows in Windows Setup.')
    def finish_for_shutdown(self):
        # A modal dialog that refuses Close can veto QApplication.quit().
        self.busy=False; self.hide(); self.accept()
    def fail(self,error):
        self.busy=False; self.stage.setText('Update failed'); self.percent.setText('')
        self.progress.setRange(0,100); self.progress.setValue(0); self.transfer.setText('MotionPing remains installed')
        self.add_log('ERROR: '+str(error)); self.note.setText('Close this window and retry the update.'); self.close_button.show()
    def reject(self):
        if not self.busy: super().reject()
    def closeEvent(self,event):
        if self.busy: event.ignore()
        else: super().closeEvent(event)

class CameraDialog(BackgroundDialog):
    def __init__(self,win,c):
        super().__init__(win); self.setWindowTitle('Camera connection'); self.setMinimumWidth(560); self.c=c
        l=QVBoxLayout(self); f=QFormLayout(); l.addLayout(f)
        self.name=QLineEdit(c['name']); f.addRow('Name',self.name)
        try: url=protect(c['url_secret'],True)
        except Exception: url=''
        self.url=QLineEdit(url); self.url.setEchoMode(QLineEdit.Password); self.url.setPlaceholderText('rtsps://…'); show=QPushButton('Show'); show.setCheckable(True); show.toggled.connect(lambda b:self.url.setEchoMode(QLineEdit.Normal if b else QLineEdit.Password)); rr=QHBoxLayout(); rr.addWidget(self.url,1); rr.addWidget(show); f.addRow('Stream URL',rr)
        self.plain=ToggleSwitch('Allow unencrypted local RTSP fallback'); self.plain.setChecked(c['allow_plain']); l.addWidget(self.plain)
        note=label('Paste a camera RTSP/RTSPS URL. Stored with Windows user encryption. The decoder does not verify TLS certificates; use a trusted LAN.','muted'); note.setWordWrap(True); l.addWidget(note)
        r=QHBoxLayout(); r.addStretch(); r.addWidget(button('Cancel',self.reject)); r.addWidget(button('Save',self.apply,True)); l.addLayout(r)
    def apply(self):
        url=self.url.text().strip(); name=self.name.text().strip()
        try:
            if not name: raise ValueError()
            if url:
                u=urlsplit(url)
                if u.scheme not in ('rtsp','rtsps') or not u.hostname: raise ValueError()
                _=u.port
            secret=protect(url)
        except Exception:
            QMessageBox.warning(self,'Camera','Enter a name and a valid RTSP/RTSPS URL. Leave URL empty for demo mode.'); return
        self.c.update(name=name,url_secret=secret,allow_plain=self.plain.isChecked()); self.accept()

class Camera:
    def __init__(self,win,c):
        self.win=win; self.c=c; self.stream=None; self.detector=MotionDetector(); self.last_seq=-1; self.frame=None; self.live=False; self.demo=False; self.start=0; self.score=0.; self.active=False; self.status='Offline'; self.last_alert='No alerts yet'; self.count=0; self.editing=False; self.demo_zone=[]; self.demo_area='custom'; self.smart_gate=SmartGate(); self.scene_guard=SceneGuard(); self.tracker=ObjectTracker(); self.pending=None; self.next_infer=0.; self.capture=EventCapture(win.capture_writer); self.connection_stats=ConnectionStats(); self.sync_capture_folder(); self.connect()
    def reset_detection(self):
        self.capture.finish()
        self.detector.reset(); self.smart_gate.reset(); self.scene_guard.reset(); self.tracker.reset(); self.next_infer=0.
        self.smart_motion_ready=False
        if self.pending: self.pending[0].cancel(); self.pending=None
    def sync_capture_folder(self):
        # Finalize and wait for this camera's queued writes before renaming its directory.
        self.capture.finish()
        for job in self.capture.jobs[:]:
            try: job.result()
            except Exception: pass
        self.capture.poll()
        try:
            self.capture_path=assign_capture_folder(DATA/'Captures',self.c); return True
        except OSError:
            logging.exception('Could not update capture directory')
            self.capture_path=capture_folder(DATA/'Captures',self.c['capture_dir']) if self.c.get('capture_dir') else getattr(self,'capture_path',legacy_capture_folder(DATA/'Captures',self.c['id']))
            self.capture.status='Capture folder update failed'; return False
    def capture_folder(self): return self.capture_path
    def points(self): return area_points(self.c,self.demo,self.demo_zone,self.demo_area)
    def area(self): return self.demo_area if self.demo else self.c.get('area','custom')
    def connect(self):
        if self.stream: self.stream.close()
        self.stream=None; self.frame=None; self.live=False; self.demo=False; self.last_seq=-1; self.reset_detection(); self.active=False; self.score=0; self.status='Offline'
        try: url=protect(self.c['url_secret'],True)
        except Exception: self.status='Stream credential unavailable'; return
        if url and self.c['enabled']:
            self.stream=Stream(url,self.c['allow_plain']); self.status='Connecting'
        elif not self.c['enabled']: self.status='Disabled'
    def toggle_demo(self):
        if self.demo: self.connect(); return
        if self.stream: self.stream.close(); self.stream=None
        self.demo=True; self.start=time.monotonic(); self.demo_zone=[]; self.demo_area='custom'; self.reset_detection(); self.live=False
    def tick(self,now):
        self.capture.poll()
        frame=None
        if self.demo:
            frame=np.full((480,640,3),(43,53,62),np.uint8); cv2.rectangle(frame,(75,40),(565,440),(85,88,92),-1)
            for x in range(100,560,55): cv2.line(frame,(x,240),(x+24,240),(145,148,150),2)
            t=(now-self.start)%8
            if t<4.5:
                x=int(560-t*126); cv2.rectangle(frame,(x,188),(x+105,292),(35,170,230),-1)
        elif self.stream:
            data,seq,state,mode=self.stream.snapshot()
            if data and now-data[1]<2.5 and state=='Live':
                if seq==self.last_seq: return
                self.last_seq=seq; frame=data[0]
            else: self.status='Reconnecting' if state!='Connecting…' else 'Connecting'
        if frame is None:
            if self.live: self.reset_detection()
            self.frame=None; self.live=False; self.active=False; self.score=0.; return
        if not self.live: self.reset_detection()
        self.live=True; self.frame=frame
        points=self.points()
        if not self.c['enabled'] or self.win.paused or self.editing or len(points)<3:
            self.capture.finish(); self.status='Disabled' if not self.c['enabled'] else 'Paused' if self.win.paused else 'Editing zone' if self.editing else 'Set zone'; self.active=False; self.score=0.; return
        mode=self.c.get('detection_mode','all')
        if mode not in MODES: mode='all'
        if mode!='all' and self.scene_guard.update(frame,now):
            self.suppress_scene(now,frame); return
        self.score,self.active,fire=self.detector.update(frame,points,self.c['sensitivity'],self.c['duration'],self.c['cooldown'],now,self.c.get('detection_interval',DEFAULT_INTERVAL))
        self.status='Motion' if self.active else 'Demo' if self.demo else 'Monitoring'
        if mode!='all':
            fire=False; service=self.win.smart; service.ensure(); state=service.status()
            self.smart_gate.observe(self.active,now)
            vehicle_mode=mode in ('vehicles','both')
            if self.active:
                self.smart_motion_ready=(self.detector.motion_since is not None
                                         and now-self.detector.motion_since>=self.c['duration'])
            if self.smart_gate.quiet_since is not None and now-self.smart_gate.quiet_since>=1.5:
                self.smart_motion_ready=False
                self.tracker.reset()
                if self.pending: self.pending[0].cancel(); self.pending=None
            if state!='Ready': self.status=state
            elif self.active: self.status='Checking motion'
            if self.pending and self.pending[0].done():
                future,started,changed,zone=self.pending; self.pending=None
                try:
                    boxes=future.result()
                    # Reject stale results and invalidate tracks on a close obstruction.
                    if now-started<=3 and (self.active or (self.smart_gate.quiet_since is not None and now-self.smart_gate.quiet_since<1.5)):
                        if close_person(boxes) and mode=='vehicles':
                            self.scene_guard.hold(now); self.suppress_scene(now,frame); return
                        direction=self.c.get('direction') if mode in DIRECTION_MODES else None
                        kinds=self.tracker.update(boxes,changed,zone,started,direction)
                        if kinds is not None:
                            if not vehicle_mode or self.smart_motion_ready:
                                fire=self.smart_gate.accept(mode,kinds,now,self.c['cooldown'])
                            if self.active: self.status='Vehicle' if 'vehicle' in kinds else 'Person' if 'person' in kinds else 'Unknown motion'
                except Exception: self.status='AI error'; service.error=True
            # Collect vehicle observations from motion onset so a short pass has
            # enough frames to confirm a track. Duration still gates the alert.
            if (state=='Ready' and self.active and self.pending is None and not self.smart_gate.latched
                    and now>=self.next_infer and (vehicle_mode or self.smart_motion_ready)
                    and now-self.smart_gate.last_alert>=self.c['cooldown']):
                future=service.submit(frame)
                if future:
                    self.pending=(future,now,self.detector.changed.copy(),self.detector.mask.copy())
                    self.next_infer=now+(.25 if vehicle_mode else .35)
        if not self.demo:
            self.capture.observe(frame,now,self.active,fire,self.c.get('capture_snapshot',False),self.c.get('capture_video',False),self.capture_folder(),self.c['name'],self.c.get('capture_seconds',10),self.c.get('capture_stop_on_quiet',True))
        if fire:
            self.count+=1
            if not self.demo:
                record_today(self.c)
                try: self.win.save()
                except OSError: logging.exception("Could not persist daily alert count")
            self.last_alert=time.strftime('%I:%M:%S %p'); self.win.alerts.enqueue(self,motion=not self.demo)
    def suppress_scene(self,now,frame):
        # Preserve cooldown and discard unaccepted candidates. Already accepted
        # fixed-length clips continue to their selected duration, even if blocked.
        if not self.demo:
            self.capture.finish_event(now,allow_trailing=True)
            self.capture.observe(frame,now,False,False,self.c.get('capture_snapshot',False),self.c.get('capture_video',False),self.capture_folder(),self.c['name'],self.c.get('capture_seconds',10),self.c.get('capture_stop_on_quiet',True))
        self.detector.reset(); self.tracker.reset()
        self.smart_motion_ready=False
        if self.pending: self.pending[0].cancel(); self.pending=None
        self.smart_gate.observe(False,now)
        self.active=False; self.score=0.; self.status='Stabilizing scene'
    def close(self):
        self.reset_detection()
        if self.stream: self.stream.close()

class Alerts:
    def __init__(self,win):
        self.win=win; self.media=MediaWorker(); self.queue=deque(); self.current=None; self.phase='idle'; self.future=None; self.deadline=0; self.held=False
        self.player=QMediaPlayer(win); self.audio=QAudioOutput(win); self.player.setAudioOutput(self.audio)
        self.player.mediaStatusChanged.connect(self.status); self.player.errorOccurred.connect(lambda *_:self.error()); self.player.durationChanged.connect(self.duration)
    def enqueue(self,cam,motion=False):
        if self.current and self.current[0]==cam.c['id']: return
        if any(a[0]==cam.c['id'] for a in self.queue): return
        if len(self.queue)>=20: return
        self.queue.append((cam.c['id'],cam.c['sound'],cam.c['volume'],bool(cam.c['pause_media']),bool(motion)))
    def tick(self,now):
        if self.phase=='idle' and self.queue:
            self.current=self.queue.popleft(); self.held=False
            if self.current[3] and sys.platform=='win32':
                self.future=self.media.pause(); self.phase='pausing'
            else: self.start(now)
        elif self.phase=='pausing' and self.future.done():
            try: self.held=bool(self.future.result())
            except Exception: self.win.notice('Windows media pause unavailable; playing chime normally.')
            self.phase='pre'; self.deadline=now+.5
        elif self.phase=='pre' and now>=self.deadline: self.start(now)
        elif self.phase=='playing' and now>=self.deadline: self.error()
        elif self.phase=='post' and now>=self.deadline:
            if self.held: self.future=self.media.resume(); self.phase='resuming'
            else: self.finish()
        elif self.phase=='resuming' and self.future.done():
            try:
                if self.future.result(): self.win.notice('Could not resume the media session. Check your media player.')
            except Exception: self.win.notice('Could not resume the media session. Check your media player.')
            self.finish()
    def start(self,now):
        self.phase='playing'; self.deadline=now+15
        camera_id,sound,volume,_,motion=self.current; path=Path(sound) if sound else BASE/'chime.wav'
        if not path.is_file(): path=BASE/'chime.wav'
        try:
            self.audio.setVolume(volume/100); self.player.setSource(QUrl.fromLocalFile(str(path)))
            if self.phase=='playing': self.player.play()
        except Exception: self.error()
        if motion:
            try: self.win.show_alert_popover(camera_id)
            except Exception: logging.exception('Could not display camera alert preview')
    def duration(self,d):
        if self.phase=='playing' and d>0: self.deadline=time.monotonic()+max(15,d/1000+10)
    def status(self,s):
        if self.phase!='playing': return
        if s==QMediaPlayer.EndOfMedia: self.end()
        elif s==QMediaPlayer.InvalidMedia: self.error()
    def end(self):
        self.phase='post'; self.deadline=time.monotonic()+(.5 if self.held else 0)
    def error(self):
        if self.phase!='playing': return
        self.end(); self.player.stop(); QApplication.beep(); self.win.notice('Alert sound could not play; check the selected audio file.')
    def finish(self): self.phase='idle'; self.current=None; self.held=False
    def close(self):
        self.queue.clear(); self.phase='closed'; self.player.stop(); self.media.shutdown()

def numeric_stepper(field):
    """Editable numeric field with explicit buttons, independent of native theme arrows."""
    field.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    field.setObjectName('stepperValue')
    field.setAlignment(Qt.AlignCenter)
    field.setMinimumWidth(64)
    field.setFixedHeight(34)
    field.setKeyboardTracking(False)
    row=QWidget(); row.setObjectName('stepper')
    layout=QHBoxLayout(row); layout.setContentsMargins(0,0,0,0); layout.setSpacing(4)
    minus=QPushButton('−'); plus=QPushButton('+')
    for control, text, action in ((minus,'Decrease',field.stepDown),(plus,'Increase',field.stepUp)):
        control.setObjectName('stepperButton'); control.setFixedSize(28,34)
        control.setAccessibleName(text); control.setToolTip(text)
        control.setAutoRepeat(True); control.clicked.connect(action)
    layout.addWidget(minus); layout.addWidget(field,1); layout.addWidget(plus)
    def update_buttons(*_):
        minus.setEnabled(field.value()>field.minimum())
        plus.setEnabled(field.value()<field.maximum())
    field.valueChanged.connect(update_buttons); update_buttons()
    return row

class NoWheelSlider(QSlider):
    def wheelEvent(self,event): event.ignore()

class NoWheelSpinBox(QSpinBox):
    def wheelEvent(self,event): event.ignore()

class NoWheelDoubleSpinBox(QDoubleSpinBox):
    def wheelEvent(self,event): event.ignore()

class IntervalRuler(QWidget):
    def __init__(self,slider):
        super().__init__(); self.slider=slider; self.setFixedHeight(30); self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed); self.setAccessibleName('Detection interval stops'); slider.valueChanged.connect(self.update)
    def positions(self):
        option=QStyleOptionSlider(); self.slider.initStyleOption(option)
        out=[]
        for i in range(len(DETECTION_INTERVALS)):
            option.sliderPosition=i; option.sliderValue=i
            rect=self.slider.style().subControlRect(QStyle.CC_Slider,option,QStyle.SC_SliderHandle,self.slider)
            out.append(self.slider.x()-self.x()+rect.center().x())
        return out
    def paintEvent(self,event):
        painter=QPainter(self); painter.setRenderHint(QPainter.Antialiasing)
        font=self.font(); font.setPixelSize(10); painter.setFont(font); fm=painter.fontMetrics()
        for i,(x,value) in enumerate(zip(self.positions(),DETECTION_INTERVALS)):
            color=QColor('#5ce0b6' if i==self.slider.value() else '#96a7b6'); painter.setPen(QPen(color,1)); painter.drawLine(x,0,x,10)
            text=f'{value:g}'; w=fm.horizontalAdvance(text); painter.drawText(max(0,min(self.width()-w,round(x-w/2))),24,text)
        painter.end()

class CameraPage(QWidget):
    def __init__(self,win,cam):
        super().__init__(); self.win=win; self.cam=cam; c=cam.c
        l=QVBoxLayout(self); l.setContentsMargins(0,0,0,0); l.setSpacing(8)
        h=QHBoxLayout(); self.name=label(c['name'],'section'); self.name.setWordWrap(True); h.addWidget(self.name,1); self.status=label('Offline','muted'); self.status.setWordWrap(True); h.addWidget(self.status); l.addLayout(h)
        nav=QHBoxLayout(); nav.addWidget(button('System status',win.dashboard)); nav.addWidget(button('Connection',self.connection)); l.addLayout(nav)
        side=QScrollArea(); side.setWidgetResizable(True); side.setFrameShape(QFrame.NoFrame); side.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); l.addWidget(side,1); panel=QWidget(); side.setWidget(panel); side.viewport().setAutoFillBackground(False); s=QVBoxLayout(panel); s.setContentsMargins(2,2,8,10); s.setSpacing(9)
        s.addWidget(label('Detection area','section'))
        self.preview=Preview(); self.preview.setMinimumSize(180,260); self.preview.setMaximumHeight(340); self.preview.points=c['zone'][:]; self.preview.full=cam.area()=='full'; self.preview.changed.connect(self.save_zone); self.preview.edit_requested.connect(self.edit); s.addWidget(self.preview)
        r=QHBoxLayout(); self.draw=button('Edit zone' if c['zone'] else 'Draw zone',self.edit); r.addWidget(self.draw); self.cancel=button('Cancel',self.cancel_edit); self.cancel.hide(); r.addWidget(self.cancel); self.redraw=button('Redraw',self.redraw_zone); self.redraw.hide(); r.addWidget(self.redraw); self.full=button('Full frame',self.select_full); r.addWidget(self.full); self.clear=button('Clear zone',self.clear_zone); r.addWidget(self.clear); s.addLayout(r)
        self.hint=label('Draw a boundary around the area you want to monitor.','muted'); self.hint.setWordWrap(True); s.addWidget(self.hint)
        self.direction_controls=QWidget(); direction_row=QHBoxLayout(self.direction_controls)
        direction_row.setContentsMargins(0,0,0,0)
        self.draw_direction=button('Draw direction',self.toggle_direction)
        self.clear_direction=button('Any direction',lambda:self.save_direction([]))
        direction_row.addWidget(self.draw_direction); direction_row.addWidget(self.clear_direction); direction_row.addStretch()
        s.addWidget(self.direction_controls)
        self.preview.direction_changed.connect(self.save_direction)
        s.addWidget(label('Detection mode','section')); self.mode_group=QButtonGroup(self); self.mode_buttons={}; self.mode_icons={}
        descriptions=[('all','All motion','Any movement, without AI.'),('vehicles','Vehicles only','Ignore people and unknown motion.'),('people','People only','Ignore vehicles and unknown motion.'),('both','Vehicles & people','Ignore unclassified movement.'),('unknown','Unknown motion','No recognized moving person or vehicle.')]
        for mode,title,desc in descriptions:
            group=QVBoxLayout(); group.setSpacing(2); radio=QRadioButton(title); radio.setIconSize(QSize(22,22)); radio.setAccessibleName(title); radio.setToolTip(desc); self.mode_group.addButton(radio); self.mode_buttons[mode]=radio; group.addWidget(radio)
            detail=label(desc,'muted'); detail.setContentsMargins(43,0,0,3); detail.setWordWrap(True); group.addWidget(detail); s.addLayout(group)
            radio.clicked.connect(lambda checked,m=mode:self.set_mode(m) if checked else None)
        self.ai_status=label('','muted'); s.addWidget(self.ai_status); self.retry_ai=button('Retry AI model',self.retry_model); s.addWidget(self.retry_ai)
        tuning_head=QHBoxLayout(); tuning_head.addWidget(label('Motion detection','section')); tuning_head.addStretch(); self.lock_note=label('','muted'); tuning_head.addWidget(self.lock_note); self.lock_btn=tool_button('lock','Unlock advanced detection settings',self.toggle_tuning); self.lock_btn.setFixedSize(32,32); tuning_head.addWidget(self.lock_btn); s.addLayout(tuning_head)
        self.metric=label('0.0% changed','metric'); s.addWidget(self.metric)
        self.tuning_panel=QWidget(); self.tuning_panel.setObjectName('tuningPanel'); tuning=QVBoxLayout(self.tuning_panel); tuning.setContentsMargins(0,0,0,0); tuning.setSpacing(9); s.addWidget(self.tuning_panel)
        self.senslabel=label(''); tuning.addWidget(self.senslabel); self.sens=NoWheelSlider(Qt.Horizontal); self.sens.setRange(1,100); self.sens.setValue(c['sensitivity']); tuning.addWidget(self.sens)
        self.interval_label=label(''); tuning.addWidget(self.interval_label)
        self.interval=NoWheelSlider(Qt.Horizontal); self.interval.setRange(0,len(DETECTION_INTERVALS)-1); self.interval.setSingleStep(1); self.interval.setPageStep(1); self.interval.setValue(DETECTION_INTERVALS.index(normalize_interval(c.get('detection_interval')))); self.interval.setAccessibleName('Detection interval')
        interval_tip='Time between the images compared for motion detection. Longer intervals can detect slower movement, but may keep motion active longer after an object stops.'
        self.interval.setToolTip(interval_tip); self.interval_label.setToolTip(interval_tip); ruler_host=QWidget(); ruler_layout=QVBoxLayout(ruler_host); ruler_layout.setContentsMargins(0,0,0,0); ruler_layout.setSpacing(1); slider_row=QHBoxLayout(); slider_row.setContentsMargins(10,0,10,0); slider_row.addWidget(self.interval); ruler_layout.addLayout(slider_row); self.interval_ruler=IntervalRuler(self.interval); ruler_layout.addWidget(self.interval_ruler); tuning.addWidget(ruler_host)
        f=QFormLayout(); self.dur=NoWheelDoubleSpinBox(); self.dur.setRange(0,5); self.dur.setSingleStep(.1); self.dur.setSuffix(' s'); self.dur.setValue(c['duration']); f.addRow('Minimum motion',numeric_stepper(self.dur)); self.cool=NoWheelSpinBox(); self.cool.setRange(1,120); self.cool.setSuffix(' s'); self.cool.setValue(c['cooldown']); f.addRow('Alert cooldown',numeric_stepper(self.cool)); tuning.addLayout(f)
        s.addWidget(label('Alert sound','section')); self.sound=label('','muted'); self.sound.setWordWrap(True); s.addWidget(self.sound); r=QHBoxLayout(); r.addWidget(button('Choose',self.choose)); r.addWidget(button('Test',lambda:win.alerts.enqueue(cam))); r.addWidget(button('Default',self.default_sound)); s.addLayout(r)
        self.vol_label=label(''); s.addWidget(self.vol_label); self.vol=NoWheelSlider(Qt.Horizontal); self.vol.setRange(0,100); self.vol.setValue(c['volume']); s.addWidget(self.vol)
        self.pause_media=ToggleSwitch('Pause media during alert'); self.pause_media.setChecked(c['pause_media']); self.pause_media.setToolTip('Pause active Windows media 0.5 s before this chime and resume 0.5 s after it ends.'); self.pause_media.toggled.connect(self.set_media_pause); s.addWidget(self.pause_media)
        s.addWidget(label('Event captures','section'))
        self.snap=ToggleSwitch('Save midpoint snapshot'); self.snap.setChecked(c.get('capture_snapshot',False)); self.snap.setToolTip('Save a JPEG near the midpoint of each accepted motion event.'); self.snap.toggled.connect(lambda v:self.set_capture('capture_snapshot',v)); s.addWidget(self.snap)
        self.clip=ToggleSwitch('Record video'); self.clip.setChecked(c.get('capture_video',False)); self.clip.setToolTip('Save an MP4 starting at detected motion.'); s.addWidget(self.clip)
        self.clip_options=QWidget(); clip_layout=QVBoxLayout(self.clip_options); clip_layout.setContentsMargins(0,0,0,0); clip_layout.setSpacing(6)
        capture_form=QFormLayout(); self.clip_seconds=NoWheelSpinBox(); self.clip_seconds.setRange(1,60); self.clip_seconds.setSuffix(' s'); self.clip_seconds.setValue(normalize_clip_limit(c.get('capture_seconds',10))); self.clip_seconds.setToolTip('Recording length from the start of detected motion.'); capture_form.addRow('Recording duration',numeric_stepper(self.clip_seconds)); clip_layout.addLayout(capture_form)
        self.clip_stop=ToggleSwitch('Stop when motion ends'); self.clip_stop.setChecked(c.get('capture_stop_on_quiet',True)); self.clip_stop.setToolTip('When off, record the full selected duration even if motion stops.'); clip_layout.addWidget(self.clip_stop); s.addWidget(self.clip_options); self.clip_options.setVisible(self.clip.isChecked())
        self.clip.toggled.connect(self.clip_options.setVisible); self.clip.toggled.connect(lambda v:self.set_capture('capture_video',v)); self.clip_seconds.valueChanged.connect(lambda v:self.set_capture('capture_seconds',v)); self.clip_stop.toggled.connect(lambda v:self.set_capture('capture_stop_on_quiet',v))
        capnote=label('Local files only. No continuous recording. Files are kept until you delete them.','muted'); capnote.setWordWrap(True); s.addWidget(capnote)
        self.capture_status=label('No captures yet','muted'); self.capture_status.setWordWrap(True); s.addWidget(self.capture_status); s.addWidget(button('Open captures folder',lambda:win.open_captures(cam)))
        self.enabled=ToggleSwitch('Enable this camera'); self.enabled.setChecked(c['enabled']); self.enabled.toggled.connect(self.enable); s.addWidget(self.enabled); s.addStretch(); self.event=label('No alerts yet','muted'); s.addWidget(self.event); s.addWidget(button('Remove camera',lambda:win.remove(cam)))
        for control in (self.sens,self.interval,self.dur,self.cool,self.vol): control.valueChanged.connect(self.params)
        self.refresh_mode(); self.refresh_tuning(); self.params(); self.refresh_sound(); self.last_frame=None; self.zone_controls()
    def params(self,*_):
        interval=DETECTION_INTERVALS[self.interval.value()]
        changed=interval!=normalize_interval(self.cam.c.get('detection_interval'))
        self.cam.c['volume']=self.vol.value()
        if not self.cam.c.get('tuning_locked',True):
            self.cam.c.update(sensitivity=self.sens.value(),duration=self.dur.value(),cooldown=self.cool.value(),detection_interval=interval)
        self.senslabel.setText(f'Sensitivity  ·  {self.sens.value()}%'); self.vol_label.setText(f'Volume  ·  {self.vol.value()}%'); self.interval_label.setText(f'Detection interval  ·  {interval:g} s')
        self.interval_ruler.update()
        if changed: self.cam.reset_detection()
        self.win.save()
    def refresh_tuning(self):
        c=self.cam.c; locked=c.get('tuning_locked',True)
        controls=((self.sens,c['sensitivity']),(self.interval,DETECTION_INTERVALS.index(normalize_interval(c.get('detection_interval')))),(self.dur,c['duration']),(self.cool,c['cooldown']))
        for control,value in controls:
            old=control.blockSignals(True); control.setValue(value); control.blockSignals(old)
        self.tuning_panel.setEnabled(not locked)
        self.lock_note.setText('Recommended' if locked else 'Custom')
        set_tool_action(self.lock_btn,'lock' if locked else 'unlock','Unlock advanced detection settings' if locked else 'Restore recommended settings and lock')
        self.senslabel.setText(f'Sensitivity  ·  {self.sens.value()}%'); self.interval_label.setText(f'Detection interval  ·  {DETECTION_INTERVALS[self.interval.value()]:g} s'); self.interval_ruler.update()
        # Stepper buttons were signal-blocked while applying the preset; refresh bounds.
        for field in (self.dur,self.cool): field.valueChanged.emit(field.value())
    def toggle_tuning(self):
        c=self.cam.c
        if c.get('tuning_locked',True): c['tuning_locked']=False
        else:
            apply_detection_preset(c); self.cam.reset_detection()
        self.refresh_tuning(); self.win.save()
    def set_mode(self,mode):
        if mode!='all' and not (self.win.smart.folder/MODEL_NAME).exists() and self.win.smart.loading is None:
            if QMessageBox.question(self,'Enable smart detection','Download the 36 MB OpenCV YOLOX model once? Camera processing stays local; no camera footage is uploaded.')!=QMessageBox.Yes:
                self.refresh_mode(); return
            self.win.smart.retry()
        if mode!=self.cam.c.get('detection_mode','all'):
            apply_detection_preset(self.cam.c,mode); self.cam.reset_detection(); self.refresh_tuning(); self.win.save()
        self.refresh_mode()
        if mode!='all': self.win.smart.ensure(); self.refresh_ai_status()
    def retry_model(self): self.win.smart.retry(); self.refresh_mode()
    def refresh_mode(self):
        mode=self.cam.c.get('detection_mode','all'); mode=mode if mode in MODES else 'all'
        for key,radio in self.mode_buttons.items():
            radio.setChecked(key==mode); radio.setIcon(toolbar_icon(key,'#5ce0b6' if key==mode else '#96a7b6'))
        self.refresh_direction()
        self.refresh_ai_status()
    def refresh_ai_status(self):
        mode=self.cam.c.get('detection_mode','all'); state=self.win.smart.status() if mode!='all' else 'Disabled'
        self.ai_status.setText('AI processing: '+state); self.retry_ai.setVisible(mode!='all' and state=='AI unavailable')
    def set_capture(self,key,value):
        self.cam.capture.finish(); self.cam.c[key]=value; self.win.save()
    def set_media_pause(self,value): self.cam.c['pause_media']=value; self.win.save()
    def refresh_sound(self): self.sound.setText(Path(self.cam.c['sound']).name if self.cam.c['sound'] else 'Default chime')
    def choose(self):
        p,_=QFileDialog.getOpenFileName(self,'Choose sound','','Audio (*.wav *.mp3);;All files (*)')
        if p: self.cam.c['sound']=p; self.win.save(); self.refresh_sound()
    def default_sound(self): self.cam.c['sound']=''; self.win.save(); self.refresh_sound()
    def enable(self,value): self.cam.c['enabled']=value; self.cancel_edit(); self.cam.connect(); self.preview.set_frame(None); self.last_frame=None; self.preview.points=self.cam.c['zone'][:]; self.zone_controls(); self.win.save()
    def connection(self):
        previous=self.cam.c['name']
        if CameraDialog(self,self.cam.c).exec():
            self.cancel_edit(); self.cam.connect()
            if previous!=self.cam.c['name'] and not self.cam.sync_capture_folder(): QMessageBox.warning(self,'Captures','Could not update the captures folder. Existing files were kept. Close any open files and restart MotionPing to retry.')
            self.preview.set_frame(None); self.last_frame=None; self.preview.points=self.cam.c['zone'][:]; self.name.setText(self.cam.c['name']); self.zone_controls(); self.win.save()
    def zone_controls(self):
        editing=self.preview.edit
        self.preview.full=self.cam.area()=='full'
        self.draw.setText('Save zone' if editing else 'Custom zone' if self.preview.full else 'Edit zone' if self.preview.points else 'Draw zone')
        self.full.setVisible(not editing); self.full.setEnabled(not self.preview.full); self.preview.update()
        self.cancel.setVisible(editing); self.redraw.setVisible(editing); self.clear.setVisible(not editing); self.clear.setEnabled(not self.preview.full and bool(self.preview.points))
        self.hint.setText('Click the first dot to close the shape. Drag dots to adjust. Right-click to undo. Save when done.' if editing else 'Full frame selected. Custom zone is preserved.' if self.preview.full else 'Drag a dot or click Edit zone to adjust the boundary.' if self.preview.points else 'Draw a boundary around the area you want to monitor.')
        self.refresh_direction()
    def refresh_direction(self):
        available=self.cam.c.get('detection_mode') in DIRECTION_MODES and not self.cam.demo
        self.direction_controls.setVisible(available and not self.preview.edit)
        if not available or self.preview.edit: self.preview.set_direction_editor(False)
        self.preview.direction=self.cam.c.get('direction',[]) if available else []
        self.draw_direction.setText('Cancel arrow' if self.preview.drawing_direction else 'Redraw direction' if self.preview.direction else 'Draw direction')
        self.clear_direction.setEnabled(bool(self.preview.direction))
        if self.preview.drawing_direction: self.hint.setText('Drag in the direction of travel. Alerts allow up to 45° on either side.')
        self.preview.update()
    def toggle_direction(self):
        if self.preview.img is None:
            QMessageBox.information(self,'Direction','Connect a camera first.'); return
        self.preview.set_direction_editor(not self.preview.drawing_direction)
        self.zone_controls()
    def save_direction(self,arrow):
        self.cam.c['direction']=arrow
        self.preview.set_direction_editor(False)
        self.cam.reset_detection()
        self.win.save()
        self.zone_controls()
    def edit(self):
        if self.preview.edit:
            if not self.preview.finish(): QMessageBox.information(self,'Zone','Select at least three corners enclosing a visible area.'); return
            self.cam.editing=False; self.zone_controls(); return
        if self.preview.img is None: QMessageBox.information(self,'Zone','Connect a camera first.'); return
        self.cam.editing=True; self.cam.reset_detection(); self.preview.start_edit(); self.zone_controls()
    def redraw_zone(self):
        self.preview.redraw(); self.zone_controls()
    def cancel_edit(self):
        was_editing=self.preview.edit or self.cam.editing
        if self.preview.edit: self.preview.cancel()
        self.preview.set_direction_editor(False)
        self.cam.editing=False
        if was_editing: self.cam.reset_detection()
        self.zone_controls()
    def save_zone(self,points):
        if self.cam.demo: self.cam.demo_zone=points; self.cam.demo_area='custom'
        else: self.cam.c['zone']=points; self.cam.c['area']='custom'; self.win.save()
        self.cam.reset_detection()
    def select_full(self):
        self.cancel_edit()
        if self.cam.demo: self.cam.demo_area='full'
        else: self.cam.c['area']='full'; self.win.save()
        self.cam.reset_detection(); self.zone_controls()
    def clear_zone(self): self.preview.points=[]; self.preview.closed=False; self.preview.update(); self.save_zone([]); self.zone_controls()
    def refresh(self):
        self.capture_status.setText(self.cam.capture.status); self.refresh_ai_status(); self.status.setText(self.cam.status); self.metric.setText(f'{self.cam.score:.1f}% changed'); self.event.setText(f'Last alert: {self.cam.last_alert}\nSession alerts: {self.cam.count}'); self.preview.active=self.cam.active
        if self.cam.frame is not self.last_frame: self.preview.set_frame(self.cam.frame); self.last_frame=self.cam.frame

DEFAULT_WINDOW_SIZE=(1000,660)
DASHBOARD_PREVIEW_WIDTH=225
DASHBOARD_CARD_MIN_WIDTH=260
DASHBOARD_GAP=12
DASHBOARD_SCROLL_GUTTER=12
SIDEBAR_MIN_WIDTH=390
ROOT_HORIZONTAL_MARGIN=22
BODY_GAP=14

def dashboard_grid_min_width(slot_width=DASHBOARD_CARD_MIN_WIDTH,gutter=DASHBOARD_SCROLL_GUTTER):
    return 2*slot_width+DASHBOARD_GAP+gutter

def dashboard_window_min_width(slot_width=DASHBOARD_CARD_MIN_WIDTH,gutter=DASHBOARD_SCROLL_GUTTER):
    return dashboard_grid_min_width(slot_width,gutter)+SIDEBAR_MIN_WIDTH+2*ROOT_HORIZONTAL_MARGIN+BODY_GAP

def dashboard_preview_size(width,height):
    # Fixed preview width; height follows the native aspect ratio.
    return DASHBOARD_PREVIEW_WIDTH,max(1,round(DASHBOARD_PREVIEW_WIDTH*max(1,height)/max(1,width)))

def initial_window_size(available_width,available_height,minimum_width=None):
    # Two camera slots are mandatory, even on a desktop narrower than the minimum.
    minimum_width=dashboard_window_min_width() if minimum_width is None else minimum_width
    return (max(minimum_width,min(DEFAULT_WINDOW_SIZE[0],max(1,available_width-16))),
            min(DEFAULT_WINDOW_SIZE[1],max(1,available_height-48)))

def dashboard_rows(widths,available,spacing=DASHBOARD_GAP):
    # Keep two slots at minimum; add columns whenever another full slot fits.
    if not widths: return ()
    slot_width=max(widths)
    columns=max(2,(available+spacing)//(slot_width+spacing))
    return tuple(tuple(range(i,min(i+columns,len(widths)))) for i in range(0,len(widths),columns))

CAMERA_DRAG_MIME='application/x-motionping-camera'

def move_slot(items,source,target):
    result=list(items)
    if 0<=source<len(result) and 0<=target<len(result) and source!=target:
        result.insert(target,result.pop(source))
    return result

class DashboardPreview(QWidget):
    """Read-only thumbnail; normalized zone points use exactly the fitted image rect."""
    def __init__(self):
        super().__init__(); self.setFixedSize(*dashboard_preview_size(16,9)); self.setSizePolicy(QSizePolicy.Fixed,QSizePolicy.Fixed)
        self.img=None; self.points=[]; self.active=False; self.aspect=None
    def set_frame(self,f):
        if f is None: self.img=None # Retain the last known size during a reconnect.
        else:
            h,w=f.shape[:2]
            target=dashboard_preview_size(w,h)
            if target!=self.aspect:
                self.aspect=target; self.setFixedSize(*target)
            scale=min(1,480/max(w,h)); rgb=cv2.cvtColor(cv2.resize(f,(max(1,int(w*scale)),max(1,int(h*scale)))),cv2.COLOR_BGR2RGB)
            h,w=rgb.shape[:2]; self.img=QImage(rgb.data,w,h,rgb.strides[0],QImage.Format_RGB888).copy()
        self.update()
    def image_rect(self):
        if self.img is None: return QRectF()
        sz=self.img.size(); sz.scale(self.size(),Qt.KeepAspectRatio)
        return QRectF((self.width()-sz.width())/2,(self.height()-sz.height())/2,sz.width(),sz.height())
    def paintEvent(self,event):
        p=QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setRenderHint(QPainter.SmoothPixmapTransform); p.fillRect(self.rect(),QColor('#0b1016'))
        if self.img is None:
            p.setPen(QColor('#748392')); p.drawText(self.rect(),Qt.AlignCenter,'No live feed'); p.end(); return
        r=self.image_rect(); p.drawImage(r,self.img)
        if len(self.points)>=3:
            p.setClipRect(r); color=QColor('#ffc15e' if self.active else '#5ce0b6'); fill=QColor(color); fill.setAlpha(38)
            p.setPen(QPen(color,1.5)); p.setBrush(fill); p.drawPolygon(QPolygonF([QPointF(r.x()+x*r.width(),r.y()+y*r.height()) for x,y in self.points]))
        p.end()

class CameraCard(QFrame):
    def __init__(self,win,cam):
        super().__init__(); self.setObjectName('panel'); self.cam=cam; self.win=win; self.last_frame=None
        self.setSizePolicy(QSizePolicy.Fixed,QSizePolicy.Fixed); self.setCursor(Qt.PointingHandCursor); self.setToolTip('Click to configure · Drag to reorder')
        self.setAcceptDrops(True); self.press_position=None; self.preferred_width=DASHBOARD_CARD_MIN_WIDTH
        l=QVBoxLayout(self); l.setContentsMargins(10,10,10,10); l.setSpacing(8)
        r=QHBoxLayout(); self.name=label(cam.c['name'],'section'); self.name.setWordWrap(True); r.addWidget(self.name,1); self.status=label(cam.status,'muted'); r.addWidget(self.status,0,Qt.AlignTop); l.addLayout(r)
        self.image=DashboardPreview(); l.addWidget(self.image,0,Qt.AlignHCenter)
        r=QHBoxLayout(); r.setSpacing(6); self.stat_labels={}
        for key,mark,tip in [('stability','signal','Connection stability — observed live time this session'),('uptime','clock','Continuous connected uptime (HH:MM:SS)'),('motion','motion','Accepted motion alerts today')]:
            group=QHBoxLayout(); group.setSpacing(3)
            glyph=QLabel(); glyph.setPixmap(toolbar_icon(mark,'#96a7b6').pixmap(15,15)); glyph.setFixedSize(15,15)
            value=label('—','muted'); value.setToolTip(tip); value.setAccessibleName(tip); glyph.setToolTip(tip)
            group.addWidget(glyph); group.addWidget(value); r.addLayout(group); self.stat_labels[key]=value
            if key!='motion': r.addStretch(1)
        l.addLayout(r)
        self.sync_size()
    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton:
            self.press_position=event.position().toPoint()
            event.accept(); return
        super().mousePressEvent(event)
    def mouseMoveEvent(self,event):
        if self.press_position is not None and event.buttons() & Qt.LeftButton:
            if (event.position().toPoint()-self.press_position).manhattanLength()>=QApplication.startDragDistance():
                self.start_card_drag()
            event.accept(); return
        super().mouseMoveEvent(event)
    def mouseReleaseEvent(self,event):
        pressed=self.press_position is not None
        self.press_position=None
        if pressed and event.button()==Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.win.open_camera(self.cam); event.accept(); return
        super().mouseReleaseEvent(event)
    def start_card_drag(self):
        hotspot=self.press_position; self.press_position=None
        drag=QDrag(self); mime=QMimeData()
        mime.setData(CAMERA_DRAG_MIME,self.cam.c['id'].encode('utf8')); drag.setMimeData(mime)
        drag.setPixmap(self.grab()); drag.setHotSpot(hotspot)
        timer=QTimer(self); timer.setInterval(50); timer.timeout.connect(self.scroll_during_drag)
        timer.start(); self.setCursor(Qt.ClosedHandCursor)
        try: drag.exec(Qt.MoveAction)
        finally:
            timer.stop(); timer.deleteLater(); drag.deleteLater()
            self.setCursor(Qt.PointingHandCursor)
            for card in self.win.cards: card.highlight_drop(False)
    def scroll_during_drag(self):
        viewport=self.win.scroll.viewport(); pos=viewport.mapFromGlobal(QCursor.pos())
        if not viewport.rect().contains(pos): return
        bar=self.win.scroll.verticalScrollBar(); edge=min(48,max(1,viewport.height()//4))
        if pos.y()<edge: bar.setValue(bar.value()-16)
        elif pos.y()>=viewport.height()-edge: bar.setValue(bar.value()+16)
    def valid_drop(self,event):
        source=event.source()
        return (isinstance(source,CameraCard) and source is not self and source.win is self.win
                and source in self.win.cards and self in self.win.cards
                and event.mimeData().hasFormat(CAMERA_DRAG_MIME))
    def highlight_drop(self,enabled):
        if self.property('dropTarget')==enabled: return
        self.setProperty('dropTarget',enabled); self.style().unpolish(self); self.style().polish(self); self.update()
    def dragEnterEvent(self,event):
        if self.valid_drop(event):
            self.highlight_drop(True); event.setDropAction(Qt.MoveAction); event.accept()
        else: event.ignore()
    def dragMoveEvent(self,event):
        if self.valid_drop(event):
            event.setDropAction(Qt.MoveAction); event.accept()
        else: event.ignore()
    def dragLeaveEvent(self,event):
        self.highlight_drop(False); event.accept()
    def dropEvent(self,event):
        self.highlight_drop(False)
        if self.valid_drop(event) and self.win.move_camera(event.source().cam,self.cam):
            event.setDropAction(Qt.MoveAction); event.accept()
        else: event.ignore()
    def sync_size(self):
        # Use the largest preferred width as the common slot width during reflow.
        self.preferred_width=max(DASHBOARD_CARD_MIN_WIDTH,self.image.width()+24,self.layout().minimumSize().width()+4)
        if self.minimumWidth()<self.preferred_width: self.setFixedWidth(self.preferred_width)
    def refresh_stats(self):
        cs=self.cam.connection_stats; now=time.monotonic()
        stable=f'{cs.stability:.1f}%' if cs.stability is not None else '—'
        secs=int(cs.connected_for(now)); hours,rem=divmod(secs,3600); minutes,seconds=divmod(rem,60)
        values={'stability':stable,'uptime':f'{hours:02d}:{minutes:02d}:{seconds:02d}','motion':str(today_count(self.cam.c))}
        changed=False
        for key,value in values.items():
            if self.stat_labels[key].text()!=value: self.stat_labels[key].setText(value); changed=True
        if changed: self.sync_size()
    def refresh(self):
        self.name.setText(self.cam.c['name']); self.status.setText(self.cam.status); self.status.setStyleSheet('color:'+('#5ce0b6' if self.cam.status=='Monitoring' else '#ffc15e' if self.cam.active else '#a6b4c1')); self.refresh_stats()
        points=self.cam.points() if self.win.cfg.get('dashboard_zones',True) else []
        if self.image.points!=points or self.image.active!=self.cam.active:
            self.image.points=[q[:] for q in points]; self.image.active=self.cam.active; self.image.update()
        f=self.cam.frame
        if f is self.last_frame: return
        self.last_frame=f; self.image.set_frame(f); self.sync_size()

ALERT_POPOVER_MS=7000

class AlertCameraCard(CameraCard):
    """Clickable version of the dashboard card; no dragging or keyboard focus."""
    def __init__(self,win,cam,activate):
        super().__init__(win,cam)
        self.activate_preview=activate
        self.setAcceptDrops(False)
        self.setToolTip('Click to open MotionPing')
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    def mouseMoveEvent(self,event):
        event.accept()
    def mouseReleaseEvent(self,event):
        pressed=self.press_position is not None
        self.press_position=None
        if pressed and event.button()==Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.activate_preview(self.cam); event.accept(); return
        event.ignore()

class AlertPopover:
    """One non-activating live camera card, sharing the existing decoded stream."""
    def __init__(self,win):
        self.win=win; self.card=None
        self.timer=QTimer(win); self.timer.setSingleShot(True)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.dismiss)
    def show_camera(self,cam):
        if self.card is None or self.card.cam is not cam:
            self.dismiss()
            card=AlertCameraCard(self.win,cam,self.open_camera)
            card.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                                Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
            card.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating,True)
            card.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground,True)
            card.setStyleSheet('QFrame#panel {background:#18232d;border:1px solid #40535f;border-radius:12px;}')
            self.card=card
        self.refresh()
        if self.card is not None:
            self.card.show()
            self.timer.start(ALERT_POPOVER_MS)
    def refresh(self):
        card=self.card
        if card is None: return
        if (self.win.quitting or self.win.paused or not self.win.cfg.get('alert_popover',True)
                or card.cam not in self.win.cameras or not card.cam.c['enabled']):
            self.dismiss(); return
        card.refresh()
        card.status.setText('Motion detected'); card.status.setStyleSheet('color:#ffc15e')
        card.sync_size()
        card.layout().activate(); card.adjustSize()
        tray_rect=self.win.tray.geometry()
        screen=QApplication.screenAt(tray_rect.center()) if tray_rect.isValid() else None
        screen=screen or QApplication.primaryScreen()
        if screen is not None:
            area=screen.availableGeometry()
            card.move(max(area.left(),area.right()-card.width()-11),
                      max(area.top(),area.bottom()-card.height()-11))
    def open_camera(self,cam):
        self.dismiss()
        self.win.restore()
        if cam in self.win.cameras: self.win.open_camera(cam)
    def dismiss(self):
        self.timer.stop()
        if self.card is not None:
            card=self.card; self.card=None; card.hide(); card.deleteLater()

class Preferences(BackgroundDialog):
    def __init__(self,win):
        super().__init__(win); self.win=win; self.setWindowTitle('Settings'); self.setMinimumWidth(510); l=QVBoxLayout(self)
        self.start=ToggleSwitch('Start with Windows (system tray only)'); self.start.setChecked(win.cfg['autostart']); l.addWidget(self.start)
        self.zones=ToggleSwitch('Show detection zones on dashboard'); self.zones.setChecked(win.cfg.get('dashboard_zones',True)); l.addWidget(self.zones)
        self.popover=ToggleSwitch('Show live camera preview on motion alerts'); self.popover.setChecked(win.cfg.get('alert_popover',True)); l.addWidget(self.popover)
        note=label('Configure media pausing individually in each camera’s alert sound settings. Closing the window keeps monitoring in the tray.','muted'); note.setWordWrap(True); l.addWidget(note)
        footer=QHBoxLayout()
        footer.addWidget(FooterLink('MotionPing on GitHub',f'https://github.com/{DEFAULT_REPOSITORY}',
                                    'Open the MotionPing GitHub repository'))
        footer.addStretch()
        footer.addWidget(button('Cancel',self.reject)); footer.addWidget(button('Save',self.apply,True))
        l.addLayout(footer)
    def apply(self):
        try:
            self.win.set_startup(self.start.isChecked())
            self.win.cfg.update(autostart=self.start.isChecked(),dashboard_zones=self.zones.isChecked(),alert_popover=self.popover.isChecked()); self.win.save(); self.win.tray_start.setChecked(self.start.isChecked())
            if not self.popover.isChecked(): self.win.alert_popover.dismiss()
        except Exception: QMessageBox.warning(self,'Settings','Could not save settings.'); return
        self.accept()

class SystemStatus(QWidget):
    def __init__(self,win):
        super().__init__(); self.win=win; self.rows={}; self.signature=None
        l=QVBoxLayout(self); l.setContentsMargins(0,0,0,0); l.setSpacing(10)
        l.addWidget(label('System status','section')); self.uptime=label('','muted'); l.addWidget(self.uptime)
        self.summary=label('','metric'); l.addWidget(self.summary)
        self.today=label('','muted'); l.addWidget(self.today)
        self.scroll=QScrollArea(); self.scroll.setWidgetResizable(True); self.scroll.setFrameShape(QFrame.NoFrame); self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); self.scroll.setMinimumHeight(0); l.addWidget(self.scroll,1)
        self.host=QWidget(); self.scroll.setWidget(self.host); self.scroll.viewport().setAutoFillBackground(False); self.items=QVBoxLayout(self.host); self.items.setContentsMargins(0,0,6,0); self.items.setSpacing(10); self.items.setAlignment(Qt.AlignTop)
    def content_height(self):
        # Measure status cards at their available width rather than QScrollArea's capped size hint.
        width=max(1,self.width()-16); cards=self.items.heightForWidth(width) if self.items.hasHeightForWidth() else self.items.sizeHint().height()
        headers=sum(w.sizeHint().height() for w in (self.layout().itemAt(0).widget(),self.uptime,self.summary,self.today))
        return headers+4*self.layout().spacing()+max(0,cards)+8
    def refresh(self,now):
        cams=self.win.cameras; ids=tuple(c.c['id'] for c in cams)
        if ids!=self.signature:
            while self.items.count():
                w=self.items.takeAt(0).widget()
                if w: w.deleteLater()
            self.rows={}; self.signature=ids
            for cam in cams:
                card=QFrame(); card.setObjectName('statusCard'); v=QVBoxLayout(card); v.setContentsMargins(12,10,12,10); v.setSpacing(5)
                name=label(cam.c['name'],'section'); name.setWordWrap(True); v.addWidget(name)
                state=label('','muted'); state.setWordWrap(True); v.addWidget(state)
                stats=label(''); stats.setWordWrap(True); v.addWidget(stats)
                events=label('','muted'); events.setWordWrap(True); v.addWidget(events)
                self.rows[cam.c['id']]=(name,state,stats,events); self.items.addWidget(card)
        self.uptime.setText('Application uptime  ·  '+format_elapsed(now-self.win.started))
        self.summary.setText(f'{sum(c.live and not c.demo for c in cams)} / {len(cams)} live')
        self.today.setText(f'{sum(today_count(c.c) for c in cams)} motion alerts today' + ('  ·  Paused' if self.win.paused else ''))
        for cam in cams:
            name,state,stats,events=self.rows[cam.c['id']]; cs=cam.connection_stats
            name.setText(cam.c['name']); state.setText(cam.status); state.setStyleSheet('color:'+('#5ce0b6' if cam.live and not cam.demo else '#96a7b6'))
            stable=f'{cs.stability:.1f}%' if cs.stability is not None else '—'
            uptime=format_elapsed(cs.connected_for(now)) if cam.live and not cam.demo else '—'
            stats.setText(f'Connected uptime: {uptime}\nConnection stability: {stable}\nInterruptions: {cs.drops}')
            events.setText(f'Motion alerts today: {today_count(cam.c)}\nLast alert: {cam.last_alert}')

class Window(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle(f'MotionPing  |  v{VERSION}'); self.setMinimumSize(dashboard_window_min_width(),650); self.resize(*DEFAULT_WINDOW_SIZE); self.setWindowIcon(icon()); self.cfg=load(); self.paused=False; self.quitting=False; self.shutdown_started=False; self.cards=[]; self.pages={}; self.active_page=None; self.started=time.monotonic(); self.last_interaction=self.started; self.fade=None; self.height_animation=None; self.sidebar_target=None
        self.capture_writer=CaptureWriter(); self.alerts=Alerts(self); self.smart=SmartService(DATA/'models'); self.updates=UpdateClient(); self.update_future=None; self.update_phase=''; self.update_dialog=None; self.update_events=SimpleQueue(); self.cameras=[Camera(self,c) for c in self.cfg['cameras']]
        self.installer_started=False
        self.pending_install=None
        root=BackgroundWidget(); self.setCentralWidget(root); l=QVBoxLayout(root); l.setContentsMargins(ROOT_HORIZONTAL_MARGIN,18,ROOT_HORIZONTAL_MARGIN,18); l.setSpacing(12)
        h=QHBoxLayout(); brand_icon=QLabel(); brand_icon.setPixmap(icon().pixmap(40,40)); brand_icon.setFixedSize(40,40); h.addWidget(brand_icon,0,Qt.AlignVCenter)
        brand=QVBoxLayout(); brand.setSpacing(1); brand.addWidget(label('MotionPing','heading')); tagline=label('Your cameras. Your rules.'); tagline.setStyleSheet('color:#5ce0b6;font-size:12px;'); brand.addWidget(tagline); h.addLayout(brand); h.addStretch(); self.pausebtn=tool_button('pause','Pause all',self.toggle_pause); h.addWidget(self.pausebtn); self.capturesbtn=tool_button('captures','Open captures',lambda:self.open_captures()); h.addWidget(self.capturesbtn); self.updatebtn=tool_button('update','Check for updates',self.update_check); h.addWidget(self.updatebtn); h.addWidget(tool_button('settings','Settings',lambda:Preferences(self).exec())); l.addLayout(h)
        body=QHBoxLayout(); body.setSpacing(BODY_GAP); l.addLayout(body,1)
        self.notice_label=label('','muted'); self.notice_label.setWordWrap(True); self.notice_label.hide(); l.addWidget(self.notice_label)
        footer=QHBoxLayout(); footer.setSpacing(8)
        footer.addWidget(label('Local intelligence. Instant alerts.','muted')); footer.addStretch(1); footer.addWidget(label('Powered by','muted'))
        self.studio_link=StudioLink(); footer.addWidget(self.studio_link)
        footer.addWidget(label('|','muted')); footer.addWidget(label(f'v{VERSION}','muted')); l.addLayout(footer)
        self.home=QWidget(); body.addWidget(self.home,1); d=QVBoxLayout(self.home); d.setContentsMargins(0,0,0,0); r=QHBoxLayout(); self.summary=label('Cameras','section'); r.addWidget(self.summary); r.addSpacing(8); r.addWidget(button('+ Add camera',self.add,True)); r.addStretch(); d.addLayout(r)
        self.scroll=QScrollArea(); self.scroll.setWidgetResizable(True); self.scroll.setFrameShape(QFrame.NoFrame); self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); d.addWidget(self.scroll,1); self.gridhost=QWidget(); self.scroll.setWidget(self.gridhost); self.scroll.viewport().setAutoFillBackground(False); self.grid=QVBoxLayout(self.gridhost); self.grid.setContentsMargins(0,0,0,0); self.grid.setAlignment(Qt.AlignTop); self.grid.setSpacing(12); self.row_signature=None
        self.sidebar=QFrame(); self.sidebar.setObjectName('sidebar'); self.sidebar.setMinimumWidth(SIDEBAR_MIN_WIDTH); self.sidebar.setMaximumWidth(440); self.sidebar.setSizePolicy(QSizePolicy.Preferred,QSizePolicy.Expanding)
        # A top-aligned item stops at its size hint even when its maximum height is larger.
        # Let the sidebar expand to its calculated height and put any remaining space below it.
        sidebar_column=QVBoxLayout(); sidebar_column.setSpacing(0)
        sidebar_column.addWidget(self.sidebar,1); sidebar_column.addStretch()
        body.addLayout(sidebar_column)
        side=QVBoxLayout(self.sidebar); side.setContentsMargins(15,15,15,15); self.stack=QStackedWidget(); side.addWidget(self.stack,1); self.system_status=SystemStatus(self); self.stack.addWidget(self.system_status); self.system_status.refresh(time.monotonic()); QTimer.singleShot(0,lambda:self.resize_sidebar(False))
        QApplication.instance().installEventFilter(self)
        self.tray=QSystemTrayIcon(icon(tray=True),self); self.tray.setToolTip('MotionPing'); menu=QMenu(self); menu.setMinimumWidth(255); menu.addAction('Open MotionPing',self.restore); self.tray_pause=menu.addAction('Pause all',self.toggle_pause); menu.addSeparator(); self.tray_start=menu.addAction('Start with Windows'); self.tray_start.setCheckable(True); self.tray_start.setChecked(self.cfg['autostart']); self.tray_start.triggered.connect(self.toggle_tray_startup); self.tray_update=menu.addAction('Check for updates',self.tray_update_check); menu.addSeparator(); menu.addAction('Exit',self.quit); self.tray.setContextMenu(menu); self.tray.activated.connect(lambda reason:self.restore() if reason==QSystemTrayIcon.DoubleClick else None); self.tray.show()
        self.alert_popover=AlertPopover(self)
        self.rebuild()
        # Monitoring is independent of whether the main window has ever been shown.
        self.monitor_timer=QTimer(self); self.monitor_timer.setInterval(70); self.monitor_timer.timeout.connect(self.monitor_tick)
        self.dashboard_timer=QTimer(self); self.dashboard_timer.setInterval(150); self.dashboard_timer.timeout.connect(self.refresh_dashboard)
        self.save()
        screen=self.screen() or QApplication.primaryScreen()
        if screen is not None:
            available=screen.availableGeometry(); width,height=initial_window_size(available.width(),available.height(),self.minimumWidth())
            self.setMinimumHeight(min(650,height)); self.resize(width,height)
        if self.cfg['autostart']:
            try: self.set_startup(True)
            except Exception: self.notice('Could not register Windows startup; check Settings.')
        self.start_monitoring()
    def start_monitoring(self):
        # Called for both normal and --tray startup, before entering the Qt event loop.
        # Camera constructors have already launched the decoder workers.
        self.monitor_timer.start()
        self.dashboard_timer.start()
        # Preload an already downloaded AI model without waiting for a camera page.
        if any(c.c['enabled'] and c.stream is not None and c.c.get('detection_mode','all')!='all' for c in self.cameras):
            if (DATA/'models'/MODEL_NAME).is_file(): self.smart.ensure()
        self.refresh_tray_status()
    def show_alert_popover(self,camera_id):
        if self.quitting or self.paused or not self.cfg.get('alert_popover',True): return
        cam=next((c for c in self.cameras if c.c['id']==camera_id and c.c['enabled'] and not c.demo),None)
        if cam is not None and cam.frame is not None: self.alert_popover.show_camera(cam)
    def refresh_tray_status(self):
        enabled=sum(bool(c.c['enabled']) for c in self.cameras)
        live=sum(bool(c.c['enabled'] and c.live and not c.demo) for c in self.cameras)
        alerts=sum(today_count(c.c) for c in self.cameras)
        tip=f'MotionPing · {live}/{enabled} cameras live\n{alerts} motion alerts today'
        if self.paused: tip+=' · Paused'
        if self.tray.toolTip()!=tip: self.tray.setToolTip(tip)
    def save(self):
        self.cfg['cameras']=[cam.c for cam in self.cameras]; tmp=CFG.with_suffix('.tmp'); tmp.write_text(json.dumps(self.cfg,indent=2),encoding='utf8'); tmp.replace(CFG)
    def set_startup(self,enabled):
        if sys.platform!='win32': return
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Run',0,winreg.KEY_SET_VALUE) as k:
            if enabled:
                args=[sys.executable,'--tray'] if getattr(sys,'frozen',False) else [str(Path(sys.executable).with_name('pythonw.exe')),str(BASE/'app.py'),'--tray']
                winreg.SetValueEx(k,'MotionPing',0,winreg.REG_SZ,subprocess.list2cmdline(args))
            else:
                try: winreg.DeleteValue(k,'MotionPing')
                except FileNotFoundError: pass
    def toggle_tray_startup(self,enabled):
        previous=self.cfg['autostart']
        try:
            self.set_startup(enabled); self.cfg['autostart']=enabled; self.save()
        except Exception:
            self.cfg['autostart']=previous; self.tray_start.setChecked(previous)
            try: self.set_startup(previous)
            except Exception: pass
            self.restore(); QMessageBox.warning(self,'Startup','Could not change Windows startup settings.')
    def tray_update_check(self):
        self.restore(); self.update_check()
    def open_captures(self,cam=None):
        path=cam.capture_folder() if cam else DATA/'Captures'
        try:
            path.mkdir(parents=True,exist_ok=True)
            if sys.platform=='win32': os.startfile(str(path))
            else:
                from PySide6.QtGui import QDesktopServices
                if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))): raise OSError()
        except Exception: QMessageBox.warning(self,'Captures','Could not open the local captures folder.')
    def notice(self,msg): self.notice_label.setText(msg); self.notice_label.setVisible(bool(msg))
    def clear_dashboard_rows(self):
        while self.grid.count():
            item=self.grid.takeAt(0)
            row=item.layout()
            if row is not None:
                while row.count(): row.takeAt(0)
                row.deleteLater()
            elif item.widget(): item.widget().deleteLater()
    def reflow_dashboard(self):
        slot_width=max((c.preferred_width for c in self.cards),default=DASHBOARD_CARD_MIN_WIDTH)
        # Reserve the vertical scrollbar even when hidden, so wrapping is stable
        # as the scrollbar appears or disappears. No horizontal scrolling.
        gutter=max(DASHBOARD_SCROLL_GUTTER,self.scroll.verticalScrollBar().sizeHint().width())
        grid_min=dashboard_grid_min_width(slot_width,gutter)
        window_min=dashboard_window_min_width(slot_width,gutter)
        if self.home.minimumWidth()!=grid_min: self.home.setMinimumWidth(grid_min)
        if self.minimumWidth()!=window_min: self.setMinimumWidth(window_min)
        if not self.cards: return
        for card in self.cards:
            if card.width()!=slot_width or card.minimumWidth()!=slot_width: card.setFixedWidth(slot_width)
        available=max(0,self.scroll.contentsRect().width()-gutter)
        rows=dashboard_rows([slot_width]*len(self.cards),available)
        signature=(rows,slot_width)
        if signature==self.row_signature: return
        self.clear_dashboard_rows(); self.row_signature=signature
        for indices in rows:
            row=QHBoxLayout(); row.setContentsMargins(0,0,0,0); row.setSpacing(DASHBOARD_GAP); row.setAlignment(Qt.AlignTop)
            for i in indices: row.addWidget(self.cards[i],0,Qt.AlignTop)
            row.addStretch(1); self.grid.addLayout(row)
    def move_camera(self,source,target):
        # Move existing Camera and CameraCard objects; do not reconnect or recreate streams.
        if source is target or source not in self.cameras or target not in self.cameras: return False
        old_cameras=self.cameras[:]; old_cards=self.cards[:]
        start=self.cameras.index(source); end=self.cameras.index(target)
        self.cameras[:]=move_slot(self.cameras,start,end)
        self.cards[:]=move_slot(self.cards,start,end)
        try: self.save()
        except Exception:
            self.cameras[:]=old_cameras; self.cards[:]=old_cards
            self.cfg['cameras']=[cam.c for cam in self.cameras]
            QMessageBox.warning(self,'Camera order','Could not save the new camera order.')
            return False
        self.row_signature=None; self.reflow_dashboard()
        self.system_status.refresh(time.monotonic()); self.select_cards()
        self.last_interaction=time.monotonic()
        return True
    def rebuild(self):
        self.clear_dashboard_rows()
        for card in self.cards: card.hide(); card.deleteLater()
        self.cards=[]; self.row_signature=None
        if not self.cameras:
            empty=label('No cameras yet. Add a camera using its RTSP or RTSPS stream URL.','muted'); empty.setWordWrap(True); self.grid.addWidget(empty)
        for cam in self.cameras:
            card=CameraCard(self,cam); self.cards.append(card); card.refresh()
        self.reflow_dashboard()
        self.summary.setText(f'Cameras  ·  {len(self.cameras)}'); self.select_cards()
    def eventFilter(self,obj,event):
        if self.active_page and isinstance(obj,QWidget) and (obj is self or self.isAncestorOf(obj)):
            if event.type() in (QEvent.MouseButtonPress,QEvent.MouseButtonRelease,QEvent.MouseButtonDblClick,QEvent.Wheel,QEvent.KeyPress,QEvent.KeyRelease,QEvent.TouchBegin,QEvent.TouchUpdate):
                self.last_interaction=time.monotonic()
            elif event.type()==QEvent.MouseMove and (obj is self.sidebar or self.sidebar.isAncestorOf(obj)):
                self.last_interaction=time.monotonic()
        return super().eventFilter(obj,event)
    def resize_sidebar(self,animate=True):
        available=max(1,self.home.height()); target=available if self.active_page else min(available,self.system_status.content_height()+30)
        if self.sidebar_target is not None and abs(target-self.sidebar_target)<=2: return
        self.sidebar_target=target
        if self.height_animation:
            self.height_animation.stop(); self.height_animation.deleteLater(); self.height_animation=None
        current=self.sidebar.height()
        if not animate or not self.isVisible() or abs(target-current)<=2:
            self.sidebar.setMaximumHeight(target); return
        self.sidebar.setMaximumHeight(current)
        anim=QVariantAnimation(self); anim.setDuration(220); anim.setEasingCurve(QEasingCurve.InOutCubic); anim.setStartValue(current); anim.setEndValue(target); self.height_animation=anim
        anim.valueChanged.connect(lambda v:self.sidebar.setMaximumHeight(int(v)))
        def done():
            if self.height_animation is anim: self.height_animation=None
            self.sidebar.setMaximumHeight(target); anim.deleteLater()
        anim.finished.connect(done); anim.start()
    def show_sidebar(self,page):
        self.resize_sidebar()
        if self.stack.currentWidget() is page: return
        if self.fade:
            old=self.stack.currentWidget(); self.fade.stop(); self.fade.deleteLater(); self.fade=None
            if old.graphicsEffect(): old.setGraphicsEffect(None)
        self.stack.setCurrentWidget(page)
        effect=QGraphicsOpacityEffect(page); effect.setOpacity(0.0); page.setGraphicsEffect(effect)
        anim=QPropertyAnimation(effect,b'opacity',self); anim.setDuration(170); anim.setStartValue(0.0); anim.setEndValue(1.0); self.fade=anim
        def done():
            if page.graphicsEffect() is effect: page.setGraphicsEffect(None)
            if self.fade is anim: self.fade=None
            anim.deleteLater()
        anim.finished.connect(done); anim.start()
    def select_cards(self):
        for card in self.cards:
            selected=self.active_page is not None and card.cam is self.active_page.cam
            if card.property('selected')!=selected:
                card.setProperty('selected',selected); card.style().unpolish(card); card.style().polish(card); card.update()
    def can_leave(self):
        if self.active_page and self.active_page.preview.edit:
            return QMessageBox.question(self,'Zone editing','Discard unsaved zone changes?',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes
        return True
    def dashboard(self,force=False):
        if not force and not self.can_leave(): return False
        if self.active_page: self.active_page.cancel_edit()
        self.active_page=None; self.system_status.refresh(time.monotonic()); self.show_sidebar(self.system_status); self.select_cards(); return True
    def open_camera(self,cam):
        if self.active_page and self.active_page.cam is cam: self.last_interaction=time.monotonic(); return
        if not self.can_leave(): return
        if self.active_page: self.active_page.cancel_edit()
        if cam.c['id'] not in self.pages:
            p=CameraPage(self,cam); self.pages[cam.c['id']]=p; self.stack.addWidget(p)
        self.active_page=self.pages[cam.c['id']]; self.last_interaction=time.monotonic(); self.active_page.refresh(); self.show_sidebar(self.active_page); self.select_cards()
    def add(self):
        c=CAM_DEFAULT|{'id':uuid.uuid4().hex,'name':f'Camera {len(self.cameras)+1}','zone':[]}
        if CameraDialog(self,c).exec():
            cam=Camera(self,c); self.cameras.append(cam); self.save(); self.rebuild(); self.open_camera(cam)
    def remove(self,cam):
        if QMessageBox.question(self,'Remove camera',f'Remove {cam.c["name"]} and its settings?')!=QMessageBox.Yes: return
        self.dashboard(force=True); p=self.pages.pop(cam.c['id'],None)
        if p: self.stack.removeWidget(p); p.deleteLater()
        self.alerts.queue=deque(a for a in self.alerts.queue if a[0]!=cam.c['id']); cam.close(); self.cameras.remove(cam); self.save(); self.rebuild()
    def toggle_pause(self):
        self.paused=not self.paused; set_tool_action(self.pausebtn,'play' if self.paused else 'pause','Resume all' if self.paused else 'Pause all')
        self.tray_pause.setText('Resume all' if self.paused else 'Pause all')
        for c in self.cameras: c.reset_detection()
        if self.paused: self.alerts.queue.clear(); self.alert_popover.dismiss()
    def update_controls(self,busy,text='Check for updates'):
        self.tray_update.setEnabled(not busy); self.updatebtn.setEnabled(not busy)
        self.updatebtn.setToolTip(text); self.updatebtn.setAccessibleName(text)
    def update_check(self):
        if self.update_future or (self.update_dialog is not None and self.update_dialog.isVisible()): return
        self.update_controls(True,'Checking…'); self.update_phase='check'; self.update_future=self.updates.check()
    def drain_update_events(self):
        while True:
            try: event=self.update_events.get_nowait()
            except Empty: return
            if self.update_dialog is not None: self.update_dialog.receive(event)
    def update_tick(self):
        self.drain_update_events()
        if self.pending_install is not None:
            self.install_when_captures_finish()
            return
        if not self.update_future or not self.update_future.done(): return
        f=self.update_future; self.update_future=None
        try:
            result=f.result()
            if self.update_phase=='check':
                if not result:
                    self.update_controls(False); QMessageBox.information(self,'Updates','You are on the latest stable version.'); return
                prompt=QMessageBox(self)
                prompt.setWindowTitle('Update available')
                prompt.setIcon(QMessageBox.Icon.Information)
                prompt.setTextFormat(Qt.TextFormat.PlainText)
                prompt.setText(f'MotionPing {result[0]} is now available.')
                details=f'Installed version: v{VERSION}\nLatest version: {result[0]}\n\nYour camera configurations, preferences and saved captures will be preserved. MotionPing will restart automatically after installation.'
                prompt.setInformativeText(details)
                install=prompt.addButton('Install update',QMessageBox.ButtonRole.AcceptRole)
                later=prompt.addButton('Later',QMessageBox.ButtonRole.RejectRole)
                prompt.setDefaultButton(later); prompt.setEscapeButton(later)
                prompt.exec()
                if prompt.clickedButton()!=install:
                    self.update_controls(False); return
                if self.update_dialog is not None: self.update_dialog.deleteLater()
                self.update_dialog=UpdateProgress(self,result[0]); self.update_dialog.show()
                self.update_events=SimpleQueue()
                self.update_controls(True,'Downloading…'); self.update_phase='download'
                self.update_future=self.updates.prepare(result,self.update_events.put)
            else:
                self.drain_update_events()
                if getattr(sys,'frozen',False):
                    for camera in self.cameras: camera.capture.finish()
                    self.pending_install=(result,time.monotonic()+30)
                    self.update_dialog.stage.setText('Finishing captures…')
                    self.update_dialog.transfer.setText('Waiting for pending recordings and snapshots')
                    self.update_dialog.add_log('Waiting for captures to finish before launching Windows Setup.')
                    self.install_when_captures_finish()
                    return
                self.update_dialog.handoff()
                import shutil
                helper=result/'update_helper.py'; shutil.copy2(BASE/'update_helper.py',helper)
                exe=Path(sys.executable).with_name('pythonw.exe')
                if not (BASE/'.venv'/'Scripts'/'python.exe').exists(): raise RuntimeError('In-app updates require Setup.cmd installation.')
                subprocess.Popen([str(exe),str(helper),str(BASE),str(result/'payload'),str(os.getpid()),str(DATA/'update.log')],cwd=result)
                self.quit()
        except Exception as e:
            self.update_controls(False)
            if self.update_phase=='download' and self.update_dialog is not None: self.update_dialog.fail(e)
            else: QMessageBox.warning(self,'Update',str(e))
    def install_when_captures_finish(self):
        root,deadline=self.pending_install
        try:
            if self.capture_writer.has_pending():
                if time.monotonic()<deadline: return
                raise TimeoutError('A capture is still being saved. Wait for it to finish before retrying the update.')
            self.update_dialog.handoff()
            launch_installer(root,DATA/'update.log')
        except Exception as error:
            self.pending_install=None
            self.update_controls(False)
            self.update_dialog.fail(error)
            return
        self.installer_started=True
        self.quit()
    def monitor_tick(self):
        # Keep decoding, detection, recordings, alerts and counters active in the tray.
        # Never gate this timer on window or widget visibility.
        if self.quitting or self.pending_install is not None: return
        now=time.monotonic()
        for c in self.cameras:
            c.tick(now); c.connection_stats.observe(now, bool(c.c['enabled'] and not c.demo and c.stream is not None), bool(c.live and not c.demo))
        self.alerts.tick(now); self.refresh_tray_status()
    def refresh_dashboard(self):
        if self.quitting: return
        self.update_tick()
        if self.quitting: return
        self.alert_popover.refresh()
        if not self.isVisible(): return
        now=time.monotonic()
        if self.active_page:
            if self.active_page.preview.edit or QApplication.activeModalWidget() or QApplication.mouseButtons()!=Qt.NoButton:
                self.last_interaction=now
            elif now-self.last_interaction>=45:
                self.dashboard(force=True)
        for card in self.cards: card.refresh()
        self.reflow_dashboard()
        self.summary.setText(f'Cameras  ·  {sum(c.live for c in self.cameras)} / {len(self.cameras)} live')
        if self.active_page: self.active_page.refresh()
        else: self.system_status.refresh(now)
        self.resize_sidebar()
    def restore(self):
        self.showNormal(); self.raise_(); self.activateWindow(); self.refresh_dashboard()
    def shutdown(self):
        # Idempotent, explicit teardown. Do not let modal windows veto an update exit.
        if self.shutdown_started: return
        self.shutdown_started=True; self.quitting=True
        self.monitor_timer.stop(); self.dashboard_timer.stop()
        if self.update_dialog is not None: self.update_dialog.finish_for_shutdown()
        self.alert_popover.dismiss()
        # Finalize captures before shutting down their writer. Preserve saved settings.
        for name,action in [('camera',c.close) for c in self.cameras]+[
                ('alerts',self.alerts.close),('updater',self.updates.close),
                ('AI',self.smart.close),('captures',self.capture_writer.close)]:
            try: action()
            except Exception: logging.exception('Error closing %s',name)
        self.tray.hide()
    def quit(self):
        self.shutdown()
        self.hide()
        # exit() is deliberate: unlike quit(), it cannot be vetoed by a modal dialog.
        QApplication.exit(0)
    def closeEvent(self,event):
        if not self.quitting and QSystemTrayIcon.isSystemTrayAvailable():
            if self.active_page and self.active_page.preview.edit: self.active_page.cancel_edit()
            self.hide(); event.ignore(); return
        self.shutdown(); event.accept(); QApplication.exit(0)


# Original procedural contour artwork generated for the public release.
TOPO_JPEG = (
    '/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAQDAwMDAgQDAwMEBAQFBgoGBgUFBgwICQcKDgwPDg4MDQ0PERYTDxAVEQ0NExoTFRcY'
    'GRkZDxIbHRsYHRYYGRj/2wBDAQQEBAYFBgsGBgsYEA0QGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgY'
    'GBgYGBgYGBj/wAARCAPABaADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUF'
    'BAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVW'
    'V1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi'
    '4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAEC'
    'AxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVm'
    'Z2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq'
    '8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD4hjQyTLGOCxxk0srmSZnOOT0HaljGEeQpuAG36E/5NR10GJKm5Ld3GPm+T39Tj9PzqIAk'
    '4HWpJhtKxlNrIMN7nrREMbpSgZVHf1PT/PtQIWcnzfLyCIxsBXpx/wDXzRFuSN5RjgbOfcHp+GaiqSUbAsRQBlGWPqT/AJH60AR1'
    'LPuVliOP3Y28evU/zpIRhjKUDKnJB6H0/Wo6BksO5Q8ox8oxz6nj/E/hUVSSDZEkZQBvvE9yCBj/AD70QIJJwG+4Pmb6Dk0CHT/K'
    'sUX91Mn6nn+o/Ki24n8z+4pf8QOP1xUcjmSVpG6scmpF+SyZu8jbR9Byf1x+VAENTPxYxDuzM34cD+hqGprn5XSL+4gX8ep/UmgZ'
    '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'
)

def main():
    if '--self-test' in sys.argv:
        # CI smoke test for the frozen imports, Qt runtime, and bundled assets.
        import av, winrt.windows.media.control
        qapp=QApplication(['MotionPing']); assert not icon().isNull()
        assert (BASE/'chime.wav').is_file(); assert cv2.__version__ and av.__version__
        player=QMediaPlayer(); audio=QAudioOutput(); player.setAudioOutput(audio)
        Path(sys.argv[sys.argv.index('--self-test')+1]).write_text('OK '+VERSION,encoding='utf8')
        return
    if '--updated' not in sys.argv and '--installed' not in sys.argv and installer_is_running():
        return
    app=QApplication(sys.argv); app.setApplicationName('MotionPing'); app.setWindowIcon(icon()); app.setQuitOnLastWindowClosed(False); app.setStyleSheet(STYLE)
    lock=QLockFile(str(DATA/'instance.lock')); lock.setStaleLockTime(0)
    # Installer restarts get a short grace period in case the previous lock is clearing.
    if not lock.tryLock(5000 if '--updated' in sys.argv else 100):
        if '--tray' not in sys.argv:
            if lock.error()==QLockFile.LockError.LockFailedError:
                QMessageBox.information(None,'MotionPing','Already running. Open MotionPing from the system tray.')
            else: QMessageBox.warning(None,'MotionPing','Could not acquire the startup lock. Check access to the MotionPing data folder.')
        return
    win=None
    try:
        win=Window()
        if '--updated' in sys.argv or '--tray' not in sys.argv or not QSystemTrayIcon.isSystemTrayAvailable(): win.show()
        update_smoke_marker=os.environ.get('MOTIONPING_UPDATE_SMOKE_MARKER')
        if '--updated' in sys.argv and update_smoke_marker:
            def check_updated_dashboard():
                if win.isVisible() and win.monitor_timer.isActive():
                    Path(update_smoke_marker).write_text('OK '+VERSION,encoding='utf8')
                win.quit()
            QTimer.singleShot(0,check_updated_dashboard)
        code=app.exec()
    finally:
        try:
            if win is not None: win.shutdown()
        finally:
            lock.unlock()
    if win.installer_started:
        # Setup waits for this process, including Python's interpreter teardown.
        # Captures have drained and the lock is released. Do not join a stuck AI
        # or media worker now that the verified installer owns the handoff.
        os._exit(code)
    sys.exit(code)
if __name__=='__main__': main()
