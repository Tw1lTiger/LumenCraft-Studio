"""Run in a disposable Blender scene. No project-supplied scripts or file names."""
import bpy
import json
import math
import sys
from pathlib import Path
from mathutils import Vector
from mathutils.bvhtree import BVHTree
import numpy as np


def axis_of(light):
    axis=Vector(light['target'])-Vector(light['pos'])
    if axis.length<.0001:axis=Vector((0,-1,0))
    axis.normalize()
    u=axis.cross(Vector((0,0,1) if abs(axis.y)>.98 else (0,1,0))).normalized()
    angle=light.get('roll',0.)
    u=u*math.cos(angle)+axis.cross(u)*math.sin(angle)
    return axis,u,u.cross(axis)


def depths(tree,light,n,size):
    pos=Vector(light['pos'])
    axis,u,v=axis_of(light)
    rays=[]
    plane=light['kind'] in (2,4)
    span=light['kind']==4
    extent=Vector(size).length
    if span:pos=Vector(size)*.5-axis*extent
    for side in range(1 if plane else 6):
        for j in range(n):
            y=2*(j+.5)/n-1
            for i in range(n):
                x=2*(i+.5)/n-1
                if plane:
                    origin=pos+u*x*(extent if span else light['width']*1.13)+v*y*(extent if span else light['height']*1.13)
                    direction=axis
                else:
                    origin=pos
                    direction=Vector((1 if side%2==0 else -1,x,y))
                    if side//2==1:direction=Vector((y,direction.x,x))
                    if side//2==2:direction=Vector((x,y,direction.x))
                    direction.normalize()
                bias=.035
                dist=tree.ray_cast(origin+direction*bias,direction,511.)[3]
                rays.append(65535 if dist is None else min(65535,round((dist+bias)*128)))
    return np.asarray(rays,dtype='<u2').view('<u4')


def xyz(p):
    return (p[0],-p[2],p[1])


