"""Read-only Java 26.4 region reader. Inclusive integer XYZ bounds."""
import gzip
import io
import os
import zlib
from pathlib import Path
import nbtlib
import numpy as np

BASE = Path(os.getenv('APPDATA',Path.home()))/'ModrinthApp'
JARS = list(BASE.glob('meta/versions/26.4*/*.jar')) + list((BASE.parent/'.minecraft').glob('versions/26.4/26.4.jar'))
SAMPLE = Path(os.getenv('LUMENCRAFT_SAMPLE') or BASE/'LumenCraftSample')
BOUNDS = [-30,-61,-36,-20,-53,-23]
AIR = {'air','cave_air','void_air','barrier','light','structure_void'}
MAX_AXIS=128
MAX_VOLUME=131072


def fits(dims):
    return min(dims)>0 and max(dims)<=MAX_AXIS and np.prod(dims)<=MAX_VOLUME


def player(world):
    meta = nbtlib.load(world/'level.dat')['Data']
    if meta['DataVersion'] != 5136:
        raise ValueError('Требуется сохранение Minecraft Java 26.4 (5136)')
    files = list((world/'players/data').glob('*.dat'))
    if files:
        return np.floor(nbtlib.load(max(files,key=lambda f:f.stat().st_mtime))['Pos']).astype(int)
    return np.array(meta.get('spawn',{}).get('pos',[0,64,0]),int)


def chunk(folder,x,z):
    path = folder/f'r.{x//32}.{z//32}.mca'
    if not path.exists():
        return
    with path.open('rb') as f:
        f.seek(4*(x%32+32*(z%32)))
        header=f.read(4)
        if len(header)!=4:
            raise ValueError(f'Повреждён заголовок {path.name}')
        offset=int.from_bytes(header[:3])
        if not offset:
            return
        f.seek(offset*4096)
        size=int.from_bytes(f.read(4))-1
        method=int.from_bytes(f.read(1))
        if size<0 or size+5>header[3]*4096 or method not in (1,2,3):
            raise ValueError(f'Неподдерживаемый чанк {x}, {z} ({method})')
        data=f.read(size)
    if method!=3:
        dec=zlib.decompressobj(31 if method==1 else 15)
        data=dec.decompress(data, 32*1024*1024)
        if not dec.eof:
            raise ValueError(f'Ошибка распаковки чанка {x}, {z}')
    return nbtlib.File.parse(io.BytesIO(data))


def state(b):
    if isinstance(b,str):
        return str(b).removeprefix('minecraft:'),()
    return state(b.get('id',b.get('','air')))[0], tuple(sorted(b.get('properties',{}).items()))


