"""Resolve installed Java models and entity instances into a batched viewport mesh."""
import base64
from collections import Counter
import hashlib
import io
import json
from pathlib import Path
import re
from resources import Assets,asset

import numpy as np
from PIL import Image
import world

ROOT=Path(__file__).resolve().parent
SPECIAL=json.loads((ROOT/'special.json').read_text())
DYES=dict(white='f9fffe',orange='f9801d',magenta='c74ebd',light_blue='3ab3da',
          yellow='fed83d',lime='80c71f',pink='f38baa',gray='474f52',light_gray='9d9d97',
          cyan='169c9c',purple='8932b8',blue='3c44aa',brown='835432',green='5e7c16',
          red='b02e26',black='1d1d21')
CHESTS={'chest':'normal','trapped_chest':'trapped','ender_chest':'ender',
        'copper_chest':'copper','exposed_copper_chest':'copper_exposed',
        'weathered_copper_chest':'copper_weathered','oxidized_copper_chest':'copper_oxidized'}
CORNERS={k:np.array(v,float) for k,v in json.loads((ROOT/'faces.json').read_text()).items()}
UV=np.array([[0,0],[0,1],[1,1],[1,0]],float)
TRI=[0,1,2,0,2,3]
HEAD={'north':(8,8),'south':(24,8),'west':(16,8),'east':(0,8),'up':(8,0),'down':(16,0)}


def rotation(axis,angle):
    a=np.deg2rad(angle)
    c,s=np.cos(a),np.sin(a)
    return np.roll(np.array([[1,0,0],[0,c,-s],[0,s,c]]),axis,(0,1))


def quat(v):
    x,y,z,w=np.asarray(v,float)
    return np.array([[1-2*y*y-2*z*z,2*x*y-2*z*w,2*x*z+2*y*w],
                     [2*x*y+2*z*w,1-2*x*x-2*z*z,2*y*z-2*x*w],
                     [2*x*z-2*y*w,2*y*z+2*x*w,1-2*x*x-2*y*y]])


def transform(e):
    yaw,pitch=e.get('Rotation',(0,0))
    r=rotation(1,-yaw)@rotation(0,pitch)
    t=e.get('transformation',{})
    if hasattr(t,'get'):
        ident=(0,0,0,1)
        m=quat(t.get('left_rotation',ident))@np.diag(t.get('scale',(1,1,1)))@quat(t.get('right_rotation',ident))
        delta=t.get('translation',(0,0,0))
    else:
        t=np.array(t,float).reshape(4,4)
        m,delta=t[:3,:3],t[:3,3]
    return r@m,np.asarray(e['Pos'],float)+r@delta


def matches(condition,props):
    for name,value in condition.items():
        if name=='OR':
            if not any(matches(v,props) for v in value):return False
        elif name=='AND':
            if not all(matches(v,props) for v in value):return False
        elif name in props and props[name] not in str(value).split('|'):
            return False
    return True


