"""Exercise ZIP round trips and the actual Java 26.4 shader pairs on the GPU."""
from io import BytesIO
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import moderngl
import numpy as np
from PIL import Image

import lighting,locations,scene,world
import pixels
from resources import Assets


def compile_pack(ctx,pack,jar):
    def expand(source):
        def replace(m):
            return expand(client.read('assets/minecraft/shaders/include/'+m[1]).decode())
        return re.sub(r'#include <minecraft:([^>]+)>',replace,source)

    with ZipFile(jar) as client:
        for name in pack.namelist():
            if name.startswith('assets/lumencraft/shaders/post/') and name.endswith('.fsh'):
                vs=expand(client.read('assets/minecraft/shaders/core/screentriangle.vsh').decode())
                ctx.program(vertex_shader=vs.replace('gl_VertexIndex','gl_VertexID'),
                            fragment_shader=expand(pack.read(name).decode())).release()
        for kind in ('terrain','block','item','entity'):
            prefix='assets/minecraft/shaders/core/'+kind
            vs,fs=[expand(pack.read(prefix+ext).decode()) for ext in ('.vsh','.fsh')]
            # Standalone OpenGL lacks Minecraft's Vulkan vertex index and pipeline
            # stride defines. Dummy strides only for linking; never draw this mesh.
            if kind=='terrain':
                vs=vs.replace('vec3 unpackPosition(','''#define gl_VertexIndex gl_VertexID
#define PER_FACE_INCREMENT 2
#define PER_BAKED_FACE_INCREMENT 4
#define PER_BAKED_FACE_VERTEX_INCREMENT 1
#define packed lcPacked
vec3 unpackPosition(''')
            program=ctx.program(vertex_shader=vs,fragment_shader=fs)
            program.release()


def sample(ctx,p,camera,interpolate=False):
    # Neutral vertex illumination isolates the fast pack's pixel contribution.
    outputs='' if not interpolate else '''
        layout(location=9) out vec3 lcMultiplier;
        layout(location=10) out vec4 lcAdditive;
        layout(location=11) out vec4 lcVolume;
        void neutral(){lcMultiplier=vec3(0.);lcAdditive=vec4(0.);lcVolume=vec4(0.);}
    '''
    program=ctx.program(vertex_shader='''#version 330
        #extension GL_ARB_separate_shader_objects : require
        '''+outputs+'void main(){'+('neutral();' if interpolate else '')+'''
        gl_Position=vec4(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.,0.,1.);}''',
        fragment_shader='#version 330\n#extension GL_ARB_separate_shader_objects : require\n'+lighting.shader(p,'fsh' if interpolate else '')+'''
        uniform ivec3 camera;
        out vec4 frag;
        void main(){
            vec3 pos=vec3(gl_FragCoord.xy*.1,1.);
            frag=vec4(lcShade(vec3(.1),pos,vec3(0.),camera),1.);
        }''')
    fbo=ctx.simple_framebuffer((4,4))
    fbo.use()
    program['camera'].value=camera
    vao=ctx.vertex_array(program,[])
    vao.render(vertices=3)
    pixel=fbo.read()[:3]
    vao.release()
    fbo.release()
    program.release()
    return pixel


def check_beams(ctx):
    p=lighting.project(world.SAMPLE,world.BOUNDS)
    p.update(ambient=0.,haze=0.)
    camera=p['bounds'][:3]
    for kind in (1,2):
        lamp=lighting.light(kind,[.025,.4,.5],[.025,0,.5],width=.09,radius=.9)
        lamp.update(spill=0.,emission=0.,bars=False)
        p['lights']=[lamp]
        for fast in (False,True):
            p['steps']=16
            lamp['volume']=.7
            bright=sample(ctx,p,camera,fast)[0]
            if kind==2:
                lamp.update(bars=True,bar_count=0)
                assert sample(ctx,p,camera,fast)[0]==bright
                lamp.update(bars=False,bar_count=1)
            lamp['scatter']=0.
            narrow=sample(ctx,p,camera,fast)
            lamp['scatter']=1.
            assert narrow!=sample(ctx,p,camera,fast)
            lamp['scatter']=.35
            lamp['volume']=0.
            assert bright>sample(ctx,p,camera,fast)[0]+30
            lamp['volume']=.7
            p['steps']=0
            assert bright>sample(ctx,p,camera,fast)[0]+30
            p['steps']=16
            lamp['pos'][2]=lamp['target'][2]=2.
            assert sample(ctx,p,camera,fast)[0]<5
            lamp['pos'][2]=lamp['target'][2]=.5


