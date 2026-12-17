"""Exercise layer controls, keyed lighting, A/B and layouts on a real viewport."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from PySide6.QtCore import QSettings,QTimer
from PySide6.QtWidgets import QInputDialog,QPushButton,QCheckBox
from main import Studio,app
import bake,lighting,locations,sequence,world


def run():
    try:
        p=s.p
        s.pick_light(0)
        assert s.layers_button.isVisible()
        original=bake.signature(p)
        def click(dialog,kind,text):
            next(w for w in dialog.findChildren(kind) if w.text()==text and w.isVisible()).click()
            a.processEvents()
        def layers():
            dialog=a.activeModalWidget()
            try:
                with patch.object(QInputDialog,'getText',return_value=('Окна',True)):
                    click(dialog,QPushButton,'+ Новый слой')
                buttons=[w for w in dialog.findChildren(QPushButton) if w.text()=='Сюда']
                buttons[-1].click()
                a.processEvents()
                assert s.current()['layer']=='Окна'
                for text in ('Замок','Соло'):
                    [w for w in dialog.findChildren(QCheckBox) if w.text()==text][-1].click()
                    a.processEvents()
            finally:dialog.accept()
        QTimer.singleShot(60,layers)
        s.layers_button.click()
        assert s.locked() and p['solo']=='Окна' and len(sequence.active(p))==1
        assert 0 not in s.view.handles.layout_points()[0]
        before=s.look()
        s.remove()
        s.duplicate()
        s.edit('power',10)
        s.batch('enabled',False)
        assert before==s.look()
        s.undo()
        s.undo()
        assert not s.locked() and bake.signature(p)==original
        with patch.object(QInputDialog,'getText',return_value=('День',True)):s.save_variant()
        s.transport.setChecked(True)
        s.game_action.setChecked(True)
        for tick,color,power in [(20,'#ff0000',4),(80,'#0000ff',0)]:
            s.seek.setValue(tick)
            s.write_key([tick,color,power])
        keys=s.current()['keys']
        assert sequence.sample(keys,5)==sequence.sample(keys,11)==[.5,0,.5,2.]
        assert bake.signature(p)==original
        for fast in (True,False):
            s.fast_zip.setChecked(fast)
            s.seek.setValue(20)
            red=s.view.grabFramebuffer()
            s.seek.setValue(80)
            assert red!=s.view.grabFramebuffer() and not s.view.game_error,s.view.game_error
            dest=tmp/'track.zip'
            lighting.export(p,s.jar,dest,fast=fast)
            assert locations.read(dest)[0]==lighting.locations(p)
            with ZipFile(dest) as pack:
                frag=pack.read('assets/minecraft/shaders/core/terrain.fsh')
                assert b'lcTrack0_0' in frag and b'beam0.rgb' in frag
        s.remove_key()
        s.undo()
        assert s.current()['keys']==keys
        camera=p['camera'].copy()
        s.choose_variant(1)
        assert not s.current().get('keys')
        s.ab.click()
        assert p['camera']==camera and s.current()['keys']==keys
        s.move_panel(True)
        s.tabs.setCurrentIndex(2)
        with patch.object(QInputDialog,'getText',return_value=('Кино',True)):s.save_space()
        s.reset_space()
        with patch.object(QInputDialog,'getItem',return_value=('Кино',True)):s.open_space()
        assert s.body.widget(0) is s.side and s.tabs.currentIndex()==2 and s.transport.isChecked()
        s.reset_space()
        assert s.body.widget(1) is s.side and s.view.playhead is None
        s.pick_light(len(p['lights'])-1)
        s.transport.setChecked(True)
        s.seek.setValue(65)
        s.load(lighting.project(world.SAMPLE,world.BOUNDS))
        s.job.finished.connect(lambda:QTimer.singleShot(100,loaded))
    except Exception:
        a.exit(1)
        raise


def loaded():
    assert s.current() and s.seek.value()==0 and s.view.playhead==0
    assert s.previous is None and not s.seek.markers
    print('PASS: layers, locks, solo, keys in both shaders, variants, history, layouts, scene switch')
    a.exit(0)


if __name__=='__main__':
    a=app()
    with TemporaryDirectory() as folder:
        tmp=Path(folder)
        s=Studio(QSettings(str(tmp/'scene.ini'),QSettings.IniFormat))
        s.show()
        s.load(lighting.project(world.SAMPLE,world.BOUNDS,True))
        s.job.finished.connect(lambda:QTimer.singleShot(200,run))
        QTimer.singleShot(20000,lambda:a.exit(1))
        sys.exit(a.exec())
