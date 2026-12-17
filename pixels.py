"""User-painted RGBA sprites and an independent per-texel emission channel."""
import io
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
