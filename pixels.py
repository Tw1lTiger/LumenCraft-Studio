"""User-painted RGBA sprites and an independent per-texel emission channel."""
import io
import re
import numpy as np
from PIL import Image
from resources import ASSET


def validate(paint):
    if not isinstance(paint,dict):raise ValueError('Неверный список рисунков')
    for path,tile in paint.items():
        if not ASSET.fullmatch(path) or '/textures/' not in path or not path.endswith('.png') or '..' in path.split('/'):
            raise ValueError('Неверное имя текстуры')
        w,h=tile['size']
        if type(w)!=int or type(h)!=int or not 1<=w<=256 or not 1<=h<=256:
            raise ValueError('Размер рисунка должен быть не больше 256 × 256')
        if len(bytes.fromhex(tile['rgba']))!=w*h*4 or len(bytes.fromhex(tile['mask']))!=w*h:
            raise ValueError('Повреждён рисунок')
        if max(bytes.fromhex(tile['mask']))>4:raise ValueError('Неизвестная яркость пикселя')


def combined(rows):
    result={}
    for row in rows:
        for name,tile in row.get('paint',{}).items():
            if name in result and result[name]!=tile:
                raise ValueError('Разные рисунки одной текстуры в локациях: '+name)
            result[name]=tile
    return result


def preview(project):
    return {k:v for row in [*project.get('locations',[]),project] for k,v in row.get('paint',{}).items()}


def validate_blocks(blocks):
    for key,tiles in blocks.items():
        if not re.fullmatch(r'block:-?\d{1,8},-?\d{1,8},-?\d{1,8}',key):
            raise ValueError('Неверные координаты рисунка')
        validate(tiles)
        for tile in tiles.values():
            w,h=tile['size']
            faces=np.asarray(tile['faces'],float)
            if (faces.ndim!=3 or faces.shape[1:]!=(3,5) or not np.isfinite(faces).all()
                    or np.max(abs(faces))>64 or len(bytes.fromhex(tile['changed']))!=w*h):
                raise ValueError('Повреждены грани рисунка')


def block_tile(image,mask,original,faces,origin):
    tile=pack(image,mask)
    changed=np.any(np.asarray(image)!=np.asarray(original),axis=2)
    # Three corners define both the face plane and its texture orientation.
    corners=faces[:,[0,1,3],:5].astype(float)
    corners[:,:,:3]-=origin
    tile.update(changed=changed.tobytes().hex(),faces=corners.tolist())
    return tile


def local_layers(mesh,objects,blocks):
    layers=[]
    if blocks:
        mesh=mesh.copy()
        ids={key:i for i,key in enumerate(objects.ids) if key in blocks}
        for key,i in ids.items():
            rows=np.flatnonzero(mesh[:,0,6]==i)
            for layer in np.unique(mesh[rows,0,5]).astype(int):
                path,tint=objects.sprites.get(layer,(None,None))
                if path not in blocks[key]:continue
                indices=rows[mesh[rows,0,5]==layer]
                layers.append((indices,layer,blocks[key][path],tint))
    return mesh,layers


