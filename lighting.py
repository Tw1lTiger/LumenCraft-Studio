import json
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
import tempfile
import math
import numpy as np
import bake
import sequence
import world
from resources import Assets

ROOT=Path(__file__).resolve().parent
SHADER=(ROOT/'light.glsl').read_text(encoding='utf8')
TYPES=['Точечный','Прожектор','Окно','Экран','Солнце','Диск','Туман • сфера','Туман • бокс']
COLORS=['#ffc477','#ffb454','#ffcf7d','#74baff','#ffedce','#ffc38d','#c5dbef','#b7c7db']


AREA=(2,3,5,7)
ASPECT={2:1.12,3:1.32,5:1.,7:1.}
MIN_SIZE,MAX_SIZE=.0005,32.


ENV=dict(bloom=0.,threshold=.8,focus=4.,aperture=0.,
         exposure=0.,contrast=1.,saturation=1.,warmth=0.,fog_start=.4,fog_end=192.,
         fog_height=128.,bounce=1.,steps=16,dust=0.,grain=0.,vignette=0.)
EXTRA=dict(softness=.5,blend=.55,pulse=0.,speed=1.,emission=1.,spill=1.,falloff=1.,two_sided=False,scatter=.35)
LOOK_FIELDS=('ambient','haze','fog','sky','lights','surfaces','layers','solo',*ENV)
LOCATION_KEYS=('bounds','camera','title','bake','cameras','dimension','variants',*LOOK_FIELDS)
STRIDE=7
WINDOW=dict(bars=True,bar_y=0.,bar_height=.13,bar_count=1)
FINISHES={'Обычный':(0.,0.,.5),'Стекло':(0.,1.2,.08),'Металл':(0.,1.5,.28),'Экран':(1.4,0.,.4)}


def location(p):
    return {k:p[k] for k in LOCATION_KEYS}


def locations(p):
    rows=list(p.get('locations',[]))
    rows.insert(p.get('active',0),location(p))
    return rows


def activate(p,rows,index):
    p.update(rows[index])
    p.update(active=index,locations=rows[:index]+rows[index+1:])


def migrate(p):
    if p['version'] not in (1,2,3,4):raise ValueError('Неизвестная версия проекта')
    p.setdefault('packs',[])
    p.setdefault('locations',[])
    p.setdefault('active',0)
    if not 0<=p['active']<=len(p['locations']):raise ValueError('Неверный номер локации')
    for row in [p,*p['locations']]:validate_location(row)
    p['version']=4
    return p


