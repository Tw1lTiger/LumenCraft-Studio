"""Exercise animated transparent materials, nested display labels and both lens paths."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile
import moderngl
import numpy as np
from main import app,Studio,QTimer,Number
from check_packs import compile_pack,sample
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
    p['surfaces']['test']=dict(name='Полка',box=[0,0,0,1,1,2],tint='#ff0000',glow=3.,shine=.3,roughness=.25)
    with TemporaryDirectory() as tmp:
        dest=Path(tmp)/'lens.zip'
        lighting.export(p,world.JARS[0],dest,fast=True)
        assert locations.read(dest)[0]==[lighting.location(p)]
        with ZipFile(dest) as pack:
            assert b'#define LC_VERTEX' not in pack.read('assets/minecraft/shaders/core/terrain.vsh')
            ctx=moderngl.create_standalone_context()
            compile_pack(ctx,pack,world.JARS[0])
            p.update(lights=[],ambient=0.,haze=0.)
            assert sample(ctx,p,p['bounds'][:3])[0]>60
            assert sample(ctx,p,[p['bounds'][0]+2,*p['bounds'][1:3]])==bytes(3)
            p['surfaces']['overlap']=dict(p['surfaces']['test'],tint='#00ff00')
            red,green,_=sample(ctx,p,p['bounds'][:3])
            assert red==0 and green>60
            other=lighting.location(p)
            other['bounds']=[v+100 for v in p['bounds']]
            other['surfaces']={'blue':dict(p['surfaces']['test'],tint='#0000ff')}
            p['locations'].append(other)
            assert sample(ctx,p,other['bounds'][:3])[2]>60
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
            studio.fast_zip.setChecked(True)
            studio.game_button.click()
            fast=v.grabFramebuffer()
            assert v.game and v.game_fast and not v.game_error,v.game_error
            shader=v.game_objects[0]
            p['camera'][3]+=1
            v.grabFramebuffer()
            assert shader is v.game_objects[0]
            p['camera'][3]-=1
            studio.fast_zip.setChecked(False)
            v.grabFramebuffer()
            assert not v.game_fast and not v.game_error,v.game_error
            studio.fast_zip.setChecked(True)
            assert v.grabFramebuffer()==fast
            p['exposure']=-3.
            assert v.grabFramebuffer()!=fast
            p['exposure']=0.
            studio.game_button.click()
            assert not v.game
            p.update(bloom=0.,aperture=0.)
            assert animated==v.grabFramebuffer()
        assert v.ctx.error=='GL_NO_ERROR'
        before=data[0][-1,:,:3].copy()
        p['camera'][3]+=15
        v.grabFramebuffer()
        assert not np.array_equal(before,data[0][-1,:,:3])
        v.selected=0
        def change(result):
            dialog=application.activeModalWidget()
            dialog.findChildren(Number)[0].setValue(2.)
            dialog.done(result)
        for result in (0,1):
            QTimer.singleShot(50,lambda r=result:change(r))
            studio.edit_surface()
            assert bool(p['surfaces'])==bool(result) and v.surface_preview is None
        key=data[2].ids[0]
        assert p['surfaces'][key]['glow']==2.
        assert data[2].surface_boxes(data[0],{key})[key]==p['surfaces'][key]['box']
        studio.undo()
        assert not p['surfaces']
        studio.redo()
        assert key in p['surfaces']
        studio.filter('')
        v.selected=0
        studio.copy_material()
        studio.objects.clearSelection()
        for item in studio.object_items[:2]:item.setSelected(True)
        studio.paste_material()
        assert len(p['surfaces'])==2
        assert p['surfaces'][data[2].ids[1]]['glow']==2.
        studio.undo()
        assert list(p['surfaces'])==[key]
        studio.game_button.click()
        for name,(glow,shine,roughness) in lighting.FINISHES.items():
            p['surfaces'][key].update(finish=name,glow=glow,shine=shine,roughness=roughness)
            v.grabFramebuffer()
            assert not v.game_error and v.game_fast==bool(not shine),v.game_error
        # A distant glossy room must not change the selected room's shading,
        # and a matte neighbour must not switch off local reflections.
        other=lighting.project(world.SAMPLE,[100,0,100,102,2,102])
        with patch('viewport.time.monotonic',return_value=1.4):
            for shine in (0.,1.):
                p['surfaces'][key]['shine']=shine
                alone=v.grabFramebuffer()
                other['surfaces']['test']=dict(p['surfaces'][key],shine=1.-shine)
                p['locations']=[lighting.location(other)]
                for order in (0,1):
                    p['active']=order
                    together=v.grabFramebuffer()
                    assert not v.game_error and v.game_fast==bool(not shine),v.game_error
                    assert together==alone
                p.update(locations=[],active=0)
        assert v.ctx.error=='GL_NO_ERROR'
        print('PASS: Text Display, tree, water, glass, materials, history, optics, ZIP and shaders')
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
