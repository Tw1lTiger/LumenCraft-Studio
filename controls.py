"""Native controls for the light inspector."""
from PySide6.QtCore import Qt, Signal, QSize, QRect
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QWidget, QLabel, QPushButton, QSlider, QDialog,
    QVBoxLayout, QHBoxLayout, QLineEdit, QDoubleSpinBox, QSizePolicy)
from scene import DYES
import sequence
from skin import (icon, KINDS, TRACK, FILL, HANDLE, SHADOW, SILVER, MUTED,
                  FOCUS, ACCENT, INK)


class Number(QDoubleSpinBox):
    def mouseDoubleClickEvent(self,event):
        self.setFocus()
        self.selectAll()


class Scrub(QLabel):
    def __init__(self,text,field,default,studio):
        super().__init__(text)
        self.setObjectName('scrub')
        self.field,self.default,self.studio=field,default,studio
        self.setCursor(Qt.SizeHorCursor)
        self.setToolTip('Тяните по горизонтали · Shift точнее · Ctrl быстрее\nДвойной клик или ПКМ — сброс')
        self.start=None

    def mousePressEvent(self,e):
        if e.button()==Qt.RightButton:self.field.setValue(self.default())
        if e.button()==Qt.LeftButton:
            self.start=e.globalPosition().x()
            self.value=self.field.value()

    def mouseMoveEvent(self,e):
        if self.start is None:return
        mods=e.modifiers()
        speed=.1 if mods & Qt.ShiftModifier else 10 if mods & Qt.ControlModifier else 1
        delta=(e.globalPosition().x()-self.start)*self.field.singleStep()*.2*speed
        self.field.setValue(self.value+delta)

    def mouseReleaseEvent(self,e):
        self.start=None
        self.studio.scrubbing=False

    def mouseDoubleClickEvent(self,e):
        self.start=None
        self.field.setValue(self.default())


class Track(QSlider):
    def __init__(self):
        super().__init__(Qt.Horizontal)
        self.setFixedHeight(24)
        self.setMinimumWidth(48)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self,e):
        q=QPainter(self)
        w=self.width()
        x=round((w-14)*(self.value()-self.minimum())/max(1,self.maximum()-self.minimum()))
        q.fillRect(0,6,w,12,QColor(SILVER))
        q.fillRect(0,6,w-2,10,QColor(SHADOW))
        q.fillRect(2,8,w-4,8,QColor(TRACK))
        q.fillRect(2,8,x+5,8,QColor(FILL if self.isEnabled() else SILVER))
        for i in range(12,w-3,12):q.fillRect(i,8,2,8,QColor(TRACK))
        for tick in getattr(self,'markers',()):
            px=round((w-14)*tick/self.maximum())+7
            q.fillRect(px-2,1,5,22,QColor(ACCENT))
        q.fillRect(x,2,14,20,QColor(FOCUS if self.hasFocus() else SHADOW))
        q.fillRect(x+1,3,12,18,QColor(HANDLE))
        q.fillRect(x+3,5,10,16,QColor(SILVER))
        q.fillRect(x+3,5,8,14,QColor(ACCENT if self.underMouse() or self.isSliderDown() else MUTED))
        q.end()

    def mousePressEvent(self,e):
        if e.button()==Qt.LeftButton:
            self.setSliderDown(True)
            self.mouseMoveEvent(e)

    def mouseMoveEvent(self,e):
        if self.isSliderDown():
            t=(e.position().x()-7)/(self.width()-14)
            self.setValue(round(self.minimum()+t*(self.maximum()-self.minimum())))

    def mouseReleaseEvent(self,e):
        self.setSliderDown(False)
        self.update()