def validate_location(p,variant=False):
    b=p['bounds']
    if len(b)!=6 or not all(type(x)==int and abs(x)<=30000000 for x in b):
        raise ValueError('Некорректные координаты локации')
    size=[b[i+3]-b[i]+1 for i in range(3)]
    if not world.fits(size):raise ValueError('Неверный размер локации')
    p.setdefault('title','Область '+', '.join(map(str,b[:3])))
    if not isinstance(p['title'],str) or len(p['camera'])!=5 or not np.isfinite(p['camera']).all():
        raise ValueError('Неверная локация')
    p.setdefault('sky','#80b5ff')
    p.setdefault('dimension','overworld')
    if p['dimension'] not in ('overworld','the_nether','the_end'):raise ValueError('Неизвестное измерение')
    p.setdefault('bake',None)
    p.setdefault('cameras',{})
    p.setdefault('surfaces',{})
    sequence.validate(p)
    if not variant:
        variants=p.setdefault('variants',{})
        if not isinstance(variants,dict):raise ValueError('Неверные варианты освещения')
        for name,state in variants.items():
            if not isinstance(name,str) or not name.strip() or not isinstance(state,dict) or set(state)!=set(LOOK_FIELDS):
                raise ValueError('Неверный вариант освещения')
            validate_location(dict(p,**state,bake=None),True)
    if not isinstance(p['surfaces'],dict):raise ValueError('Неизвестный формат материалов')
    for key,surface in p['surfaces'].items():
        if not isinstance(key,str) or not isinstance(surface,dict) or not isinstance(surface.get('name'),str):
            raise ValueError('Некорректный материал')
        rgb(surface['tint'])
        if surface.get('finish','Обычный') not in FINISHES:raise ValueError('Неизвестное покрытие')
        for param,maximum in [('glow',8),('shine',2),('roughness',1)]:
            if type(surface[param]) not in (int,float) or not 0<=surface[param]<=maximum:
                raise ValueError('Некорректный параметр материала')
        box=surface['box']
        if len(box)!=6 or not all(type(v) in (float,int) and abs(v)<=10000 for v in box) or any(
                box[i]>box[i+3] for i in range(3)):raise ValueError('Неверные границы материала')
    if not isinstance(p['cameras'],dict) or any(not isinstance(c,list) or len(c)!=5 or
            not all(type(x) in (int,float) and math.isfinite(x) for x in c) for c in p['cameras'].values()):
        raise ValueError('Некорректный ракурс')
    for k,v in ENV.items():p.setdefault(k,v)
    if not all(type(p[k]) in (int,float) and math.isfinite(p[k]) for k in ENV):
        raise ValueError('Некорректное окружение')
    if p['steps'] not in (0,8,16,32):raise ValueError('Неизвестный профиль качества')
    rgb(p['sky'])
    for l in p['lights']:
        if (type(l['kind'])!=int or l['kind'] not in range(len(TYPES)) or not isinstance(l['name'],str)
                or len(l['pos'])!=3 or len(l['target'])!=3):
            raise ValueError('Неверный источник')
        rgb(l['color'])
        if not isinstance(l.get('group',''),str):raise ValueError('Некорректная группа')
        if 'anchor' in l and (not isinstance(l['anchor'],str) or len(l['anchor_center'])!=3
                or not np.isfinite(l['anchor_center']).all()):
            raise ValueError('Некорректная привязка источника')
        for k,v in EXTRA.items():l.setdefault(k,v)
        if not 0<=l['scatter']<=1:raise ValueError('Рассеивание вне диапазона')
        if l['kind']==2:
            for k,v in WINDOW.items():l.setdefault(k,v)
            if (not .001<=l['bar_height']<=64 or not -32<=l['bar_y']<=32
                    or l['bar_count'] not in range(1,33)):
                raise ValueError('Неверный размер переплёта')
        if l['kind'] in AREA:
            if 'height' not in l:
                l['height']=l['width']/ASPECT[l['kind']]
                l['legacy']=True
            l.setdefault('legacy',False)
            l.setdefault('linked',False)
            if not all(MIN_SIZE<=l[k]<=MAX_SIZE for k in ('width','height')):
                raise ValueError('Размер источника вне диапазона')
    bake.validate(p)
    params(dict(p,bake=None,layers={},solo=None,lights=[dict(l,enabled=True) for l in p['lights']]))


def dimensions(l,w,h,driver=None):
    if l['linked']:
        a,b=l['width'],l['height']
        factor=w/a if driver=='width' else h/b if driver=='height' else (a*w+b*h)/(a*a+b*b)
        factor=max(MIN_SIZE/min(a,b),min(MAX_SIZE/max(a,b),factor))
        w,h=a*factor,b*factor
    w,h=[max(MIN_SIZE,min(MAX_SIZE,x)) for x in (w,h)]
    return dict(width=w,height=h,legacy=l['legacy'] and (w,h)==(l['width'],l['height']))


def light(kind,pos,target,name=None,power=1.8,radius=4,width=.6,volume=.55,height=None):
    shape=dict(height=width/ASPECT[kind] if height is None else height,
               linked=False,legacy=False) if kind in AREA else {}
    if kind==2:shape.update(WINDOW)
    return dict(name=name or TYPES[kind],kind=kind,pos=list(pos),target=list(target),
                power=power,radius=radius,width=width,volume=volume,color=COLORS[kind],enabled=True,**shape,**EXTRA)


