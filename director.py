"""Scene variants, light layers, animation transport and named layouts."""
from copy import deepcopy
import time

from PySide6.QtCore import QTimer,Qt
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QPushButton,QLabel,
    QComboBox,QCheckBox,QInputDialog,QMessageBox,QWidget,QSizePolicy,QScrollArea)

import lighting,sequence
from controls import Track,Picker,swatch,Number


def action(layout,text,callback):
    b=QPushButton(text)
    layout.addWidget(b)
    b.clicked.connect(callback)
    return b


class Director:
    def sync_zone(self):
        sphere=self.p['spheres'][self.zone.currentIndex()-1]
        for k,box in self.zone_boxes.items():
            blocked=box.blockSignals(True)
            box.setValue(sphere.get(k,0.)*(100 if k=='fade' else 1))
            box.blockSignals(blocked)

    def edit_zone(self,key,value):
        if self.syncing or not self.p or self.zone.currentIndex()<1:return
        self.record()
        self.p['spheres'][self.zone.currentIndex()-1][key]=value/100 if key=='fade' else value
        self.changed()

    def atmosphere(self):
        i=self.zone.currentIndex()-1
        return self.p['spheres'][i]['env'] if self.p and 0<=i<len(self.p['spheres']) else self.p

    def add_zone(self,*,copy_selected=False):
        if not self.ready():return
        self.record()
        zones=self.p['spheres']
        env={k:self.atmosphere()[k] for k in lighting.ATMOS}
        if copy_selected:
            zone=deepcopy(zones[self.zone.currentIndex()-1])
            zone['name']+=' · копия'
            zone['pos'][0]+=.25
        else:zone=dict(name=f'Сфера {len(zones)+1}',enabled=True,pos=self.p['camera'][:3],radius=3.,fade=0.,env=env)
        zones.append(zone)
        self.zone.addItem(zones[-1]['name'])
        self.zone.setCurrentIndex(len(zones))
        self.tabs.setCurrentIndex(2)
        self.select(self.list.currentRow())
        self.mode('pos')
        self.changed()
        self.notify('G — переместить сферу · B — изменить радиус · 0% — мгновенный переход')

    def delete_zone(self):
        if not self.ready() or self.zone.currentIndex()<1:return
        self.record()
        self.p['spheres'].pop(self.zone.currentIndex()-1)
        self.refresh(self.list.currentRow())
        self.changed()

    def configure_zone(self):
        if not self.ready() or self.zone.currentIndex()<1:return
        from PySide6.QtWidgets import QLineEdit
        index=self.zone.currentIndex()
        sphere=self.p['spheres'][index-1]
        dialog=QDialog(self)
        dialog.setWindowTitle('Сфера окружения')
        layout=QVBoxLayout(dialog)
        title=QLineEdit(sphere['name'])
        layout.addWidget(title)
        enabled=QCheckBox('Включена')
        enabled.setChecked(sphere['enabled'])
        layout.addWidget(enabled)
        fields=[]
        bounds=self.p['bounds']
        for i,key in enumerate(('X','Y','Z','Радиус, блоки')):
            line=QHBoxLayout()
            layout.addLayout(line)
            line.addWidget(QLabel(key))
            box=Number()
            box.setRange(*((.05,256) if i==3 else (-30001000,30001000)))
            box.setDecimals(3)
            box.setSingleStep(.1)
            box.setValue(sphere['radius'] if i==3 else bounds[i]+sphere['pos'][i])
            fields.append(box)
            line.addWidget(box)
        def center():
            for i in range(3):fields[i].setValue(bounds[i]+self.p['camera'][i])
        action(layout,'Перенести к камере',center)
        action(layout,'Применить',dialog.accept)
        if dialog.exec():
            self.record()
            sphere.update(name=title.text().strip() or sphere['name'],enabled=enabled.isChecked(),
                          pos=[fields[i].value()-bounds[i] for i in range(3)],radius=fields[3].value())
            self.zone.setItemText(index,sphere['name'])
            self.sync_zone()
            self.changed()

    def setup_director(self,center,lights):
        menu=self.menuBar().addMenu('Сцена')
        menu.addAction('Слои света…').triggered.connect(self.layer_dialog)
        menu.addAction('Сохранить вариант…').triggered.connect(self.save_variant)
        menu.addAction('Удалить вариант…').triggered.connect(self.delete_variant)
        menu.addAction('Сравнить с предыдущим · F7').triggered.connect(self.swap_variant)
        self.transport=menu.addAction('Ключевые кадры · F6')
        self.transport.setCheckable(True)
        self.transport.toggled.connect(self.show_tracks)
        QShortcut('F6',self,activated=self.transport.toggle)
        QShortcut('F7',self,activated=self.swap_variant)
        spaces=self.menuBar().addMenu('Рабочая область')
        spaces.addAction('Поменять панели местами').triggered.connect(lambda:self.move_panel(not self.panel_left))
        spaces.addAction('Сохранить раскладку…').triggered.connect(self.save_space)
        spaces.addAction('Открыть раскладку…').triggered.connect(self.open_space)
        spaces.addAction('Исходная раскладка').triggered.connect(self.reset_space)
        self.panel_left=False
        if self.settings.value('panelLeft',False,type=bool):
            self.move_panel(True)
            if self.settings.contains('columns'):self.body.restoreState(self.settings.value('columns'))
        bar=QHBoxLayout()
        lights.insertLayout(0,bar)
        self.layers_button=action(bar,'Слои',self.layer_dialog)
        self.variants=QComboBox()
        self.variants.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        self.variants.activated.connect(self.choose_variant)
        bar.addWidget(self.variants,1)
        action(bar,'+',self.save_variant).setToolTip('Сохранить вариант освещения')
        self.ab=action(bar,'A/B',self.swap_variant)
        self.ab.setToolTip('Предыдущий вариант · F7')
        self.ab.setEnabled(False)
        action(bar,'F6',self.transport.toggle).setToolTip('Ключевые кадры · F6')
        self.strip=QWidget()
        center.addWidget(self.strip)
        line=QHBoxLayout(self.strip)
        line.setContentsMargins(0,0,0,0)
        self.play_button=action(line,'Старт',self.toggle_play)
        self.play_button.setCheckable(True)
        self.clock=QLabel()
        self.clock.setFixedWidth(72)
        line.addWidget(self.clock)
        self.seek=Track()
        self.seek.setRange(0,sequence.PERIOD-1)
        self.seek.setToolTip('Цикл 12 секунд · щёлкните для перехода')
        self.seek.valueChanged.connect(self.seek_to)
        self.seek.sliderPressed.connect(self.pause)
        line.addWidget(self.seek,1)
        self.key_button=action(line,'+ Ключ',self.edit_key)
        self.key_button.setToolTip('Ключи заменяют базовые цвет и мощность на весь цикл. Удалите все ключи, чтобы вернуть базовый свет.')
        self.drop_key=action(line,'Удалить',self.remove_key)
        action(line,'×',self.transport.toggle)
        self.ticker=QTimer(self)
        self.ticker.setInterval(33)
        self.ticker.timeout.connect(self.advance)
        self.strip.hide()

    def ready(self):
        return self.p and not self.job and not self.view.handles.drag

    def locked(self):
        return sequence.locked(self.p,self.current())

    def update_director(self):
        self.layers_button.setText('Соло' if self.p['solo'] is not None else 'Слои')
        self.variants.clear()
        self.variants.addItems(['Варианты света',*self.p['variants']])
        self.ab.setEnabled(self.previous is not None)
        self.sync_keys()

    def layer_dialog(self):
        if not self.ready():return
        indices=[i.row() for i in self.list.selectedIndexes()]
        dialog=QDialog(self)
        dialog.setWindowTitle('Слои освещения')
        dialog.resize(510,340)
        outer=QVBoxLayout(dialog)
        outer.addWidget(QLabel(f'Выбрано источников: {len(indices)} · Соло действует и в ZIP'))
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        layers=self.p['layers']
        def rebuild():
            body=QWidget()
            stack=QVBoxLayout(body)
            for name in dict.fromkeys(['',*layers]):
                flags=layers.get(name,dict(on=True,locked=False))
                count=sum(l.get('layer','')==name for l in self.p['lights'])
                line=QHBoxLayout()
                stack.addLayout(line)
                title=QLabel(f'{name or "Без слоя"} · {count}')
                title.setTextFormat(Qt.PlainText)
                line.addWidget(title,1)
                for key,text in [('on','Свет'),('solo','Соло'),('locked','Замок')]:
                    check=QCheckBox(text)
                    check.setChecked(self.p['solo']==name if key=='solo' else flags[key])
                    check.clicked.connect(lambda on,k=key,n=name:modify(n,k,on))
                    line.addWidget(check)
                move=action(line,'Сюда',lambda _,n=name:modify(n,'assign'))
                move.setEnabled(bool(indices) and not flags['locked'])
                if name:action(line,'×',lambda _,n=name:modify(n,'remove')).setEnabled(not flags['locked'])
            stack.addStretch()
            scroll.setWidget(body)
        def modify(name,key,on=True):
            if key=='assign' and any(sequence.locked(self.p,self.p['lights'][i]) for i in indices):
                return QMessageBox.information(dialog,'Слои','Сначала снимите замок с выбранных источников.')
            self.record()
            if key=='remove':
                for l in self.p['lights']:
                    if l.get('layer')==name:l.pop('layer')
                if self.p['solo']==name:self.p['solo']=None
                del layers[name]
            elif key=='assign':
                for i in indices:self.p['lights'][i]['layer']=name
            else:
                flags=layers.setdefault(name,dict(on=True,locked=False))
                if key=='solo':self.p['solo']=name if on else None
                elif key!='create':flags[key]=on
            self.refresh(self.list.currentRow())
            for i in indices:self.list.item(i).setSelected(True)
            self.changed()
            QTimer.singleShot(0,rebuild)
        def create():
            name,ok=QInputDialog.getText(dialog,'Новый слой','Название')
            name=name.strip()
            if not ok or not name:return
            if name in layers:return QMessageBox.information(dialog,'Слои','Такой слой уже есть.')
            modify(name,'create')
        line=QHBoxLayout()
        outer.addLayout(line)
        action(line,'+ Новый слой',create)
        line.addStretch()
        action(line,'Готово',dialog.accept)
        rebuild()
        dialog.exec()

    def look(self):
        return deepcopy({k:self.p[k] for k in lighting.LOOK_FIELDS})

    def save_variant(self):
        if not self.ready():return
        name,ok=QInputDialog.getText(self,'Вариант освещения','Название снимка')
        name=name.strip()
        if not ok or not name:return
        if name in self.p['variants'] and QMessageBox.question(self,'Варианты','Обновить этот вариант?')!=QMessageBox.Yes:return
        self.record()
        self.p['variants'][name]=self.look()
        self.update_director()
        self.changed()
        self.notify('Сохранён вариант: '+name)

    def delete_variant(self):
        if not self.ready() or not self.p['variants']:return
        name,ok=QInputDialog.getItem(self,'Варианты','Удалить снимок',list(self.p['variants']),0,False)
        if ok:
            self.record()
            del self.p['variants'][name]
            self.update_director()
            self.changed()

    def choose_variant(self,index):
        if not self.ready() or index<1:return
        name=list(self.p['variants'])[index-1]
        self.swap_variant(self.p['variants'][name])
        self.notify('Применён вариант: '+name+' · F7 — сравнить')

    def swap_variant(self,state=None):
        if not self.ready():return
        if not isinstance(state,dict):state=self.previous
        if state is None:return self.notify('Сначала выберите сохранённый вариант')
        self.record()
        self.previous=self.look()
        self.p.update(deepcopy(state))
        self.refresh(max(0,self.list.currentRow()))
        self.changed()

    def show_tracks(self,on):
        self.pause()
        self.strip.setVisible(on)
        self.view.playhead=self.seek.value()/10 if on else None
        self.sync_keys()
        self.view.update()

    def sync_keys(self):
        lamp=self.current()
        tick=self.seek.value()
        self.seek.markers=[k[0] for k in lamp.get('keys',[])] if lamp else []
        self.seek.update()
        self.clock.setText(f'{tick/10:.1f} / 12 с')
        found=tick in self.seek.markers
        self.key_button.setText('Править' if found else '+ Ключ')
        self.key_button.setEnabled(bool(lamp) and not self.locked())
        self.drop_key.setEnabled(found and not self.locked())

    def pause(self):
        self.ticker.stop()
        if self.transport.isChecked():
            self.view.playhead=self.seek.value()/10
            self.view.update()
        self.play_button.setChecked(False)
        self.play_button.setText('Старт')

    def toggle_play(self,on):
        if not on:return self.pause()
        self.play_button.setText('Пауза')
        self.started=time.monotonic()-self.seek.value()/10
        self.ticker.start()

    def advance(self):
        seconds=(time.monotonic()-self.started)%(sequence.PERIOD/10)
        self.seek.blockSignals(True)
        self.seek.setValue(int(seconds*10))
        self.seek.blockSignals(False)
        self.sync_keys()
        self.view.playhead=seconds
        self.view.update()

    def seek_to(self,tick):
        self.pause()
        self.view.playhead=tick/10
        self.sync_keys()
        self.view.update()

    def edit_key(self):
        lamp=self.current()
        if not self.ready() or not lamp or self.locked():return
        self.pause()
        tick=self.seek.value()
        color,power=lamp['color'],lamp['power']
        if lamp.get('keys'):
            r,g,b,power=sequence.sample(lamp['keys'],tick/10)
            color='#'+''.join(f'{round(x*255):02x}' for x in (r,g,b))
        dialog=QDialog(self)
        dialog.setWindowTitle(f'{lamp["name"]} · {tick/10:.1f} с')
        layout=QVBoxLayout(dialog)
        line=QHBoxLayout()
        layout.addLayout(line)
        def choose():
            nonlocal color
            picker=Picker(color,dialog)
            if picker.exec():
                color=picker.value
                swatch(tint,color)
        tint=action(line,'',choose)
        swatch(tint,color)
        line.addWidget(QLabel('Мощность'))
        field=Number()
        field.setRange(0,25)
        field.setDecimals(3)
        field.setSingleStep(.1)
        field.setValue(power)
        line.addWidget(field)
        action(layout,'Записать ключ',dialog.accept)
        if dialog.exec():self.write_key([tick,color,field.value()])

    def remove_key(self):
        self.write_key(None)

    def write_key(self,key):
        if not self.ready() or not self.current() or self.locked():return
        self.pause()
        lamp=self.current()
        tick=self.seek.value()
        keys=[k for k in lamp.get('keys',[]) if k[0]!=tick]
        if key:keys.append(key)
        self.record()
        if keys:lamp['keys']=sorted(keys)
        else:lamp.pop('keys',None)
        self.seek_to(tick)
        self.sync_row()
        self.changed()

    def move_panel(self,left):
        if self.panel_left==left:return
        sizes=self.body.sizes()
        self.body.insertWidget(0 if left else 1,self.side)
        self.panel_left=left
        self.body.setSizes(sizes[::-1])
        self.coordinate_layout()

    def save_space(self):
        name,ok=QInputDialog.getText(self,'Рабочая область','Имя раскладки')
        name=name.strip()
        if not ok or not name or '/' in name or '\\' in name:return
        names=self.settings.value('spaces',[],type=list)
        if name not in names:self.settings.setValue('spaces',names+[name])
        for key,value in [('left',self.panel_left),('columns',self.body.saveState()),('panels',self.side.saveState()),
                          ('tab',self.tabs.currentIndex()),('tracks',self.transport.isChecked())]:
            self.settings.setValue('space/'+name+'/'+key,value)
        self.notify('Раскладка сохранена: '+name)

    def open_space(self):
        names=self.settings.value('spaces',[],type=list)
        if not names:return self.notify('Сначала сохраните раскладку')
        name,ok=QInputDialog.getItem(self,'Рабочая область','Открыть',names,0,False)
        if not ok:return
        prefix='space/'+name+'/'
        self.move_panel(self.settings.value(prefix+'left',False,type=bool))
        self.body.restoreState(self.settings.value(prefix+'columns'))
        self.side.restoreState(self.settings.value(prefix+'panels'))
        self.tabs.setCurrentIndex(self.settings.value(prefix+'tab',0,type=int))
        self.transport.setChecked(self.settings.value(prefix+'tracks',False,type=bool))
        self.coordinate_layout()

    def reset_space(self):
        self.move_panel(False)
        self.body.setSizes([1030,372])
        self.side.setSizes([192,510])
        self.tabs.setCurrentIndex(0)
        self.transport.setChecked(False)
        self.coordinate_layout()