class Group(QWidget):
    def __init__(self,layout,text,settings):
        super().__init__()
        layout.addWidget(self)
        stack=QVBoxLayout(self)
        stack.setContentsMargins(0,0,0,0)
        stack.setSpacing(4)
        self.header=QPushButton(' '+text)
        self.header.setObjectName('fold')
        self.header.setCheckable(True)
        self.header.setFixedHeight(28)
        stack.addWidget(self.header)
        body=QWidget()
        stack.addWidget(body)
        self.rows=QVBoxLayout(body)
        self.rows.setContentsMargins(4,0,4,4)
        self.rows.setSpacing(4)
        key='groups/'+text
        def toggle(on):
            self.header.setIcon(icon('right' if on else 'down'))
            body.setVisible(not on)
            settings.setValue(key,on)
        self.header.setChecked(settings.value(key,False,type=bool))
        toggle(self.header.isChecked())
        self.header.clicked.connect(toggle)


class LightRow(QWidget):
    def __init__(self,studio,index):
        super().__init__()
        self.setObjectName('lightrow')
        row=QHBoxLayout(self)
        row.setContentsMargins(0,0,0,0)
        row.setSpacing(4)
        self.pic,self.title=QLabel(),QLabel()
        self.title.setTextFormat(Qt.PlainText)
        self.title.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        row.addWidget(self.pic)
        row.addWidget(self.title,1)
        self.editor=QLineEdit()
        row.addWidget(self.editor,1)
        self.editor.hide()
        self.toggles={}
        for key,tip in [('visible','Показать ручки в сцене'),('enabled','Включить свет в сцене и ZIP')]:
            b=QPushButton()
            b.setObjectName('small')
            b.setFixedSize(24,24)
            b.setToolTip(tip)
            b.setAccessibleName(tip)
            b.clicked.connect(lambda _,k=key:studio.toggle_light(index,k))
            self.toggles[key]=b
            row.addWidget(b)
        self.editor.editingFinished.connect(self.finish)
        self.studio,self.index=studio,index

    def sync(self,l):
        self.title.setText(self.title.fontMetrics().elidedText(l['name'],Qt.ElideRight,max(40,self.title.width())))
        self.title.setToolTip(l['name']+' · Двойной клик — переименовать')
        self.pic.setPixmap(icon(KINDS[l['kind']],l['color']).pixmap(16,16))
        self.toggles['visible'].setIcon(icon('eye' if l.get('visible',True) else 'closed'))
        self.toggles['enabled'].setIcon(icon('on' if l['enabled'] else 'off'))
        self.full=(l['group']+' / ' if l.get('group') else '')+l['name']
        flags=sequence.layer(self.studio.p,l)
        prefix=('Блок · ' if flags.get('locked') else '')+('Выкл · ' if not sequence.visible(self.studio.p,l) else '')
        if l.get('layer'):prefix+=l['layer']+' / '
        if l.get('keys'):prefix+='◆ '
        self.full=prefix+self.full
        self.title.setToolTip(self.full)
        for control in self.toggles.values():control.setEnabled(not flags.get('locked',False))
        self.title.setText(self.title.fontMetrics().elidedText(self.full,Qt.ElideRight,max(40,self.title.width())))

    def resizeEvent(self,e):
        super().resizeEvent(e)
        if hasattr(self,'full'):
            self.title.setText(self.title.fontMetrics().elidedText(self.full,Qt.ElideRight,self.title.width()))

    def mouseDoubleClickEvent(self,e):
        self.studio.list.setCurrentRow(self.index)
        if sequence.locked(self.studio.p,self.studio.current()):return
        self.title.hide()
        self.editor.setText(self.studio.p['lights'][self.index]['name'])
        self.editor.show()
        self.editor.setFocus()
        self.editor.selectAll()

    def finish(self):
        if self.editor.isHidden():return
        name=self.editor.text().strip()
        self.editor.hide()
        self.title.show()
        if name and name!=self.full:self.studio.rename_row(self.index,name)


def swatch(button,value):
    tile=QPixmap(16,16)
    tile.fill(QColor(value))
    button.setObjectName('hex')
    button.setIcon(QIcon(tile))
    button.setText(' '+value.upper())
    button.setFixedSize(116,26)


