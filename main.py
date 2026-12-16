import json
import sys
from copy import deepcopy
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QThread, QSize, QTimer, QSettings
from PySide6.QtGui import QFontDatabase, QSurfaceFormat, QShortcut
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QLabel, QPushButton, QListWidget, QLineEdit,
    QDoubleSpinBox, QFileDialog, QCheckBox, QMessageBox,
    QScrollArea, QSplitter, QTabWidget, QSizePolicy)
from skin import STYLE, icon, AXES, KINDS, FIELD, PRIMARY, SILVER
from controls import Number, Track, Scrub, Group, LightRow, Picker, swatch
import lighting, scene, world
from mapview import Region
from viewport import View

ROOT = Path(sys.executable if getattr(sys,'frozen',False) else __file__).resolve().parent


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
    r.setSpacing(4)
    layout.addLayout(r)
    return r


def spin(start, end, step, callback):
    v = Number()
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
    b.setIconSize(QSize(32,32))
    b.setFixedHeight(40)
    b.setToolTip(title)
    b.setAccessibleName(title)
    b.setCheckable(toggle)
    return b


def divider(layout):
    label(layout,'','line').setFixedSize(2,28)


def compact(layout,key,title,callback,text='',toggle=False):
    b=tool(layout,key,title,callback,text,toggle)
    b.setIconSize(QSize(16,16))
    b.setFixedHeight(26)
    return b


