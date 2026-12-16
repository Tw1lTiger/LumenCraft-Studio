"""Integration test: the imported ground must occlude a point lamp in the ZIP shader."""
from pathlib import Path
from tempfile import TemporaryDirectory
import moderngl
import bake
import lighting
import locations
import scene
import world
from check_packs import sample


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
    p['exposure']=.25
    assert bake.active(p)
    lamp['pos'][1]+=.5
    assert not bake.active(p)
    print('PASS: ground occlusion, fog offsets, ZIP, cache and invalidation',list(bright),list(shaded))


if __name__=='__main__':run()
