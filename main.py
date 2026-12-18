import json
import os
import shutil
from datetime import datetime
import sys
from copy import deepcopy
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QThread, QSize, QTimer, QSettings,Signal
from PySide6.QtGui import QFontDatabase, QSurfaceFormat, QShortcut
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QLabel, QPushButton, QListWidget, QLineEdit,QTreeWidget,QTreeWidgetItem,
    QDoubleSpinBox, QFileDialog, QCheckBox, QMessageBox,
    QScrollArea, QSplitter, QTabWidget, QSizePolicy,QDialog,QInputDialog,QComboBox,QProgressDialog)
from skin import STYLE, icon, AXES, KINDS
from controls import Number, Track, Scrub, Group, LightRow, Picker, swatch
import lighting, scene, world, locations,bake
from mapview import Region
from viewport import View
from director import Director
import sequence
import playtest
import painter
from tempfile import TemporaryDirectory

ROOT = Path(sys.executable if getattr(sys,'frozen',False) else __file__).resolve().parent
STORAGE=Path(os.getenv('LOCALAPPDATA',Path.home()))/'LumenCraft'
LOOKS={
    'Воспоминание':(.72,.036,'#ffd6aa',.24,.92,.84,.32,.06,.18),
    'Летнее утро':(.96,.012,'#fff5dd',.32,1.03,1.12,.1,0.,0.),
    'Закат':(.56,.042,'#ffac66',.12,1.09,1.16,.54,0.,.16),
    'Уютная ночь':(.28,.014,'#725d83',-.18,1.04,.9,.37,.02,.32),
    'Дождливый вечер':(.48,.055,'#879ebd',-.16,.94,.68,-.32,.05,.24),
    'Лунный свет':(.32,.033,'#97afff',-.2,1.08,.58,-.6,.01,.28),
    'Заброшенный дом':(.34,.073,'#928a72',-.26,1.14,.47,.05,.09,.52),
    'Киноплёнка':(.65,.02,'#e9cab8',.08,1.13,.84,.12,.14,.37)}
LOOK_KEYS=('ambient','haze','fog','exposure','contrast','saturation','warmth','grain','vignette')


def store(path,p):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(p,ensure_ascii=False,indent=2,allow_nan=False),'utf8')
    tmp.replace(path)


class Loader(QThread):
    def run(self):
        try:
            self.result = scene.load(Path(self.p['world']), self.p['bounds'], self.jar,self.p['packs'],self.p['dimension'])
        except Exception as exc:
            self.result = exc


class ExportJob(QThread):
    progress=Signal(int)
    def report(self,value):
        if self.isInterruptionRequested():raise InterruptedError()
        if value!=self.last:self.progress.emit(value)
        self.last=value

    def run(self):
        self.result=None
        self.last=-1
        try:
            if hasattr(self,'sandbox'):playtest.prepare(self.sandbox,self.project,self.report)
            if self.path.exists():
                backup=self.path.with_suffix('.zip.bak')
                if backup.is_symlink():raise ValueError('Резервная копия — символическая ссылка')
                shutil.copy2(self.path,backup)
            lighting.export(self.project,self.jar,self.path,self.report,fast=self.fast)
        except Exception as exc:self.result=exc


class RenderJob(QThread):
    stage=Signal(str)
    def run(self):
        try:
            self.result=bake.run(self.row,self.data,self.exe,self.quality,self.gpu,self.stage.emit,self.isInterruptionRequested)
        except Exception as exc:self.result=exc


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


class Assembly(QDialog):
    def __init__(self,studio,project):
        super().__init__(studio)
        self.setWindowTitle('Локации и ресурс-паки')
        self.resize(640,540)
        self.p=deepcopy(project)
        self.rows=lighting.locations(self.p)
        self.packs=self.p['packs']
        layout=QVBoxLayout(self)
        label(layout,'Локации мира','section')
        label(layout,'Выберите локацию для редактирования. В ZIP попадут все. При пересечении побеждает верхняя.')
        self.areas=QListWidget()
        layout.addWidget(self.areas,2)
        r=row(layout)
        button(r,'+ Область',self.new_area)
        button(r,'+ Свет из ZIP',self.import_zip)
        button(r,'Имя',self.rename)
        self.order_buttons(r,self.areas,self.rows)
        label(layout,'Ресурс-паки','section')
        label(layout,'Текстуры и модели для всех локаций. Нижний пак заменяет совпадающие файлы.')
        self.files=QListWidget()
        layout.addWidget(self.files,1)
        r=row(layout)
        button(r,'+ Ресурс-пак ZIP',self.add_pack)
        self.order_buttons(r,self.files,self.packs)
        r=row(layout)
        r.addStretch()
        button(r,'Отмена',self.reject)
        button(r,'Применить',self.apply,'gold').setDefault(True)
        self.refresh(project['active'])

    def order_buttons(self,r,widget,items):
        r.addStretch()
        for text,step in [('Выше',-1),('Ниже',1),('Удалить',0)]:
            button(r,text,lambda _,s=step:self.change(widget,items,s))

    def change(self,widget,items,step):
        i=widget.currentRow()
        if i<0 or not 0<=i+step<len(items):return
        if step:
            items[i],items[i+step]=items[i+step],items[i]
        else:
            if items is self.rows and len(items)==1:return
            items.pop(i)
        target=min(i+step,len(items)-1)
        if widget is self.files:self.refresh(self.areas.currentRow(),target)
        else:self.refresh(target)

    def refresh(self,index,pack_index=None):
        self.areas.clear()
        for area in self.rows:
            b=area['bounds']
            self.areas.addItem(f"{world.DIMENSIONS[area['dimension']]} • {area['title']}    •    {b[:3]} → {b[3:]}    •    Свет: {len(area['lights'])}")
        self.areas.setCurrentRow(index)
        self.files.clear()
        self.files.addItems([('' if Path(f).is_file() else 'Нет файла: ')+f for f in self.packs])
        self.files.setCurrentRow(len(self.packs)-1 if pack_index is None else pack_index)

    def rename(self):
        i=self.areas.currentRow()
        name,ok=QInputDialog.getText(self,'Локация','Название',text=self.rows[i]['title'])
        if ok and name.strip():
            self.rows[i]['title']=name.strip()
            self.refresh(i)

    def insert(self,area):
        for i,existing in enumerate(self.rows):
            if area['bounds']==existing['bounds'] and area['dimension']==existing['dimension']:
                if QMessageBox.question(self,'Совпадают границы','Заменить освещение «'+existing['title']+'»?')!=QMessageBox.Yes:
                    return
                self.rows[i]=area
                self.refresh(i)
                return
        self.rows.append(area)
        self.refresh(len(self.rows)-1)

    def new_area(self):
        folder=Path(self.p['world'])
        row=self.rows[self.areas.currentRow()]
        dialog=Region(folder,row['bounds'],self,row['dimension'])
        if dialog.exec():
            if Path(dialog.folder)!=folder:
                return QMessageBox.warning(self,'Локация','Выберите тот же мир.')
            self.insert(dict(lighting.location(lighting.project(folder,dialog.bounds())),dimension=dialog.dimension))

    def import_zip(self):
        for path in QFileDialog.getOpenFileNames(self,'Освещение LumenCraft','','ZIP (*.zip)')[0]:
            try:
                rows,assets=locations.read(path)
                for area in rows:self.insert(area)
                if assets and path not in self.packs and QMessageBox.question(
                        self,'Ресурсы','Подключить также текстуры и модели из '+Path(path).name+'?')==QMessageBox.Yes:
                    self.packs.append(path)
                    self.refresh(self.areas.currentRow())
            except Exception as exc:QMessageBox.warning(self,'Импорт '+Path(path).name,str(exc))

    def add_pack(self):
        for path in QFileDialog.getOpenFileNames(self,'Текстуры и модели','','ZIP (*.zip)')[0]:
            if path not in self.packs:self.packs.append(path)
        self.refresh(self.areas.currentRow())

    def apply(self):
        lighting.activate(self.p,self.rows,self.areas.currentRow())
        self.accept()