class Studio(QMainWindow):
    def __init__(self,settings=None):
        super().__init__()
        self.settings=settings or QSettings('LumenCraft','Studio')
        self.scrubbing=False
        self.setWindowTitle('LumenCraft Studio   /   0.4 · Java 26.4')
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
        container.setObjectName('base')
        self.setCentralWidget(container)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(4,4,4,4)
        layout.setSpacing(4)
        bar = row(layout)
        label(bar,'').setPixmap(icon('lamp').pixmap(32,32))
        label(bar,'LumenCraft ', 'brand')
        divider(bar)
        tool(bar,'world','Выбрать область мира  ·  Ctrl+M',self.region,' Мир')
        tool(bar,'open','Открыть проект  ·  Ctrl+O',self.open)
        tool(bar,'save','Сохранить  ·  Ctrl+S',self.save)
        divider(bar)
        self.back=tool(bar,'undo','Отменить правку света  ·  Ctrl+Z',self.undo)
        self.forward=tool(bar,'redo','Повторить  ·  Ctrl+Y',self.redo)
        bar.addStretch()
        divider(bar)
        self.creators=[]
        for i,k in enumerate(KINDS):
            text=lighting.TYPES[i]
            fn=lambda checked=False,j=i:self.add(j)
            self.creators.append(tool(bar,k,f'Добавить: {text} · Alt+{i+1}',fn,' '+text))
            self.creators[-1].setMinimumWidth(44)
            QShortcut(f'Alt+{i+1}',self,activated=fn)
        divider(bar)
        bar.addStretch()
        export=button(bar, ' Собрать ZIP', self.export, 'gold')
        export.setIcon(icon('zip'))
        export.setFixedHeight(40)
        export.setToolTip('Собрать ресурс-пак  ·  Ctrl+E')
        body=self.body=QSplitter(Qt.Horizontal)
        layout.addWidget(body,1)
        body.setChildrenCollapsible(False)
        body.setHandleWidth(6)
        canvas=QWidget()
        canvas.setMinimumWidth(580)
        body.addWidget(canvas)
        center=QVBoxLayout(canvas)
        center.setContentsMargins(0,0,0,0)
        center.setSpacing(4)
        side=self.side=QSplitter(Qt.Vertical)
        side.setChildrenCollapsible(False)
        side.setHandleWidth(6)
        side.setMinimumWidth(320)
        body.addWidget(side)
        body.setStretchFactor(0,1)
        self.tabs=QTabWidget()
        self.tabs.setMinimumHeight(154)
        self.tabs.tabBar().setExpanding(True)
        side.addWidget(self.tabs)
        lights=QWidget()
        left=QVBoxLayout(lights)
        left.setContentsMargins(4,4,4,4)
        left.setSpacing(4)
        self.tabs.addTab(lights,'Источники')
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.select)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        left.addWidget(self.list, 1)
        self.empty=QWidget()
        empty=QVBoxLayout(self.empty)
        empty.setContentsMargins(0,0,0,0)
        label(empty,'Нет источников. Добавьте свет:','heading').setAlignment(Qt.AlignCenter)
        create=row(empty)
        create.addStretch()
        for i,k in enumerate(KINDS):
            tool(create,k,lighting.TYPES[i],lambda _,j=i:self.add(j))
        create.addStretch()
        left.addWidget(self.empty,1)
        r = row(left)
        self.count=label(r,'Свет')
        self.slots=[label(r,'') for _ in range(lighting.LIMIT)]
        for slot in self.slots:slot.setFixedSize(10,14)
        r.addStretch()
        self.copybtn=compact(r,'copy','Создать копию · Ctrl+D',self.duplicate,' Копия')
        self.deletebtn=compact(r,'delete','Удалить источник · Del',self.remove)
        self.deletebtn.setObjectName('delete')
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
        env=QWidget()
        self.tabs.addTab(env,'Окружение')
        environment=QVBoxLayout(env)
        environment.setContentsMargins(8,4,8,4)
        environment.setSpacing(4)
        self.view = View()
        self.view.picked.connect(self.pick)
        self.view.notice.connect(self.notify)
        self.view.moved.connect(self.changed)
        self.view.lightPicked.connect(self.pick_light)
        self.view.transformed.connect(self.sync_coords)
        self.view.committed.connect(self.commit_drag)
        overlay=QVBoxLayout(self.view)
        overlay.setContentsMargins(8,8,8,8)
        hud=QWidget()
        hud.setObjectName('hud')
        overlay.addWidget(hud)
        tools=QHBoxLayout(hud)
        tools.setContentsMargins(8,4,4,4)
        tools.setSpacing(8)
        label(tools,'Перспектива  /','heading')
        self.title=label(tools,'Сцена')
        self.title.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        tools.setStretch(1,1)
        lit = button(tools, 'Освещение', self.preview,'tool')
        lit.setToolTip('Переключить предпросмотр освещения · L')
        lit.setCheckable(True)
        lit.setChecked(True)
        button(tools, 'Сброс вида', self.reset,'tool').setToolTip('Вернуть камеру и срез · Home')
        label(tools, 'Срез Y')
        self.cut = Track()
        self.cut.setToolTip('Верхний видимый слой мира')
        self.cut.setFixedWidth(94)
        self.cut.valueChanged.connect(self.slice)
        tools.addWidget(self.cut)
        self.cutlabel=label(tools,'—','heading')
        self.cutlabel.setFixedWidth(32)
        overlay.addStretch()
        self.info=QLabel('Откройте область мира')
        self.info.setObjectName('stats')
        self.info.setAttribute(Qt.WA_TransparentForMouseEvents)
        overlay.addWidget(self.info,0,Qt.AlignRight)
        work=row(center)
        center.setStretch(0,1)
        rail=QVBoxLayout()
        work.addLayout(rail)
        self.movebtn=tool(rail,'move','Перемещение источника  ·  G',lambda:self.mode('pos'),toggle=True)
        self.rotatebtn=tool(rail,'rotate','Вращение света  ·  R',lambda:self.mode('rotate'),toggle=True)
        self.scalebtn=tool(rail,'scale','Размер площадного света  ·  B',lambda:self.mode('scale'),toggle=True)
        self.targetbtn=tool(rail,'target','Изменить направление  ·  T',lambda:self.mode('target'),toggle=True)
        rail.addSpacing(10)
        self.snapbtn=tool(rail,'snap','Привязка · M · временно Ctrl',self.snap,toggle=True)
        tool(rail,'focus','Направить камеру на источник  ·  F',self.aim)
        self.visibility=tool(rail,'eye','Показать манипуляторы  ·  H',self.show_handles,toggle=True)
        self.visibility.setChecked(True)
        self.movebtn.setChecked(True)
        for j in range(rail.count()):
            b=rail.itemAt(j).widget()
            if b:
                b.setObjectName('slot')
                b.setFixedSize(44,44)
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
        side.setSizes([192,510])
        body.setSizes([1030,372])
        for key,splitter in [('columns',body),('panels',side)]:
            if self.settings.contains(key):splitter.restoreState(self.settings.value(key))
        right = QVBoxLayout(panel)
        right.setContentsMargins(4,4,4,4)
        self.lightpanel = QWidget()
        right.addWidget(self.lightpanel)
        props = QVBoxLayout(self.lightpanel)
        props.setContentsMargins(0, 0, 0, 0)
        props.setSpacing(4)
        title=row(props)
        self.typeicon=label(title,'')
        self.heading=label(title,'Свет','heading')
        self.heading.setTextFormat(Qt.PlainText)
        self.heading.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        title.setStretch(1,1)
        self.typename=label(title,'')
        self.basic=Group(props,'Основное',self.settings)
        self.shape=Group(props,'Форма',self.settings)
        self.energy=Group(props,'Интенсивность',self.settings)
        basic=self.basic.rows
        self.name = QLineEdit()
        self.name.editingFinished.connect(self.rename)
        names=row(basic)
        label(names,'Имя','field').setFixedWidth(100)
        names.addWidget(self.name)
        r = row(basic)
        self.enabled = QCheckBox('Включён')
        self.enabled.toggled.connect(lambda v:self.edit('enabled', v))
        r.addWidget(self.enabled)
        r.addStretch()
        label(r,'Цвет')
        self.color = button(r, '', lambda:self.tint('color'),'hex')
        self.color.setToolTip('Цвет света')
        self.values = {}
        self.sliders={}
        self.rows={}
        self.captions={}
        form=row(self.shape.rows)
        dimensions=QVBoxLayout()
        dimensions.setSpacing(4)
        form.addLayout(dimensions,1)
        for k, text, lo, hi, step in [('power','Мощность',0,25,.1),('radius','Дальность',.01,128,.1),
                                      ('width','Ширина',.001,32,.025),('height','Высота',.0005,32,.025),
                                      ('volume','Яркость луча',0,5,.05)]:
            field = spin(lo, hi, step, lambda v,key=k:self.edit(key,v))
            if k in ('width','height'):
                field.setDecimals(4)
                field.setMinimum(lighting.MIN_SIZE)
            self.slider(dimensions if k in ('width','height') else self.energy.rows,text,k,field)
        self.link=compact(form,'chain','Связать пропорции',lambda on:self.edit('linked',on),toggle=True)
        self.link.setFixedWidth(26)
        self.transform=QWidget()
        self.transform.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        center.addWidget(self.transform)
        tr=self.tr=QHBoxLayout(self.transform)
        tr.setContentsMargins(8,4,8,4)
        tr.setSpacing(16)
        self.coords = {}
        for key, title in [('pos','Положение'), ('target','Цель')]:
            group=QWidget()
            tr.addWidget(group,0,Qt.AlignLeft)
            r=QHBoxLayout(group)
            r.setContentsMargins(0,0,0,0)
            r.setSpacing(4)
            caption=label(r,title,'heading')
            caption.setFixedWidth(82 if key=='pos' else 40)
            if key=='target':self.target_caption=caption
            for i in range(3):
                label(r,'XYZ'[i],'axis').setStyleSheet(f'color:{AXES[i]};font-weight:bold')
                box = spin(-30001000,30001000,.05,lambda v,k=key,j=i:self.coordinate(k,j,v))
                box.setFixedWidth(96)
                box.setAccessibleName(title+' '+'XYZ'[i])
                r.addWidget(box,1)
                self.coords[key,i] = box
            b=compact(r,'target','Указать точку кликом в мире',lambda _,k=key:self.arm(k))
            if key=='target':self.targetpick=b
        tr.addStretch()
        label(environment, 'Атмосфера', 'section')
        for k,text,step in [('ambient','Фоновый свет',.05),('haze','Дымка',.005)]:
            v = spin(0,3,step,lambda value,key=k:self.edit(key,value,True))
            self.slider(environment,text,k,v)
        colors=row(environment)
        for title,key in [('Дымка','fog'),('Небо','sky')]:
            col=QVBoxLayout()
            col.setSpacing(2)
            colors.addLayout(col)
            label(col,title)
            setattr(self,key,button(col,'',lambda _,k=key:self.tint(k),'hex'))
        self.fog.setToolTip('Цвет дымки')
        environment.addStretch()
        self.sky.setToolTip('Фон предпросмотра. В игре небо управляется Minecraft.')
        right.addStretch()
        footer=row(layout)
        self.status = label(footer, 'Готово')
        self.status.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        footer.setStretch(0,1)
        for key,word in [('Shift','точно'),('Ctrl','шаг'),('WASD','полёт'),('Q/E','высота'),('H','ручки')]:
            label(footer,key,'key')
            label(footer,word+'  ')
        label(footer,'GLSL · без запекания теней')
        QShortcut('Ctrl+M',self,activated=self.region)
        QShortcut('Ctrl+E',self,activated=self.export)
        QShortcut('Ctrl+D',self,activated=self.duplicate)
        QShortcut('Delete',self.list,activated=self.remove).setContext(Qt.WidgetShortcut)
        QShortcut('Ctrl+S', self, activated=self.save)
        QShortcut('Ctrl+O', self, activated=self.open)
        QShortcut('Escape', self, activated=self.cancel)
        QShortcut('Ctrl+Z', self, activated=self.undo)
        QShortcut('Ctrl+Y', self, activated=self.redo)
        for key,fn in [('G',lambda:self.mode('pos')),('T',lambda:self.mode('target')),('R',lambda:self.mode('rotate')),
                       ('F',self.aim),('H',self.visibility.click),('B',lambda:self.mode('scale')),
                       ('Home',self.reset),('M',self.snapbtn.click),('L',lit.click),('Delete',self.remove)]:
            shortcut=QShortcut(key,self.view,activated=fn)
            shortcut.setContext(Qt.WidgetShortcut)
        self.history_state()
        body.splitterMoved.connect(self.coordinate_layout)
        self.tabs.currentChanged.connect(self.tab_changed)
        self.empty.hide()
        self.env=env
        self.lightpanel.setEnabled(False)
        self.select(-1)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.coordinate_layout()
        for i,b in enumerate(self.creators):
            b.setText(' '+lighting.TYPES[i] if self.width()>=1120 else '')

    def coordinate_layout(self,*args):
        available=self.body.sizes()[0]
        wide=available>=880
        for field in self.coords.values():field.setFixedWidth(88 if wide and available<940 else 96)
        self.target_caption.setFixedWidth(40 if wide else 82)
        self.tr.setDirection(QHBoxLayout.LeftToRight if wide else QHBoxLayout.TopToBottom)
        self.tr.setSpacing(16 if wide else 4)

    def tab_changed(self,index):
        self.tabs.setMinimumHeight(184 if index==2 else 154)

    def default_value(self,key):
        if key=='ambient':return .65
        if key=='haze':return .028
        return lighting.light(self.current()['kind'],[],[])[key]

    def slider(self,layout,text,key,field):
        self.rows[key]=QWidget()
        layout.addWidget(self.rows[key])
        r=QHBoxLayout(self.rows[key])
        r.setContentsMargins(0,0,0,0)
        r.setSpacing(4)
        self.captions[key]=Scrub(text,field,lambda:self.default_value(key),self)
        r.addWidget(self.captions[key])
        self.captions[key].setFixedWidth(100)
        slide=Track()
        slide.setRange(0,10000)
        slide.setAccessibleName(text)
        field.setAccessibleName(text)
        field.setFixedWidth(82)
        field.setFixedHeight(26)
        r.addWidget(slide,1)
        r.addWidget(field)
        self.values[key]=field
        self.sliders[key]=slide
        # Quadratic travel leaves room for subtle haze and narrow beams.
        low=field.minimum()
        span=field.maximum()-low
        def sync(value):
            slide.blockSignals(True)
            slide.setValue(round(10000*((value-low)/span)**.5))
            slide.blockSignals(False)
        field.valueChanged.connect(sync)
        slide.valueChanged.connect(lambda t:field.setValue(low+span*(t/10000)**2))
        slide.sliderReleased.connect(self.end_scrub)

    def end_scrub(self):
        self.scrubbing=False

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
        else:
            self.settings.setValue('columns',self.body.saveState())
            self.settings.setValue('panels',self.side.saveState())
            e.accept()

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
        self.title.setText(Path(self.p['world']).name)
        self.title.setToolTip(self.title.text())
        _,_,objects,stats,issues = job.result
        self.info.setText(f"{stats['blocks']} блоков  ·  {stats['display']} Display")
        self.objects.clear()
        self.objects.addItems([('◇  ' if display else '▪  ')+name for name,_,display in objects])
        self.search.clear()
        self.detail.setText('Выберите объект в 3D')
        self.cut.setRange(1,self.p['bounds'][4]-self.p['bounds'][1]+1)
        self.cut.setValue(self.cut.maximum())
        self.slice(self.cut.value())
        self.refresh(0)
        self.dirty = False
        if self.view.error or issues:self.notify(self.view.error or '; '.join(issues))
        self.view.setFocus()

    def refresh(self, index):
        self.list.blockSignals(True)
        self.list.clear()
        self.list.addItems(['']*len(self.p['lights']))
        for i,l in enumerate(self.p['lights']):
            item=self.list.item(i)
            item.setSizeHint(QSize(0,28))
            widget=LightRow(self,i)
            self.list.setItemWidget(item,widget)
            widget.sync(l)
        count=self.list.count()
        self.list.setVisible(count>0)
        self.empty.setVisible(count==0)
        self.count.setText(f'Свет {count}/{lighting.LIMIT}')
        for i,slot in enumerate(self.slots):
            slot.setStyleSheet(f'background:{PRIMARY if i<count else FIELD};border:1px solid {SILVER}')
        for i,b in enumerate(self.creators):
            b.setEnabled(count<lighting.LIMIT)
            b.setToolTip(f'Добавить: {lighting.TYPES[i]} · Alt+{i+1}' if b.isEnabled() else 'Лимит: 8 источников')
        self.list.setCurrentRow(min(index,self.list.count()-1))
        self.list.blockSignals(False)
        self.select(self.list.currentRow())

    def toggle_light(self,index,key):
        self.list.setCurrentRow(index)
        self.edit(key,not self.current().get(key,True))
        self.select(index)

    def rename_row(self,index,name):
        self.list.setCurrentRow(index)
        self.name.setText(name)
        self.rename()

    def sync_row(self):
        l=self.current()
        self.list.itemWidget(self.list.currentItem()).sync(l)
        self.heading.setText(l['name'])
        self.heading.setToolTip(l['name'])
        self.typeicon.setPixmap(icon(KINDS[l['kind']],l['color']).pixmap(32,32))
        self.typename.setText(lighting.TYPES[l['kind']])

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
        self.lightpanel.setVisible(bool(l))
        self.deletebtn.setEnabled(bool(l))
        self.copybtn.setEnabled(bool(l) and self.list.count()<lighting.LIMIT)
        self.transform.setEnabled(bool(l))
        directed=bool(l and l['kind'])
        area=bool(l and l['kind'] in lighting.AREA)
        self.scalebtn.setEnabled(area)
        self.shape.setVisible(directed)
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
            self.sync_row()
            self.name.setText(l['name'])
            self.enabled.setChecked(l['enabled'])
            for (key,i),v in self.coords.items():v.setValue(l[key][i]+self.p['bounds'][i])
            for k in ('width','volume'):
                active=l['kind'] in ((1,2,3) if k=='width' else (1,2))
                self.values[k].setEnabled(active)
                self.sliders[k].setEnabled(active)
            swatch(self.color,l['color'])
        else:
            self.name.clear()
            self.heading.setText('Добавьте источник на верхней панели')
            for box in self.coords.values():box.setValue(0)
        for k,v in self.values.items():
            if k in self.p:v.setValue(self.p[k])
            elif l and k in l:v.setValue(l[k])
        swatch(self.fog,self.p['fog'])
        swatch(self.sky,self.p['sky'])
        self.syncing = False

    def changed(self):
        self.dirty = True
        self.view.update()

    def edit(self,k,v,env=False):
        target = self.p if env else self.current()
        if self.syncing or not target:return
        if not self.scrubbing:self.record()
        if k in self.sliders and (self.sliders[k].isSliderDown() or self.captions[k].start is not None):
            self.scrubbing=True
        if k=='pos':
            target['target']=(np.subtract(target['target'],target['pos'])+v).tolist()
        if k in ('width','height') and target['kind'] in lighting.AREA:
            target.update(lighting.dimensions(target,v if k=='width' else target['width'],
                                               v if k=='height' else target['height'],k))
            self.sync_coords()
        else:target[k] = v
        if k in ('name','color','enabled','visible'):self.sync_row()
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
        if self.current():self.name.setText(self.current()['name'])

    def tint(self,k):
        env=k in ('fog','sky')
        target = self.p if env else self.current()
        if not target:return
        picker=Picker(target[k],self)
        if picker.exec() and picker.value!=target[k]:
            self.edit(k,picker.value,env)
            self.select(self.list.currentRow())
        picker.deleteLater()

    def arm(self,key):
        self.place = key
        self.view.placing=bool(key)
        self.view.setCursor(Qt.CrossCursor if key else Qt.ArrowCursor)
        hints={'rotate':'R   Вращение   ·   Тяните кольцо X, Y или Z   ·   Шаг 15°',
               'scale':'B   Размер   ·   Сторона — одна ось, угол — обе   ·   Шаг ¼',
               'target':'T   Направление   ·   Переместите цель луча',
               'pos':'G   Перемещение   ·   Тяните стрелку, плоскость или центр   ·   Шаг ¼'}
        self.notify('Укажите точку в 3D   ·   Esc — отмена' if key else hints[self.view.handles.mode])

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
        if self.p:self.cutlabel.setText(str(self.p['bounds'][1]+v-1))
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
    for font in (Path(__file__).resolve().parent/'fonts').glob('*.ttf'):
        QFontDatabase.addApplicationFont(str(font))
    a.setStyle('Fusion')
    a.setStyleSheet(STYLE)
    return a


if __name__=='__main__':
    application = app()
    studio = Studio()
    studio.showMaximized()
    QTimer.singleShot(0,studio.start)
    sys.exit(application.exec())
