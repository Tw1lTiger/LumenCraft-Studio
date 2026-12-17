"""Integration test: the imported ground must occlude a point lamp in the ZIP shader."""
from pathlib import Path
from tempfile import TemporaryDirectory
import moderngl
import bake
import lighting
import locations
import scene
import world
from zipfile import ZipFile
from check_packs import sample,compile_pack


def check_large_export(ctx,jar):
    """Regression: 68 shadow faces at 80 px used to generate megabytes of GLSL."""
    p=lighting.project(world.SAMPLE,world.BOUNDS)
    p['lights']=[lighting.light(kind,[3,4,5],[3,1,4]) for kind in [0,2,1,3,2]+[1]*8]
    grid=[9,16,13]
    count=9*16*13+68*80*80//2
    words=[(i*2654435761)&0xffffffff for i in range(count)]
    p['bake']=dict(resolution=80,grid=grid,words=words,signature=bake.signature(p),
                   quality=next(k for k,v in bake.PRESETS.items() if v[0]==80))
    with TemporaryDirectory() as folder:
        for fast in (False,True):
            dest=Path(folder)/'large.zip'
            lighting.export(p,jar,dest,fast=fast)
            with ZipFile(dest) as pack:
                assert pack.getinfo('pack.mcmeta').file_size<16000
                assert all(item.file_size<40000 for item in pack.infolist() if item.filename.endswith(('vsh','fsh')))
                if fast:
                    vertex=pack.read('assets/minecraft/shaders/core/terrain.vsh')
                    assert b'lcTable[' not in vertex and b'lcLoad(' in vertex
                compile_pack(ctx,pack,jar)
            assert locations.read(dest)[0]==[lighting.location(p)]
            assert p['bake']['words']==words


def run():
    jar=world.JARS[0]
    p=lighting.project(world.SAMPLE,world.BOUNDS)
    data=scene.load(world.SAMPLE,world.BOUNDS,jar)
    lamp=lighting.light(0,[.48,1.85,1.1],[.48,0.,1.1],power=4)
    p.update(lights=[lighting.light(6,[3,4,5],[3,2,5],power=0),lamp],haze=0.,bounce=0.)
    ctx=moderngl.create_standalone_context(require=330)
    camera=p['bounds'][:3]
    bright=sample(ctx,p,camera)
    args=p,data,bake.executable(),'Черновик',False,print,lambda:False
    p['bake'],_=bake.run(*args)
    x,y,z=p['bake']['grid']
    assert any(p['bake']['words'][:x*y*z]),'Cycles produced no indirect light'
    assert bake.run(*args)[1]
    with TemporaryDirectory() as folder:
        dest=Path(folder)/'floor.zip'
        lighting.export(p,jar,dest)
        rows,_=locations.read(dest)
        assert rows==[lighting.location(p)]
        shaded=sample(ctx,dict(p,**rows[0]),camera)
    assert shaded[0]+12<bright[0],(bright,shaded)
    second=lighting.location(p)
    second['bounds']=[v+200 for v in p['bounds']]
    second['bake']=dict(p['bake'],signature=bake.signature(second))
    assert bake.active(second)
    assert sample(ctx,dict(p,locations=[second]),second['bounds'][:3])==shaded
    lamp['scatter']=.93
    assert bake.active(p)
    p['exposure']=.25
    assert bake.active(p)
    lamp['pos'][1]+=.5
    assert not bake.active(p)
    check_large_export(ctx,jar)
    print('PASS: ground occlusion, fog offsets, ZIP, cache and invalidation',list(bright),list(shaded))


if __name__=='__main__':run()
