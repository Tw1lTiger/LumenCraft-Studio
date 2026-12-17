from pathlib import Path
import numpy as np
from PySide6.QtCore import Qt,QRectF,QTimer
from collections import OrderedDict
from math import floor
from PySide6.QtGui import QImage,QPainter,QColor,QPen
from PySide6.QtWidgets import (QComboBox,QDialog,QFileDialog,QGridLayout,QHBoxLayout,QLabel,
                               QMessageBox,QPushButton,QSpinBox,QVBoxLayout,QWidget)
import world


class Map(QWidget):
    def __init__(self,owner):
        super().__init__()
        self.owner=owner
        self.setFixedSize(480,480)
        self.setCursor(Qt.CrossCursor)
        self.start=None
        self.pan=None
        self.tiles=OrderedDict()
        self.pending=[]
        self.timer=QTimer(self)
        self.timer.setInterval(1)
        self.timer.timeout.connect(self.next_tile)
        self.scale=5
        self.x0=self.z0=0.
        self.setMouseTracking(True)

    def refresh(self,x,z):
        self.x0,self.z0=x-240/self.scale,z-240/self.scale
        self.schedule()

    def visible_tiles(self):
        for i in range(floor(self.x0/32),floor((self.x0+480/self.scale)/32)+1):
            for j in range(floor(self.z0/32),floor((self.z0+480/self.scale)/32)+1):
                yield self.owner.folder,i*32,j*32

    def schedule(self):
        self.pending=[]
        for key in self.visible_tiles():
            if key in self.tiles:self.tiles.move_to_end(key)
            else:self.pending.append(key)
        self.pending.sort(key=lambda k: (k[1]+16-self.x0-240/self.scale)**2+
                          (k[2]+16-self.z0-240/self.scale)**2,reverse=True)
        if self.pending:self.timer.start()
        self.update()

    def next_tile(self):
        if not self.pending:
            self.timer.stop()
            return
        key=self.pending.pop()
        folder,x,z=key
        try:
            im,_=world.overview(folder,x+16,z+16,16,self.owner.dimension)
            self.tiles[key]=QImage(im.data,32,32,96,QImage.Format_RGB888).copy()
        except Exception as exc:
            self.timer.stop()
            QMessageBox.warning(self,'Карта',str(exc))
            return
        if len(self.tiles)>512:self.tiles.popitem(last=False)
        self.update()

    def zoom(self,steps,x=240,y=240):
        old=self.scale
        self.scale=max(1.,min(40.,old*1.4**steps))
        self.x0+=x*(1/old-1/self.scale)
        self.z0+=y*(1/old-1/self.scale)
        self.schedule()

    def wheelEvent(self,e):
        if e.angleDelta().y() and self.pan is None:
            self.zoom(e.angleDelta().y()/120,e.position().x(),e.position().y())
        e.accept()

    def cell(self,pos):
        return (floor(self.x0+min(479,max(0,pos.x()))/self.scale),
                floor(self.z0+min(479,max(0,pos.y()))/self.scale))

    def area(self,x,z,w,h):
        return QRectF((x-self.x0)*self.scale,(z-self.z0)*self.scale,w*self.scale,h*self.scale)

    def reset_zoom(self):
        self.scale=5
        self.owner.center()
        self.update()

    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor('#191b1f'))
        for key in self.visible_tiles():
            if key in self.tiles:p.drawImage(self.area(*key[1:],32,32),self.tiles[key])
        p.setPen(QColor(255,255,255,38))
        for i in range(int(480/self.scale/16)+2):
            u=round((16*i-self.x0%16)*self.scale)
            v=round((16*i-self.z0%16)*self.scale)
            p.drawLine(u,0,u,480)
            p.drawLine(0,v,480,v)
        x,_,z,X,_,Z=self.owner.bounds()
        rect=self.area(x,z,X-x+1,Z-z+1)
        p.setPen(QPen(QColor('#ffc471'),2))
        p.setBrush(QColor(255,176,65,64))
        p.drawRect(rect)
        p.fillRect(6,6,188,24,QColor(20,20,20,205))
        p.setPen(Qt.white)
        p.drawText(12,23,f'Север ↑    {480/self.scale:.0f} блоков по X')
        p.end()

    def mousePressEvent(self,e):
        if e.button() in (Qt.RightButton,Qt.MiddleButton):
            self.pan=e.position()
            self.setCursor(Qt.ClosedHandCursor)
            return
        if e.button()!=Qt.LeftButton:return
        self.start=self.cell(e.position())
        self.mouseMoveEvent(e)

    def mouseMoveEvent(self,e):
        if self.pan is not None:
            delta=e.position()-self.pan
            self.pan=e.position()
            self.x0-=delta.x()/self.scale
            self.z0-=delta.y()/self.scale
            self.schedule()
        x,z=self.cell(e.position())
        self.owner.cursor_info.setText(f'X: {x}     Z: {z}')
        if self.start is None:return
        i,j=self.start
        for n,v in [(0,min(i,x)),(2,min(j,z)),(3,max(i,x)),(5,max(j,z))]:
            self.owner.box[n].setValue(int(v))

    def mouseReleaseEvent(self,e):
        self.start=None
        self.pan=None
        self.setCursor(Qt.CrossCursor)


