"""Interactive Qt smoke test using a read-only import of the room."""
import json
import tempfile
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest

from main import Studio, app, Region
import lighting, world, scene


def point(p):
    return QPoint(*np.rint(p).astype(int).tolist())


def run():
    v=s.view
    h=v.handles
    assert v.vao and not v.error
    for width,height in [(1024,640),(1280,720),(1440,900)]:
        s.resize(width,height)
        a.processEvents()
        assert s.width()==width and v.width()>450
        s.grab().save(str(Path(tempfile.gettempdir())/f'lumen-{width}.png'))
    def drag(p,d,mods=Qt.NoModifier,cancel=False):
        QTest.mousePress(v,Qt.LeftButton,mods,point(p))
        assert h.drag
        QTest.mouseMove(v,point(p+d),15)
        if cancel:QTest.keyClick(v,Qt.Key_Escape)
        QTest.mouseRelease(v,Qt.LeftButton,mods,point(p+d))
        assert not h.drag
    def coords():
        l=s.current()
        return np.array([l['pos'],l['target']])
    base=coords()
    for i in range(3):
        marks,arrows,target=h.layout_points()
        d=arrows[i]
        drag(marks[0]+d*.77,d*.4)
        diff=coords()-base
        assert np.abs(diff[0,i])>.001 and np.count_nonzero(diff[0])==1,(i,diff)
        assert np.allclose(diff[0],diff[1])
        assert len(s.history)==1
        s.undo()
        assert np.allclose(coords(),base)
        s.redo()
        assert np.allclose(coords(),base+diff)
        s.undo()
    marks,_,target=h.layout_points()
    normal,pad=next(h.planes(marks[0],h.layout_points()[1]))
    drag(pad,[22,18])
    diff=coords()-base
    assert diff[0,normal]==0 and np.count_nonzero(diff[0])==2
    s.undo()
    drag(marks[0],[40,10],cancel=True)
    assert np.allclose(coords(),base)
    s.snapbtn.click()
    drag(marks[0],[55,25])
    shifts=(coords()-base)*4
    assert np.abs(shifts).max()>=1 and np.allclose(shifts,np.round(shifts))
    s.undo()
    s.snapbtn.click()
    drag(target,[33,20])
    assert np.allclose(coords()[0],base[0]) and not np.allclose(coords()[1],base[1])
    with tempfile.TemporaryDirectory() as tmp:
        s.path=Path(tmp)/'scene.lumen'
        s.save()
        p=json.loads(s.path.read_text('utf8'))
        assert p['lights'][0]['target']==s.current()['target']
        dest=Path(tmp)/'pack.zip'
        lighting.export(p,s.jar,dest)
        with ZipFile(dest) as z:
            assert lighting.shader(p).encode() in z.read('assets/minecraft/shaders/core/terrain.fsh')
    QTest.mouseClick(v,Qt.LeftButton,Qt.NoModifier,point(marks[2]))
    assert s.list.currentRow()==2
    QTest.keyClick(v,Qt.Key_T)
    assert h.mode=='target'
    s.pick_light(0)
    s.aim()
    QTest.keyClick(v,Qt.Key_R)
    assert h.mode=='rotate'
    a.processEvents()
    s.grab().save(str(Path(tempfile.gettempdir())/'lumen-rotate.png'))
    base=coords()
    target=h.layout_points()[2]
    assert h.hit(target)==(0,'target',None)
    s.snapbtn.click()
    for axis,m in h.rings():
        center=h.layout_points()[0][0]
        for t in np.arange(0,6,.1):
            start=center+m@[np.cos(t),np.sin(t)]
            if h.hit(np.round(start))==(0,'rotate',axis):break
        end=center+m@[np.cos(t+.55),np.sin(t+.55)]
        drag(start,end-start)
        assert np.allclose(coords()[0],base[0])
        assert np.allclose(coords()[1]-base[0],scene.rotation(axis,30)@(base[1]-base[0]),atol=.0001)
        assert np.isfinite(lighting.params(s.p)[1]['lcD']).all()
        s.undo()
        assert np.allclose(coords(),base)
    s.snapbtn.click()
    QTest.keyClick(v,Qt.Key_G)
    assert h.mode=='pos'
    for kind in lighting.AREA:
        s.add(kind)
        QTest.keyClick(v,Qt.Key_B)
        assert h.mode=='scale'
        s.values['height'].setValue(.32)
        s.values['width'].setValue(.4)
        for side in ((0,1),(1,0),(1,1)):
            start=h.frame()[side][0]
            drag(start,[24,-26])
            w,hgt=s.current()['width'],s.current()['height']
            assert (w!=.4,hgt!=.32)==tuple(map(bool,side))
            assert abs(s.values['height'].value()-hgt)<.0001
            s.undo()
            assert s.current()['height']==.32 and s.current()['width']==.4
            s.redo()
            assert s.current()['height']==hgt
            s.undo()
        s.link.click()
        s.values['width'].setValue(.8)
        assert np.isclose(s.current()['height'],.64)
        s.duplicate()
        assert s.current()['linked'] and np.isclose(s.current()['height'],.64)
        with tempfile.TemporaryDirectory() as tmp:
            s.path=Path(tmp)/'shape.lumen'
            s.save()
            p=lighting.migrate(json.loads(s.path.read_text('utf8')))
            assert np.isclose(lighting.params(p)[1]['lcD'][5,3],.64)
            dest=Path(tmp)/'shape.zip'
            lighting.export(p,s.jar,dest)
            with ZipFile(dest) as z:
                for name in z.namelist():
                    if name.endswith('.fsh'):assert lighting.shader(p).encode() in z.read(name)
        s.remove()
        s.remove()
        s.pick_light(0)
    s.duplicate()
    assert s.list.count()==5
    s.remove()
    assert s.list.count()==4
    for b in s.creators:
        b.click()
        assert s.list.count()==5
        s.remove()
    assert v.ctx.error=='GL_NO_ERROR'
    dlg=Region(world.SAMPLE,world.BOUNDS,s)
    dlg.show()
    a.processEvents()
    m=dlg.map
    pos=QPoint(154,207)
    anchor=m.cell(pos)
    m.zoom(-2,154,207)
    assert m.cell(pos)==anchor
    QTest.mousePress(m,Qt.RightButton,Qt.NoModifier,pos)
    QTest.mouseMove(m,pos+QPoint(230,170))
    QTest.mouseRelease(m,Qt.RightButton,Qt.NoModifier,pos+QPoint(230,170))
    assert dlg.bounds()==world.BOUNDS and m.cell(pos)[0]<world.BOUNDS[0]-48
    m.zoom(2,154,207)
    QTest.mousePress(m,Qt.LeftButton,Qt.NoModifier,pos)
    QTest.mouseMove(m,pos+QPoint(35,50))
    QTest.mouseRelease(m,Qt.LeftButton,Qt.NoModifier,pos+QPoint(35,50))
    assert dlg.bounds()[::2][:2]==list(m.cell(pos))
    assert dlg.bounds()[3]-dlg.bounds()[0]==7
    # Y cuts must never move the rectangle or reset the viewport.
    horizontal=dlg.bounds()[::3]+dlg.bounds()[2::3]
    anchor=(m.x0,m.z0,m.scale)
    dlg.sliders[4].setValue(-58)
    assert dlg.levels()==(-61,-58) and dlg.bounds()[::3]+dlg.bounds()[2::3]==horizontal
    dlg.single.click()
    QTest.keyClick(dlg.sliders[4],Qt.Key_Right)
    assert dlg.levels()==(-57,-57)
    dlg.single.click()
    assert dlg.levels()==(-61,-57)
    dlg.box[1].setValue(-56)
    assert dlg.levels()==(-56,-56) and dlg.sliders[4].value()==-56
    assert anchor==(m.x0,m.z0,m.scale)
    dlg.switch_dimension(1)
    assert dlg.levels()==(0,0) and dlg.sliders[4].maximum()==255
    dlg.switch_dimension(0)
    assert dlg.sliders[1].minimum()==-64
    dlg.close()
    s.add_zone()
    a.processEvents()
    assert h.index==-2
    start=s.p['spheres'][0]['pos'][:]
    drag(h.layout_points()[0][-2],np.array([42,16]))
    assert s.p['spheres'][0]['pos']!=start
    s.undo()
    assert s.p['spheres'][0]['pos']==start
    s.mode('scale')
    drag(h.frame()[1,0][0],np.array([36,0]),cancel=True)
    assert s.p['spheres'][0]['radius']==3
    drag(h.frame()[1,0][0],np.array([36,0]))
    assert s.p['spheres'][0]['radius']>3
    s.undo()
    assert s.p['spheres'][0]['radius']==3
    s.zone_boxes['fade'].setValue(60)
    assert s.p['spheres'][0]['fade']==.6
    count=len(s.p['lights'])
    s.duplicate()
    assert len(s.p['spheres'])==2 and s.p['spheres'][1]['fade']==.6
    s.remove()
    assert len(s.p['lights'])==count and len(s.p['spheres'])==1
    s.pick_light(-2)
    s.delete_zone()
    assert not s.p['spheres']
    print('PASS: rotation XYZ / zoom / pan / selection / move / snap / cancel / undo / redo / aim / save / export / copy / add')
    a.exit(0)


if __name__=='__main__':
    a=app()
    s=Studio()
    s.show()
    s.start()
    s.job.finished.connect(lambda:QTimer.singleShot(200,run))
    QTimer.singleShot(9000,lambda:a.exit(1))
    raise SystemExit(a.exec())
