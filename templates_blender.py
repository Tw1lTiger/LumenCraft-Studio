"""Run through bridge.py in Blender. Shared face order for imported cuboids."""
from pathlib import Path
import json, bpy, bmesh

bm=bmesh.new()
bmesh.ops.create_cube(bm,size=1)
templates={}
for face in bm.faces:
    # Blender (x,y,z) -> Minecraft (x,z,-y)
    coords=[(round(v.co.x+.5),round(v.co.z+.5),round(.5-v.co.y)) for v in face.verts]
    axis=next(i for i in range(3) if len({p[i] for p in coords})==1)
    side=coords[0][axis]
    key=(('west','east'),('down','up'),('north','south'))[axis][side]
    def tex(p):
        x,y,z=p
        return {'west':(z,1-y),'east':(1-z,1-y),'north':(1-x,1-y),
                'south':(x,1-y),'up':(x,z),'down':(x,1-z)}[key]
    templates[key]=[next(p for p in coords if tex(p)==uv) for uv in [(0,0),(0,1),(1,1),(1,0)]]
bm.free()
assert len(templates)==6
Path(ROOT,'faces.json').write_text(json.dumps(templates,indent=2))
print(templates.keys())
