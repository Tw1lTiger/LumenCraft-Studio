"""Static resource-pack sprite editor. A stroke is one undo step."""
import io
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage,QPainter,QColor,QShortcut
from PySide6.QtWidgets import (QDialog,QWidget,QVBoxLayout,QHBoxLayout,QLabel,
    QComboBox,QPushButton,QInputDialog,QCheckBox)

from controls import Picker,swatch
from resources import Assets
import pixels


class Canvas(QWidget):
    def __init__(self,editor):
        super().__init__()
        self.editor=editor
        w,h=editor.image.size
        scale=max(1,480//max(w,h))
        self.setFixedSize(w*scale,h*scale)
        self.scale=scale
        self.last=None

    def paintEvent(self,event):
        e=self.editor
        q=QPainter(self)
        q.fillRect(self.rect(),QColor('#27292d'))
        image=e.image
        if e.overlay.isChecked():
            image=image.copy()
            for i,n in enumerate(e.mask.tobytes()):
                if n:
                    pos=(i%image.width,i//image.width)
                    r,g,b,a=image.getpixel(pos)
                    image.putpixel(pos,(r//3,150+n*25,255,255))
        data=image.tobytes()
        q.drawImage(self.rect(),QImage(data,*image.size,4*image.width,QImage.Format_RGBA8888))
        if self.scale>=10:
            q.setPen(QColor(0,0,0,85))
            for x in range(self.scale,self.width(),self.scale):q.drawLine(x,0,x,self.height())
            for y in range(self.scale,self.height(),self.scale):q.drawLine(0,y,self.width(),y)
        q.end()

    def mousePressEvent(self,event):
        e=self.editor
        e.history.append((e.image.copy(),e.mask.copy()))
        e.history=e.history[-64:]
        self.last=None
        self.mouseMoveEvent(event)

    def mouseMoveEvent(self,event):
        if not event.buttons():return
        e=self.editor
        x,y=int(event.position().x()//self.scale),int(event.position().y()//self.scale)
        if not (0<=x<e.image.width and 0<=y<e.image.height):return
        x0,y0=self.last or (x,y)
        count=max(1,abs(x-x0),abs(y-y0))
        for t in range(1,count+1):
            xy=round(x0+(x-x0)*t/count),round(y0+(y-y0)*t/count)
            mode=e.mode.currentIndex()
            if event.buttons() & Qt.RightButton or mode==3:
                if mode!=1:e.image.putpixel(xy,e.original.getpixel(xy))
                e.mask.putpixel(xy,0)
            elif mode==2:
                e.color=QColor(*e.image.getpixel(xy)).name()
                swatch(e.tint,e.color)
            elif mode==1:
                if e.image.getpixel(xy)[3]==255:e.mask.putpixel(xy,e.power.currentIndex()+1)
            else:e.image.putpixel(xy,QColor(e.color).getRgb())
        self.last=x,y
        self.update()


class PaintDialog(QDialog):
    def __init__(self,parent,path,original,tile):
        super().__init__(parent)
        self.setWindowTitle('Пиксели · '+path.split('/textures/')[-1])
        self.original=original
        self.image,self.mask=pixels.unpack(tile) if tile else (original.copy(),Image.new('L',original.size))
        if self.image.size!=original.size:raise ValueError('Изменился размер исходной текстуры. Сбросьте рисунок.')
        self.color='#ffd165'
        self.history=[]
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel('Рисунок заменит эту текстуру во всём ресурс-паке.'))
        line=QHBoxLayout()
        layout.addLayout(line)
        self.mode=QComboBox()
        self.mode.addItems(['Карандаш','Свечение','Пипетка','Восстановить'])
        line.addWidget(self.mode)
        self.tint=QPushButton()
        self.tint.clicked.connect(self.choose)
        swatch(self.tint,self.color)
        line.addWidget(self.tint)
        self.power=QComboBox()
        self.power.addItems(['Свет ×0,5','Свет ×1','Свет ×1,5','Свет ×2'])
        self.power.setCurrentIndex(2)
        line.addWidget(self.power)
        self.overlay=QCheckBox('Показать маску голубым')
        self.overlay.setChecked(True)
        self.canvas=Canvas(self)
        self.overlay.toggled.connect(self.canvas.update)
        layout.addWidget(self.canvas,0,Qt.AlignCenter)
        layout.addWidget(self.overlay)
        layout.addWidget(QLabel('ПКМ — стереть правку. Свет наносится на непрозрачные пиксели.'))
        line=QHBoxLayout()
        layout.addLayout(line)
        for text,fn in [('Назад',self.undo),('Сбросить',self.reset),('Отмена',self.reject),('Применить',self.accept)]:
            b=QPushButton(text)
            b.clicked.connect(fn)
            line.addWidget(b)
        QShortcut('Ctrl+Z',self,activated=self.undo)

    def choose(self):
        dialog=Picker(self.color,self)
        if dialog.exec():
            self.color=dialog.value
            swatch(self.tint,self.color)
            self.mode.setCurrentIndex(0)

    def undo(self):
        if self.history:
            self.image,self.mask=self.history.pop()
            self.canvas.update()

    def reset(self):
        self.history.append((self.image,self.mask))
        self.image=self.original.copy()
        self.mask=Image.new('L',self.image.size)
        self.canvas.update()


def edit(studio,all_textures=False):
    if not studio.ready():return
    p=studio.p
    mesh,_,objects=studio.view.data[:3]
    selected=studio.view.selected
    with Assets(studio.jar,p['packs']) as assets:
        if all_textures:
            paths=sorted(path for path in assets.NameToInfo if '/textures/' in path and path.endswith('.png')
                         and path.startswith('assets/') and path+'.mcmeta' not in assets.NameToInfo)
        else:
            ids=mesh[mesh[:,0,6]==selected,0,5] if selected>=0 else objects.sprites
            paths=sorted({objects.sprites[i][0] for i in ids if i in objects.sprites and i not in objects.animations
                          and objects.sprites[i][0]+'.mcmeta' not in assets.NameToInfo})
        if not paths:raise ValueError('Нет статичной текстуры. Выберите другой объект.')
        labels={path.replace('assets/minecraft/textures/',''):path for path in paths}
        name,ok=QInputDialog.getItem(studio,'Редактор пикселей','Текстура',list(labels),0,True)
        if not ok:return
        if name not in labels:raise ValueError('Выберите имя из списка.')
        path=labels[name]
        source=Image.open(io.BytesIO(assets.read(path)))
        if max(source.size)>256:raise ValueError('Редактор поддерживает текстуры до 256 × 256.')
        original=source.convert('RGBA')
    dialog=PaintDialog(studio,path,original,p['paint'].get(path))
    if not dialog.exec():return
    studio.record()
    if dialog.image.tobytes()==original.tobytes() and not dialog.mask.getbbox():p['paint'].pop(path,None)
    else:p['paint'][path]=pixels.pack(dialog.image,dialog.mask)
    studio.changed()
    studio.notify('Обновлена текстура: '+name)
