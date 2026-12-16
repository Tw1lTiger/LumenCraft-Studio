"""Exercise animated transparent materials, nested display labels and both lens paths."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile
import moderngl
import numpy as np
from main import app,Studio,QTimer
from check_packs import compile_pack
import lighting,locations,scene,world


def fixture():
    blocks=[((x,0,z),('water',())) for x in range(3) for z in range(3)]
    blocks.append(((0,1,1),('red_stained_glass',())))
    blocks.append(((2,1,1),('spruce_wall_sign',(('facing','south'),))))
    def materials(folder,bounds,banners,dimension,biomes):
        banners[2,1,1]={'front_text':{'messages':['Тест','Мир','',''],'color':'yellow','has_glowing_text':True}}
        return blocks
    def displays(folder,bounds,dimension,parents):
        text=dict(id='minecraft:text_display',UUID=[0,0,0,2],Pos=[1.5,1.2,1.5],billboard='center',
                  text={'text':'Свет','color':'gold','extra':[{'text':' 26.4','color':'white'}]},shadow=True)
        parents[world.uid(text)]='1'.zfill(32)
        yield text
    with patch.object(world,'blocks',materials),patch.object(world,'displays',displays):
        return scene.load(world.SAMPLE,[0,0,0,2,2,2],world.JARS[0])


def check_pack():
    p=lighting.project(world.SAMPLE,world.BOUNDS,True)
    p.update(bloom=1.2,aperture=8.,focus=2.4)
    with TemporaryDirectory() as tmp:
        dest=Path(tmp)/'lens.zip'
        lighting.export(p,world.JARS[0],dest)
        assert locations.read(dest)[0]==[lighting.location(p)]
        with ZipFile(dest) as pack:
            ctx=moderngl.create_standalone_context()
            compile_pack(ctx,pack,world.JARS[0])
            ctx.release()


def run():
    v=studio.view
    try:
        data=fixture()
        assert data[2].animations and data[2][-1][0]=='text_display'
        assert data[2].emissive and data[2].billboards
        assert not data[4],data[4]
        p=lighting.project(world.SAMPLE,[0,0,0,2,2,2])
        p['camera']=[1.5,2.3,4.3,180.,-20.]
        studio.p=p
        v.install(data,p)
        studio.build_tree(data[2])
        studio.filter('text_display')
        assert not studio.object_items[-1].isHidden() and studio.object_items[0].isHidden()
        assert studio.object_items[-1].parent().text(0).startswith('Группа')
        with patch('viewport.time.monotonic',return_value=1.):original=v.grabFramebuffer()
        with patch('viewport.time.monotonic',return_value=1.4):animated=v.grabFramebuffer()
        assert original!=animated
        with patch('viewport.time.monotonic',return_value=1.4):
            p['bloom']=1.2
            p['threshold']=.2
            glow=v.grabFramebuffer()
            p.update(aperture=16.,focus=.5)
            blurred=v.grabFramebuffer()
            assert glow!=animated and blurred!=glow
            p.update(bloom=0.,aperture=0.)
            assert animated==v.grabFramebuffer()
        assert v.ctx.error=='GL_NO_ERROR'
        before=data[0][-1,:,:3].copy()
        p['camera'][3]+=15
        v.grabFramebuffer()
        assert not np.array_equal(before,data[0][-1,:,:3])
        print('PASS: Text Display, tree, animated water, glass, bloom, depth, ZIP and shaders')
        application.exit(0)
    except Exception:
        application.exit(1)
        raise


if __name__=='__main__':
    check_pack()
    application=app()
    studio=Studio()
    studio.show()
    QTimer.singleShot(250,run)
    sys.exit(application.exec())