def check_effects(ctx,path,jar):
    p=lighting.project(world.SAMPLE,world.BOUNDS)
    p['variants']['RC1']={k:p[k] for k in lighting.LOOK_FIELDS if k not in (*lighting.EFFECTS,'paint','spheres','block_paint')}
    lighting.migrate(p)
    assert not lighting.screen_files(p)
    lamp=lighting.light(2,[1,1,1],[2,1,1])
    lamp['bar_count']=0
    p['lights']=[lamp]
    assert lighting.params(p)[1]['lcE'][0][1]==0
    env={k:p[k] for k in lighting.ATMOS}
    env.update(flakes=.75,glitch=.35,moving_noise=1,grain=.05,screen_blur=4,aperture=2)
    zone=dict(name='Зона',pos=[1,1,1],radius=1,env=env,enabled=True)
    p['spheres']=[zone,dict(zone,env=dict(env,flakes=.4))]
    lighting.migrate(p)
    p['camera'][:3]=[2,1,1]
    assert lighting.environment(p)['flakes']==.4
    p['spheres'][1]['enabled']=False
    assert lighting.environment(p)['flakes']==.75
    p['camera'][0]+=.01
    assert lighting.environment(p)['flakes']==0
    zone['fade']=.5
    p['camera'][0]=1.75
    assert lighting.environment(p)['flakes']==.375
    p['camera'][0]=2.
    assert lighting.environment(p)['flakes']==0
    # Keep the same local fragment in the scene while moving the eye across the boundary.
    ambient=dict(p,lights=[],haze=0.,ambient=0.)
    env.update(haze=0.,ambient=2.,grain=0.,bloom=0.)
    origin=p['bounds'][:3]
    assert sample(ctx,ambient,[i+1 for i in origin])[0]>sample(ctx,ambient,origin)[0]
    env.update(grain=.05)
    name='assets/minecraft/textures/block/oak_planks.png'
    mask=Image.new('L',(16,16))
    mask.putpixel((2,3),4)
    p['paint'][name]=pixels.pack(Image.new('RGBA',mask.size,'white'),mask)
    local='assets/minecraft/textures/block/stone.png'
    base=Image.new('RGBA',mask.size,'black')
    painted=base.copy()
    painted.putpixel((2,3),(255,0,0,255))
    face=np.array([[[0,0,1,0,0],[1,0,1,1,0],[1,1,1,1,1],[0,1,1,0,1]]],float)
    p['block_paint']['block:-1,2,3']={local:pixels.block_tile(painted,mask,base,face,[0,0,0])}
    # Draw the same UV on two neighbouring blocks. Only the first should emit.
    program=ctx.program(vertex_shader='''#version 330
        void main(){gl_Position=vec4(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.,0.,1.);}''',
        fragment_shader='#version 330\n'+pixels.local_shader([p])+'''
        out vec4 frag;
        void main(){
            vec3 c=vec3(0.),glow=vec3(0.);
            lcPaint(vec3(floor(gl_FragCoord.x)+2.5/16.,3.5/16.,1.),ivec3(-1,2,3),c,glow);
            frag=vec4(glow,1.);
        }''')
    fbo=ctx.simple_framebuffer((2,1))
    fbo.use()
    vao=ctx.vertex_array(program,[])
    vao.render(vertices=3)
    assert fbo.read()==bytes([255,0,0,0,0,0])
    vao.release()
    fbo.release()
    program.release()
    for fast in (False,True):
        lighting.export(p,jar,path,fast=fast)
        with ZipFile(path) as pack:
            compile_pack(ctx,pack,jar)
            assert local not in pack.namelist()
            assert 'assets/minecraft/post_effect/end_of_frame.json' in pack.namelist()
            image=Image.open(BytesIO(pack.read(name)))
            assert image.getpixel((2,3))[3]==251 and image.getpixel((3,3))==(255,)*4
        row=locations.read(path)[0][0]
        assert row['block_paint']==p['block_paint']
        assert row['paint']==p['paint'] and row['spheres']==p['spheres']