class Spectrum(QWidget):
    changed=Signal()
    def __init__(self):
        super().__init__()
        self.setFixedSize(236,208)
        self.setCursor(Qt.CrossCursor)
        self.h=self.s=self.v=0

    def paintEvent(self,e):
        p=QPainter(self)
        g=QLinearGradient(0,0,207,0)
        g.setColorAt(0,Qt.white)
        g.setColorAt(1,QColor.fromHsv(self.h,255,255))
        p.fillRect(0,0,208,208,g)
        g=QLinearGradient(0,0,0,207)
        g.setColorAt(0,QColor(0,0,0,0))
        g.setColorAt(1,Qt.black)
        p.fillRect(0,0,208,208,g)
        for y in range(208):p.fillRect(216,y,20,1,QColor.fromHsv(round(y*359/207),255,255))
        x,y=round(self.s*207/255),207-round(self.v*207/255)
        for t,c in ((4,Qt.black),(2,Qt.white)):
            p.setPen(QPen(c,t))
            p.drawRect(x-4,y-4,8,8)
            p.drawRect(216,round(self.h*207/359)-2,19,4)
        p.end()

    def mousePressEvent(self,e):
        self.hue=e.position().x()>=212
        self.mouseMoveEvent(e)

    def mouseMoveEvent(self,e):
        x,y=[max(0,min(1,v/207)) for v in e.position().toTuple()]
        if self.hue:self.h=round(y*359)
        else:self.s,self.v=round(x*255),round((1-y)*255)
        self.changed.emit()
        self.update()


class Picker(QDialog):
    def __init__(self,value,parent):
        super().__init__(parent)
        self.setWindowTitle('Выбор цвета')
        stack=QVBoxLayout(self)
        self.pad=Spectrum()
        stack.addWidget(self.pad,0,Qt.AlignHCenter)
        row=QHBoxLayout()
        stack.addLayout(row)
        self.preview=QLabel()
        self.preview.setFixedSize(28,24)
        self.hex=QLineEdit()
        self.hex.setMaxLength(7)
        row.addWidget(self.preview)
        row.addWidget(self.hex)
        names='Белый Оранжевый Пурпурный Голубой Жёлтый Лаймовый Розовый Серый Светло-серый Бирюзовый Фиолетовый Синий Коричневый Зелёный Красный Чёрный'.split()
        for i,(name,code) in enumerate(zip(names,DYES.values())):
            if i%8==0:
                row=QHBoxLayout()
                row.setSpacing(4)
                stack.addLayout(row)
            b=QPushButton()
            b.setFixedSize(26,26)
            b.setStyleSheet(f'background:#{code};padding:0')
            b.setToolTip(name)
            b.setAccessibleName(name)
            b.clicked.connect(lambda _,v=code:self.set_color('#'+v))
            row.addWidget(b)
        row=QHBoxLayout()
        stack.addLayout(row)
        cancel=QPushButton('Отмена')
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        self.ok=QPushButton('Применить')
        self.ok.setObjectName('gold')
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        row.addWidget(self.ok)
        self.hex.textEdited.connect(self.set_color)
        self.pad.changed.connect(self.sync)
        self.set_color(value)

    def set_color(self,value):
        value='#'+value.lstrip('#')
        c=QColor(value)
        self.ok.setEnabled(len(value)==7 and c.isValid())
        if not self.ok.isEnabled():return
        h,s,v,_=c.getHsv()
        if h>=0:self.pad.h=h
        self.pad.s,self.pad.v=s,v
        self.pad.update()
        self.sync(c)

    def sync(self,c=None):
        c=c or QColor.fromHsv(self.pad.h,self.pad.s,self.pad.v)
        self.value=c.name()
        self.ok.setEnabled(True)
        self.preview.setStyleSheet('background:'+self.value)
        if self.sender()!=self.hex:self.hex.setText(self.value.upper())
