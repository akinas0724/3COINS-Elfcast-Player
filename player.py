"""Elfcast Player • Windows desktop"""
import sys, time, queue, shutil
from pathlib import Path
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parent

import av
from PySide6.QtCore import QRect,QPoint,Qt, Signal, QThread, QTimer, QSize
from PySide6.QtGui import QImage,QPixmap,QColor,QPainter,QIcon,QFont,QShortcut,QKeySequence
from PySide6.QtWidgets import (QApplication,QWidget,QVBoxLayout,QHBoxLayout,QLabel,
    QPushButton,QSlider,QComboBox,QFileDialog,QCheckBox,QFrame,QSizePolicy)
import player_core as core

def image_of(decoder,packet):
    data=b''.join(b'\x00\x00\x00\x01'+u for u in core.unpack(packet))
    frames=decoder.decode(av.Packet(data))
    core.check(len(frames)==1,'プレビューのデコードに失敗しました')
    rgb=frames[0].reformat(format='rgb24')
    pl=rgb.planes[0]
    return QImage(bytes(pl),rgb.width,rgb.height,pl.line_size,QImage.Format_RGB888).copy()

def monitor_rect(screen):
    rect=screen.geometry()
    scale=screen.devicePixelRatio()
    return rect.x(),rect.y(),round(rect.width()*scale),round(rect.height()*scale)