def indices(states,count=4096,minimum=4):
    bits=max(minimum,(len(states['palette'])-1).bit_length())
    if len(states['palette'])==1:
        return np.zeros(count,dtype=int)
    i=np.arange(count,dtype=np.uint64)
    n=64//bits
    return ((np.asarray(states['data'],dtype=np.uint64)[i//n] >> ((i%n)*bits)) & ((1<<bits)-1)).astype(int)


DIMENSIONS={'overworld':'Верхний мир','the_nether':'Незер','the_end':'Энд'}


def sections(world,bounds,banners=None,dimension='overworld',biomes=None):
    x,y,z,X,Y,Z=bounds
    dim=world/'dimensions/minecraft'/dimension
    for cx in range(x//16,X//16+1):
        for cz in range(z//16,Z//16+1):
            c=chunk(dim/'region',cx,cz)
            if not c:
                continue
            if banners is not None:
                for e in c.get('block_entities',[]):
                    if e.get('id')=='minecraft:banner':
                        banners[tuple(int(e[k]) for k in 'xyz')]=patterns(e.get('patterns',[]))
                    elif e.get('id') in ('minecraft:sign','minecraft:hanging_sign'):
                        banners[tuple(int(e[k]) for k in 'xyz')]=e
            for s in c.get('sections',[]):
                cy=int(s['Y'])
                if not y//16<=cy<=Y//16 or 'block_states' not in s:
                    continue
                bs=s['block_states']
                if biomes is not None and 'biomes' in s:
                    biome=s['biomes']
                    names=np.array([str(v).removeprefix('minecraft:') for v in biome['palette']])
                    biomes[cx,cy,cz]=names[indices(biome,64,1)].reshape(4,4,4)
                pal=[state(v) for v in bs['palette']]
                yield (16*cx,16*cy,16*cz),pal,indices(bs).reshape(16,16,16)


def patterns(entries):
    return tuple((str(v['pattern']).removeprefix('minecraft:'),str(v['color']))
                 for v in entries[:16] if 'pattern' in v and 'color' in v)


def blocks(world,bounds,banners=None,dimension='overworld',biomes=None):
    x,y,z,X,Y,Z=bounds
    for (a,b,c),pal,ids in sections(world,bounds,banners,dimension,biomes):
        # Skip cells outside the selection before creating Python coordinates.
        window=ids[max(0,y-b):Y-b+1,max(0,z-c):Z-c+1,max(0,x-a):X-a+1]
        mask=np.array([name not in AIR for name,_ in pal])[window]
        for j,k,i in zip(*np.where(mask)):
            yield (max(a,x)+int(i),max(b,y)+int(j),max(c,z)+int(k)),pal[window[j,k,i]]


MAP_COLORS={'grass':(108,155,67),'leaves':(57,105,58),'water':(53,107,182),
            'lava':(240,90,23),'bedrock':(70,69,73),'deepslate':(87,89,97),
            'dirt':(132,92,63),'gravel':(154,143,137),'terracotta':(185,106,80),
            'spruce':(120,81,51),'wood':(164,116,77),'planks':(207,165,112),
            'log':(128,97,60),'sand':(218,192,148),'snow':(212,222,231),
            'glass':(144,201,210),'bookshelf':(178,116,61),'shroomlight':(255,178,72),
            'glowstone':(255,217,126),'torch':(255,212,84),'netherrack':(126,53,51),
            'end_stone':(210,214,156),'obsidian':(52,42,76),'brick':(166,90,72)}


class MapLayers:
    """Cache nonempty sections, so scrubbing Y never reopens region files."""
    def __init__(self,folder,cx,cz,r=48,dimension='overworld'):
        self.size=2*r
        box=(cx-r,-64,cz-r,cx+r-1,319,cz+r-1)
        names={'air':0}
        self.slabs={}
        for (a,b,c),pal,ids in sections(folder,box,dimension=dimension):
            lut=np.array([0 if n in AIR else names.setdefault(n,len(names)) for n,_ in pal],dtype=np.uint16)
            if not lut.any():continue
            if b not in self.slabs:self.slabs[b]=np.zeros((16,self.size,self.size),np.uint16)
            x,z=a-box[0],c-box[2]
            x0,z0=max(x,0),max(z,0)
            x1,z1=min(x+16,self.size),min(z+16,self.size)
            self.slabs[b][:,z0:z1,x0:x1]=lut[ids[:,z0-z:z1-z,x0-x:x1-x]]
        self.names=list(names)
        self.colors=np.array([next((rgb for key,rgb in MAP_COLORS.items() if key in n),
                                   (130,131,134)) for n in names],np.uint8)
        self.colors[0]=(31,34,40)

    def slice(self,low,high):
        height=np.full((self.size,self.size),-1000,np.int16)
        ids=np.zeros_like(height,dtype=np.uint16)
        for b in sorted(self.slabs,reverse=True):
            if b>high or b+15<low:continue
            slab=self.slabs[b][max(0,low-b):min(16,high-b+1)][::-1]
            top=(slab!=0).argmax(axis=0)
            visible=np.take_along_axis(slab,top[None],axis=0)[0]
            take=(ids==0)&(visible!=0)
            ids[take]=visible[take]
            height[take]=min(high,b+15)-top[take]
            if ids.all():break
        return self.colors[ids],height,ids


def overview(world,cx,cz,r=48,dimension='overworld',low=-64,high=319):
    return MapLayers(world,cx,cz,r,dimension).slice(low,high)[:2]


def uid(e):
    return ''.join(f'{int(x)&0xffffffff:08x}' for x in e.get('UUID',()))


def displays(world,bounds,dimension='overworld',parents=None):
    x,_,z,X,_,Z=bounds
    folder=world/'dimensions/minecraft'/dimension/'entities'
    seen=set()
    for a in range(x//16-1,X//16+2):
        for b in range(z//16-1,Z//16+2):
            c=chunk(folder,a,b)
            stack=[(e,None) for e in c.get('Entities',[])] if c else []
            while stack:
                e,parent=stack.pop()
                identity=uid(e)
                stack.extend((child,identity or parent) for child in e.get('Passengers',[]))
                if parents is not None and identity:parents[identity]=parent
                key=tuple(e.get('UUID',()))
                if not e['id'].endswith('_display') or (key and key in seen):
                    continue
                seen.add(key)
                yield e