class Models:
    def __init__(self,jar):
        self.jar=jar
        self.layers=[]
        self.tex={}
        self.cache={}
        self.issues=Counter()
        self.animations={}
        self.colors={}
        self.maps={}
        self.emissive={}
        if json.loads(jar.read('version.json'))['id']!='26.4':
            raise ValueError('Выберите клиентский JAR версии 26.4')

    def texture(self,key,tint=None):
        if tint:
            cachekey=(key,tint)
            if cachekey in self.tex:return self.tex[cachekey]
            source=self.texture(key)
            def color(pixels):
                result=pixels.copy()
                result[:,:,:3]=pixels[:,:,:3]*(np.array(tint)/255.)
                return result
            layer=len(self.layers)
            self.layers.append(color(self.layers[source]))
            if source in self.emissive:self.emissive[layer]=self.emissive[source]
            if source in self.animations:
                frames,ticks=self.animations[source]
                self.animations[layer]=([color(f) for f in frames],ticks)
            self.tex[cachekey]=layer
            return layer
        if key in self.tex:return self.tex[key]
        try:
            if key.startswith('skin/'):
                digest=hashlib.sha1(key[5:].encode('utf-16le')).hexdigest()
                raw=(world.BASE/'meta/assets/skins'/digest[:2]/digest).read_bytes()
            else:
                raw=self.jar.read(asset('textures',key,'png'))
            im=Image.open(io.BytesIO(raw)).convert('RGBA')
            if not key.startswith('skin/'):
                emission=asset('textures',key+'_e','png')
                if emission in self.jar.NameToInfo:
                    try:
                        glow=Image.open(io.BytesIO(self.jar.read(emission))).convert('RGBA')
                        self.emissive[len(self.layers)]=np.asarray(glow.resize((64,64),Image.Resampling.NEAREST))
                    except OSError:self.issues['Карта свечения: '+key]+=1
            if im.height>im.width:
                meta=asset('textures',key,'png.mcmeta')
                if meta in self.jar.NameToInfo:
                    try:
                        anim=json.loads(self.jar.read(meta))['animation']
                        count=im.height//im.width
                        sequence=anim.get('frames') or range(count)
                        frames,ticks=[],[]
                        for entry in sequence[:256]:
                            i=int(entry['index'] if isinstance(entry,dict) else entry)
                            if not 0<=i<count:continue
                            delay=anim.get('frametime',1)
                            if isinstance(entry,dict):delay=entry.get('time',delay)
                            ticks.append(max(1,int(delay)))
                            box=(0,i*im.width,im.width,(i+1)*im.width)
                            frames.append(np.asarray(im.crop(box).resize((64,64),Image.Resampling.NEAREST)))
                        if len(frames)>1:
                            self.animations[len(self.layers)]=(frames,np.cumsum(ticks))
                            im=Image.fromarray(frames[0])
                    except (KeyError,TypeError,ValueError,AttributeError):
                        self.issues['Анимация: '+key]+=1
                im=im.crop((0,0,im.width,im.width))
            im=im.resize((64,64),Image.Resampling.NEAREST)
        except (KeyError,OSError):
            self.issues['Нет текстуры: '+key[:30]]+=1
            im=Image.new('RGBA',(64,64),(167,87,136,255))
        self.tex[key]=len(self.layers)
        self.layers.append(np.asarray(im))
        return self.tex[key]

    def read(self,path):
        folder,key=path.split('/',1)
        return json.loads(self.jar.read(asset(folder,key,'json')))

    def variants(self,name,props):
        bs=self.read('blockstates/'+name)
        for cond,obj in bs.get('variants',{}).items():
            if matches(dict(v.split('=') for v in cond.split(',') if v),props):
                yield obj
                break
        for item in bs.get('multipart',[]):
            if matches(item.get('when',{}),props):yield item['apply']

    def tint(self,biome,kind):
        key=biome,kind
        if key in self.colors:return self.colors[key]
        try:
            profile=json.loads(self.jar.read('data/minecraft/worldgen/biome/'+biome+'.json'))
            effects=profile['effects']
            override=effects.get(kind+'_color')
            if override:
                color=tuple(bytes.fromhex(override.lstrip('#'))) if isinstance(override,str) else tuple(override>>i&255 for i in (16,8,0))
            elif kind=='grass' and effects.get('grass_color_modifier')=='swamp':
                color=(106,112,57)
            else:
                if kind not in self.maps:
                    raw=self.jar.read('assets/minecraft/textures/colormap/'+kind+'.png')
                    self.maps[kind]=Image.open(io.BytesIO(raw)).convert('RGB')
                temp=max(0,min(1,profile['temperature']))
                rain=max(0,min(1,profile['downfall']))*temp
                image=self.maps[kind]
                color=image.getpixel((int((1-temp)*(image.width-1)),int((1-rain)*(image.height-1))))
                if kind=='grass' and effects.get('grass_color_modifier')=='dark_forest':
                    color=tuple((c+d)//2 for c,d in zip(color,(40,52,10)))
        except (KeyError,ValueError,OSError,TypeError):
            color={'grass':(145,189,89),'foliage':(119,171,68),'water':(63,118,228)}[kind]
            self.issues['Цвет биома: '+biome]+=1
        self.colors[key]=color
        return color

    def elements(self,variant,biome='plains'):
        textures={}
        elements=None
        path=variant['model']
        for _ in range(20):
            model=self.read('models/'+path.removeprefix('minecraft:'))
            textures={**model.get('textures',{}),**textures}
            if elements is None:elements=model.get('elements')
            path=model.get('parent')
            if not path:break
        rot=rotation(1,-variant.get('y',0))@rotation(0,-variant.get('x',0))
        for el in elements or []:
            a,b=np.array(el['from'])/16,np.array(el['to'])/16
            for side,face in el['faces'].items():
                tex=face['texture']
                for _ in range(12):
                    if isinstance(tex,dict):tex=tex['sprite']
                    if not tex.startswith('#'):break
                    tex=textures[tex[1:]]
                p=a+(b-a)*CORNERS[side]
                if 'uv' in face:
                    u,v,U,V=np.array(face['uv'])/16
                    uv=UV*[U-u,V-v]+[u,v]
                else:
                    x,y,z=p.T
                    uv=np.column_stack({'north':(1-x,1-y),'south':(x,1-y),'west':(z,1-y),
                                        'east':(1-z,1-y),'up':(x,z),'down':(x,1-z)}[side])
                uv=np.roll(uv,face.get('rotation',0)//90,axis=0)
                if 'rotation' in el:
                    r=el['rotation']
                    origin=np.array(r.get('origin',[8,8,8]))/16
                    for axis,key in enumerate('xyz'):
                        angle=r.get(key,r.get('angle',0) if key==r.get('axis') else 0)
                        if angle:p=(p-origin)@rotation(axis,angle).T+origin
                p=(p-.5)@rot.T+.5
                tint=None
                if 'tintindex' in face:
                    if 'spruce_leaves' in tex:tint=(97,153,97)
                    elif 'birch_leaves' in tex:tint=(128,167,85)
                    elif 'leaves' in tex or 'vine' in tex:tint=self.tint(biome,'foliage')
                    elif 'grass' in tex or 'fern' in tex:tint=self.tint(biome,'grass')
                yield np.column_stack((p,uv,np.full(4,self.texture(tex,tint))))

    def banner_layer(self,color,patterns):
        key=('banner',color,patterns)
        if key in self.tex:return self.tex[key]
        cloth=self.layers[self.texture('entity/banner/banner_base')].copy()
        for name,dye in (('base',color),)+patterns:
            path='entity/banner/'+name
            if dye not in DYES or 'assets/minecraft/textures/'+path+'.png' not in self.jar.NameToInfo:
                self.issues['Узор знамени: '+name]+=1
                continue
            layer=self.layers[self.texture(path)]
            tint=np.array(list(bytes.fromhex(DYES[dye])))/255
            alpha=layer[:,:,3:4]/255
            cloth[:,:,:3]=cloth[:,:,:3]*(1-alpha)+layer[:,:,:3]*tint*alpha
        self.tex[key]=len(self.layers)
        self.layers.append(cloth)
        return self.tex[key]

    def special(self,name,props,patterns):
        angle={'south':0,'west':-90,'north':180,'east':90}.get(props.get('facing'),0)
        if name.endswith('_banner'):
            wall=name.endswith('_wall_banner')
            if not wall:angle=-22.5*int(props.get('rotation',0))
            color=name.removesuffix('_banner').removesuffix('_wall')
            faces=np.array(SPECIAL['wall' if wall else 'standing'],float)
            faces[:,:,5]=np.where(faces[:,:,5],self.banner_layer(color,patterns),
                                  self.texture('entity/banner/banner_base'))
        else:
            part=props.get('type','single')
            if part not in ('left','right'):part='single'
            texture=CHESTS[name.removeprefix('waxed_')]
            if part!='single':texture+='_'+part
            faces=np.array(SPECIAL[part],float)
            faces[:,:,5]=self.texture('entity/chest/'+texture)
        faces[:,:,:3]=(faces[:,:,:3]-.5)@rotation(1,angle).T+.5
        return faces

    def block(self,key,patterns=(),biome='plains',neighbors=()):
        if key[0] in ('water','lava'):
            name=key[0]
            level=int(dict(key[1]).get('level',0))
            height=1. if 'up' in neighbors else (8-level%8)/9
            layer=self.texture('block/'+name+'_still',self.tint(biome,'water') if name=='water' else None)
            return np.array([np.column_stack((p*[1,height,1],UV,np.full(4,layer))) for side,p in CORNERS.items()
                             if side not in neighbors])
        if key[0].endswith('_banner') or key[0].removeprefix('waxed_') in CHESTS:
            tag=(key,patterns)
            if tag not in self.cache:self.cache[tag]=self.special(key[0],dict(key[1]),patterns)
            return self.cache[tag]
        tag=key,biome
        if tag not in self.cache:
            faces=[]
            try:
                for v in self.variants(key[0],dict(key[1])):
                    faces.extend(self.elements(v[0] if isinstance(v,list) else v,biome))
            except (KeyError,IndexError):
                self.issues['Модель: '+key[0]]+=1
            if not faces:
                self.issues['Упрощено: '+key[0]]+=1
                faces=[np.column_stack((p,UV,np.full(4,self.texture('block/stone')))) for p in CORNERS.values()]
            self.cache[tag]=np.array(faces)
        if key[0].endswith('_sign') and isinstance(patterns,dict):
            return self.sign(self.cache[tag],patterns)
        return self.cache[tag]

    def sign(self,model,entity):
        # The largest pair of opposing faces are the printable sides of the board.
        edges=model[:,[1,3],:3]-model[:,0:1,:3]
        areas=np.linalg.norm(np.cross(edges[:,0],edges[:,1]),axis=1)
        sides=np.argsort(-areas,kind='stable')[:2]
        layers=[model]
        for index,key in zip(sides[::-1],('front_text','back_text')):
            data=entity.get(key,{})
            lines=data.get('messages',())
            if not lines:continue
            from display_text import chunks
            text='\n'.join(''.join(s for s,_ in chunks(line)) for line in lines)
            if not text.strip():continue
            dye=DYES.get(str(data.get('color','black')),'191919')
            label=self.text(dict(text=dict(text=text,color='#'+dye),background=0,line_width=480))
            if label is None:continue
            face=model[index,:,:3]
            across,down=edges[index,1],edges[index,0]
            normal=np.cross(down,across)
            center=face.mean(0)+.002*normal/max(1e-8,np.linalg.norm(normal))
            label[0,:,:3]=center+(.92*(label[0,:,3:4]-.5))*across+(.88*(label[0,:,4:5]-.5))*down
            layers.append(label)
            if data.get('has_glowing_text'):
                layer=int(label[0,0,5])
                self.emissive[layer]=self.layers[layer]
        return np.concatenate(layers)

    def text(self,e):
        from display_text import raster
        result=raster(e)
        if result is None:return None
        pixels,width,height=result
        key=('text',hashlib.sha256(pixels).hexdigest())
        if key not in self.tex:
            self.tex[key]=len(self.layers)
            self.layers.append(pixels)
        quad=np.array([[-.5,0,0],[.5,0,0],[.5,1,0],[-.5,1,0]])*[width,height,1]
        uv=np.array([[0,1],[1,1],[1,0],[0,0]])
        return np.array([np.column_stack((quad,uv,np.full(4,self.tex[key])))])

    def head(self,item):
        try:
            profile=item['components']['minecraft:profile']
            value=next(v['value'] for v in profile['properties'] if v['name']=='textures')
            url=json.loads(base64.b64decode(value))['textures']['SKIN']['url']
            key=url.split('/')[-1]
            if not re.fullmatch('[a-f0-9]{32,64}',key):raise ValueError()
        except (ValueError,KeyError,StopIteration,TypeError):
            self.issues['Нет профиля головы']+=1
            key='missing'
        layer=self.texture('skin/'+key)
        return np.array([np.column_stack(((p-.5)*.5,(UV*8+HEAD[side])/64,np.full(4,layer)))
                         for side,p in CORNERS.items()])


class Objects(list):
    def __init__(self):
        super().__init__()
        self.ids=[]
        self.centers={}
        self.materials=[]
        self.parents={}
        self.animations={}
        self.emissive={}
        self.billboards={}

    def window(self,index):
        name,center,display=self[index]
        if display or 'glass' not in name:raise ValueError('Выберите стеклянный блок в геометрии')
        cells={tuple(np.floor(p).astype(int)) for n,p,d in self if not d and 'glass' in n}
        def connected(axis):
            pending=[tuple(np.floor(center).astype(int))]
            found=set()
            while pending:
                cell=pending.pop()
                if cell in found or cell not in cells:continue
                found.add(cell)
                for i in (axis,1):
                    for step in (-1,1):
                        pending.append(cell[:i]+(cell[i]+step,)+cell[i+1:])
            return np.array(list(found))
        plane=max((connected(0),connected(2)),key=len)
        low,high=plane.min(0),plane.max(0)+1
        size=high-low
        axis=0 if size[2]>1 else 2
        return (low+high)*.5,axis,min(32,max(size[0],size[2])/2),min(32,size[1]/2)

    def surface_boxes(self,mesh,keys):
        if not keys:return {}
        # Reduce once per mesh rather than scanning all faces per material.
        low=np.full((len(self),3),np.inf)
        high=-low
        ids=mesh[:,0,6].astype(int)
        np.minimum.at(low,ids,mesh[:,:,:3].min(axis=1))
        np.maximum.at(high,ids,mesh[:,:,:3].max(axis=1))
        return {key:low[i].tolist()+high[i].tolist() for i,key in enumerate(self.ids)
                if key in keys and np.isfinite(low[i]).all()}

    def follow(self,lights):
        missing=[]
        for light in lights:
            if not light.get('anchor'):continue
            center=self.centers.get(light['anchor'])
            if center is None:
                missing.append(light['name'])
                continue
            shift=np.subtract(center,light['anchor_center'])
            if np.any(shift):
                for key in ('pos','target'):light[key]=np.add(light[key],shift).tolist()
                light['anchor_center']=center.copy()
        return missing


def buried_faces(mesh,images,objects):
    """Only omit vertical seams of adjacent solid unit blocks; keep tops for Y slicing."""
    hidden=np.zeros(len(mesh),bool)
    solid=(images[:,:,:,3]==255).all(axis=(1,2))
    blocks=np.array([not display for _,_,display in objects])
    ids=mesh[:,0,6].astype(int)
    counts=np.bincount(ids,minlength=len(objects))
    candidates=np.flatnonzero((counts[ids]==6)&blocks[ids])
    if not len(candidates):return hidden
    faces=mesh[candidates,:,:3].reshape(-1,6,4,3)
    centers=faces.mean(axis=2)
    low=faces.min(axis=(1,2))
    high=faces.max(axis=(1,2))
    full=((high-low==1).all(axis=1)&(low==np.floor(low)).all(axis=1)
          &(low>=0).all(axis=1)&(high<=world.MAX_AXIS).all(axis=1)
          &((faces==low[:,None,None,:])|(faces==high[:,None,None,:])).all(axis=(1,2,3))
          &solid[mesh[candidates,0,5].astype(int)].reshape(-1,6).all(axis=1))
    normal=(centers-low[:,None,:]-.5)*2
    full&=(abs(normal).sum(axis=2)==1).all(axis=1)
    full&=(normal.sum(axis=1)==0).all(axis=1)&(abs(normal).sum(axis=1)==2).all(axis=1)
    if not full.any():return hidden
    coords=low[full].astype(int)+1
    grid=np.zeros(tuple(coords.max(axis=0)+2),bool)
    grid[tuple(coords.T)]=True
    sides=normal[full].astype(int)
    neighbor=coords[:,None,:]+sides
    occupied=grid[tuple(neighbor.transpose(2,0,1))]
    # Retain edge faces along exposed walls: rounding at a shared edge can
    # otherwise leave a pinhole in the depth buffer at grazing angles.
    interior=np.zeros_like(grid)
    interior[tuple(coords.T)]=occupied.all(axis=1)
    buried=occupied & (sides[:,:,1]==0) & (
        occupied.all(axis=1)[:,None] | interior[tuple(neighbor.transpose(2,0,1))])
    hidden[candidates.reshape(-1,6)[full].ravel()]=buried.ravel()
    return hidden


def load(folder,bounds,jar,packs=(),dimension='overworld'):
    world.player(folder)
    low=np.array(bounds[:3])
    high=np.array(bounds[3:])+1
    if not world.fits(high-low):
        raise ValueError(f'Область: до {world.MAX_AXIS} блоков на сторону и {world.MAX_VOLUME} по объёму.')
    objects=Objects()
    arrays=[]
    used=0
    stats=Counter()
    def add(name,faces,offset,matrix=None,display=False,identity=None):
        nonlocal used
        f=faces.copy()
        if matrix is not None:f[:,:,:3]=f[:,:,:3]@matrix.T
        f[:,:,:3]+=offset-low
        pos=f[:,:,:3].reshape(-1,3)
        mn,mx=pos.min(0),pos.max(0)
        if display and ((mx<0).any() or (mn>high-low).any()):return
        objects.append((name,((mn+mx)/2).tolist(),display))
        objects.ids.append(identity)
        if identity:objects.centers[identity]=objects[-1][1]
        objects.materials.append(set(f[:,0,5].astype(int)))
        # Write directly into contiguous batches instead of a separate allocation
        # and a double-precision concatenate for every block and Display.
        if not arrays or used+len(f)>len(arrays[-1]):
            if arrays:arrays[-1]=arrays[-1][:used]
            arrays.append(np.empty((max(8192,len(f)),4,7),dtype='f4'))
            used=0
        batch=arrays[-1][used:used+len(f)]
        batch[:,:,:6]=f
        batch[:,:,6]=len(objects)-1
        used+=len(f)
        stats['display' if display else 'blocks']+=1
    with Assets(jar,packs) as source:
        models=Models(source)
        for path,count in source.conflicts.items():models.issues['Замены из '+path]=count
        banners,biomes={},{}
        blocks=dict(world.blocks(folder,bounds,banners,dimension,biomes))
        normals={side:tuple((face.mean(0)*2-1).astype(int)) for side,face in CORNERS.items()}
        for p,key in blocks.items():
            x,y,z=p
            names=biomes.get((x//16,y//16,z//16))
            biome=str(names[y%16//4,z%16//4,x%16//4]) if names is not None else 'plains'
            adjacent=set()
            if key[0] in ('water','lava'):
                adjacent={side for side,(dx,dy,dz) in normals.items()
                          if blocks.get((x+dx,y+dy,z+dz),(None,))[0]==key[0]}
                if len(adjacent)==6:
                    stats['interior']+=1
                    continue
            add(key[0],models.block(key,banners.get(p,()),biome,adjacent),p,identity='block:'+','.join(map(str,p)))
        for e in world.displays(folder,bounds,dimension,objects.parents):
            stats['scanned']+=1
            if e['id'].endswith('text_display'):
                faces=models.text(e)
                if faces is None:stats['empty']+=1
                else:
                    m,p=transform(e)
                    mode=str(e.get('billboard','fixed'))
                    before=len(objects)
                    add('text_display',faces,p,m,True,world.uid(e))
                    if len(objects)>before and mode in ('center','vertical','horizontal'):
                        objects.billboards[before]=(mode,p-low)
                continue
            item=e.get('item')
            key=world.state(e.get('block_state',item or 'air'))
            if key[0] in world.AIR:
                stats['empty']+=1
                continue
            m,p=transform(e)
            if item and key[0]=='player_head':
                faces=models.head(item)
            elif item and key[0].endswith('_banner'):
                faces=models.block(key,world.patterns(item.get('components',{}).get('minecraft:banner_patterns',[])))
                p-=m@np.full(3,.5)
            elif item and 'assets/minecraft/textures/item/'+key[0]+'.png' in source.NameToInfo:
                face=CORNERS['south']-[.5,.5,1.]
                faces=np.array([np.column_stack((face,UV,np.full(4,models.texture('item/'+key[0]))))])
            else:
                faces=models.block(key)
                if item:p-=m@np.full(3,.5)
            add(key[0],faces,p,m,True,world.uid(e) or None)
        objects.animations=models.animations
        objects.emissive=models.emissive
        objects.sprites={}
        for key,i in models.tex.items():
            tint=None
            if isinstance(key,tuple) and len(key)==2 and isinstance(key[1],tuple):key,tint=key
            if isinstance(key,str) and not key.startswith('skin/'):
                path=asset('textures',key,'png')
                if path in source.NameToInfo:objects.sprites[i]=(path,tint)
        names={i:str(k) for k,i in models.tex.items()}
        objects.materials=[', '.join(names.get(i,'?') for i in sorted(ids)) for ids in objects.materials]
    if not arrays:raise ValueError('В выделении нет видимых объектов.')
    arrays[-1]=arrays[-1][:used]
    mesh=np.concatenate(arrays)
    arrays.clear()
    if not np.isfinite(mesh).all():raise ValueError('Неверная трансформация в сохранении.')
    images=np.stack(models.layers)
    objects.buried=buried_faces(mesh,images,objects)
    stats['buried']=int(objects.buried.sum())
    return mesh,images,objects,stats,models.issues