def indirect(scene,job,faces,colors):
    from mathutils import Matrix
    def obj(name,data):
        ob=bpy.data.objects.new(name,data)
        scene.collection.objects.link(ob)
        return ob
    mesh=bpy.data.meshes.new('World snapshot')
    pts=faces.reshape(-1,3)[:,[0,2,1]].copy()
    pts[:,1]*=-1
    mesh.from_pydata(pts.tolist(),[],np.arange(len(pts)).reshape(-1,4).tolist())
    mesh.update()
    room=obj('Room',mesh)
    # Bake one guarded UV island per face. The atlas is reduced to local RGB probes.
    cols=math.ceil(math.sqrt(len(faces)))
    pitch=6
    width=cols*pitch
    uv=mesh.uv_layers.new(name='Irradiance')
    indices=np.arange(len(faces))
    origins=np.column_stack((indices%cols,indices//cols))*pitch
    coords=(origins[:,None,:]+np.array([[1,1],[5,1],[5,5],[1,5]]))/width
    uv.data.foreach_set('uv',coords.astype('f4').ravel())
    image=bpy.data.images.new('Indirect',width,width,float_buffer=True)
    palette,slots=np.unique(np.rint(colors*12).astype(int),axis=0,return_inverse=True)
    for color in palette:
        mat=bpy.data.materials.new('Surface')
        mat.use_nodes=True
        nodes=mat.node_tree.nodes
        nodes.get('Principled BSDF').inputs['Base Color'].default_value=(*np.maximum(color/12,.025),1.)
        tex=nodes.new('ShaderNodeTexImage')
        tex.image=image
        nodes.active=tex
        mesh.materials.append(mat)
    mesh.polygons.foreach_set('material_index',slots.astype('i4').ravel())
    for light in job['lights']:
        kind=light['kind']
        lamp=bpy.data.lights.new('Source',('POINT','SPOT','AREA','AREA','SUN','AREA')[kind])
        lamp.color=tuple((x/255)**2.2 for x in bytes.fromhex(light['color'][1:]))
        lamp.energy=light['power']*(2 if kind==4 else 14)
        lamp.use_custom_distance=True
        lamp.cutoff_distance=light['radius']
        ob=obj('Light',lamp)
        ob.location=xyz(light['pos'])
        axis,right,up=axis_of(light)
        ob.rotation_euler=Matrix((xyz(right),xyz(up),xyz(-axis))).transposed().to_euler()
        if lamp.type=='AREA':
            lamp.shape='DISK' if kind==5 else 'RECTANGLE'
            lamp.size=light['width']*2
            lamp.size_y=light.get('height',light['width'])*2
        elif kind==1:
            lamp.spot_size=2*math.atan(light['width'])
            lamp.spot_blend=light.get('blend',.55)
        elif kind==4:lamp.angle=.06
        else:lamp.shadow_soft_size=.08
    scene.world=bpy.data.worlds.new('Black')
    scene.world.color=(0,0,0)
    scene.render.engine='CYCLES'
    scene.cycles.samples=job['samples']
    scene.cycles.max_bounces=3
    scene.cycles.seed=17
    scene.cycles.device='CPU'
    if job['gpu']:
        prefs=bpy.context.preferences.addons['cycles'].preferences
        for backend in ('CUDA','OPTIX','HIP','ONEAPI'):
            try:
                prefs.compute_device_type=backend
                prefs.refresh_devices()
                devices=[d for d in prefs.devices if d.type==backend]
                if devices:
                    for d in prefs.devices:d.use=d.type==backend
                    scene.cycles.device='GPU'
                    break
            except (TypeError,RuntimeError):continue
    bpy.context.view_layer.objects.active=room
    room.select_set(True)
    if 'FINISHED' not in bpy.ops.object.bake(type='DIFFUSE',pass_filter={'INDIRECT'},margin=0):
        raise RuntimeError('Cycles bake cancelled')
    pixels=np.empty(width*width*4,dtype='f4')
    image.pixels.foreach_get(pixels)
    patches=pixels.reshape(cols,pitch,cols,pitch,4).transpose(0,2,1,3,4)
    rgb=patches[:,:,1:5,1:5,:3].mean((2,3)).reshape(-1,3)[:len(faces)]
    if not np.isfinite(rgb).all():raise ValueError('Non-finite irradiance')
    dims=np.array(job['size'])
    grid=np.minimum(dims,16)
    sums=np.zeros((*grid,3))
    counts=np.zeros(tuple(grid))
    centers=faces.mean(axis=1)
    ids=tuple(np.clip((centers*grid/dims).astype(int),0,grid-1).T)
    np.add.at(sums,ids,rgb)
    np.add.at(counts,ids,1)
    for _ in range(2):
        values=np.pad(sums,((1,1),(1,1),(1,1),(0,0)))
        weights=np.pad(counts,1)
        slices=[tuple(slice(v,v+int(n)) for v,n in zip(delta,grid))
                for delta in ((0,1,1),(2,1,1),(1,0,1),(1,2,1),(1,1,0),(1,1,2))]
        sums+=sum(values[s] for s in slices)*.35
        counts+=sum(weights[s] for s in slices)*.35
    data=np.clip(np.sqrt(np.maximum(0,sums/np.maximum(counts[...,None],1.e-6)))*128,0,255).astype('u4')
    packed=data[...,0]+(data[...,1]<<8)+(data[...,2]<<16)
    return grid.tolist(),packed.ravel()


def run(folder):
    def stage(text):(folder/'stage.txt').write_text(text,encoding='utf8')
    job=json.loads((folder/'job.json').read_text('utf8'))
    faces=np.fromfile(str(folder/'faces.bin'),dtype='<f4').reshape(-1,4,3)
    colors=np.fromfile(str(folder/'colors.bin'),dtype='<f4').reshape(-1,3)
    stage('Построение дерева видимости')
    tree=BVHTree.FromPolygons(faces.reshape(-1,3).tolist(),np.arange(len(faces)*4).reshape(-1,4).tolist())
    n=job['resolution']
    depth=[]
    for i,light in enumerate(job['lights']):
        stage(f"Тени: {i+1} / {len(job['lights'])}")
        depth.append(depths(tree,light,n,job['size']))
    scene=bpy.data.scenes.new('LumenCraft Bake')
    previous=bpy.context.window.scene
    bpy.context.window.scene=scene
    try:
        stage('Cycles: отражённый свет')
        grid,gi=indirect(scene,job,faces,colors)
        result=dict(grid=grid,resolution=n,words=np.concatenate([gi,*depth]).tolist(),
                    device=scene.cycles.device,faces=len(faces))
        (folder/'result.json').write_text(json.dumps(result),encoding='utf8')
    finally:
        bpy.context.window.scene=previous
        bpy.data.scenes.remove(scene)


if __name__=='__main__' and '--' in sys.argv:
    run(Path(sys.argv[-1]))
