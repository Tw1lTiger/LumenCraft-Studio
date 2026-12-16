import json
import sys
from copy import deepcopy
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QThread, QSize, QTimer
from PySide6.QtGui import QColor, QSurfaceFormat, QShortcut
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QLabel, QPushButton, QListWidget, QLineEdit,
    QDoubleSpinBox, QColorDialog, QFileDialog, QCheckBox, QMessageBox,
    QScrollArea, QSlider, QSplitter, QTabWidget, QSizePolicy)
from skin import STYLE, icon, AXES, KINDS
import lighting, scene, world
from mapview import Region
from viewport import View

ROOT = Path(__file__).resolve().parent


class Loader(QThread):
    def run(self):
        try:
            self.result = scene.load(Path(self.p['world']), self.p['bounds'], self.jar)
        except Exception as exc:
            self.result = exc


def button(layout, text, callback, style=''):
    b = QPushButton(text)
    b.setObjectName(style)
    b.clicked.connect(callback)
    layout.addWidget(b)
    return b


def label(layout, text, style='minor'):
    l = QLabel(text)
    l.setObjectName(style)
    layout.addWidget(l)
    return l


def row(layout):
    r = QHBoxLayout()
    layout.addLayout(r)
    return r


def spin(start, end, step, callback):
    v = QDoubleSpinBox()
    v.setButtonSymbols(QDoubleSpinBox.NoButtons)
    v.setAlignment(Qt.AlignRight)
    v.setDecimals(3)
    v.setRange(start, end)
    v.setSingleStep(step)
    v.setKeyboardTracking(False)
    v.valueChanged.connect(callback)
    return v


def tool(layout,key,title,callback,text='',toggle=False):
    b=button(layout,text,callback,'tool')
    b.setIcon(icon(key))
    b.setIconSize(QSize(24,24))
    b.setToolTip(title)
    b.setAccessibleName(title)
    b.setCheckable(toggle)
    return b