def project(folder,bounds,sample=False):
    low=np.array(bounds[:3])
    size=np.array(bounds[3:])-low+1
    mid=size*.5
    result=dict(version=4,world=str(folder),bounds=list(map(int,bounds)),ambient=.65,haze=.028,fog='#ffd68a',
                lights=[light(0,mid+[0,1,0],mid)],camera=[*(mid+[0,1,max(size)*1.1]),180.,-6.])
    if sample:
        def at(x,y,z):return (np.array([x-27,y-60,z-31])-low).tolist()
        result.update(lights=[
            light(2,at(5.42,2,5),at(1,.2,4.15),'Большое окно',2.5,7,1.04,.68),
            light(2,at(3.5,4.5,-2.43),at(2.5,3,1),'Мансарда',2.1,4,.54,.53),
            light(1,at(4.31,4.55,.72),at(3.66,4,-.025),'Настольная лампа',3.1,1.85,.55,.59),
            light(3,at(.658,4.387,-1.306),at(.658,4.387,-.6),'Монитор',1.65,1.45,.248,0)
        ],camera=[*at(1.06,2.23,6.82),151.,-14.])
    return migrate(result)


def rgb(s):
    if len(s)!=7 or s[0]!='#':raise ValueError('Цвет должен быть в формате #RRGGBB')
    return [int(s[j:j+2],16)/255 for j in (1,3,5)]


def params(p,seconds=None):
    dims=np.subtract(p['bounds'][3:],p['bounds'][:3])+1
    data={'lcSize':dims,'lcEnv':[p['ambient'],p['haze']],'lcFog':rgb(p['fog'])}
    active=sequence.active(p)
    surfaces=p.get('surfaces',{})
    for key in 'ABCDEFG':data['lc'+key]=np.zeros((len(active)+len(surfaces),4),'f4')
    atlas=bake.active(p)
    offset=int(np.prod(atlas['grid'])) if atlas else 0
    data['lcGrid']=[*atlas['grid'],atlas['resolution']] if atlas else [1,1,1,0]
    data['lcGrade']=[p[k] for k in ('exposure','contrast','saturation','warmth')]
    data['lcLens']=[p[k] for k in ('bloom','threshold','focus','aperture')]
    data['lcAir']=[p[k] for k in ('fog_start','fog_end','fog_height','bounce')]
    data['lcFx']=[p[k] for k in ('steps','dust','grain','vignette')]
    for i,l in enumerate(active):
        if l['kind'] not in range(len(TYPES)):raise ValueError('Неизвестный источник')
        axis=np.subtract(l['target'],l['pos'])
        target=l['target'] if np.linalg.norm(axis)>.0001 else np.add(l['pos'],[0,-1,0])
        data['lcA'][i]=[*l['pos'],l['kind']]
        data['lcB'][i]=[*target,l['radius']]
        data['lcC'][i]=[*rgb(l['color']),l['power']]
        if seconds is not None and l.get('keys'):data['lcC'][i]=sequence.sample(l['keys'],seconds)
        data['lcD'][i]=[l['width'],l['volume'],l.get('roll',0.),l.get('height',1.)]
        data['lcE'][i]=[l.get('scatter',.35) if l['kind']==1 else l.get('legacy',False),l.get('bar_count',1) if l.get('bars') else 0,
                        l.get('bar_y',0.),l.get('bar_height',.13)]
        if l['kind']==2:data['lcE'][i,0]+=l.get('scatter',.35)*.25
        data['lcF'][i]=[offset,l['softness'],l['blend'],l['emission']]
        data['lcG'][i]=[l['pulse'],l['speed'],l['spill'],l['falloff']*(-1 if l['two_sided'] else 1)]
        if atlas and l['kind']<6:offset+=atlas['resolution']**2//2*(1 if l['kind'] in (2,4) else 6)
    for i,s in enumerate(surfaces.values(),len(active)):
        data['lcA'][i]=[*s['box'][:3],s['roughness']]
        data['lcB'][i]=[*s['box'][3:],s['shine']]
        data['lcC'][i]=[*rgb(s['tint']),s['glow']]
        data['lcD'][i,0]=list(FINISHES).index(s.get('finish','Обычный'))
    if not all(np.isfinite(v).all() for v in data.values()):raise ValueError('Некорректные параметры света')
    return len(active),data