def run(tmp):
    jar=world.JARS[0]
    ctx=moderngl.create_standalone_context(require=330)
    check_beams(ctx)
    check_effects(ctx,Path(tmp)/'effects.zip',jar)
    p=lighting.project(world.SAMPLE,world.BOUNDS,True)
    key='assets/minecraft/textures/block/stone.png'
    for i,color in enumerate(('red','blue')):
        path=tmp/f'pack{i}.zip'
        buf=BytesIO()
        Image.new('RGBA',(16,16),color).save(buf,format='PNG')
        with ZipFile(path,'w') as z:
            z.writestr('pack.mcmeta','{}')
            z.writestr(key,buf.getvalue())
            z.writestr('assets/minecraft/shaders/core/terrain.fsh','bad')
            z.writestr('assets/minecraft/textures/../unsafe.png','bad')
        p['packs'].append(str(path))
    with Assets(jar,p['packs']) as source:
        model=scene.Models(source)
        assert tuple(model.layers[model.texture('block/stone')][0,0])==(0,0,255,255)
    p['lights'][0].update(bars=False,bar_y=.45,bar_height=.23)
    p['lights'][1]['enabled']=False
    far=lighting.project(world.SAMPLE,[27000000,20,-12,27000006,25,-6])
    far.update(ambient=0.,haze=0.)
    far['lights']=[lighting.light(0,[.3,.3,2],[0,0,0],power=0.) for _ in range(40)]
    far['lights'][-1].update(color='#ff0000',power=5.)
    p['locations'].append(lighting.location(far))
    output=tmp/'combined.zip'
    lighting.export(p,jar,output)
    with ZipFile(output) as pack:
        assert pack.read(key)==buf.getvalue() and len(pack.namelist())==10
        assert str(world.SAMPLE).encode() not in pack.read('pack.mcmeta')
        compile_pack(ctx,pack,jar)
    rows,has_assets=locations.read(output)
    assert has_assets and rows==lighting.locations(p)
    outside=sample(ctx,p,[0,0,0])
    assert all(25<=c<=26 for c in outside)
    assert sample(ctx,p,p['bounds'][:3])!=outside
    rgb=sample(ctx,p,far['bounds'][:3])
    assert rgb[0]>70 and rgb[1:]==bytes(2),rgb
    lighting.activate(p,rows,1)
    assert sample(ctx,p,far['bounds'][:3])==rgb
    assert lighting.locations(p)==rows
    lighting.export(p,jar,output,fast=True)
    with ZipFile(output) as pack:
        compile_pack(ctx,pack,jar)
        assert b'#define LC_VERTEX' in pack.read('assets/minecraft/shaders/core/terrain.vsh')
    assert locations.read(output)[0]==rows
    p['lights']=[]
    p['locations']=[]
    for fast in (False,True):
        lighting.export(p,jar,output,fast=fast)
        with ZipFile(output) as pack:compile_pack(ctx,pack,jar)
    assert ctx.error=='GL_NO_ERROR'
    print('PASS: texture priority, shader isolation, combined ZIP, distant region, 40th light, empty scene, Java shader pairs')


if __name__=='__main__':
    with TemporaryDirectory() as directory:run(Path(directory))
