"""Run in Blender via bridge.py. Emit face vertices and pixel UVs for special blocks."""
import bmesh, json
from pathlib import Path

root=Path(ROOT)
corners=json.loads((root/'faces.json').read_text())
templates={}

def box(name,lo,hi,rects,cloth=False):
    bm=bmesh.new()
    result=bmesh.ops.create_cube(bm,size=1)
    for v in result['verts']:
        t=(v.co.x+.5,v.co.z+.5,.5-v.co.y)
        x,y,z=[(a+(b-a)*k)/16 for a,b,k in zip(lo,hi,t)]
        v.co=(x,-z,y)
    verts={(int(v.co.x*16>lo[0]+.01),int(v.co.z*16>lo[1]+.01),int(-v.co.y*16>lo[2]+.01)):
           (v.co.x,v.co.z,-v.co.y) for v in bm.verts}
    for side,(x,y,w,h) in rects.items():
        uv=[(x,y),(x,y+h),(x+w,y+h),(x+w,y)]
        face=[[*verts[tuple(p)],u/64,v/64,int(cloth)] for p,(u,v) in zip(corners[side],uv)]
        templates.setdefault(name,[]).append(face)
    bm.free()

for kind in ('single','left','right'):
    x1,x2={'single':(1,15),'left':(0,15),'right':(1,16)}[kind]
    width=x2-x1
    for y,h,tex in [(0,10,43),(10,4,19)]:
        sides={'south':(14,tex,width,-h),'north':(28+width,tex,width,-h),
               'east':(0,tex,14,-h),'west':(14+width,tex,14,-h),
               'up':(14+width,tex-h-14,width,14),'down':(14,tex-h-14,width,14)}
        if kind=='left':del sides['west']
        if kind=='right':del sides['east']
        box(kind,(x1,y,1),(x2,y+h,15),sides)
    x,w={'single':(7,2),'left':(0,1),'right':(15,1)}[kind]
    box(kind,(x,8,15),(x+w,12,16),{s:(1,1,w,4) for s in corners})

for wall in (False,True):
    name='wall' if wall else 'standing'
    z=2 if wall else 8
    top=14 if wall else 30
    if not wall:box(name,(7,0,7),(9,top,9),{s:(44,2,2,40) for s in corners})
    box(name,(1,top-1,z-1),(15,top+.3,z+.3),{s:(2,43,20,2) for s in corners})
    sides={s:(1,1,20,40) for s in corners}
    sides['north']=(21,1,20,40)
    box(name,(1.333,top-26.667,z+.35),(14.667,top,z+1.017),sides,True)
(root/'special.json').write_text(json.dumps(templates,separators=(',',':')))
print({name:len(data) for name,data in templates.items()})