def records(data):
    return np.stack([data['lc'+k] for k in 'ABCDEFG'],axis=1)


def compact_bake(row,data,atlas,probes,faces):
    """Build a bounded shader representation; keep original data for editing."""
    n=atlas['resolution']
    grid=atlas['grid']
    words=np.asarray(atlas['words'],dtype='u4')
    start=math.prod(grid)
    # Average in linear light, not in the square-root encoded colour space.
    cells=words[:start].reshape(grid)
    rgb=((cells[...,None] >> np.array([0,8,16],dtype='u4')) & 255).astype(float)**2
    size=[min(4,d) for d in grid]
    for axis,count in enumerate(size):
        # Integrate equal spatial intervals, including fractional boundary cells.
        d=grid[axis]
        edges=np.arange(count+1)*d/count
        x=np.arange(d)
        weights=np.diff(np.clip(edges[:,None]-x,0,1),axis=0)*count/d
        rgb=np.moveaxis(np.tensordot(weights,rgb,axes=([1],[axis])),0,axis)
    probes.extend(int(r)+256*int(g)+65536*int(b) for r,g,b in np.rint(np.sqrt(rgb)).reshape(-1,3))
    data['lcGrid']=[*size,4]
    # Each cube face fits in four uints. Nonlinear depth preserves near detail.
    depth=words[start:].astype('<u4').view('<u2').reshape(-1,4,n//4,4,n//4)
    distance=np.quantile(depth,.5,axis=(2,4))/128.
    # Reserve 255 for open sky; sqrt alone previously lost every blocker past 72 m.
    packed=np.where(distance>=511,255,np.minimum(254,np.rint(np.log2(1+distance)*28))).astype('u4')
    cursor=0
    for i,l in enumerate(sequence.active(row)):
        if l['kind']>=6:continue
        count=1 if l['kind'] in (2,4) else 6
        data['lcF'][i,0]=len(faces)*8
        for face in packed[cursor:cursor+count]:
            faces.append(tuple(sum(int(x)<<(8*k) for k,x in enumerate(line)) for line in face))
        cursor+=count


def beam_reach(atlas,offset,axis,window,radius):
    """Read blocker distance once on export, never fetch a shadow atlas per pixel."""
    if not atlas:return radius
    n=atlas['resolution']
    if window:
        # A window frame can block the centre but leave the panes open.
        samples=[(x*n//8,y*n//8) for x in (1,3,5,7) for y in (1,3,5,7)]
    else:
        # Same cube face order and coordinate permutation as lcShadow.
        k=int(np.argmax(abs(axis)))
        offset+=(2*k+int(axis[k]<0))*n*n//2
        samples=[tuple(min(n-1,max(0,int((axis[(k+i)%3]/abs(axis[k])+1)*n*.5))) for i in (1,2))]
    depths=[]
    for x,y in samples:
        index=y*n+x
        word=atlas['words'][offset+index//2]
        depths.append(((word>>(16*(index%2)))&65535)/128.)
    return min(radius,sorted(depths)[len(depths)*3//4])


def shader(p=None,stage=''):
    camera=',ivec3 cameraBlock' if p is not None else ''
    normal='vec3(0.)' if stage=='vsh' else 'normalize(cross(dFdx(p),dFdy(p)))'
    header='vec3 lcShade(vec3 albedo,vec3 p,vec3 eye'+camera+'){\n    vec3 n='+normal+';\n'
    if p is None:
        return '''uniform int lcCount,lcSurfaces;
uniform vec3 lcSize,lcFog;
uniform vec2 lcEnv;
uniform vec4 lcGrid,lcGrade,lcAir,lcFx;
uniform float lcTime;
uniform vec2 lcScreen;
uniform usampler2D lcBake;
uint lcWord(int j){
    int w=textureSize(lcBake,0).x;
    return texelFetch(lcBake,ivec2(j%w,j/w),0).r;
}
uniform sampler2D lcLights;
vec4 lcRead(int i,int k){
    int j=i*7+k,w=textureSize(lcLights,0).x;
    return texelFetch(lcLights,ivec2(j%w,j/w),0);
}
'''+SHADER+header+'''
    if(any(lessThan(p,vec3(-.001)))||any(greaterThan(p,lcSize+.001)))return albedo;
    return lcLocal(albedo,p,eye,n,lcSize,lcEnv,lcFog,0,lcCount,lcSurfaces,0,lcGrid,lcGrade,lcAir,lcFx,vec4(0.),vec3(0.));
}
'''
    def vec(v):return f'vec{len(v)}('+','.join(f'{t:.7f}' for t in v)+')'
    def beams(table,row,atlas,tracks):
        lines=['vec3 shafts=vec3(0.);']
        if stage=='vsh' or not row['steps']:return lines[0]
        for i,(a,b,c,shape,frame,tuning,anim) in enumerate(table):
            if a[3] not in (1,2) or shape[1]<=0 or (c[3]<=0 and i not in tracks):continue
            axis=b[:3].astype(float)-a[:3]
            length=np.linalg.norm(axis)
            if length<.00001:continue
            axis/=length
            reach=beam_reach(atlas,int(tuning[0]),axis,a[3]==2,max(.01,b[3]))
            if reach<.001:continue
            o=f'eye+delta-{vec(a[:3])}'
            args=f'{o},dir,dist,{vec(axis)}'
            if a[3]==1:
                value=f'lcShaft({args},{reach:.6f},{b[3]:.6f},{shape[0]:.6f},{tuning[2]:.6f},{frame[0]:.6f})'
            else:
                right=f'lcRight({vec(axis)},{shape[2]:.6f})'
                extent=vec([shape[0],shape[0]/1.12 if frame[0]>.5 else shape[3]])
                value=f'lcShaftWindow({args},{right},{extent},{reach:.6f},{b[3]:.6f},{vec(frame)})'
            power=vec(c[:3]*c[3]*shape[1])
            if i in tracks:
                lines.append(f'vec4 beam{i}={tracks[i]}();')
                power=f'beam{i}.rgb*beam{i}.a*{shape[1]:.7f}'
            if anim[0]>0:power+=f'*(1.-{anim[0]:.6f}*(.5+.5*cos(6.2831853*lcTime*{anim[1]:.6f})))'
            lines.append(f'shafts+={power}*{value};')
        if len(lines)>1:
            lines.insert(0,'float dist=max(.0001,length(p-eye));vec3 dir=(p-eye)/dist;')
        return '\n            '.join(lines)
    # Subtract block coordinates as integers before converting to local floats.
    # This keeps distant locations precise regardless of the active editor tab.
    values=[]
    probes=[]
    faces=[]
    cases=[]
    functions=[]
    animated=[]
    for area,row in enumerate(locations(p)):
        count,data=params(row)
        start=len(values)//STRIDE
        base=len(probes)
        atlas=bake.active(row)
        # Read the original offsets before compact_bake remaps them.
        tracks={}
        for i,lamp in enumerate(sequence.active(row)):
            if not lamp.get('keys'):continue
            if stage=='fsh' and (lamp['kind'] not in (1,2) or not row['steps'] or lamp['volume']<=0):continue
            name=f'lcTrack{area}_{i}'
            tracks[i]=name
            functions.append(sequence.function(name,lamp['keys'],vec))
            if not stage:animated.append(f'case {start+i}:return {name}();')
        shafts=beams(records(data)[:count],row,atlas,tracks)
        if atlas and stage!='fsh':compact_bake(row,data,atlas,probes,faces)
        table=records(data)
        if stage=='vsh':
            table=table[:count]
        elif stage=='fsh':
            table=table[count:]
            count=0
        values.extend(vec(v) for v in table.reshape(-1,4))
        if stage=='vsh':
            # Evaluate tracks inside lcLoad instead of dispatching a second switch.
            for i,name in tracks.items():values[(start+i)*STRIDE+2]=name+'()'
        origin='ivec3('+','.join(str(int(x)) for x in row['bounds'][:3])+')'
        size=vec(data['lcSize'])
        cases.append(f'''    {{
        vec3 delta=vec3(cameraBlock-{origin}),localPos=p+delta;
        if(all(greaterThanEqual(localPos,vec3(-.001))) && all(lessThanEqual(localPos,{size}+.001))){{
            {shafts}
            return lcLocal(albedo,localPos,eye+delta,n,{size},{vec(data["lcEnv"])},{vec(data["lcFog"])},{start},{start+count},{len(row['surfaces'])},{base},{vec(data["lcGrid"])},{vec(data["lcGrade"])},{vec(data["lcAir"])},{vec(data["lcFx"])},{vec(data["lcLens"])},shafts);
        }}
    }}
''')
    if stage=='vsh':
        # Vulkan can lower dynamically indexed constants to a private copy
        # per invocation. Load one complete light from literals instead.
        lines=['void lcLoad(int i,out vec4 a,out vec4 b,out vec4 c,out vec4 d,out vec4 e,out vec4 f,out vec4 g){switch(i){']
        for i in range(0,len(values),STRIDE):
            fields=''.join(f'{k}={v};' for k,v in zip('abcdefg',values[i:i+STRIDE]))
            lines.append(f'case {i//STRIDE}:{fields}return;')
        src='\n'.join(lines)+'\ndefault:a=b=c=d=e=f=g=vec4(0.);}}\n'
    else:
        table=',\n'.join(values or ['vec4(0.)'])
        src=f'const vec4 lcTable[{max(1,len(values))}]=vec4[]({table});\n'
        src+='vec4 lcRead(int i,int k){return lcTable[i*7+k];}\n'
    globals_='#ifndef LC_GAME\nconst float lcTime=0.;const vec2 lcScreen=vec2(1920.,1080.);\n#endif\n'
    src=globals_+'#define LC_COMPACT\n'+''.join(functions)+src
    if animated:
        src+='#define LC_TRACKS\nvec4 lcAnimate(int i,vec4 c){switch(i){'+''.join(animated)+'default:return c;}}\n'
    def lookup(name,rows):
        # No dynamically indexed large constant arrays in Vulkan private storage.
        lines=[f'uvec4 {name}(int i){{switch(i){{']
        for i,values in enumerate(rows):
            lines.append(f'case {i}:return uvec4('+','.join(f'{v}u' for v in values)+');')
        return '\n'.join(lines)+'\ndefault:return uvec4(0u);}}\n'
    probes.extend([0]*(-len(probes)%4))
    src+=lookup('lcProbes',[probes[i:i+4] for i in range(0,len(probes),4)])
    src+='uint lcWord(int j){return lcProbes(j/4)[j%4];}\n'
    src+=lookup('lcFace',faces)
    if stage:
        vertex=stage=='vsh'
        src+='#define LC_VERTEX\n' if vertex else '#define LC_INTERPOLATE\n'
        for slot,var in enumerate(('vec3 lcMultiplier','vec4 lcAdditive','vec4 lcVolume'),9):
            src+=f'layout(location={slot}) '+('out ' if vertex else 'in ')+var+';\n'
    return src+SHADER+header+''.join(cases)+'    return albedo;\n}\n'


def surface_focus(p):
    """Vanilla core programs only see the current material, not the full scene."""
    rows=locations(p)
    if not any(r['aperture'] for r in rows):return ''
    cases=[]
    for row in rows:
        b=row['bounds']
        origin=','.join(str(i) for i in b[:3])
        size=','.join(str(b[i+3]-b[i]+1)+'.' for i in range(3))
        cases.append(f'''{{
            vec3 q=lcPosition-CameraOffset+vec3(CameraBlockPos-ivec3({origin}));
            if(all(greaterThanEqual(q,vec3(-.001))) && all(lessThanEqual(q,vec3({size})+.001)))
                return vec2({row['focus']:.6f},{row['aperture']:.6f});
        }}''')
    return 'vec2 lcFocus(){'+''.join(cases)+'''return vec2(1.,0.);}
vec4 lcMaterial(vec4 original){
    vec2 optics=lcFocus();
    float radius=min(12.,optics.y*abs(1.-optics.x/max(.05,length(lcPosition))));
    vec2 dx=dFdx(texCoord0),dy=dFdy(texCoord0);
    if(radius<.25)return original;
    vec2 texel=1./vec2(textureSize(Sampler0,0));
    vec3 rgb=original.rgb;
    float weight=1.;
    for(int j=0;j<8;j++){
        float a=float(j)*.78539816;
        vec2 offset=(cos(a)*dx+sin(a)*dy)*radius*.65;
        vec2 coord=texCoord0+clamp(offset,-1.5*texel,1.5*texel);
        vec4 c=textureGrad(Sampler0,coord,dx,dy);
        rgb+=c.rgb*c.a;
        weight+=c.a;
    }
    return vec4(mix(original.rgb,rgb/weight,smoothstep(.25,1.5,radius)),original.a);
}
'''


def once(text,needle,repl):
    if text.count(needle)!=1:raise ValueError('Несовместимый шейдер: '+needle)
    return text.replace(needle,repl)


def can_interpolate(p):
    # Highlights need per-fragment normals, which terrain vertices don't supply.
    return not any(s['shine'] for r in locations(p) for s in r['surfaces'].values())


def game_sources(p,fast):
    if len({row['dimension'] for row in locations(p)})>1:
        raise ValueError('Соберите измерения отдельно: шейдер различает области только по координатам.')
    fast=fast and can_interpolate(p)
    code=shader(p,'fsh' if fast else '')
    vertex_code=shader(p,'vsh') if fast else ''
    focus='' if fast else surface_focus(p)
    return vertex_code,code,focus


def budget(p,fast):
    rows=locations(p)
    vertex,fragment,focus=game_sources(p,fast)
    counts=[len(sequence.active(r)) for r in rows]
    beams=fragment.count('*lcShaft(')+fragment.count('*lcShaftWindow(')
    size=len(vertex)+len(fragment)+len(focus)
    warnings=[]
    if size>128*1024:warnings.append('Большой шейдер: разделите локации на несколько ZIP.')
    if beams>24:warnings.append('Много лучей: уменьшите яркость ненужных до нуля.')
    if not vertex and max(counts)>16:warnings.append('Более 16 источников на пиксель. Для режима FPS отключите блики.')
    return [f'Максимум источников в локации: {max(counts)} · Лучей в ZIP: {beams}',
            f'Код освещения: {size/1024:.1f} КиБ · Выборок размытия: {8 if focus else 0}'],warnings


def export(p,jar,dest,progress=lambda value:None,fast=False):
    progress(0)
    rows=locations(p)
    if sum(len(r['bake']['words'])*4 for r in rows if r['bake'])>16<<20:
        raise ValueError('Карты запекания превышают 16 МиБ. Разделите локации на несколько ZIP.')
    vertex_code,code,focus=game_sources(p,fast)
    fast=bool(vertex_code)
    files={}
    # Keep editor-only maps out of the game's JSON parser.
    for i,row in enumerate(rows):
        if row['bake']:
            files[f'lumencraft/{i}.bin']=np.asarray(row['bake']['words'],dtype='<u4').tobytes()
            rows[i]=dict(row,bake=None,binary_bake={k:v for k,v in row['bake'].items() if k!='words'})
    files['pack.mcmeta']=json.dumps({'pack':dict(min_format=104,max_format=104,description='LumenCraft Studio | Java 26.4'),
            'lumencraft':dict(version=4,fast=fast,locations=rows)},ensure_ascii=False,allow_nan=False)
    if len(files['pack.mcmeta'].encode())>16<<20:raise ValueError('Описание локаций превышает 16 МиБ')
    with ZipFile(jar) as client:
        ver=json.loads(client.read('version.json'))
        if ver['id']!='26.4' or ver['pack_version']['resource_major']!=104:raise ValueError('Нужна Java 26.4')
        for index,kind in enumerate(('terrain','block','item','entity')):
            progress(10+index*10)
            for ext in ('vsh','fsh'):
                path=f'assets/minecraft/shaders/core/{kind}.{ext}'
                src=client.read(path).decode()
                vertex=ext=='vsh'
                extra='layout(location=8) '+('out' if vertex else 'in')+' vec3 lcPosition;\n'
                if not vertex or fast:
                    if kind!='terrain':extra+='#include <minecraft:globals.glsl>\n'
                    extra+='#define LC_GAME\n#define lcTime (GameTime*1200.)\n#define lcScreen ScreenSize\n'
                if vertex:
                    pos='pos' if kind in ('terrain','block') else 'Position'
                    setup=f'    lcPosition={pos};\n'
                    if fast:
                        extra+=vertex_code
                        setup+='''    lcAdditive=vec4(0.);
    lcVolume=vec4(0.);
    lcMultiplier=lcShade(vec3(1.),lcPosition-CameraOffset,-CameraOffset,ivec3(CameraBlockPos));
'''
                    src=once(src,'    gl_Position =',setup+'    gl_Position =')
                else:
                    extra+=code
                    if focus:
                        extra+=focus
                        sample='texture(Sampler0, texCoord0)'
                        if kind=='terrain':
                            sample='(UseRgss == 1 ? sampleRGSS(Sampler0, texCoord0, 1.0f / TextureSize) : sampleNearest(Sampler0, texCoord0, 1.0f / TextureSize))'
                        src=once(src,sample,'lcMaterial('+sample+')')
                    line='fragColor = calculateFinalColor(color);'
                    src=once(src,line,line+f'''
    fragColor.rgb=lcShade(fragColor.rgb,lcPosition-CameraOffset,-CameraOffset,ivec3(CameraBlockPos));''')
                files[path]=once(src,'void main() {',extra+'\nvoid main() {')
    with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as f:tmp=Path(f.name)
    try:
        if any(Path(f).resolve()==dest.resolve() for f in p['packs']):
            raise ValueError('Сохраните сборку отдельно от подключённых паков')
        with Assets(jar,p['packs']) as assets, ZipFile(tmp,'w',ZIP_DEFLATED) as z:
            for name,body in files.items():z.writestr(name,body)
            for index,name in enumerate(assets.overrides):
                progress(50+40*index//len(assets.overrides))
                z.writestr(name,assets.read(name))
        progress(90)
        with ZipFile(tmp) as z:
            if z.testzip() or len(z.namelist())!=len(files)+len(assets.overrides):raise IOError('Повреждён архив')
        progress(99)
        tmp.replace(dest)
    finally:tmp.unlink(missing_ok=True)