def local_shader(rows):
    """Map terrain fragments back to the selected model's UVs, without replacing its atlas tile."""
    def vec(v):return f'vec{len(v)}('+','.join(f'{x:.9f}' for x in v)+')'
    functions=[]
    cases=[]
    for row in rows:
        for key,tiles in row['block_paint'].items():
            origin=','.join(str(int(x)) for x in key[6:].split(','))
            cases.append('{vec3 p=rel+vec3(cam-ivec3('+origin+'));')
            for tile in tiles.values():
                w,h=tile['size']
                colors=bytes.fromhex(tile['rgba'])
                edits={}
                for i,(changed,level) in enumerate(zip(bytes.fromhex(tile['changed']),bytes.fromhex(tile['mask']))):
                    if changed or level:
                        rgb=colors[i*4:i*4+3]
                        edits.setdefault((rgb,level,bool(changed)),[]).append(i)
                name=f'lcInk{len(functions)}'
                code=[f'void {name}(vec2 uv,inout vec3 color,inout vec3 glow){{',
                      f'ivec2 t=clamp(ivec2(uv*vec2({w},{h})),ivec2(0),ivec2({w-1},{h-1}));',
                      f'switch(t.x+t.y*{w}){{']
                for (rgb,level,changed),indices in edits.items():
                    code.extend(f'case {i}:' for i in indices)
                    if changed:code.append('color='+vec([v/255 for v in rgb])+';')
                    if level:code.append(f'glow=color*{level*.5:.1f};')
                    code.append('return;')
                functions.append('\n'.join(code)+'default:return;}}')
                faces=np.asarray(tile['faces'],float)
                xyz=faces[:,:,:3]
                other=xyz[:,1]+xyz[:,2]-xyz[:,0]
                points=np.vstack((xyz.reshape(-1,3),other))
                cases.append(f'if(all(greaterThanEqual(p,{vec(points.min(0)-.0002)})) && all(lessThanEqual(p,{vec(points.max(0)+.0002)}))){{')
                for a,b,c in faces:
                    basis=np.stack((b-a,c-a))
                    x,y=basis[:,:3]
                    n=np.cross(x,y)
                    if np.linalg.norm(n)<1.e-8:continue
                    u,v=np.linalg.pinv(basis[:,:3].T)
                    cases.append(f'''{{vec3 d=p-{vec(a[:3])};
                    if(abs(dot(d,{vec(n/np.linalg.norm(n))}))<.0002){{
                        vec2 q=vec2(dot(d,{vec(u)}),dot(d,{vec(v)}));
                        if(all(greaterThanEqual(q,vec2(0.))) && all(lessThanEqual(q,vec2(1.)))){{
                            {name}({vec(a[3:])}+q.x*{vec(basis[0,3:])}+q.y*{vec(basis[1,3:])},color,glow);
                            return;
                        }}
                    }}}}''')
                cases.append('}')
            cases.append('}')
    if not functions:return ''
    shader='\n'.join(functions)+'\nvoid lcPaint(vec3 rel,ivec3 cam,inout vec3 color,inout vec3 glow){\n'+'\n'.join(cases)+'}\n'
    if len(shader)>256*1024:raise ValueError('Слишком много локальных пикселей для одного ZIP. Разделите рисунки по пакетам.')
    return shader


def unpack(tile):
    size=tuple(tile['size'])
    return Image.frombytes('RGBA',size,bytes.fromhex(tile['rgba'])),Image.frombytes('L',size,bytes.fromhex(tile['mask']))


def pack(image,mask):
    return dict(size=list(image.size),rgba=image.tobytes().hex(),mask=mask.tobytes().hex())


def png(tile):
    image,mask=unpack(tile)
    # The vanilla atlas has no extra sampler. Mark opaque pixels with near-opaque
    # alpha and a low-bit signature. Read mip zero only, never filtered neighbours.
    for i,level in enumerate(mask.tobytes()):
        if not level:continue
        xy=i%image.width,i//image.width
        r,g,b,a=image.getpixel(xy)
        if a==255:image.putpixel(xy,((r&248)|5,(g&248)|2,(b&248)|6,255-level))
    out=io.BytesIO()
    image.save(out,'PNG')
    return out.getvalue()


GLOW='''
    ivec2 lcDim=textureSize(Sampler0,0);
    ivec2 lcUV=clamp(ivec2(texCoord0*vec2(lcDim)),ivec2(0),lcDim-1);
    vec4 lcTexel=texelFetch(Sampler0,lcUV,0);
    ivec4 lcByte=ivec4(round(lcTexel*255.));
    if(lcByte.a>=251 && lcByte.a<=254 && all(equal(lcByte.rgb & ivec3(7),ivec3(5,2,6)))){
        fragColor.rgb=max(fragColor.rgb,lcTexel.rgb*(.5*float(255-lcByte.a)));
    }
'''