class Region(QDialog):
    def __init__(self,folder,bounds,parent,dimension='overworld'):
        super().__init__(parent)
        self.folder=folder
        self.dimension=dimension
        self.setWindowTitle('Открыть область')
        layout=QHBoxLayout(self)
        layout.setContentsMargins(18,18,18,18)
        self.map=Map(self)
        layout.addWidget(self.map)
        right=QVBoxLayout()
        layout.addLayout(right)
        self.title=QLabel(folder.name)
        self.title.setObjectName('heading')
        right.addWidget(self.title)
        dimensions=QComboBox()
        dimensions.addItems(list(world.DIMENSIONS.values()))
        dimensions.setCurrentIndex(list(world.DIMENSIONS).index(dimension))
        dimensions.activated.connect(self.switch_dimension)
        right.addWidget(dimensions)
        choose=QPushButton('Выбрать папку мира…')
        choose.clicked.connect(self.choose)
        right.addWidget(choose)
        right.addWidget(QLabel('ЛКМ — выделение, Y — высота\nПКМ / средняя — сдвиг карты\nКолесо — масштаб под курсором'))
        zoom=QHBoxLayout()
        right.addLayout(zoom)
        for text,fn in [('−',lambda:self.map.zoom(-1)),('Сброс',self.map.reset_zoom),('+',lambda:self.map.zoom(1))]:
            btn=QPushButton(text)
            btn.clicked.connect(fn)
            zoom.addWidget(btn)
        self.cursor_info=QLabel('X: —     Z: —')
        right.addWidget(self.cursor_info)
        grid=QGridLayout()
        self.box=[]
        for n in range(6):
            v=QSpinBox()
            v.setRange(*((-64,319) if n%3==1 else (-29999999,29999999)))
            v.setMinimumWidth(100)
            v.setValue(bounds[n])
            v.valueChanged.connect(self.changed)
            self.box.append(v)
            grid.addWidget(v,n%3+1,n//3+1)
        for n,k in enumerate('XYZ'):grid.addWidget(QLabel(k),n+1,0)
        for n,k in enumerate(['От','До включительно']):grid.addWidget(QLabel(k),0,n+1)
        right.addLayout(grid)
        self.desc=QLabel()
        right.addWidget(self.desc)
        for text,cb in [('К выделению',self.center),('К игроку',self.player)]:
            btn=QPushButton(text)
            btn.clicked.connect(cb)
            right.addWidget(btn)
        right.addStretch()
        self.ok=QPushButton('Открыть в 3D')
        self.ok.setObjectName('gold')
        self.ok.clicked.connect(self.accept)
        right.addWidget(self.ok)
        self.changed()
        self.center()

    def bounds(self):return [v.value() for v in self.box]

    def switch_dimension(self,index):
        self.dimension=list(world.DIMENSIONS)[index]
        self.map.tiles.clear()
        self.center()

    def changed(self):
        b=self.bounds()
        dims=[b[i+3]-b[i]+1 for i in range(3)]
        ok=world.fits(dims)
        self.desc.setText(' × '.join(map(str,dims))+' блоков' if ok else
                          f'Проверьте границы: ≤ {world.MAX_AXIS} по оси,\nдо {world.MAX_VOLUME:,} блоков по объёму.'.replace(',',' '))
        self.ok.setEnabled(bool(ok))
        self.map.update()

    def center(self):
        b=self.bounds()
        try:self.map.refresh((b[0]+b[3])//2,(b[2]+b[5])//2)
        except Exception as exc:QMessageBox.warning(self,'Карта',str(exc))

    def player(self):
        p=world.player(self.folder)
        for v,a in zip(self.box,[*(p-[9,4,9]),*(p+[9,10,9])]):v.setValue(int(a))
        self.center()

    def choose(self):
        path=QFileDialog.getExistingDirectory(self,'Мир с level.dat',str(self.folder.parent))
        if not path:return
        try:world.player(Path(path))
        except Exception as exc:
            QMessageBox.warning(self,'Мир не открыт',str(exc))
            return
        self.folder=Path(path)
        self.title.setText(self.folder.name)
        self.player()