class Studio(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('LumenCraft Studio   /   0.3 · Java 26.4')
        self.setWindowIcon(icon('lamp'))
        self.resize(1390, 820)
        self.p = self.path = self.job = None
        self.jar = world.JARS[0] if world.JARS else None
        self.syncing = self.dirty = False
        self.place = None
        self.history,self.future=[],[]
        for title,actions in [
            ('Файл',[('Область мира…',self.region),('Открыть проект…',self.open),
                     ('Сохранить',self.save),('Сохранить как…',lambda:self.save(True)),('Собрать ZIP…',self.export)]),
            ('Правка',[('Отменить изменение света',self.undo),('Повторить',self.redo),
                       ('Создать копию',self.duplicate),('Удалить источник',self.remove)]),
            ('Вид',[('Исходный вид',self.reset),('К источнику',self.aim),
                    ('Показать / скрыть ручки',lambda:self.visibility.click())])]:
            menu=self.menuBar().addMenu(title)
            for text,cb in actions:menu.addAction(text).triggered.connect(cb)
        container = QWidget()
        self.setCentralWidget(container)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(6,3,6,4)
        layout.setSpacing(4)
        bar = row(layout)
        bar.setSpacing(3)
        label(bar,'').setPixmap(icon('lamp').pixmap(24,24))
        label(bar,'LumenCraft  ', 'brand')
        tool(bar,'world','Выбрать область мира',self.region,' Мир')
        tool(bar,'open','Открыть проект  ·  Ctrl+O',self.open)
        tool(bar,'save','Сохранить  ·  Ctrl+S',self.save)
        bar.addSpacing(10)
        self.back=tool(bar,'undo','Отменить правку света  ·  Ctrl+Z',self.undo)
        self.forward=tool(bar,'redo','Повторить  ·  Ctrl+Y',self.redo)
        bar.addStretch()
        self.creators=[]
        for i,k in enumerate(KINDS):
            text=lighting.TYPES[i]
            self.creators.append(tool(bar,k,'Добавить: '+text,lambda _,j=i:self.add(j),' '+text))
        bar.addStretch()
        button(bar, 'Собрать ZIP', self.export, 'gold')
        body=QSplitter(Qt.Horizontal)
        layout.addWidget(body,1)
        body.setChildrenCollapsible(False)
        body.setHandleWidth(5)
        canvas=QWidget()
        body.addWidget(canvas)
        center=QVBoxLayout(canvas)
        center.setContentsMargins(0,0,0,0)
        center.setSpacing(4)
        side=QSplitter(Qt.Vertical)
        side.setChildrenCollapsible(False)
        side.setHandleWidth(5)
        side.setMinimumWidth(302)
        body.addWidget(side)
        body.setStretchFactor(0,1)
        self.tabs=QTabWidget()
        self.tabs.setMinimumHeight(126)
        side.addWidget(self.tabs)
        lights=QWidget()
        left=QVBoxLayout(lights)
        left.setContentsMargins(3,3,3,3)
        self.tabs.addTab(lights,'Источники')
        self.list = QListWidget()
        self.list.setIconSize(QSize(20,20))
        self.list.currentRowChanged.connect(self.select)
        self.list.itemDoubleClicked.connect(lambda _:self.aim())
        left.addWidget(self.list, 1)
        r = row(left)
        self.count=label(r,'Нет источников')
        r.addStretch()
        tool(r,'copy','Создать копию',self.duplicate,' Копия')
        tool(r,'delete','Удалить источник',self.remove)
        geo=QWidget()
        self.tabs.addTab(geo,'Геометрия')
        left=QVBoxLayout(geo)
        left.setContentsMargins(4,4,4,4)
        self.search = QLineEdit()
        self.search.setPlaceholderText('Поиск по модели…')
        self.search.textChanged.connect(self.filter)
        left.addWidget(self.search)
        self.objects = QListWidget()
        left.addWidget(self.objects, 2)
        self.objects.itemClicked.connect(self.focus_object)
        self.detail = label(left, 'Выберите объект в 3D')
        self.detail.setWordWrap(True)
        tools = row(center)
        self.view = View()
        self.view.picked.connect(self.pick)
        self.view.notice.connect(self.notify)
        self.view.moved.connect(self.changed)
        self.view.lightPicked.connect(self.pick_light)
        self.view.transformed.connect(self.sync_coords)
        self.view.committed.connect(self.commit_drag)
        label(tools,'  Перспектива    /  ','heading')
        self.title=label(tools,'Сцена')
        tools.addStretch()
        lit = button(tools, 'Освещение', self.preview,'tool')
        lit.setCheckable(True)
        lit.setChecked(True)
        button(tools, 'Сброс вида', self.reset,'tool')
        label(tools, 'Срез Y')
        self.cut = QSlider(Qt.Horizontal)
        self.cut.setFixedWidth(94)
        self.cut.valueChanged.connect(self.slice)
        tools.addWidget(self.cut)
        work=row(center)
        center.setStretch(1,1)
        rail=QVBoxLayout()
        work.addLayout(rail)
        self.movebtn=tool(rail,'move','Перемещение источника  ·  G',lambda:self.mode('pos'),toggle=True)
        self.rotatebtn=tool(rail,'rotate','Вращение света  ·  R',lambda:self.mode('rotate'),toggle=True)
        self.scalebtn=tool(rail,'scale','Размер площадного света  ·  B',lambda:self.mode('scale'),toggle=True)
        self.targetbtn=tool(rail,'target','Изменить направление  ·  T',lambda:self.mode('target'),toggle=True)
        rail.addSpacing(10)
        self.snapbtn=tool(rail,'snap','Шаг ¼ блока или 15°  ·  Ctrl',self.snap,toggle=True)
        tool(rail,'focus','Направить камеру на источник  ·  F',self.aim)
        self.visibility=tool(rail,'eye','Показать манипуляторы  ·  H',self.show_handles,toggle=True)
        self.visibility.setChecked(True)
        self.movebtn.setChecked(True)
        rail.addStretch()
        work.addWidget(self.view,1)
        scroll = QScrollArea()
        scroll.setMinimumHeight(200)
        scroll.setWidgetResizable(True)
        panel = QWidget()
        scroll.setWidget(panel)
        side.addWidget(scroll)
        side.setStretchFactor(0,0)
        side.setStretchFactor(1,1)
        side.setSizes([220,510])
        body.setSizes([1030,340])
        right = QVBoxLayout(panel)
        self.lightpanel = QWidget()
        right.addWidget(self.lightpanel)
        props = QVBoxLayout(self.lightpanel)
        props.setContentsMargins(0, 0, 0, 0)
        self.heading = label(props, 'Свет', 'section')
        self.name = QLineEdit()
        self.name.editingFinished.connect(self.rename)
        props.addWidget(self.name)
        r = row(props)
        self.enabled = QCheckBox('Включён')
        self.enabled.toggled.connect(lambda v:self.edit('enabled', v))
        r.addWidget(self.enabled)
        self.color = button(r, 'Цвет света', lambda:self.tint('color'))
        self.values = {}
        self.sliders={}
        self.rows={}
        self.captions={}
        for k, text, lo, hi, step in [('power','Мощность',0,25,.1),('radius','Дальность',.01,128,.1),
                                      ('width','Ширина',.001,32,.025),('height','Высота',.0005,32,.025),
                                      ('volume','Яркость луча',0,5,.05)]:
            field = spin(lo, hi, step, lambda v,key=k:self.edit(key,v))
            if k in ('width','height'):
                field.setDecimals(4)
                field.setMinimum(lighting.MIN_SIZE)
            self.slider(props,text,k,field)
            if k=='width':
                self.link=tool(props,'chain','Связать пропорции',lambda on:self.edit('linked',on),toggle=True)
        self.transform=QWidget()
        center.addWidget(self.transform)
        tr=QVBoxLayout(self.transform)
        tr.setContentsMargins(6,3,6,3)
        self.coords = {}
        for key, title in [('pos','Положение'), ('target','Цель')]:
            r = row(tr)
            label(r,title,'heading').setFixedWidth(94)
            for i in range(3):
                label(r,'XYZ'[i],'axis').setStyleSheet(f'color:{AXES[i]};font-weight:bold')
                box = spin(-30001000,30001000,.05,lambda v,k=key,j=i:self.coordinate(k,j,v))
                box.setMinimumWidth(60)
                box.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
                box.setAccessibleName(title+' '+'XYZ'[i])
                r.addWidget(box,1)
                self.coords[key,i] = box
            b=button(r,'По клику',lambda _,k=key:self.arm(k))
            if key=='target':self.targetpick=b
        label(right, 'Атмосфера', 'section')
        for k,text,step in [('ambient','Фоновый свет',.05),('haze','Дымка',.005)]:
            v = spin(0,3,step,lambda value,key=k:self.edit(key,value,True))
            self.slider(right,text,k,v)
        colors=row(right)
        self.fog = button(colors, 'Цвет дымки', lambda:self.tint('fog'))
        self.sky = button(colors, 'Цвет неба', lambda:self.tint('sky'))
        self.sky.setToolTip('Фон предпросмотра. В игре небо управляется Minecraft.')
        label(right, 'Java 26.4   /   GLSL без запекания теней', 'minor')
        right.addStretch()
        footer=row(layout)
        self.status = label(footer, 'Готово')
        self.status.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        footer.setStretch(0,1)
        self.info=label(footer,'Откройте область мира')
        QShortcut('Ctrl+S', self, activated=self.save)
        QShortcut('Ctrl+O', self, activated=self.open)
        QShortcut('Escape', self, activated=self.cancel)
        QShortcut('Ctrl+Z', self, activated=self.undo)
        QShortcut('Ctrl+Y', self, activated=self.redo)
        for key,fn in [('G',lambda:self.mode('pos')),('T',lambda:self.mode('target')),('R',lambda:self.mode('rotate')),
                       ('F',self.aim),('H',self.visibility.click),('B',lambda:self.mode('scale'))]:
            shortcut=QShortcut(key,self.view,activated=fn)
            shortcut.setContext(Qt.WidgetShortcut)
        self.history_state()
        self.lightpanel.setEnabled(False)
        self.select(-1)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        for i,b in enumerate(self.creators):
            b.setText(' '+lighting.TYPES[i] if self.width()>=980 else '')

    def slider(self,layout,text,key,field):
        self.rows[key]=QWidget()
        layout.addWidget(self.rows[key])
        r=QHBoxLayout(self.rows[key])
        r.setContentsMargins(0,0,0,0)
        self.captions[key]=label(r,text,'field')
        self.captions[key].setFixedWidth(100)
        slide=QSlider(Qt.Horizontal)
        slide.setRange(0,1000)
        slide.setAccessibleName(text)
        field.setAccessibleName(text)
        field.setFixedWidth(76)
        r.addWidget(slide,1)
        r.addWidget(field)
        self.values[key]=field
        self.sliders[key]=slide
        # Quadratic travel leaves room for subtle haze and narrow beams.
        low=field.minimum()
        span=field.maximum()-low
        def sync(value):
            slide.blockSignals(True)
            slide.setValue(round(1000*((value-low)/span)**.5))
            slide.blockSignals(False)
        field.valueChanged.connect(sync)
        slide.valueChanged.connect(lambda t:field.setValue(low+span*(t/1000)**2))
        slide.sliderPressed.connect(lambda:self.record())

    def snapshot(self):
        return ({k:deepcopy(self.p[k]) for k in ('lights','ambient','haze','fog','sky')},self.list.currentRow())

    def history_state(self):
        self.back.setEnabled(bool(self.history))
        self.forward.setEnabled(bool(self.future))

    def record(self,before=None):
        if not self.p or self.syncing:return
        state,index=self.snapshot()
        if before is not None:state['lights'][index].update(before)
        self.history.append((state,index))
        self.history=self.history[-100:]
        self.future.clear()
        self.history_state()

    def replay(self,source,dest):
        if not source or self.job or self.view.handles.drag:return
        dest.append(self.snapshot())
        state,index=source.pop()
        self.p.update(state)
        self.refresh(index)
        self.history_state()
        self.changed()

    def undo(self):self.replay(self.history,self.future)
    def redo(self):self.replay(self.future,self.history)

    def commit_drag(self,before):
        self.record(before)
        self.changed()

    def sync_coords(self):
        l=self.current()
        if not l:return
        self.syncing=True
        if l['kind'] in lighting.AREA:
            for k in ('width','height'):self.values[k].setValue(l[k])
        for (k,i),box in self.coords.items():box.setValue(l[k][i]+self.p['bounds'][i])
        self.syncing=False

    def pick_light(self,index):
        self.tabs.setCurrentIndex(0)
        self.list.setCurrentRow(index)
        self.view.selected=-1
        self.view.update()

    def mode(self,key):
        if key=='scale' and not self.scalebtn.isEnabled():key='pos'
        self.scalebtn.setChecked(key=='scale')
        if key!='pos' and not self.targetbtn.isEnabled():key='pos'
        self.view.handles.mode=key
        self.movebtn.setChecked(key=='pos')
        self.targetbtn.setChecked(key=='target')
        self.rotatebtn.setChecked(key=='rotate')
        self.visibility.setChecked(True)
        self.show_handles(True)
        self.view.setFocus()
        self.arm(None)

    def show_handles(self,visible):
        self.view.handles.setVisible(visible)
        self.view.handles.update()

    def snap(self,on):
        self.view.handles.snap=on

    def cancel(self):
        self.view.handles.finish(True)
        self.arm(None)

    def notify(self, text):
        self.status.setText(text.splitlines()[0][:120])
        self.status.setToolTip(text)

    def start(self):
        if not self.jar:
            name = QFileDialog.getOpenFileName(self,'Клиент Java 26.4','','JAR (*.jar)')[0]
            if not name:return
            self.jar = Path(name)
        if world.SAMPLE.is_dir():
            self.load(lighting.project(world.SAMPLE,world.BOUNDS,True))
        else:self.region()

    def confirm(self):
        return not self.dirty or QMessageBox.question(self,'Проект','Отбросить несохранённые изменения?')==QMessageBox.Yes

    def closeEvent(self,e):
        if self.job or not self.confirm():e.ignore()
        else:e.accept()

    def region(self):
        if self.job:return
        if self.p:
            folder,bounds = Path(self.p['world']),self.p['bounds']
        else:
            name = QFileDialog.getExistingDirectory(self,'Папка мира')
            if not name:return
            folder = Path(name)
            try:pt = world.player(folder)
            except Exception as exc:return self.error(exc)
            bounds = [*(pt-[8,4,8]),*(pt+[8,10,8])]
        dialog = Region(folder,bounds,self)
        if dialog.exec() and self.confirm():
            b = dialog.bounds()
            self.load(lighting.project(dialog.folder,b,dialog.folder==world.SAMPLE and b==world.BOUNDS))

    def load(self,p,path=None):
        if self.job:return
        lighting.migrate(p)
        self.job = Loader(self)
        self.job.p,self.job.path,self.job.jar = p,path,self.jar
        self.centralWidget().setEnabled(False)
        self.notify('Чтение мира и подготовка моделей…')
        self.job.finished.connect(self.loaded)
        self.job.start()

    def loaded(self):
        job,self.job = self.job,None
        self.centralWidget().setEnabled(True)
        job.deleteLater()
        if isinstance(job.result,Exception):return self.error(job.result)
        self.p,self.path = job.p,job.path
        self.history.clear()
        self.future.clear()
        self.history_state()
        self.initial = self.p['camera'].copy()
        self.view.install(job.result,self.p)
        self.place = None
        self.title.setText(Path(self.p['world']).name[:19])
        _,_,objects,stats,issues = job.result
        self.info.setText(f"{stats['blocks']} блоков  ·  {stats['display']} Display")
        self.objects.clear()
        self.objects.addItems([('◇  ' if display else '▪  ')+name for name,_,display in objects])
        self.search.clear()
        self.detail.setText('Выберите объект в 3D')
        self.cut.setRange(1,self.p['bounds'][4]-self.p['bounds'][1]+1)
        self.cut.setValue(self.cut.maximum())
        self.refresh(0)
        self.dirty = False
        if self.view.error or issues:self.notify(self.view.error or '; '.join(issues))
        self.view.setFocus()

    def refresh(self, index):
        self.list.blockSignals(True)
        self.list.clear()
        self.list.addItems([l['name'] for l in self.p['lights']])
        for i,l in enumerate(self.p['lights']):
            self.list.item(i).setIcon(icon(KINDS[l['kind']],l['color']))
        self.count.setText(f'Свет: {self.list.count()} из {lighting.LIMIT}')
        self.list.setCurrentRow(min(index,self.list.count()-1))
        self.list.blockSignals(False)
        self.select(self.list.currentRow())

    def current(self):
        i = self.list.currentRow()
        if self.p and i>=0:return self.p['lights'][i]

    def select(self, index):
        self.arm(None)
        self.view.handles.index=index
        self.view.selected=-1
        self.view.update()
        l = self.current()
        self.lightpanel.setEnabled(bool(l))
        self.transform.setEnabled(bool(l))
        directed=bool(l and l['kind'])
        area=bool(l and l['kind'] in lighting.AREA)
        self.scalebtn.setEnabled(area)
        self.link.setVisible(area)
        self.link.setChecked(area and l['linked'])
        self.rows['height'].setVisible(area)
        self.rows['width'].setVisible(directed)
        self.rows['volume'].setVisible(bool(l and l['kind'] in (1,2)))
        self.captions['width'].setText('Ширина' if area else 'Раскрытие')
        self.rows['width'].setToolTip('От центра до края в блоках' if area else 'Прирост радиуса конуса на блок пути (тангенс полуугла)')
        self.rows['height'].setToolTip('От центра до края в блоках')
        self.targetbtn.setEnabled(directed)
        self.rotatebtn.setEnabled(directed)
        self.rotatebtn.setToolTip('Вращение света  ·  R' if directed else 'Точечный источник светит во все стороны')
        self.targetpick.setEnabled(directed)
        for j in range(3):self.coords['target',j].setEnabled(directed)
        if not directed or (not area and self.view.handles.mode=='scale'):
            self.scalebtn.setChecked(False)
            self.view.handles.mode='pos'
            self.movebtn.setChecked(True)
            self.targetbtn.setChecked(False)
            self.rotatebtn.setChecked(False)
        if not self.p:return
        self.syncing = True
        if l:
            self.heading.setText('Свойства   /   '+lighting.TYPES[l['kind']])
            self.name.setText(l['name'])
            self.enabled.setChecked(l['enabled'])
            for (key,i),v in self.coords.items():v.setValue(l[key][i]+self.p['bounds'][i])
            for k in ('width','volume'):
                active=l['kind'] in ((1,2,3) if k=='width' else (1,2))
                self.values[k].setEnabled(active)
                self.sliders[k].setEnabled(active)
            self.swatch(self.color,l['color'])
        else:
            self.name.clear()
            self.heading.setText('Добавьте источник на верхней панели')
            for box in self.coords.values():box.setValue(0)
        for k,v in self.values.items():
            if k in self.p:v.setValue(self.p[k])
            elif l and k in l:v.setValue(l[k])
        self.swatch(self.fog,self.p['fog'])
        self.swatch(self.sky,self.p['sky'])
        self.syncing = False

    def swatch(self,b,c):
        text = '#15181d' if QColor(c).lightness()>128 else 'white'
        b.setStyleSheet(f'background:{c};color:{text}')

    def changed(self):
        self.dirty = True
        self.view.update()

    def edit(self,k,v,env=False):
        target = self.p if env else self.current()
        if self.syncing or not target:return
        if k not in self.sliders or not self.sliders[k].isSliderDown():self.record()
        if k=='pos':
            target['target']=(np.subtract(target['target'],target['pos'])+v).tolist()
        if k in ('width','height') and target['kind'] in lighting.AREA:
            target.update(lighting.dimensions(target,v if k=='width' else target['width'],
                                               v if k=='height' else target['height'],k))
            self.sync_coords()
        else:target[k] = v
        if k=='color':self.list.currentItem().setIcon(icon(KINDS[target['kind']],v))
        self.changed()

    def coordinate(self,k,i,v):
        if not self.syncing and self.current():
            self.record()
            l=self.current()
            value=v-self.p['bounds'][i]
            if k=='pos':l['target'][i]+=value-l['pos'][i]
            l[k][i]=value
            self.sync_coords()
            self.changed()

    def rename(self):
        if self.current() and self.name.text().strip() and self.name.text()!=self.current()['name']:
            self.edit('name',self.name.text())
            self.list.currentItem().setText(self.name.text())

    def tint(self,k):
        env=k in ('fog','sky')
        target = self.p if env else self.current()
        if not target:return
        c = QColorDialog.getColor(QColor(target[k]), self)
        if c.isValid():
            self.edit(k,c.name(),env)
            self.select(self.list.currentRow())

    def arm(self,key):
        self.place = key
        self.view.placing=bool(key)
        self.view.setCursor(Qt.CrossCursor if key else Qt.ArrowCursor)
        if not key and self.view.handles.mode=='rotate':
            self.notify('Тяните кольцо X, Y или Z   ·   Ctrl — шаг 15°   ·   Shift — точно   ·   Esc — отмена   ·   G — перенос')
            return
        self.notify('Укажите точку в 3D   ·   Esc — отмена' if key else
                    'Тяните стрелку или центр   ·   Shift — точно   ·   Ctrl — шаг ¼   ·   WASD + Q/E — полёт   ·   H — ручки')

    def pick(self,index,pos):
        if self.place and self.current():
            self.edit(self.place,pos)
            self.select(self.list.currentRow())
            self.view.selected = -1
            self.notify('Точка установлена')
        else:
            self.tabs.setCurrentIndex(1)
            self.view.selected = index
            self.objects.setCurrentRow(index)
            self.detail.setText(self.view.data[2][index][0]+'\n'+ '   '.join(f'{v:.2f}' for v in np.add(pos,self.p['bounds'][:3])))
        self.view.update()

    def focus_object(self,item):
        i = self.objects.row(item)
        pos = self.view.data[2][i][1]
        self.place = None
        self.pick(i,pos)
        self.view.aim(pos)

    def filter(self,text):
        for i in range(self.objects.count()):
            self.objects.setRowHidden(i,text.lower() not in self.objects.item(i).text().lower())

    def add(self,kind,copy=None):
        if not self.p:return
        lights = self.p['lights']
        if len(lights)>=lighting.LIMIT:return self.notify('В этом профиле доступно 8 источников')
        eye,f,*_ = self.view.basis()
        self.record()
        lights.append(copy or lighting.light(kind,eye+f,eye+f*3))
        self.refresh(len(lights)-1)
        self.pick_light(len(lights)-1)
        self.mode('pos')
        self.changed()

    def duplicate(self):
        if self.current():
            new=deepcopy(self.current())
            new['name']+=' · копия'
            for key in ('pos','target'):new[key][0]+=.25
            self.add(new['kind'],new)

    def remove(self):
        if self.current():
            self.record()
            i = self.list.currentRow()
            self.p['lights'].pop(i)
            self.refresh(i)
            self.changed()

    def aim(self):
        if self.current():
            self.view.aim(self.current()['pos'])
            self.view.setFocus()

    def reset(self):
        if self.p:
            self.p['camera'] = self.initial.copy()
            self.cut.setValue(self.cut.maximum())
            self.view.selected = -1
            self.view.update()

    def slice(self,v):
        self.view.cut = v+.001
        self.view.update()

    def preview(self,enabled):
        self.view.lit = enabled
        self.view.update()

    def error(self,exc):
        QMessageBox.warning(self,'LumenCraft Studio',str(exc))

    def open(self):
        if self.job:return
        name = QFileDialog.getOpenFileName(self,'Проект',str(ROOT),'LumenCraft (*.lumen)')[0]
        if not name or not self.confirm():return
        try:
            p = json.loads(Path(name).read_text('utf8'))
            if (p['version'] not in (1,2) or len(p['bounds'])!=6 or not all(type(i)==int and abs(i)<=30000000 for i in p['bounds'])
                    or len(p['camera'])!=5 or not np.isfinite(p['camera']).all()
                    or any(not isinstance(l['name'],str) or type(l['kind'])!=int or
                           len(l['pos'])!=3 or len(l['target'])!=3 for l in p['lights'])):
                raise ValueError('Неверный формат проекта')
            lighting.params(lighting.migrate(p))
            self.load(p,Path(name))
        except Exception as exc:self.error(exc)

    def save(self,as_new=False):
        if not self.p or self.job:return
        dest = self.path
        if not dest or as_new:
            name = QFileDialog.getSaveFileName(self,'Сохранить проект',str(ROOT/'Сцена.lumen'),'LumenCraft (*.lumen)')[0]
            if not name:return
            dest = Path(name)
        try:
            tmp = dest.with_suffix('.lumen.tmp')
            tmp.write_text(json.dumps(self.p,ensure_ascii=False,indent=2,allow_nan=False),'utf8')
            tmp.replace(dest)
            self.path,self.dirty = dest,False
            self.notify('Сохранено: '+str(dest))
        except Exception as exc:self.error(exc)

    def export(self):
        if not self.p:return
        name = QFileDialog.getSaveFileName(self,'Собрать ресурс-пак',str(ROOT/'LumenCraft.zip'),'ZIP (*.zip)')[0]
        if name:
            try:
                lighting.export(self.p,self.jar,Path(name))
                self.notify('Собран ресурс-пак: '+name)
            except Exception as exc:self.error(exc)


def app():
    fmt = QSurfaceFormat()
    fmt.setVersion(3,3)
    fmt.setProfile(QSurfaceFormat.CoreProfile)
    fmt.setDepthBufferSize(24)
    QSurfaceFormat.setDefaultFormat(fmt)
    a = QApplication(sys.argv)
    a.setStyle('Fusion')
    a.setStyleSheet(STYLE)
    return a


if __name__=='__main__':
    application = app()
    studio = Studio()
    studio.showMaximized()
    QTimer.singleShot(0,studio.start)
    sys.exit(application.exec())
