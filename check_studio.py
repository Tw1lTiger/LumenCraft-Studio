"""Native integration checks. Uses the same read-only sample as check_handles."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from PySide6.QtCore import Qt,QPoint,QSettings,QTimer
from PySide6.QtGui import QRawFont
from PySide6.QtOpenGL import QOpenGLShader,QOpenGLShaderProgram
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog,QPushButton

import lighting,viewport,world
from controls import Picker
from main import Studio,app


def compile_shaders(view,p):
    view.makeCurrent()
    exported=viewport.FS.replace(lighting.shader(),lighting.shader(p)).replace(
        'lcShade(base,p,eye)',"lcShade(base,p,eye,ivec3("+','.join(map(str,p['bounds'][:3]))+'))')
    for fragment in (viewport.FS,exported):
        program=QOpenGLShaderProgram()
        for kind,source in [(QOpenGLShader.Vertex,viewport.VS),(QOpenGLShader.Fragment,fragment)]:
            assert program.addShaderFromSourceCode(kind,source),program.log()
            assert not program.log().strip(),program.log()
        assert program.link(),program.log()
        assert not program.log().strip(),program.log()
        del program
    view.doneCurrent()


def loaded():
    assert not s.view.error and s.view.vao
    assert s.current()['height']==.75
    assert s.current()['name']=='Проверка'
    assert s.current()['linked']
    assert s.p['version']==4
    s.fast_zip.setChecked(True)
    with patch.object(QFileDialog,'getSaveFileName',return_value=(str(tmp/'scene.zip'),'')):
        s.export()
    with ZipFile(tmp/'scene.zip') as pack:
        assert len(pack.namelist())==9 and not pack.testzip()
        for stage in ('vsh','fsh'):
            assert lighting.shader(s.p,stage).encode() in pack.read('assets/minecraft/shaders/core/terrain.'+stage)
    compile_shaders(s.view,s.p)
    s.body.setSizes([1100,420])
    s.side.setSizes([260,500])
    s.energy.header.click()
    a.processEvents()
    sizes=s.body.sizes(),s.side.sizes()
    s.close()
    other=Studio(settings)
    other.setWindowFlag(Qt.FramelessWindowHint)
    other.resize(s.size())
    other.show()
    a.processEvents()
    assert other.energy.header.isChecked()
    assert np_close(sizes,(other.body.sizes(),other.side.sizes())),(sizes,other.body.sizes(),other.side.sizes())
    other.close()
    print('PASS: layouts, fonts, list, picker, scrub, fields, history, limit, migration, reload, ZIP, GLSL logs')
    a.exit(0)


def np_close(old,new):
    return all(abs(x-y)<=2 for a,b in zip(old,new) for x,y in zip(a,b))


def run():
    assert s.view.vao and not s.view.error
    assert s.p['version']==4 and s.current()['legacy']
    for path in Path('fonts').glob('*.ttf'):
        f=QRawFont(str(path),16)
        assert all(f.supportsCharacter(c) for c in [1025,1105,*range(1040,1104)])
    for w in (1920,1280):
        s.resize(w,w*9//16)
        a.processEvents()
        a.processEvents()
        assert s.size().toTuple()==(w,w*9//16),s.size()
        assert s.side.width()>=320
        capture_dir=Path.cwd() if '--capture' in sys.argv else tmp
        assert s.grab().save(str(capture_dir/f'after-{w}.png'))
        for k,field in s.values.items():
            if field.isVisible():
                label=s.captions[k]
                assert label.fontMetrics().horizontalAdvance(label.text())<=label.width(),k
                assert field.width()>=field.fontMetrics().horizontalAdvance(field.text())+12
    s.body.setSizes([1600,320])
    a.processEvents()
    assert s.side.width()==320,s.side.width()
    s.tabs.setCurrentIndex(2)
    a.processEvents()
    for k in ('ambient','haze'):
        s.values[k].setValue(.15)
        assert s.p[k]==.15
    s.grab().save(str(tmp/'environment.png'))
    picker=Picker('#ffffff',s)
    picker.show()
    a.processEvents()
    QTest.mouseClick(picker.pad,Qt.LeftButton,Qt.NoModifier,QPoint(222,88))
    QTest.mouseClick(picker.pad,Qt.LeftButton,Qt.NoModifier,QPoint(176,48))
    assert picker.value!='#ffffff'
    picker.hex.selectAll()
    QTest.keyClicks(picker.hex,'#ab1234')
    assert picker.value=='#ab1234'
    presets=[b for b in picker.findChildren(QPushButton) if b.toolTip()]
    assert len(presets)==16
    presets[-2].click()
    assert picker.value=='#b02e26'
    picker.grab().save(str(tmp/'picker.png'))
    picker.reject()
    s.tabs.setCurrentIndex(0)
    a.processEvents()
    frame=s.view.grabFramebuffer()
    s.bars.click()
    assert not s.current()['bars'] and s.rows['bar_y'].isHidden()
    assert frame!=s.view.grabFramebuffer()
    s.undo()
    assert s.current()['bars']
    s.values['bar_count'].setValue(5)
    assert s.current()['bar_count']==5
    s.values['bar_y'].setValue(.35)
    s.values['bar_height'].setValue(.21)
    assert frame!=s.view.grabFramebuffer()
    r=s.list.itemWidget(s.list.item(0))
    QTest.mouseDClick(r,Qt.LeftButton)
    r.editor.setText('Проверка')
    QTest.keyClick(r.editor,Qt.Key_Return)
    assert s.current()['name']=='Проверка'
    before=lighting.shader(s.p)
    r.toggles['visible'].click()
    assert 0 not in s.view.handles.layout_points()[0] and lighting.shader(s.p)==before
    r.toggles['visible'].click()
    r.toggles['enabled'].click()
    assert lighting.params(s.p)[0]==3 and not s.enabled.isChecked()
    s.undo()
    for k in ('power','radius','width','volume'):
        s.values[k].setValue(1.11)
        assert s.current()[k]==1.11
    caption=s.captions['power']
    QTest.mousePress(caption,Qt.LeftButton,Qt.NoModifier,QPoint(10,10))
    for x in (20,40,60):QTest.mouseMove(caption,QPoint(x,10))
    QTest.mouseRelease(caption,Qt.LeftButton)
    assert s.current()['power']>1.11
    s.undo()
    assert s.current()['power']==1.11
    QTest.mouseClick(caption,Qt.RightButton)
    assert s.current()['power']==1.8
    box=s.values['height']
    QTest.mouseDClick(box,Qt.LeftButton)
    box.selectAll()
    QTest.keyClicks(box,box.locale().toString(.75,'f',2))
    QTest.keyClick(box,Qt.Key_Return)
    assert s.current()['height']==.75
    s.link.click()
    for b in s.creators:b.click()
    for i in range(4):s.copybtn.click()
    assert len(s.p['lights'])==12 and all(b.isEnabled() for b in s.creators)
    s.view.grabFramebuffer()
    assert s.view.program['lcCount'].value==12
    compile_shaders(s.view,s.p)
    for i in range(12):s.remove()
    assert s.empty.isVisible() and not s.list.isVisible()
    for i in range(20):s.undo()
    s.pick_light(0)
    s.path=tmp/'scene.lumen'
    s.save()
    assert json.loads(s.path.read_text('utf8'))['version']==4
    with patch.object(QFileDialog,'getOpenFileName',return_value=(str(s.path),'')):
        s.open()
    s.job.finished.connect(lambda:QTimer.singleShot(100,loaded))


if __name__=='__main__':
    a=app()
    a.setQuitOnLastWindowClosed(False)
    with TemporaryDirectory() as directory:
        tmp=Path(directory)
        settings=QSettings(str(tmp/'layout.ini'),QSettings.IniFormat)
        s=Studio(settings)
        s.setWindowFlag(Qt.FramelessWindowHint)
        s.show()
        p=lighting.project(world.SAMPLE,world.BOUNDS,True)
        p['version']=1
        for l in p['lights']:
            for k in ('height','legacy','linked'):l.pop(k,None)
        s.load(p)
        s.job.finished.connect(lambda:QTimer.singleShot(200,run))
        QTimer.singleShot(12000,lambda:a.exit(1))
        sys.exit(a.exec())