class AreaPicker(QWidget):
    picked=Signal(tuple)
    def __init__(self,screen):
        super().__init__(None,Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint|Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setScreen(screen)
        self.area=monitor_rect(screen)
        self.setGeometry(screen.geometry())
        self.setCursor(Qt.CrossCursor)
        self.origin=self.point=None
    def paintEvent(self,event):
        q=QPainter(self)
        q.fillRect(self.rect(),QColor(7,11,20,115))
        if self.origin is not None:
            rect=QRect(self.origin,self.point).normalized()
            q.setCompositionMode(QPainter.CompositionMode_Clear)
            q.fillRect(rect,Qt.transparent)
            q.setCompositionMode(QPainter.CompositionMode_SourceOver)
            q.setPen(QColor('#69e2c2'))
            q.drawRect(rect)
        q.fillRect(15,15,410,42,QColor('#192230'))
        q.setPen(Qt.white)
        q.drawText(30,42,'ドラッグで表示範囲を指定   /   Esc または右クリックで取消')
        q.end()
    def keyPressEvent(self,e):
        if e.key()==Qt.Key_Escape:self.close()
    def mousePressEvent(self,e):
        if e.button()!=Qt.LeftButton:
            self.close()
            return
        self.origin=self.point=e.position().toPoint()
    def mouseMoveEvent(self,e):
        if self.origin is not None:
            self.point=e.position().toPoint()
            self.update()
    def mouseReleaseEvent(self,e):
        if self.origin is None or e.button()!=Qt.LeftButton:return
        rect=QRect(self.origin,e.position().toPoint()).normalized().intersected(self.rect())
        x,y,w,h=self.area
        left,top=round(rect.x()*w/self.width()),round(rect.y()*h/self.height())
        width=min(w-left,round(rect.width()*w/self.width()))
        height=min(h-top,round(rect.height()*h/self.height()))
        self.close()
        if min(width,height)>=16:
            self.picked.emit((x+left,y+top,width,height))

class Worker(QThread):
    picture=Signal(QImage,float)
    info=Signal(str,float,str)
    state=Signal(str)
    status=Signal(str)
    link=Signal(str)
    rate=Signal(str)

    def __init__(self):
        super().__init__()
        self.commands=queue.Queue()
        self.dev=self.frames=self.path=None
        self.region=None
        self.cursor=True
        self.mode='fit' 
        self.rotation=0
        self.usb=True
        self.loop=False
        self.duration=self.pos=0
        self.playing=False
        self.index=0

    def post(self,*cmd):
        self.commands.put(cmd)

    def release(self):
        if self.dev is not None:
            import usb.util
            dev,self.dev=self.dev,None
            usb.util.dispose_resources(dev)

    def reset(self):
        if self.frames is not None:
            self.frames.close()
            self.frames=None
        self.release()
        self.playing=False
        self.rate.emit('— fps')

    def start_stream(self,position):
        if self.frames is not None:
            self.frames.close()
        position=max(0,min(position,max(0,self.duration-0.1)))
        args=SimpleNamespace(file=self.path,mode=self.mode,rotate=self.rotation,
                             loop=False,repeat=1,offset=position,region=self.region,cursor=self.cursor)
        self.frames=core.stream(args)
        self.decoder=av.CodecContext.create('h264','r')
        self.decoder.thread_count=1
        self.base=position
        self.offset=0
        self.frame=next(self.frames)
        self.preview=image_of(self.decoder,self.frame)
        self.pos=position
        self.picture.emit(self.preview,self.pos)
        self.clock()

    def clock(self):
        self.due=self.since=time.monotonic()
        self.count=0

    def attach(self):
        if self.usb and self.dev is None:
            import usb.core
            self.status.emit('USB 通信を開始しています…')
            self.dev=core.device()
            self.send,self.read,self.counts=core.handshake(self.dev,usb.core.USBTimeoutError)
            self.index=0
            self.link.emit('●  Elfcast 接続中')
            self.clock()

    def present(self):
        if self.dev is not None:
            # Timestamp is relative to the current USB session, independent of seeks.
            packet=bytearray(self.frame)
            core.check(packet[32:36]==b'stpo','時刻フィールド不一致')
            core.struct.pack_into('<q',packet,36,self.index*1000)
            self.send(bytes(packet))
            self.index+=1
        self.pos=self.base+self.offset/30
        self.picture.emit(self.preview,self.pos)
        self.frame=None

    def tick(self):
        if self.frame is None:
            packet=next(self.frames,None)
            if packet is None:
                if self.region:
                    raise RuntimeError("画面の取得が終了しました。モニターを再選択してください")
                if self.loop:
                    self.start_stream(0)
                else:
                    self.reset()
                    self.state.emit('end')
                    self.status.emit('再生終了')
                    return
            else:
                self.offset+=1
                self.frame=packet
                self.preview=image_of(self.decoder,packet)
        while self.dev is not None and self.due-time.monotonic()>.003:
            self.read(self.due-.002)
        time.sleep(max(0,self.due-time.monotonic()))
        if not self.commands.empty():
            return
        self.present()
        now=time.monotonic()
        self.due=max(self.due+1/30,now+.020)
        self.count+=1
        if now-self.since>=1:
            self.rate.emit(f'{(self.count-1)/(now-self.since):.1f} fps')
            self.since=now
            self.count=1

    def handle(self,cmd,*args):
        if cmd=='probe':
            if self.dev is None:
                try:
                    import usb.util
                    dev=core.device()
                    usb.util.dispose_resources(dev)
                    self.link.emit('●  Elfcast 接続済み')
                except Exception:
                    self.link.emit('○  USB 未接続')
        elif cmd=='desktop':
            self.reset()
            self.region,self.cursor=args
            self.pos=0
            self.state.emit('idle')
            self.status.emit('開始すると選択範囲の通知やウィンドウも映ります')
        elif cmd=='cursor':
            self.cursor=args[0]
            if self.region and self.playing:self.start_stream(0)
        elif cmd=='load':
            self.region=None
            self.reset()
            self.path=None
            self.state.emit('idle')
            self.status.emit('動画を読み込んでいます…')
            path=Path(args[0])
            with av.open(str(path)) as media:
                v=next((v for v in media.streams.video if not v.disposition & av.stream.Disposition.attached_pic),None)
                core.check(v is not None,'映像トラックがありません')
                self.duration=float(v.duration*v.time_base) if v.duration else (media.duration or 0)/1e6
                core.check(self.duration>0,'動画の長さを取得できません')
                details=f'{v.width} × {v.height}   /   {v.codec_context.name.upper()}'
            self.path=path
            self.info.emit(path.name,self.duration,details)
            self.start_stream(0)
            self.status.emit('再生準備完了')
        elif cmd=='loop':
            self.loop=args[0]
        elif cmd=='usb':
            self.usb=args[0]
            if not self.usb:
                self.release()
            elif self.playing:
                self.start_stream(self.pos)
                self.attach()
            if self.playing:
                self.status.emit(('画面を USB 送信中' if self.region else 'USB 再生中') if self.usb else 'PC プレビュー中')
        elif cmd in ('seek','view','stop'):
            if cmd=='view':
                self.mode,self.rotation=args
            if cmd=='stop':
                self.reset()
                self.state.emit('idle')
                self.status.emit('停止中')
            if self.region:
                if cmd=='view' and self.playing:self.start_stream(0)
            elif self.path:
                pos=args[0] if cmd=='seek' else (0 if cmd=='stop' else self.pos)
                self.start_stream(pos)
                if not self.playing and self.dev is not None:
                    self.present()
        elif cmd=='play' and (self.path or self.region):
            if self.playing:
                if self.region and self.frames is not None:
                    self.frames.close()
                    self.frames=None
                self.playing=False
                self.state.emit('paused')
                self.status.emit('一時停止')
                self.rate.emit('— fps')
            else:
                if self.frames is None:
                    self.start_stream(0)
                elif self.usb and self.dev is None and self.offset:
                    self.start_stream(self.pos)
                self.attach()
                self.clock()
                self.playing=True
                self.state.emit('playing')
                self.status.emit(('画面を USB 送信中' if self.region else 'USB 再生中') if self.usb else 'PC プレビュー中')

    def run(self):
        try:
            while True:
                try:
                    try:
                        msg=self.commands.get(timeout=0 if self.playing else (.01 if self.dev else .2))
                    except queue.Empty:
                        if self.playing:
                            self.tick()
                        elif self.dev:
                            self.read(time.monotonic()+.03)
                        continue
                    if msg[0]=='quit':
                        break
                    self.handle(*msg)
                except Exception as ex:
                    self.reset()
                    self.state.emit('idle')
                    self.status.emit('エラー  '+str(ex))
                    self.handle('probe')
        finally:
            self.reset()

def clock(sec):
    s=int(sec)
    return (f'{s//3600}:' if s>=3600 else '')+f'{s//60%60:02}:{s%60:02}'

CSS="""
QWidget { background:#10151e; color:#e8eef8; font: 14px "Yu Gothic UI"; }
QFrame#panel { background:#192230; border:1px solid #2d394b; border-radius:16px; }
QLabel,QCheckBox { background:transparent; }
QLabel#muted {color:#a1b1c9;font-size:13px;}
QLabel#heading {font: bold 22px "Segoe UI";}
QLabel#name {font-size:17px;font-weight:bold;}
QLabel#stage {background:#06090f;border:1px solid #263348;border-radius:14px;}
QPushButton,QComboBox {background:#263247; border:1px solid #35445b;border-radius:9px;padding:9px 14px;}
QPushButton:hover,QComboBox:hover {background:#32445e;}
QPushButton#primary {background:#69e2c2;color:#0b302a;font-weight:bold;border:0;}
QPushButton#primary:hover {background:#96f0d6;}
QPushButton#link {color:#73e6c7;background:transparent;border:0;}
QComboBox QAbstractItemView {background:#223047;selection-background-color:#38516f;}
QCheckBox {spacing:9px;}
QCheckBox::indicator {width:17px;height:17px;}
QSlider::groove:horizontal {height:5px;border-radius:2px;background:#35445b;}
QSlider::sub-page:horizontal {background:#69e2c2;border-radius:2px;}
QSlider::handle:horizontal {width:15px;margin:-5px 0;background:#98f6dd;border-radius:7px;}
"""
class Player(QWidget):
    def __init__(self,path):
        super().__init__()
        self.setWindowTitle('Elfcast Player  •  Desktop')
        self.resize(850,690)
        self.setAcceptDrops(True)
        self.setStyleSheet(CSS)
        self.live=False
        self.region=None
        self.picker=None
        self.lastfile=path
        self.duration=0
        self.worker=Worker()
        w=self.worker
        self.send=w.post
        def label(text,name='muted'):
            widget=QLabel(text)
            widget.setTextFormat(Qt.PlainText)
            widget.setObjectName(name)
            return widget
        def button(text,action,name=''):
            b=QPushButton(text)
            b.setObjectName(name)
            b.clicked.connect(lambda:action())
            b.setCursor(Qt.PointingHandCursor)
            return b
        root=QVBoxLayout(self)
        root.setContentsMargins(24,16,24,18)
        root.setSpacing(14)
        head=QHBoxLayout()
        root.addLayout(head)
        head.addWidget(label('Elfcast Player','heading'))
        head.addStretch()
        self.link=button('USB を確認',lambda:self.send('probe'),'link')
        self.link.setToolTip('クリックしてUSB接続を再確認')
        head.addWidget(self.link)
        head.addWidget(button('動画を開く',self.choose))
        top=QHBoxLayout()
        root.addLayout(top)
        self.input=QComboBox()
        self.input.addItems(['動画ファイル','デスクトップ'])
        top.addWidget(self.input)
        self.mon=QComboBox()
        top.addWidget(self.mon,1)
        self.area_btn=button('範囲を指定',self.pick)
        self.full_btn=button('画面全体',self.full)
        top.addWidget(self.area_btn)
        top.addWidget(self.full_btn)
        self.tip=label('ファイルをドロップして再生できます')
        top.addWidget(self.tip,1)
        row=QHBoxLayout()
        row.setSpacing(18)
        root.addLayout(row,1)
        self.stage=label('動画をドロップ','stage')
        self.stage.setMinimumSize(285,330)
        self.stage.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
        self.stage.setAlignment(Qt.AlignCenter)
        row.addWidget(self.stage,1)
        self.img=None
        panel=QFrame()
        panel.setObjectName('panel')
        panel.setFixedWidth(295)
        row.addWidget(panel)
        side=QVBoxLayout(panel)
        side.setContentsMargins(20,19,20,20)
        side.setSpacing(9)
        self.file=label('動画を選択','name')
        self.source=label('—')
        side.addWidget(self.file)
        side.addWidget(self.source)
        side.addSpacing(8)
        side.addWidget(label('画面への収め方'))
        self.mode=QComboBox()
        self.mode.addItems(['全体表示（余白あり）','中央を切り抜いて拡大','画面に合わせて伸縮'])
        side.addWidget(self.mode)
        side.addWidget(label('回転（時計回り）'))
        self.rot=QComboBox()
        self.rot.addItems(['0°','90°','180°','270°'])
        side.addWidget(self.rot)
        side.addSpacing(6)
        self.loop=QCheckBox('ループ再生')
        self.usb=QCheckBox('USB ディスプレイに送信')
        self.usb.setChecked(True)
        self.cursor=QCheckBox('マウスポインターを表示')
        self.cursor.setChecked(True)
        self.cursor.toggled.connect(lambda b:self.send('cursor',b))
        self.preview_on=QCheckBox('PC にプレビューを表示')
        self.preview_on.setToolTip("同じモニターにプレビューを出すと画面が繰り返し映ります")
        self.preview_on.toggled.connect(self.toggle_preview)
        side.addWidget(self.cursor)
        side.addWidget(self.preview_on)
        side.addWidget(self.loop)
        side.addWidget(self.usb)
        side.addStretch()
        side.addWidget(label('出力   240 × 296   /   30 fps   /   映像のみ'))
        self.mode.currentIndexChanged.connect(self.view)
        self.rot.currentIndexChanged.connect(self.view)
        self.loop.toggled.connect(lambda b:self.send('loop',b))
        self.usb.toggled.connect(lambda b:self.send('usb',b))
        line=QHBoxLayout()
        self.time=label('00:00')
        self.end=label('00:00')
        self.slider=QSlider(Qt.Horizontal)
        self.slider.setRange(0,10000)
        self.slider.sliderReleased.connect(self.seek)
        self.slider.sliderMoved.connect(lambda x:self.time.setText(clock(x*self.duration/10000)))
        self.slider.actionTriggered.connect(lambda a: QTimer.singleShot(0,self.seek) if not self.slider.isSliderDown() else None)
        for item in (self.time,self.slider,self.end):line.addWidget(item)
        root.addLayout(line)
        ctrl=QHBoxLayout()
        root.addLayout(ctrl)
        self.play=button('▶   再生',lambda:self.send('play'),'primary')
        self.play.setFixedWidth(125)
        self.stop=button('■   停止',lambda:self.send('stop'))
        self.status=label('起動中')
        self.status.setWordWrap(True)
        self.status.setMaximumHeight(58)
        self.rate=label('— fps')
        for item in (self.play,self.stop,self.status,self.rate):ctrl.addWidget(item)
        ctrl.setStretch(2,1)
        self.shortcut=QShortcut(QKeySequence('Ctrl+O'),self)
        self.shortcut.activated.connect(self.choose)
        w.info.connect(self.set_info)
        w.picture.connect(self.show_image)
        w.state.connect(self.set_state)
        w.status.connect(self.set_status)
        w.rate.connect(self.rate.setText)
        w.link.connect(self.link.setText)
        self.input.currentIndexChanged.connect(self.switch)
        self.mon.currentIndexChanged.connect(self.full)
        self.refresh()
        app=QApplication.instance()
        app.screenAdded.connect(self.refresh)
        app.screenRemoved.connect(self.refresh)
        self.layout_source()
        w.start()
        self.send('probe')
        if path.is_file():self.send('load',path)
        else:self.set_status('動画を開いてください')

    def refresh(self,*_):
        self.mon.blockSignals(True)
        self.mon.clear()
        for i,screen in enumerate(QApplication.screens()):
            x,y,w,h=monitor_rect(screen)
            self.mon.addItem(f'{i+1}   {screen.name()}   ·   {w} × {h}',screen)
            screen.geometryChanged.connect(self.geometry_change,Qt.UniqueConnection)
        self.mon.blockSignals(False)
        if self.live:self.full()
    def geometry_change(self,*_):
        if self.live:self.full()
    def layout_source(self):
        for item in [self.mon,self.area_btn,self.full_btn,self.cursor,self.preview_on]:
            item.setVisible(self.live)
        for item in [self.tip,self.slider,self.time,self.end,self.loop]:
            item.setVisible(not self.live)
        self.set_state('idle')
    def switch(self,i):
        self.live=bool(i)
        self.layout_source()
        self.img=None
        self.stage.clear()
        if self.live:
            self.duration=0
            self.full()
        elif self.lastfile:
            self.send('load',self.lastfile)
    def pick(self):
        screen=self.mon.currentData()
        if screen:
            self.send('stop')
            self.picker=AreaPicker(screen)
            self.picker.picked.connect(self.select_area)
            self.picker.show()
            self.picker.activateWindow()
    def full(self,*_):
        if not self.live:return
        screen=self.mon.currentData()
        if screen:self.select_area(monitor_rect(screen))
        else:self.send('stop')
    def select_area(self,area):
        if not self.live:return
        self.region=area
        self.send('desktop',area,self.cursor.isChecked())
        x,y,w,h=area
        self.file.setText('画面全体' if area==monitor_rect(self.mon.currentData()) else '指定範囲')
        self.source.setText(f'{w} × {h}   /   X {x}   Y {y}')
        self.img=None
        self.stage.setText('画面送信は停止中です')
    def toggle_preview(self,on):
        if self.live and not on:
            self.img=None
            self.stage.setText('プレビューはオフです')
    def load_file(self,path):
        self.lastfile=Path(path)
        if self.live:self.input.setCurrentIndex(0)
        else:self.send('load',self.lastfile)
    def set_status(self,text):
        self.status.setToolTip(text)
        self.status.setText(text[:85])
    def set_state(self,s):
        if self.live:
            self.play.setText({'playing':'Ⅱ   一時停止','paused':'▶   再開'}.get(s,'▶   開始'))
            if s=='idle':
                self.img=None
                self.stage.setText('画面送信は停止中です')
            elif not self.preview_on.isChecked():
                self.stage.setText('プレビューはオフです')
            return
        self.play.setText({'paused' :'▶   再開','playing':'Ⅱ   一時停止'}.get(s,'▶   再生'))
        if s=='end':
            self.slider.setValue(10000)
            self.time.setText(clock(self.duration))
    def set_info(self,name,length,details):
        if self.live:return
        self.file.setText(self.file.fontMetrics().elidedText(name,Qt.ElideMiddle,243))
        self.file.setToolTip(name)
        self.source.setText(details)
        self.duration=length
        self.end.setText(clock(length))
    def seek(self):
        self.send('seek',self.duration*self.slider.value()/10000)
    def view(self):
        self.send('view',('fit','fill','stretch')[self.mode.currentIndex()],90*self.rot.currentIndex())
    def show_image(self,img,t):
        if self.live and (not self.preview_on.isChecked() or not self.worker.playing):return
        self.img=img
        self.draw()
        if not self.slider.isSliderDown():
            self.time.setText(clock(t))
            self.slider.setValue(int(10000*t/max(.01,self.duration)))
    def draw(self):
        if self.img is not None:
            self.stage.setPixmap(QPixmap.fromImage(self.img).scaled(self.stage.size()-QSize(20,20),Qt.KeepAspectRatio,Qt.SmoothTransformation))
    def resizeEvent(self,event):
        self.draw()
    def choose(self):
        f,_=QFileDialog.getOpenFileName(self,'動画を開く','','動画 (*.mp4 *.mov *.avi *.mkv *.m4v *.webm);;すべて (*.*)')
        if f:self.load_file(f)
    def dragEnterEvent(self,e):
        if e.mimeData().hasUrls() and e.mimeData().urls()[0].isLocalFile():e.acceptProposedAction()
    def dropEvent(self,e):
        self.load_file(e.mimeData().urls()[0].toLocalFile())
        e.acceptProposedAction()
    def closeEvent(self,e):
        if self.picker:self.picker.close()
        self.send('quit')
        if not self.worker.wait(500):
            e.ignore()
            QTimer.singleShot(300,self.close)

if __name__=='__main__':
    app=QApplication(sys.argv)
    app.setWindowIcon(QIcon(str(ROOT/"player.ico")))
    desktop=sys.argv[1:]==['--desktop']
    player=Player(Path(sys.argv[1]) if len(sys.argv)>1 and not sys.argv[1].startswith('--') else ROOT/'Step5.mp4')
    if desktop:player.input.setCurrentIndex(1)
    if sys.argv[1:] in (['--check'],['--check-usb']):
        # Exercise the same GUI and stream pipeline on the embedded sample.
        usb_test=sys.argv[1]=='--check-usb'
        player.usb.setChecked(usb_test)
        app.setQuitOnLastWindowClosed(False)
        def finish(code):
            player.worker.post('quit')
            player.worker.wait()
            app.exit(code)
        def status(text):
            if text=='再生準備完了':
                player.play.click()
            elif text=='再生終了':
                finish(0 if player.worker.offset==179 and (not usb_test or player.worker.index==180) else 3)
            elif text.startswith('エラー'):
                finish(4)
        player.worker.status.connect(status)
        QTimer.singleShot(35000,lambda:finish(5))
    else:
        player.show()
    sys.exit(app.exec())
