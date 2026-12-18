from pathlib import Path
import numpy as np
from PySide6.QtCore import Qt,QRectF,QTimer
from collections import OrderedDict
from math import floor
from PySide6.QtGui import QImage,QPainter,QColor,QPen
from PySide6.QtWidgets import (QCheckBox,QComboBox,QDialog,QFileDialog,QGridLayout,QHBoxLayout,QLabel,
                               QMessageBox,QPushButton,QSpinBox,QVBoxLayout,QWidget)
from controls import Track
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
        self.layers={}
        self.cursor_cell=None
        self.redraw=QTimer(self)
        self.redraw.setSingleShot(True)
        self.redraw.timeout.connect(self.slice_visible)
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

    def release_tiles(self):
        self.timer.stop()
        self.redraw.stop()
        self.pending.clear()
        self.tiles.clear()
        self.layers.clear()

    def visible_tiles(self):
        for i in range(floor(self.x0/32),floor((self.x0+480/self.scale)/32)+1):
            for j in range(floor(self.z0/32),floor((self.z0+480/self.scale)/32)+1):
                yield self.owner.folder,i*32,j*32,self.owner.dimension

    def render_tile(self,key):
        layers=self.layers[key]
        im,height,ids=layers.slice(*self.owner.levels())
        image=QImage(im.data,32,32,96,QImage.Format_RGB888).copy()
        self.tiles[key]=image,height,ids,self.owner.levels()

    def slice_visible(self):
        for key in self.visible_tiles():
            if key in self.tiles and self.tiles[key][3]!=self.owner.levels():self.render_tile(key)
        self.describe()
        self.update()

    def describe(self):
        if self.cursor_cell is None:return
        x,z=self.cursor_cell
        key=self.owner.folder,x//32*32,z//32*32,self.owner.dimension
        y,name='—','Загрузка…'
        if key in self.tiles:
            _,height,ids,_=self.tiles[key]
            index=ids[z%32,x%32]
            if index:
                y=height[z%32,x%32]
                name=self.layers[key].names[index]
            else:name='Пусто'
        self.owner.cursor_info.setText(f'X: {x}     Y: {y}     Z: {z}\n{name}')

    def schedule(self):
        self.pending=[]
        for key in self.visible_tiles():
            if key in self.tiles:self.tiles.move_to_end(key)
            else:self.pending.append(key)
        self.pending.sort(key=lambda k: (k[1]+16-self.x0-240/self.scale)**2+
                          (k[2]+16-self.z0-240/self.scale)**2,reverse=True)
        if self.pending:self.timer.start()
        self.slice_visible()

    def next_tile(self):
        if not self.pending:
            self.timer.stop()
            return
        key=self.pending.pop()
        folder,x,z,dimension=key
        try:
            self.layers[key]=world.MapLayers(folder,x+16,z+16,16,dimension)
            self.render_tile(key)
        except Exception as exc:
            self.timer.stop()
            QMessageBox.warning(self,'Карта',str(exc))
            return
        if len(self.tiles)>256:
            oldest,_=self.tiles.popitem(last=False)
            del self.layers[oldest]
        self.describe()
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

    def fit_selection(self):
        x,_,z,X,_,Z=self.owner.bounds()
        self.scale=max(1.,min(40.,400/max(1,abs(X-x)+1,abs(Z-z)+1)))
        self.refresh((x+X+1)/2,(z+Z+1)/2)

    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor('#191b1f'))
        for key in self.visible_tiles():
            if key in self.tiles:p.drawImage(self.area(*key[1:3],32,32),self.tiles[key][0])
        if self.scale>=14:
            p.setPen(QColor(0,0,0,32))
            for i in range(int(480/self.scale)+2):
                u=round((i-self.x0%1)*self.scale)
                v=round((i-self.z0%1)*self.scale)
                p.drawLine(u,0,u,480)
                p.drawLine(0,v,480,v)
        p.setPen(QColor(255,255,255,38))
        for i in range(int(480/self.scale/16)+2):
            u=round((16*i-self.x0%16)*self.scale)
            v=round((16*i-self.z0%16)*self.scale)
            p.drawLine(u,0,u,480)
            p.drawLine(0,v,480,v)
        x,_,z,X,_,Z=self.owner.bounds()
        rect=self.area(x,z,X-x+1,Z-z+1)
        p.setPen(QPen(QColor('#e19aff'),2))
        p.setBrush(QColor(179,55,222,82))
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
        self.cursor_cell=x,z
        self.describe()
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
        layout.setSpacing(18)
        self.map=Map(self)
        self.finished.connect(self.map.release_tiles)
        left=QVBoxLayout()
        layout.addLayout(left)
        layers=QGridLayout()
        left.addLayout(layers)
        self.sliders={}
        self.readouts={}
        for row,(i,title) in enumerate(((4,'Высота'),(1,'Глубина'))):
            layers.addWidget(QLabel(title),row,0)
            track=Track()
            track.setAccessibleName(title+' Y')
            track.setToolTip(('Верхний' if i==4 else 'Нижний')+' слой области, включительно. Стрелки и −/+ — шаг в один блок.')
            track.setRange(*self.y_limits())
            track.setValue(bounds[i])
            self.sliders[i]=track
            for col,sign,step in ((1,'−',-1),(3,'+',1)):
                btn=QPushButton(sign)
                btn.setFixedWidth(28)
                btn.setAutoDefault(False)
                btn.clicked.connect(lambda _,t=track,d=step:t.setValue(t.value()+d))
                layers.addWidget(btn,row,col)
            layers.addWidget(track,row,2)
            value=QLabel(str(track.value()))
            value.setAlignment(Qt.AlignRight|Qt.AlignVCenter)
            value.setFixedWidth(38)
            self.readouts[i]=value
            layers.addWidget(value,row,4)
            track.valueChanged.connect(lambda y,n=i:self.box[n].setValue(y))
        layers.setColumnStretch(2,1)
        left.addWidget(self.map)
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
        right.addWidget(QLabel('ЛКМ — выделить область\nПКМ / средняя — сдвинуть карту\nКолесо — масштаб под курсором'))
        zoom=QHBoxLayout()
        right.addLayout(zoom)
        for text,fn in [('−',lambda:self.map.zoom(-1)),('Вписать',self.map.fit_selection),('Сброс',self.map.reset_zoom),('+',lambda:self.map.zoom(1))]:
            btn=QPushButton(text)
            btn.clicked.connect(fn)
            zoom.addWidget(btn)
        self.cursor_info=QLabel('X: —     Y: —     Z: —\nНаведите курсор на карту')
        self.cursor_info.setMinimumWidth(280)
        right.addWidget(self.cursor_info)
        self.single=QCheckBox('Один слой')
        self.single.setToolTip('Обе границы следуют за высотой. Снимите галочку, чтобы вернуть глубину.')
        self.single.toggled.connect(self.single_layer)
        right.addWidget(self.single)
        grid=QGridLayout()
        self.box=[]
        for n in range(6):
            v=QSpinBox()
            v.setRange(*(self.y_limits() if n%3==1 else (-29999999,29999999)))
            v.setMinimumWidth(100)
            v.setValue(bounds[n])
            if n%3==1:
                v.setKeyboardTracking(False)
                v.valueChanged.connect(lambda y,i=n:self.move_layer(i,y))
            else:v.valueChanged.connect(self.changed)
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
        self.sliders[4].setFocus()
        self.changed()
        self.center()

    def bounds(self):return [v.value() for v in self.box]

    def y_limits(self):
        return (-64,319) if self.dimension=='overworld' else (0,255)

    def levels(self):
        return self.box[1].value(),self.box[4].value()

    def single_layer(self,on):
        if on:self.saved_depth=self.box[1].value()
        self.box[1].setValue(self.box[4].value() if on else min(self.saved_depth,self.box[4].value()))

    def move_layer(self,i,y):
        low,high=self.levels()
        if self.single.isChecked() or low>high:
            other=self.box[5-i]
            other.blockSignals(True)
            other.setValue(y)
            other.blockSignals(False)
        for n in (1,4):
            level=self.box[n].value()
            self.sliders[n].setValue(level)
            self.readouts[n].setText(str(level))
        if not self.map.redraw.isActive():self.map.redraw.start(16)
        self.changed()

    def switch_dimension(self,index):
        self.dimension=list(world.DIMENSIONS)[index]
        for i in (1,4):
            self.box[i].setRange(*self.y_limits())
            self.sliders[i].setRange(*self.y_limits())
        self.move_layer(4,self.box[4].value())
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