class Studio(QMainWindow,Director):
    def __init__(self,settings=None):
        super().__init__()
        self.settings=settings or QSettings('LumenCraft','Studio')
        self.scrubbing=False
        self.setWindowTitle('LumenCraft Studio   /   1.0 RC3 · Java 26.4')
        self.preview_process=None
        self.preview_timer=QTimer(self)
        self.preview_timer.timeout.connect(self.check_preview)
        QShortcut('F9',self,activated=self.play_test)
        self.previous=None
        self.panel_left=False
        self.render=None
        self.setWindowIcon(icon('lamp'))
        self.resize(1390, 820)
        self.p = self.path = self.job = None
        self.jar = world.JARS[0] if world.JARS else None
        self.syncing = self.dirty = False
        self.place = None
        self.history,self.future=[],[]
        self.recovery=STORAGE/f'recovery-{os.getpid()}.lumen'
        self.autosave=QTimer(self)
        self.autosave.setInterval(60000)
        self.autosave.timeout.connect(self.save_copy)
        self.autosave.start()
        self.recent=self.settings.value('recent',[],type=list)
        for title,actions in [
            ('Файл',[('Область мира…',self.region),('Открыть проект…',self.open),
                     ('Миры и проекты…',self.library),
                     ('Недавние проекты…',self.open_recent),('Восстановить автосохранение…',self.recover),
                     ('Перечитать мир',self.reload_world),
                     ('Локации и ресурс-паки…',self.assembly),
                     ('Проверить в Minecraft · F9',self.play_test),
                     ('Журнал проверки Minecraft',self.preview_log),
                     ('Установить ZIP в профиль…',self.install_pack),
                     ('Копия мира с resources.zip…',self.copy_world),
                     ('Сохранить',self.save),('Сохранить как…',lambda:self.save(True)),('Собрать ZIP…',self.export)]),
            ('Правка',[('Отменить изменение света',self.undo),('Повторить',self.redo),
                       ('История изменений…',self.timeline),
                       ('Назначить группу…',self.group_lights),('Выделить группу…',self.select_group),
                       ('Включить выделенные',lambda:self.batch('enabled',True)),
                       ('Выключить выделенные',lambda:self.batch('enabled',False)),
                       ('Скрыть ручки выделенных',lambda:self.batch('visible',False)),
                       ('Показать ручки выделенных',lambda:self.batch('visible',True)),
                       ('Создать копию',self.duplicate),('Удалить источник',self.remove)]),
            ('Вид',[('Исходный вид',self.reset),('К источнику',self.aim),
                    ('Показатели кадра',self.toggle_fps),
                    ('Сохранить ракурс…',self.save_camera),('Перейти к ракурсу…',self.restore_camera),
                    ('Полный экран · F11',self.fullscreen),
                    ('Сравнить до / после',self.toggle_compare),
                    ('Показать / скрыть ручки',lambda:self.visibility.click())])]:
            menu=self.menuBar().addMenu(title)
            for text,cb in actions:menu.addAction(text).triggered.connect(cb)
            if title=='Вид':
                self.game_action=menu.addAction('Как в Minecraft · F8')
                self.game_action.setCheckable(True)
            if title=='Файл':
                self.fast_zip=menu.addAction('ZIP: приоритет FPS')
                self.fast_zip.setCheckable(True)
                self.fast_zip.setChecked(self.settings.value('fastZip',True,type=bool))
                self.fast_zip.triggered.connect(lambda on:self.settings.setValue('fastZip',on))
        create_menu=self.menuBar().addMenu('Добавить')
        for i,name in enumerate(lighting.TYPES):
            create_menu.addAction(icon(KINDS[i]),name).triggered.connect(lambda _,k=i:self.add(k))
        self.render_menu=self.menuBar().addMenu('Свет')
        self.render_menu.addAction('Материал выбранного объекта…').triggered.connect(self.edit_surface)
        self.render_menu.addAction('Только выбранный блок · F5').triggered.connect(lambda:self.paint_sprite())
        self.render_menu.addAction('Общая текстура · все блоки…').triggered.connect(lambda:self.paint_sprite(True))
        QShortcut('F5',self,activated=self.paint_sprite)
        self.render_menu.addAction('Копировать материал').triggered.connect(self.copy_material)
        self.render_menu.addAction('Нанести на выделенные объекты').triggered.connect(self.paste_material)
        self.render_menu.addAction('Материалы локации…').triggered.connect(self.choose_surface)
        self.render_menu.addAction('Создать окно по стеклу').triggered.connect(self.detect_window)
        self.render_menu.addAction('Привязать свет к выбранному объекту').triggered.connect(self.attach)
        self.render_menu.addAction('Снять привязку').triggered.connect(self.detach)
        self.render_menu.addAction('Диагностика сцены…').triggered.connect(self.diagnostics)
        QShortcut('F11',self,activated=self.fullscreen)
        looks=self.render_menu.addMenu('Пресеты окружения')
        for name,values in LOOKS.items():
            looks.addAction(name).triggered.connect(lambda _,v=values:self.apply_look(dict(zip(LOOK_KEYS,v))))
        looks.addSeparator()
        looks.addAction('Сохранить свой…').triggered.connect(self.save_look)
        looks.addAction('Мои пресеты…').triggered.connect(self.load_look)
        self.render_menu.addAction('Запечь тени и отражения…').triggered.connect(self.start_bake)
        self.stop_bake=self.render_menu.addAction('Отменить расчёт')
        self.stop_bake.setEnabled(False)
        self.stop_bake.triggered.connect(lambda:self.render and self.render.requestInterruption())
        self.render_menu.addAction('Убрать запекание').triggered.connect(self.forget_bake)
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
        self.projectbtn=button(bar,'Локации и паки',self.assembly)
        self.projectbtn.setMinimumWidth(92)
        self.projectbtn.setFixedHeight(40)
        self.projectbtn.setToolTip('Объединить освещение локаций, добавить текстуры и модели')
        divider(bar)
        self.back=tool(bar,'undo','Отменить правку света  ·  Ctrl+Z',self.undo)
        self.forward=tool(bar,'redo','Повторить  ·  Ctrl+Y',self.redo)
        bar.addStretch()
        divider(bar)
        self.creators=[]
        for i,k in enumerate(KINDS[:4]):
            text=lighting.TYPES[i]
            fn=lambda checked=False,j=i:self.add(j)
            self.creators.append(tool(bar,k,f'Добавить: {text} · Alt+{i+1}',fn,' '+text))
            self.creators[-1].setMinimumWidth(44)
            QShortcut(f'Alt+{i+1}',self,activated=fn)
        more=QPushButton('+')
        bar.addWidget(more)
        more.setMenu(create_menu)
        more.setFixedHeight(40)
        more.setToolTip('Все источники, солнце и локальный туман')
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
        self.list.setSelectionMode(QListWidget.ExtendedSelection)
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
        for i,k in enumerate(KINDS[:4]):
            tool(create,k,lighting.TYPES[i],lambda _,j=i:self.add(j))
        create.addStretch()
        left.addWidget(self.empty,1)
        r = row(left)
        self.count=label(r,'Свет')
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
        self.objects = QTreeWidget()
        self.objects.setSelectionMode(QTreeWidget.ExtendedSelection)
        self.objects.setHeaderHidden(True)
        self.objects.setUniformRowHeights(True)
        self.objects.setIndentation(14)
        self.object_items=[]
        left.addWidget(self.objects, 2)
        self.objects.itemClicked.connect(self.focus_object)
        self.objects.itemDoubleClicked.connect(lambda item,_:self.edit_surface() if item.data(0,Qt.UserRole) is not None else None)
        self.detail = label(left, 'Выберите объект в 3D')
        self.detail.setWordWrap(True)
        env=QWidget()
        env_scroll=QScrollArea()
        env_scroll.setWidgetResizable(True)
        env_scroll.setWidget(env)
        self.tabs.addTab(env_scroll,'Окружение')
        environment=QVBoxLayout(env)
        environment.setContentsMargins(8,4,8,4)
        environment.setSpacing(4)
        self.view = View()
        self.compare=Track()
        self.compare.setRange(0,100)
        self.compare.setValue(50)
        self.compare.setToolTip('Слева — без света, справа — результат')
        self.compare.valueChanged.connect(self.compare_at)
        self.compare.hide()
        center.addWidget(self.compare)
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
        self.lit_button=lit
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
        game_row=QHBoxLayout()
        overlay.addLayout(game_row)
        self.game_button=button(game_row,'Как в Minecraft · F8',lambda on:self.game_action.setChecked(on),'tool')
        self.game_button.setCheckable(True)
        self.game_button.setMinimumWidth(205)
        self.view.preview_mode.connect(self.game_button.setText)
        self.game_button.setToolTip('Шейдер освещения из ZIP на геометрии редактора. Базовый свет игры может отличаться.')
        game_row.addStretch()
        self.game_action.toggled.connect(self.game_preview)
        self.fast_zip.toggled.connect(self.game_preview)
        self.view.fast=self.fast_zip.isChecked()
        QShortcut('F8',self,activated=self.game_button.click)
        self.fps=QLabel()
        self.fps.setObjectName('hud')
        self.fps.hide()
        overlay.addWidget(self.fps,0,Qt.AlignLeft)
        self.view.metrics.connect(self.fps.setText)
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
        self.inspector=scroll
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
        self.effects=Group(props,'Эффекты',self.settings)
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
        self.bars=QCheckBox('Оконный переплёт')
        self.bars.clicked.connect(lambda on:self.edit('bars',on))
        self.shape.rows.addWidget(self.bars)
        for k, text, lo, hi, step in [('power','Мощность',0,25,.1),('radius','Дальность',.01,128,.1),
                                      ('bar_count','Полосы',0,32,1),('bar_y','Высота полос',-32,32,.025),
                                      ('bar_height','Толщина',.001,64,.01),
                                      ('width','Ширина',.001,32,.025),('height','Высота',.0005,32,.025),
                                      ('volume','Яркость луча',0,5,.05),('scatter','Рассеивание',0,1,.01)]:
            field = spin(lo, hi, step, lambda v,key=k:self.edit(key,v))
            if k=='bar_count':field.setDecimals(0)
            if k in ('width','height'):
                field.setDecimals(4)
                field.setMinimum(lighting.MIN_SIZE)
            parent=self.shape.rows if k.startswith('bar_') else dimensions if k in ('width','height') else self.energy.rows
            self.slider(parent,text,k,field)
        self.rows['bar_count'].setToolTip('0 — полностью убрать переплёт, включая вертикальную полосу')
        self.rows['bar_y'].setToolTip('Смещение горизонтальных полос от центра окна в блоках')
        self.rows['bar_height'].setToolTip('Толщина горизонтальной полосы в блоках')
        self.link=compact(form,'chain','Связать пропорции',lambda on:self.edit('linked',on),toggle=True)
        self.link.setFixedWidth(26)
        self.two_sided=QCheckBox('Светить с двух сторон')
        self.two_sided.clicked.connect(lambda on:self.edit('two_sided',on))
        self.effects.rows.addWidget(self.two_sided)
        for k,text,lo,hi,step in [('blend','Край конуса',0,1,.01),('softness','Мягкость тени',0,1,.025),
                                   ('emission','Свечение',0,8,.05),('spill','Отсвет',0,8,.05),
                                   ('falloff','Спад',.05,5,.05),('pulse','Пульсация',0,1,.01),('speed','Частота, Гц',0,12,.1)]:
            self.slider(self.effects.rows,text,k,spin(lo,hi,step,lambda v,key=k:self.edit(key,v)))
        self.rows['softness'].setToolTip('После запекания. Сглаживание границы тени.')
        self.rows['blend'].setToolTip('Доля радиуса между внутренним и внешним краями светового конуса')
        button(self.effects.rows,'Температура, K…',self.temperature)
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
        label(environment,'Область действия','section')
        self.zone=QComboBox()
        environment.addWidget(self.zone)
        self.zone.activated.connect(lambda _:self.select(self.list.currentRow()))
        zr=row(environment)
        button(zr,'+ Сфера',self.add_zone)
        self.zone_setup=button(zr,'Положение…',self.configure_zone)
        self.zone_delete=button(zr,'Удалить',self.delete_zone)
        self.zone_fields=QWidget()
        environment.addWidget(self.zone_fields)
        fields=QVBoxLayout(self.zone_fields)
        fields.setContentsMargins(0,0,0,0)
        self.zone_boxes={}
        for k,text,lo,hi,step in [('radius','Радиус, блоки',.05,256,.1),('fade','Плавность, %',0,100,1)]:
            line=row(fields)
            label(line,text)
            box=spin(lo,hi,step,lambda v,key=k:self.edit_zone(key,v))
            if k=='fade':
                box.setDecimals(0)
                box.setToolTip('0 — мгновенно. 50 — переход на внешней половине радиуса. 100 — до центра.')
            line.addWidget(box)
            self.zone_boxes[k]=box
        tools=row(fields)
        button(tools,'G · Переместить',lambda:self.mode('pos'))
        button(tools,'B · Радиус',lambda:self.mode('scale'))
        self.menuBar().addMenu('Эффекты').addAction('Сфера у камеры').triggered.connect(self.add_zone)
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
        self.quality=QComboBox()
        self.quality.addItems(['Без лучей','Быстро · 8','Обычно · 16','Высоко · 32'])
        self.quality.activated.connect(lambda i:self.edit('steps',(0,8,16,32)[i],True))
        environment.addWidget(self.quality)
        for k,text,lo,hi,step in [('fog_start','Начало',0,192,.1),('fog_end','Дальность',0,192,.1),
                                   ('fog_height','Высота дымки',0,128,.1),('dust','Пыль в лучах',0,1,.01),
                                   ('bounce','Отражения',0,8,.05),('exposure','Экспозиция',-4,4,.05),
                                   ('contrast','Контраст',0,3,.025),('saturation','Насыщенность',0,3,.025),
                                   ('warmth','Теплота',-1,1,.01),('grain','Зерно',0,.3,.005),
                                   ('vignette','Виньетка',0,1,.01),('bloom','Bloom',0,3,.02),
                                   ('threshold','Порог света',0,2,.02),('focus','Фокус, блоки',.05,192,.1),
                                   ('aperture','Диафрагма',0,24,.2),('screen_blur','Размытие',0,14,.1),
                                   ('glitch','Глитч',0,1,.01),('flakes','Пылинки',0,1,.01),
                                   ('flake_size','Размер, px',.5,10,.1),('fall_speed','Падение',.1,5,.1)]:
            if k=='exposure':label(environment,'Цвет и оптика','section')
            self.slider(environment,text,k,spin(lo,hi,step,lambda v,key=k:self.edit(key,v,True)))
            if k=='grain':
                self.noise_mode=QComboBox()
                self.noise_mode.addItems(['Зерно · статичное','Зерно · анимированное'])
                self.noise_mode.activated.connect(lambda i:self.edit('moving_noise',i,True))
                environment.addWidget(self.noise_mode)
        button(environment,'Фокус по центру кадра',self.focus_center)
        button(environment,'Сохранить кадр PNG…',self.capture)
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
        self.bake_button=button(footer,'Запечь тени…',self.start_bake)
        self.bake_button.setToolTip('Blender Cycles · прямые тени и непрямой свет выбранной локации')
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
        self.setup_director(center,lights.layout())
        self.lightpanel.setEnabled(False)
        self.select(-1)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.pack_title()
        self.coordinate_layout()
        for i,b in enumerate(self.creators):
            b.setText(' '+lighting.TYPES[i] if self.width()>=1240 else '')

    def coordinate_layout(self,*args):
        available=self.body.sizes()[int(self.panel_left)]
        wide=available>=880
        for field in self.coords.values():field.setFixedWidth(88 if wide and available<940 else 96)
        self.target_caption.setFixedWidth(40 if wide else 82)
        self.tr.setDirection(QHBoxLayout.LeftToRight if wide else QHBoxLayout.TopToBottom)
        self.tr.setSpacing(16 if wide else 4)

    def pack_title(self):
        if self.p:
            self.projectbtn.setText(f"Локации: {1+len(self.p['locations'])} · Паки: {len(self.p['packs'])}"
                                    if self.width()>=1120 else 'Локации')

    def tab_changed(self,index):
        self.inspector.setVisible(index!=2)
        self.tabs.setMinimumHeight(184 if index==2 else 154)
        if self.p and (self.view.handles.index<=-2 or index==2 and self.zone.currentIndex()>0):
            self.select(self.list.currentRow())

    def default_value(self,key):
        if key in lighting.ENV:return lighting.ENV[key]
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
            if key=='bar_y':
                slide.setValue(5000+round(5000*np.sign(value)*(abs(value)/32)**.5))
            else:slide.setValue(round(10000*((value-low)/span)**.5))
            slide.blockSignals(False)
        field.valueChanged.connect(sync)
        sync(field.value())
        if key=='bar_y':
            slide.valueChanged.connect(lambda t:field.setValue(32*(t-5000)*abs(t-5000)/5000**2))
        else:slide.valueChanged.connect(lambda t:field.setValue(low+span*(t/10000)**2))
        slide.sliderReleased.connect(self.end_scrub)

    def end_scrub(self):
        self.scrubbing=False

    def snapshot(self):
        state={k:deepcopy(self.p[k]) for k in ('cameras',*lighting.LOOK_FIELDS)}
        # Stored variants are immutable snapshots, not live light dictionaries.
        state['variants']=self.p['variants'].copy()
        state['bake']=self.p['bake']
        return state,self.list.currentRow()

    def history_state(self):
        self.back.setEnabled(bool(self.history))
        self.forward.setEnabled(bool(self.future))

    def record(self,before=None):
        if not self.p or self.syncing:return
        state,index=self.snapshot()
        if before is not None:
            if 'sphere' in before:
                state['spheres'][before['sphere']].update({k:v for k,v in before.items() if k!='sphere'})
            else:state['lights'][index].update(before)
        self.history.append((state,index))
        self.history=self.history[-100:]
        self.future.clear()
        self.history_state()

    def replay(self,source,dest):
        if not source or self.job or self.view.handles.drag:return
        dest.append(self.snapshot())
        state,index=source.pop()
        zone=self.zone.currentIndex()
        self.p.update(state)
        self.refresh(index)
        if 0<zone<self.zone.count():
            self.zone.setCurrentIndex(zone)
            self.select(index)
        self.history_state()
        self.changed()

    def undo(self):self.replay(self.history,self.future)
    def redo(self):self.replay(self.future,self.history)

    def commit_drag(self,before):
        self.record(before)
        self.changed()

    def sync_coords(self):
        if self.view.handles.index<=-2:
            self.sync_zone()
            return
        l=self.current()
        if not l:return
        self.syncing=True
        if l['kind'] in lighting.AREA:
            for k in ('width','height'):self.values[k].setValue(l[k])
        for (k,i),box in self.coords.items():box.setValue(l[k][i]+self.p['bounds'][i])
        self.syncing=False

    def pick_light(self,index):
        if index<=-2:
            self.zone.setCurrentIndex(-index-1)
            self.tabs.setCurrentIndex(2)
            self.select(self.list.currentRow())
            return
        self.tabs.setCurrentIndex(0)
        self.list.setCurrentRow(index)
        self.view.selected=-1
        self.view.update()

    def mode(self,key):
        if key=='scale' and not self.scalebtn.isEnabled():key='pos'
        self.scalebtn.setChecked(key=='scale')
        if key in ('target','rotate') and not self.targetbtn.isEnabled():key='pos'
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

    def toggle_fps(self):
        self.view.measure=self.fps.isHidden()
        self.fps.setVisible(self.view.measure)
        self.view.update()

    def focus_center(self):
        if not self.p:return
        hit=self.view.pick(self.view.width()/2,self.view.height()/2)
        if not hit:return self.notify('В центре кадра нет поверхности')
        self.values['focus'].setValue(float(np.linalg.norm(self.view.basis()[0]-hit[1])))

    def capture(self):
        if not self.p:return
        path=QFileDialog.getSaveFileName(self,'Кадр без панелей','LumenCraft.png','PNG (*.png)')[0]
        if not path:return
        index=self.view.selected
        try:
            self.view.selected=-1
            if not self.view.grabFramebuffer().save(path,'PNG'):self.error('Не удалось записать PNG')
        finally:
            self.view.selected=index
            self.view.update()

    def timeline(self):
        if not self.p or not self.history:return self.notify('История пуста')
        states=self.history+[self.snapshot()]
        items=[]
        for i,((a,_),(b,_)) in enumerate(zip(states,states[1:])):
            if len(a['lights'])!=len(b['lights']):
                desc='Источники: '+str(len(a['lights']))+' → '+str(len(b['lights']))
            elif a['lights']!=b['lights']:
                names=[y['name'] for x,y in zip(a['lights'],b['lights']) if x!=y]
                desc='Свет: '+', '.join(names)[:60]
            elif a['cameras']!=b['cameras']:desc='Ракурсы'
            elif a['variants']!=b['variants']:desc='Варианты света'
            elif a['layers']!=b['layers'] or a['solo']!=b['solo']:desc='Слои'
            elif list(a['surfaces'].items())!=list(b['surfaces'].items()):desc='Материал'
            elif a['bake'] is not b['bake']:desc='Запекание'
            else:desc='Окружение'
            items.append(f'{i+1}. {desc}')
        choice,ok=QInputDialog.getItem(self,'История','Отменить начиная с действия',items,len(items)-1,False)
        if ok:
            for _ in range(len(items)-items.index(choice)):self.undo()

    def library(self):
        if self.job or not self.jar:return
        dialog=QDialog(self)
        dialog.setWindowTitle('LumenCraft Studio · Миры и проекты')
        dialog.resize(700,440)
        layout=QVBoxLayout(dialog)
        label(layout,'Проекты, аварийные копии и миры Java','heading')
        listing=QListWidget()
        layout.addWidget(listing)
        options=[]
        def entry(title,kind,path):
            listing.addItem(title)
            listing.item(listing.count()-1).setToolTip(str(path))
            options.append((kind,path))
        for f in sorted(STORAGE.glob('recovery-*.lumen'),key=lambda p:p.stat().st_mtime,reverse=True):
            if f!=self.recovery:entry('Восстановить · '+str(datetime.fromtimestamp(f.stat().st_mtime))[:16],'backup',f)
        for recent in self.recent:
            if Path(recent).is_file():entry('Проект · '+recent,'project',Path(recent))
        worlds=list((world.BASE/'profiles').glob('*/saves/*/level.dat'))
        worlds+=list((world.BASE.parent/'.minecraft/saves').glob('*/level.dat'))
        for f in sorted(worlds,key=lambda p:p.stat().st_mtime,reverse=True):
            stamp=datetime.fromtimestamp(f.stat().st_mtime).strftime('%d.%m.%Y %H:%M')
            entry(f'{f.parent.name}    ·    {f.parents[2].name}    ·    {stamp}','world',f.parent)
            if (f.parent/'icon.png').is_file():
                from PySide6.QtGui import QIcon
                listing.item(listing.count()-1).setIcon(QIcon(str(f.parent/'icon.png')))
        listing.setCurrentRow(0)
        listing.itemDoubleClicked.connect(dialog.accept)
        actions=QHBoxLayout()
        layout.addLayout(actions)
        button(actions,'Проект с диска…',lambda:dialog.done(2))
        button(actions,'Папка мира…',lambda:dialog.done(3))
        actions.addStretch()
        button(actions,'Открыть',dialog.accept,'gold').setEnabled(bool(options))
        result=dialog.exec()
        if not result:return
        if result==2:return self.open()
        if result==3:
            name=QFileDialog.getExistingDirectory(self,'Папка мира')
            if not name:return
            kind,path='world',Path(name)
        else:kind,path=options[listing.currentRow()]
        if kind!='world':
            if self.confirm():self.read_project(str(path),kind=='backup')
            return
        try:pt=world.player(path)
        except Exception as exc:return self.error(exc)
        bounds=world.BOUNDS if path==world.SAMPLE else [*(pt-[8,4,8]),*(pt+[8,10,8])]
        self.choose_region(path,bounds,'overworld')

    def start(self,show_library=False):
        if not self.jar:
            name = QFileDialog.getOpenFileName(self,'Клиент Java 26.4','','JAR (*.jar)')[0]
            if not name:return
            self.jar = Path(name)
        if show_library:
            if len(sys.argv)==2 and Path(sys.argv[1]).suffix.lower()=='.lumen':
                return self.read_project(sys.argv[1])
            return self.library()
        if world.SAMPLE.is_dir():
            self.load(lighting.project(world.SAMPLE,world.BOUNDS,True))
        else:self.region()

    def confirm(self):
        return not self.dirty or QMessageBox.question(self,'Проект','Отбросить несохранённые изменения?')==QMessageBox.Yes

    def closeEvent(self,e):
        if self.preview_process is not None:
            self.notify('Сначала закройте тестовое окно Minecraft.')
            return e.ignore()
        if self.render:
            self.render.requestInterruption()
            self.notify('Отмена запекания… Закройте окно после завершения.')
            e.ignore()
        elif self.job or not self.confirm():e.ignore()
        else:
            self.settings.setValue('columns',self.body.saveState())
            self.settings.setValue('panels',self.side.saveState())
            self.settings.setValue('panelLeft',self.panel_left)
            self.recovery.unlink(missing_ok=True)
            e.accept()

    def fullscreen(self):
        if self.isFullScreen():
            self.showMaximized() if self.was_maximized else self.showNormal()
        else:
            self.was_maximized=self.isMaximized()
            self.showFullScreen()

    def compare_at(self,value):
        self.view.split=value
        self.view.update()

    def toggle_compare(self):
        enabled=self.compare.isHidden()
        self.compare.setVisible(enabled)
        self.compare_at(self.compare.value() if enabled else 0)

    def batch(self,key,value):
        if not self.p or self.job:return
        indices=[i.row() for i in self.list.selectedIndexes() if not sequence.locked(self.p,self.p['lights'][i.row()])]
        if not indices:return
        self.record()
        for i in indices:
            light=self.p['lights'][i]
            light[key]=value
            self.list.itemWidget(self.list.item(i)).sync(light)
        self.select(self.list.currentRow())
        self.changed()

    def group_lights(self):
        if not self.current():return
        name,ok=QInputDialog.getText(self,'Группа','Название (пустое — убрать из группы)',
                                     text=self.current().get('group',''))
        if ok:self.batch('group',name.strip())

    def select_group(self):
        if not self.p:return
        names=sorted({l['group'] for l in self.p['lights'] if l.get('group')})
        if not names:return self.notify('Выделите источники с Ctrl и назначьте группу')
        name,ok=QInputDialog.getItem(self,'Группа','Выделить',names,0,False)
        if ok:
            indices=[i for i,l in enumerate(self.p['lights']) if l.get('group')==name]
            self.list.clearSelection()
            self.list.setCurrentRow(indices[0])
            for i in indices:self.list.item(i).setSelected(True)

    def apply_look(self,values):
        if not self.p or self.job:return
        self.record()
        self.atmosphere().update(values)
        self.select(self.list.currentRow())
        self.changed()

    def save_look(self):
        if not self.p:return
        name,ok=QInputDialog.getText(self,'Пресет окружения','Название')
        if not ok or not name.strip():return
        looks=json.loads(self.settings.value('looks','{}'))
        looks[name.strip()]={k:self.atmosphere()[k] for k in lighting.ATMOS}
        self.settings.setValue('looks',json.dumps(looks))

    def load_look(self):
        looks=json.loads(self.settings.value('looks','{}'))
        if not looks:return self.notify('Сначала сохраните пресет окружения')
        name,ok=QInputDialog.getItem(self,'Мои пресеты','Окружение',list(looks),0,False)
        if ok:self.apply_look(looks[name])

    def save_camera(self):
        if not self.p:return
        name,ok=QInputDialog.getText(self,'Сохранить ракурс','Название')
        if ok and name.strip():
            self.record()
            self.p['cameras'][name.strip()]=self.p['camera'].copy()
            self.changed()

    def restore_camera(self):
        if not self.p or not self.p['cameras']:return self.notify('Нет сохранённых ракурсов')
        cams=self.p['cameras']
        name,ok=QInputDialog.getItem(self,'Ракурсы','Камера',list(cams),0,False)
        if ok:
            self.p['camera']=cams[name].copy()
            self.changed()

    def reload_world(self):
        if self.job or not self.p:return
        project=deepcopy(self.p)
        for row in [project,*project['locations']]:row['bake']=None
        self.load(project,self.path,True)

    def save_copy(self):
        if self.dirty and self.p and not self.job and not self.view.handles.drag:
            try:store(self.recovery,self.p)
            except Exception as exc:self.notify('Автосохранение: '+str(exc))

    def recover(self):
        files=sorted(STORAGE.glob('recovery-*.lumen'),key=lambda f:f.stat().st_mtime,reverse=True)
        self.choose_project([str(f) for f in files],True)

    def open_recent(self):
        self.choose_project(self.recent,False)

    def choose_project(self,files,recover):
        if self.job:return
        if not files:return self.notify('Список пуст')
        name,ok=QInputDialog.getItem(self,'Открыть проект','Файл',files,0,False)
        if ok and self.confirm():self.read_project(name,recover)

    def remember(self):
        if self.path:
            self.recent=[str(self.path)]+[x for x in self.recent if x!=str(self.path)][:9]
            self.settings.setValue('recent',self.recent)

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
        self.choose_region(folder,bounds,self.p['dimension'] if self.p else 'overworld')

    def choose_region(self,folder,bounds,dimension):
        dialog = Region(folder,bounds,self,dimension)
        if dialog.exec() and self.confirm():
            b = dialog.bounds()
            sample=dialog.dimension=='overworld' and dialog.folder==world.SAMPLE and b==world.BOUNDS
            self.load(dict(lighting.project(dialog.folder,b,sample),dimension=dialog.dimension))

    def assembly(self):
        if self.job or not self.p:return
        dialog=Assembly(self,self.p)
        if dialog.exec() and dialog.p!=self.p:
            self.load(dialog.p,self.path,True)

    def load(self,p,path=None,modified=False):
        if self.job:return
        lighting.migrate(p)
        self.job = Loader(self)
        self.job.modified=modified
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
        self.previous=None
        self.pause()
        missing=job.result[2].follow(self.p['lights'])
        variants=self.p['variants'].values()
        variant_boxes=job.result[2].surface_boxes(job.result[0],{k for v in variants for k in v['surfaces']})
        for variant in variants:
            job.result[2].follow(variant['lights'])
            for key,surface in variant['surfaces'].items():
                if key in variant_boxes:surface['box']=variant_boxes[key]
        surfaces=self.p['surfaces']
        boxes=job.result[2].surface_boxes(job.result[0],surfaces)
        for key,s in surfaces.items():
            if key not in boxes:
                job.result[4]['Материал остался на прежнем месте: '+s['name']]+=1
            elif boxes[key]!=s['box']:
                s['box']=boxes[key]
                job.modified=True
        for name in missing:job.result[4]['Утеряна привязка: '+name]+=1
        self.remember()
        self.history.clear()
        self.future.clear()
        self.history_state()
        self.initial = self.p['camera'].copy()
        self.view.install(job.result,self.p)
        self.place = None
        self.title.setText(Path(self.p['world']).name+'  /  '+self.p['title'])
        self.pack_title()
        self.title.setToolTip(self.title.text())
        _,_,objects,stats,issues = job.result
        self.info.setText(f"{stats['blocks']} блоков  ·  {stats['display']} Display")
        self.build_tree(objects)
        self.search.clear()
        self.detail.setText('Выберите объект в 3D')
        self.cut.setRange(1,self.p['bounds'][4]-self.p['bounds'][1]+1)
        self.cut.setValue(self.cut.maximum())
        self.slice(self.cut.value())
        self.refresh(0)
        if self.transport.isChecked():self.seek.setValue(0)
        self.bake_state()
        self.dirty = job.modified
        if self.view.error or issues:self.notify(self.view.error or '; '.join(issues))
        self.view.setFocus()

    def refresh(self, index):
        self.zone.clear()
        self.zone.addItems(['Общее окружение']+[s['name'] for s in self.p['spheres']])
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
        self.count.setText(f'Источников: {count}')
        self.list.setCurrentRow(min(index,self.list.count()-1))
        self.list.blockSignals(False)
        self.select(self.list.currentRow())
        self.update_director()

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
        if l.get('keys'):self.typename.setText(f"Ключей: {len(l['keys'])} · F6")

    def current(self):
        i = self.list.currentRow()
        if self.p and 0<=i<len(self.p['lights']):return self.p['lights'][i]

    def select(self, index):
        self.arm(None)
        zoned=self.tabs.currentIndex()==2 and self.zone.currentIndex()>0
        self.view.handles.index=-1-self.zone.currentIndex() if zoned else index
        self.zone_fields.setVisible(zoned)
        self.transform.setVisible(not zoned)
        if zoned:self.sync_zone()
        self.view.selected=-1
        self.view.update()
        l = self.current()
        self.sync_keys()
        editable=bool(l) and not self.locked()
        self.lightpanel.setEnabled(editable)
        self.lightpanel.setVisible(bool(l))
        self.deletebtn.setEnabled(editable)
        self.copybtn.setEnabled(editable)
        self.transform.setEnabled(editable)
        directed=bool(l and l['kind'] not in (0,6))
        area=bool(l and l['kind'] in lighting.AREA)
        self.scalebtn.setEnabled(area or zoned)
        self.shape.setVisible(directed)
        kind=l['kind'] if l else -1
        self.effects.setVisible(bool(l))
        self.two_sided.setVisible(kind in (3,5))
        self.two_sided.setChecked(bool(l and l['two_sided']))
        self.rows['radius'].setVisible(kind!=4)
        self.rows['blend'].setVisible(kind==1)
        self.rows['softness'].setVisible(kind<6)
        self.rows['emission'].setVisible(kind not in (4,6,7))
        self.rows['spill'].setVisible(kind<6)
        self.rows['falloff'].setVisible(kind not in (4,6,7))
        self.captions['power'].setText('Плотность' if kind>=6 else 'Мощность')
        self.captions['radius'].setText('Глубина' if kind==7 else 'Радиус' if kind==6 else 'Дальность')
        window=bool(l and l['kind']==2)
        self.bars.setVisible(window)
        self.bars.setChecked(window and l['bars'])
        self.show_bars(window and l['bars'])
        self.link.setVisible(area)
        self.link.setChecked(area and l['linked'])
        self.rows['height'].setVisible(area)
        self.rows['width'].setVisible(directed and kind!=4)
        self.shape.setVisible(directed and kind!=4)
        self.rows['volume'].setVisible(bool(l and l['kind'] in (1,2)))
        self.rows['scatter'].setVisible(bool(l and l['kind'] in (1,2)))
        self.captions['width'].setText('Ширина' if area else 'Раскрытие')
        self.rows['width'].setToolTip('От центра до края в блоках' if area else 'Прирост радиуса конуса на блок пути (тангенс полуугла)')
        self.rows['height'].setToolTip('От центра до края в блоках')
        self.targetbtn.setEnabled(directed and not zoned)
        self.rotatebtn.setEnabled(directed and not zoned)
        self.rotatebtn.setToolTip('Вращение света  ·  R' if directed else 'Точечный источник светит во все стороны')
        self.targetpick.setEnabled(directed)
        for j in range(3):self.coords['target',j].setEnabled(directed)
        if (zoned and self.view.handles.mode not in ('pos','scale')) or (not zoned and
                (not directed or (not area and self.view.handles.mode=='scale'))):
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
                active=l['kind'] in ((1,*lighting.AREA) if k=='width' else (1,2))
                self.values[k].setEnabled(active)
                self.sliders[k].setEnabled(active)
            swatch(self.color,l['color'])
        else:
            self.name.clear()
            self.heading.setText('Добавьте источник на верхней панели')
            for box in self.coords.values():box.setValue(0)
        env=self.atmosphere()
        self.zone_setup.setEnabled(self.zone.currentIndex()>0)
        self.zone_delete.setEnabled(self.zone.currentIndex()>0)
        for k,v in self.values.items():
            if k in env:v.setValue(env[k])
            elif l and k in l:v.setValue(l[k])
        swatch(self.fog,env['fog'])
        swatch(self.sky,env['sky'])
        self.quality.setCurrentIndex((0,8,16,32).index(env['steps']))
        self.noise_mode.setCurrentIndex(int(env['moving_noise']))
        self.syncing = False

    def show_bars(self,on):
        for k in ('bar_count','bar_y','bar_height'):self.rows[k].setVisible(on)

    def changed(self):
        self.dirty = True
        self.bake_state()
        if self.view.game and self.scrubbing:self.view.settle.start(180)
        self.view.update()

    def temperature(self):
        if not self.current():return
        value,ok=QInputDialog.getInt(self,'Цвет света','Температура, K',3200,1000,40000,50)
        if not ok:return
        t=value/100
        r=255 if t<=66 else 329.6987*(t-60)**(-.1332048)
        g=99.4708*np.log(t)-161.1196 if t<=66 else 288.1222*(t-60)**(-.0755148)
        b=255 if t>=66 else 0 if t<=19 else 138.5177*np.log(t-10)-305.0448
        self.edit('color','#'+''.join(f'{round(c):02x}' for c in np.clip([r,g,b],0,255)))
        self.select(self.list.currentRow())

    def bake_state(self):
        if self.render:return
        text='Запечь тени…'
        if self.p and self.p.get('bake'):
            text='Тени · '+self.p['bake']['quality'] if bake.active(self.p) else 'Обновить тени…'
        self.bake_button.setText(text)

    def forget_bake(self):
        if self.p and self.p['bake']:
            self.record()
            self.p['bake']=None
            self.changed()

    def start_bake(self):
        if self.render:
            self.render.requestInterruption()
            return
        if self.job or not self.p:return
        exe=self.settings.value('blender',bake.executable())
        if not exe or not Path(exe).is_file():
            exe=QFileDialog.getOpenFileName(self,'Выберите Blender 5.0','','Blender (blender.exe)')[0]
            if not exe:return
            self.settings.setValue('blender',exe)
        options=[q+' · '+device for q in bake.PRESETS for device in ('GPU','CPU')]
        choice,ok=QInputDialog.getItem(self,'Тени и отражения','Качество и устройство Cycles',options,0,False)
        if not ok:return
        self.bake_button.setText('Отменить расчёт')
        self.stop_bake.setEnabled(True)
        self.notify('Подготовка снимка для Blender…')
        self.render=job=RenderJob(self)
        job.exe=exe
        job.quality,device=choice.split(' · ')
        job.gpu=device=='GPU'
        job.project=self.p
        job.row=deepcopy(lighting.location(self.p))
        job.data=self.view.data
        job.stage.connect(self.notify)
        job.finished.connect(self.bake_done)
        job.start()

    def bake_done(self):
        job,self.render=self.render,None
        job.deleteLater()
        self.stop_bake.setEnabled(False)
        self.bake_state()
        if job.isInterruptionRequested() or isinstance(job.result,InterruptedError):return self.notify('Расчёт отменён')
        if isinstance(job.result,Exception):return self.error(job.result)
        result,cached=job.result
        if job.project is not self.p or result['signature']!=bake.signature(self.p):
            return self.notify('Сцена изменилась. Старый расчёт сохранён в кеше.')
        self.record()
        self.p['bake']=result
        self.changed()
        self.notify(('Кеш' if cached else 'Cycles')+f" · {result['device']} · {result['faces']} граней")

    def edit(self,k,v,env=False):
        target = self.atmosphere() if env else self.current()
        if self.syncing or not target or (not env and self.locked()):return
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
        if k=='bars':self.show_bars(v)
        if k in ('name','color','enabled','visible'):self.sync_row()
        self.changed()

    def coordinate(self,k,i,v):
        if not self.syncing and self.current() and not self.locked():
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
        target = self.atmosphere() if env else self.current()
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
        if self.view.handles.index<=-2:
            hints['scale']='B   Радиус сферы   ·   Тяните жёлтые квадраты   ·   Ctrl — шаг ¼'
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
            item=self.object_items[index]
            if self.objects.currentItem() is not item:self.objects.setCurrentItem(item)
            self.objects.scrollToItem(item)
            self.detail.setText(self.view.data[2][index][0]+'\n'+ '   '.join(f'{v:.2f}' for v in np.add(pos,self.p['bounds'][:3])))
        self.view.update()

    def choose_surface(self):
        if self.job:return
        if not self.p or not self.p['surfaces']:return self.notify('Выберите объект в геометрии двойным кликом')
        surfaces=self.p['surfaces']
        names=[s['name']+' · '+key for key,s in surfaces.items()]
        name,ok=QInputDialog.getItem(self,'Материалы локации','Объект',names,0,False)
        if not ok:return
        key=list(surfaces)[names.index(name)]
        objects=self.view.data[2]
        if key not in objects.ids:
            if QMessageBox.question(self,'Материал','Объект не найден. Удалить настройку?')==QMessageBox.Yes:
                self.record()
                del surfaces[key]
                self.changed()
            return
        i=objects.ids.index(key)
        self.place=None
        self.pick(i,objects[i][1])
        self.edit_surface()

    def paint_sprite(self,all_textures=False):
        try:painter.edit(self,all_textures)
        except Exception as exc:self.error(exc)

    def copy_material(self):
        if not self.p or self.view.selected<0:return self.notify('Выберите объект с материалом')
        key=self.view.data[2].ids[self.view.selected]
        material=self.p['surfaces'].get(key)
        if not material:return self.notify('У выбранного объекта нет настроенного материала')
        self.material_copy={k:v for k,v in material.items() if k not in ('name','box')}
        self.notify('Материал скопирован. Выделите объекты с Ctrl в дереве геометрии.')

    def paste_material(self):
        if not self.p or self.job:return
        if not hasattr(self,'material_copy'):return self.notify('Сначала скопируйте материал')
        objects=self.view.data[2]
        indices=[item.data(0,Qt.UserRole) for item in self.objects.selectedItems() if not item.isHidden()]
        targets={objects.ids[i]:objects[i][0] for i in indices if i is not None and objects.ids[i]}
        if not targets:return self.notify('Выберите объекты в дереве геометрии')
        boxes=objects.surface_boxes(self.view.data[0],targets)
        if not boxes:return
        self.record()
        for key,box in boxes.items():
            self.p['surfaces'].pop(key,None)
            self.p['surfaces'][key]=dict(self.material_copy,name=targets[key],box=box)
        self.changed()
        self.notify(f'Материал нанесён на объекты: {len(boxes)} · Ctrl+Z для отмены')

    def edit_surface(self):
        if not self.p or self.job or self.view.selected<0:return self.notify('Выберите объект в 3D или в дереве')
        mesh,_,objects=self.view.data[:3]
        index=self.view.selected
        key=objects.ids[index]
        if not key:return self.notify('У объекта нет постоянного идентификатора')
        points=mesh[mesh[:,0,6]==index,:,:3].reshape(-1,3)
        if not len(points):return self.notify('У объекта нет видимых поверхностей')
        box=np.concatenate([points.min(0),points.max(0)]).tolist()
        original=self.p['surfaces']
        value=dict(name=objects[index][0],tint='#ffffff',glow=0.,shine=0.,roughness=.5)
        value.update(original.get(key,{}))
        value['box']=box
        draft={k:v for k,v in original.items() if k!=key}
        draft[key]=value
        dialog=QDialog(self)
        dialog.setWindowTitle('Материал · '+value['name'])
        dialog.setMinimumWidth(360)
        layout=QVBoxLayout(dialog)
        label(layout,'Материал поверхности','heading')
        bounds=np.array(box).reshape(2,3)+self.p['bounds'][:3]
        label(layout,' → '.join(' / '.join(f'{v:.3f}' for v in xyz) for xyz in bounds))
        note=label(layout,'В ZIP настройка действует на все поверхности в этой рамке. При пересечении приоритет у последней правки.')
        note.setWordWrap(True)
        def change(k,v):
            value[k]=v
            if self.view.game:self.view.settle.start(180)
            self.view.update()
        def pick_color():
            picker=Picker(value['tint'],dialog)
            if picker.exec():
                change('tint',picker.value)
                swatch(tint,picker.value)
        tint=button(layout,'',pick_color,'hex')
        tint.setToolTip('Оттенок поверхности')
        swatch(tint,value['tint'])
        finish=QComboBox()
        finish.addItems(list(lighting.FINISHES))
        finish.setCurrentIndex(list(lighting.FINISHES).index(value.get('finish','Обычный')))
        layout.addWidget(finish)
        fields=[]
        for k,name,maximum in [('glow','Свечение',8),('shine','Сила блика',2),('roughness','Шероховатость',1)]:
            r=row(layout)
            label(r,name).setFixedWidth(116)
            slider=Track()
            slider.setRange(0,maximum*100)
            field=spin(0,maximum,.01,lambda v,param=k:change(param,v))
            fields.append(field)
            field.setFixedWidth(76)
            slider.setValue(round(value[k]*100))
            field.setValue(value[k])
            slider.valueChanged.connect(lambda v,f=field:f.setValue(v/100))
            field.valueChanged.connect(lambda v,s=slider:s.setValue(round(v*100)))
            r.addWidget(slider,1)
            r.addWidget(field)
        def set_finish(index):
            name=list(lighting.FINISHES)[index]
            change('finish',name)
            for field,v in zip(fields,lighting.FINISHES[name]):field.setValue(v)
        finish.activated.connect(set_finish)
        library=row(layout)
        saved=QComboBox()
        saved.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        library.addWidget(saved,1)
        presets=json.loads(self.settings.value('materialPresets','{}'))
        def refresh_presets():
            saved.clear()
            saved.addItems(['Мои материалы',*presets])
        def save_preset():
            name,ok=QInputDialog.getText(dialog,'Материал','Название')
            name=name.strip()
            if not ok or not name:return
            presets[name]={k:value.get(k,'Обычный') for k in ('finish','tint','glow','shine','roughness')}
            self.settings.setValue('materialPresets',json.dumps(presets,ensure_ascii=False))
            refresh_presets()
        def apply_preset(index):
            if index<1:return
            preset=list(presets.values())[index-1]
            change('finish',preset['finish'])
            finish.setCurrentIndex(list(lighting.FINISHES).index(preset['finish']))
            change('tint',preset['tint'])
            swatch(tint,preset['tint'])
            for field,key in zip(fields,('glow','shine','roughness')):field.setValue(preset[key])
        refresh_presets()
        saved.activated.connect(apply_preset)
        button(library,'Сохранить…',save_preset)
        actions=QHBoxLayout()
        layout.addLayout(actions)
        button(actions,'Сбросить',lambda:dialog.done(2))
        actions.addStretch()
        button(actions,'Отмена',dialog.reject)
        button(actions,'Применить',dialog.accept,'gold')
        dialog.adjustSize()
        pos=self.side.mapToGlobal(self.side.rect().topLeft())
        screen=self.screen().availableGeometry()
        pos.setX(min(pos.x(),screen.right()-dialog.width()-12))
        pos.setY(min(pos.y(),screen.bottom()-dialog.height()-36))
        dialog.move(pos)
        self.view.selected=-1
        self.view.surface_preview=draft
        self.view.update()
        try:result=dialog.exec()
        finally:
            self.view.surface_preview=None
            self.view.selected=index
            self.view.update()
            dialog.deleteLater()
        if result==2:draft.pop(key)
        if result and list(draft.items())!=list(original.items()):
            self.record()
            self.p['surfaces']=draft
            self.changed()

    def diagnostics(self):
        if not self.p:return
        mesh,images,objects,stats,issues=self.view.data
        details=[f'{len(mesh):,} граней · {len(images)} текстур · {len(objects)} объектов',
                 f'Скрытых граней: {stats["buried"]} · Анимаций: {len(objects.animations)} · Карт свечения: {len(objects.emissive)}',
                 f'Геометрия и пиксели в памяти: {(mesh.nbytes+images.nbytes)/2**20:.1f} МБ',
                 f'Активных источников и зон: {len(sequence.active(self.p))}',
                 f'Ключи света: {sum(len(l.get("keys",[])) for l in sequence.active(self.p))}']
        if not lighting.can_interpolate(self.p):
            details.append('ZIP: Баланс · для бликов материалов нужны нормали поверхности')
        elif self.fast_zip.isChecked():
            details.append('ZIP: приоритет FPS · свет по вершинам')
        else:
            details.append('ZIP: Баланс · свет по пикселям')
        try:
            stats,warnings=lighting.budget(self.p,self.fast_zip.isChecked())
            details.extend(stats+warnings)
        except ValueError as exc:details.append(str(exc))
        if self.view.selected>=0:
            i=self.view.selected
            details.extend([objects[i][0],objects.ids[i] or 'Без UUID',objects.materials[i]])
        details.extend(f'{key}: {count}' for key,count in issues.items())
        QMessageBox.information(self,'Диагностика сцены','\n'.join(details))

    def attach(self):
        if self.locked():return
        if not self.current() or self.view.selected<0:return self.notify('Выберите источник, затем объект в 3D')
        objects=self.view.data[2]
        i=self.view.selected
        if not objects.ids[i]:return self.notify('У объекта нет постоянного идентификатора')
        self.record()
        self.current().update(anchor=objects.ids[i],anchor_center=objects[i][1].copy())
        self.changed()
        self.notify('Привязка к '+objects[i][0]+' · обновление при чтении мира')

    def detach(self):
        if self.locked():return
        if self.current() and self.current().get('anchor'):
            self.record()
            for key in ('anchor','anchor_center'):self.current().pop(key)
            self.changed()
            self.notify('Привязка снята')

    def detect_window(self):
        if not self.p or self.view.selected<0:return self.notify('Сначала выберите стекло в 3D')
        try:center,axis,w,h=self.view.data[2].window(self.view.selected)
        except ValueError as exc:return self.notify(str(exc))
        target=center.copy()
        target[axis]+=1 if self.view.basis()[0][axis]>=center[axis] else -1
        self.add(2,lighting.light(2,center,target,width=w,height=h))

    def build_tree(self,objects):
        self.objects.clear()
        self.object_items=[]
        roots=[QTreeWidgetItem(self.objects,[text]) for text in ('Блоки','Display и мебель')]
        nodes={}
        for i,(name,_,display) in enumerate(objects):
            item=QTreeWidgetItem([name])
            item.setData(0,Qt.UserRole,i)
            item.setToolTip(0,objects.materials[i][:250])
            self.object_items.append(item)
            if display and objects.ids[i]:nodes[objects.ids[i]]=item
        groups={}
        for i,(name,_,display) in enumerate(objects):
            item=self.object_items[i]
            if display:
                parent=objects.parents.get(objects.ids[i])
                if parent and parent not in nodes:
                    nodes[parent]=QTreeWidgetItem(roots[1],['Группа '+parent[:8]])
                owner=nodes.get(parent,roots[1])
                if owner is item:owner=roots[1]
            else:
                if name not in groups:groups[name]=QTreeWidgetItem(roots[0],[name])
                owner=groups[name]
                item.setText(0,objects.ids[i].split(':')[-1])
            owner.addChild(item)
        for group in groups.values():group.setText(0,f'{group.text(0)}  ·  {group.childCount()}')
        for root in roots:root.setExpanded(True)

    def focus_object(self,item):
        i=item.data(0,Qt.UserRole)
        if i is None:
            item.setExpanded(not item.isExpanded())
            return
        pos = self.view.data[2][i][1]
        self.place = None
        self.pick(i,pos)
        self.view.aim(pos)

    def filter(self,text):
        needle=text.strip().casefold()
        root=self.objects.invisibleRootItem()
        queue=[root]
        for item in queue:
            queue.extend(item.child(i) for i in range(item.childCount()))
        for item in reversed(queue[1:]):
            i=item.data(0,Qt.UserRole)
            words=item.text(0)
            if i is not None:words+=' '+self.view.data[2][i][0]+' '+self.view.data[2].materials[i]
            visible=not needle or needle in words.casefold() or any(
                not item.child(j).isHidden() for j in range(item.childCount()))
            item.setHidden(not visible)
            if needle and visible:item.setExpanded(True)

    def add(self,kind,copy=None):
        if not self.p:return
        lights = self.p['lights']
        eye,f,*_ = self.view.basis()
        self.record()
        lights.append(copy or lighting.light(kind,eye+f,eye+f*3))
        self.refresh(len(lights)-1)
        self.pick_light(len(lights)-1)
        self.mode('pos')
        self.changed()

    def duplicate(self):
        if self.view.handles.drag:return
        if self.view.handles.index<=-2:return self.add_zone(copy_selected=True)
        if self.current() and not self.locked():
            new=deepcopy(self.current())
            new['name']+=' · копия'
            for key in ('pos','target'):new[key][0]+=.25
            self.add(new['kind'],new)

    def remove(self):
        if self.view.handles.drag:return
        if self.view.handles.index<=-2:return self.delete_zone()
        if self.current() and not self.locked():
            self.record()
            i = self.list.currentRow()
            self.p['lights'].pop(i)
            self.refresh(i)
            self.changed()

    def aim(self):
        if self.view.handles.index<=-2:
            self.view.aim(self.p['spheres'][self.zone.currentIndex()-1]['pos'])
            self.view.setFocus()
            return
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

    def game_preview(self,_):
        enabled=self.game_action.isChecked()
        self.view.fast=self.fast_zip.isChecked()
        self.view.game=enabled
        self.game_button.setChecked(enabled)
        if enabled and not self.view.lit:self.lit_button.click()
        self.game_button.setText('Minecraft · F8' if enabled else 'Как в Minecraft · F8')
        self.view.update()

    def preview(self,enabled):
        if not enabled:self.game_action.setChecked(False)
        self.view.lit = enabled
        self.view.update()

    def error(self,exc):
        QMessageBox.warning(self,'LumenCraft Studio',str(exc))

    def open(self):
        if self.job:return
        name = QFileDialog.getOpenFileName(self,'Проект',str(ROOT),'LumenCraft (*.lumen)')[0]
        if not name or not self.confirm():return
        self.read_project(name)

    def read_project(self,name,recover=False):
        try:
            p = json.loads(Path(name).read_text('utf8'))
            lighting.migrate(p)
            path=None if recover else Path(name)
            if p['packs']:
                dialog=Assembly(self,p)
                if not dialog.exec():return
                self.load(dialog.p,path,recover or dialog.p!=p)
            else:self.load(p,path,recover)
        except Exception as exc:self.error(exc)

    def save(self,as_new=False):
        if not self.p or self.job:return
        dest = self.path
        if not dest or as_new:
            name = QFileDialog.getSaveFileName(self,'Сохранить проект',str(ROOT/'Сцена.lumen'),'LumenCraft (*.lumen)')[0]
            if not name:return
            dest = Path(name)
        try:
            store(dest,self.p)
            self.path,self.dirty = dest,False
            self.remember()
            self.recovery.unlink(missing_ok=True)
            self.notify('Сохранено: '+str(dest))
        except Exception as exc:self.error(exc)

    def install_pack(self):
        if not self.p:return
        profile=Path(self.p['world']).parent.parent
        folder=QFileDialog.getExistingDirectory(self,'Папка resourcepacks',str(profile/'resourcepacks'))
        if folder:self.build_pack(Path(folder)/'LumenCraft.zip')

    def copy_world(self):
        if not self.p:return
        source=Path(self.p['world']).resolve()
        folder=QFileDialog.getExistingDirectory(self,'Куда скопировать закрытый мир?',str(source.parent))
        if not folder:return
        dest=Path(folder).resolve()/(source.name+' - LumenCraft')
        try:
            if dest.exists() or source in dest.parents:raise ValueError('Нужна новая папка вне исходного мира')
            if not (source/'level.dat').is_file():raise ValueError('Нет level.dat')
            shutil.copytree(source,dest,symlinks=True,ignore=shutil.ignore_patterns('session.lock'))
            if (dest/'resources.zip').is_symlink():raise ValueError('resources.zip — символическая ссылка')
            self.build_pack(dest/'resources.zip')
        except Exception as exc:self.error(exc)

    def play_test(self):
        if not self.ready() or self.render:return
        if self.preview_process is not None:return self.notify('Тест Minecraft уже запущен.')
        try:
            args=playtest.runtime()
            sandbox=TemporaryDirectory(prefix='LumenCraft-',ignore_cleanup_errors=True)
            root=Path(sandbox.name)
            packs=root/'resourcepacks'
            packs.mkdir()
            try:
                if not self.build_pack(packs/'Scene.zip',root):return
                self.preview_process=playtest.launch(root,args)
                self.sandbox=sandbox
            finally:
                if self.preview_process is None:sandbox.cleanup()
            self.preview_status=''
            self.preview_timer.start(1200)
            self.notify('Minecraft 26.4 · запуск на временной копии мира…')
        except Exception as exc:self.error(exc)

    def check_preview(self):
        code=self.preview_process.poll()
        log=Path(self.sandbox.name)/'run.log'
        try:
            text=log.read_text('utf8',errors='replace')
            status=playtest.diagnose(text,code)
            if status!=self.preview_status or code is not None:
                self.preview_status=status
                self.notify(status)
                STORAGE.mkdir(exist_ok=True,parents=True)
                (STORAGE/'minecraft.log').write_text(status+'\n\n'+text,'utf8')
        except OSError as exc:self.notify(str(exc))
        if code is not None:
            self.preview_timer.stop()
            self.preview_process=None
            self.sandbox.cleanup()
            QMessageBox.information(self,'Minecraft 26.4',self.preview_status+'\nФайл → Журнал проверки Minecraft')

    def preview_log(self):
        path=STORAGE/'minecraft.log'
        if not path.exists():return self.notify('Сначала запустите проверку через F9.')
        try:os.startfile(path)
        except OSError as exc:self.error(exc)

    def build_pack(self,path,sandbox=None):
        solo=[r['title'] for r in lighting.locations(self.p) if r.get('solo') is not None]
        if solo and QMessageBox.question(self,'Соло','Будет экспортирован только изолированный слой в локациях: '
                +', '.join(solo)+'. Продолжить?')!=QMessageBox.Yes:return
        try:stats,warnings=lighting.budget(self.p,self.fast_zip.isChecked())
        except ValueError as exc:return self.error(exc)
        if warnings and QMessageBox.question(self,'Нагрузка на видеокарту',
                '\n'.join(stats+warnings)+'\nПродолжить сборку?')!=QMessageBox.Yes:return
        stale=[row['title'] for row in lighting.locations(self.p) if row['bake'] and not bake.active(row)]
        if stale and QMessageBox.question(self,'Обновите тени','Продолжить без запекания для: '
                +', '.join(stale)+'?')!=QMessageBox.Yes:return
        dialog=QProgressDialog('Сборка и проверка ZIP…','Отменить',0,100,self)
        dialog.setMinimumDuration(0)
        dialog.setWindowTitle('LumenCraft Studio')
        job=ExportJob(self)
        if sandbox:
            dialog.setLabelText('Копирование мира и сборка тестового ZIP…')
            job.sandbox=sandbox
        job.project,job.jar,job.path=deepcopy(self.p),self.jar,path
        job.fast=self.fast_zip.isChecked() and lighting.can_interpolate(self.p)
        job.progress.connect(dialog.setValue)
        job.finished.connect(dialog.accept)
        dialog.canceled.connect(job.requestInterruption)
        job.start()
        accepted=dialog.exec()
        if not accepted:job.requestInterruption()
        job.wait()
        dialog.deleteLater()
        job.deleteLater()
        if isinstance(job.result,InterruptedError):return self.notify('Сборка отменена')
        if job.result:return self.error(job.result)
        if sandbox and not accepted:return
        self.notify(('Приоритет FPS' if job.fast else 'Баланс')+' · Собран ресурс-пак: '+str(path))
        return True

    def export(self):
        if not self.p:return
        name = QFileDialog.getSaveFileName(self,'Собрать ресурс-пак',str(ROOT/'LumenCraft.zip'),'ZIP (*.zip)')[0]
        if name:self.build_pack(Path(name))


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
    QTimer.singleShot(0,lambda:studio.start(True))
    sys.exit(application.exec())
