import json
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
import tempfile
import math
import numpy as np
from resources import Assets

ROOT=Path(__file__).resolve().parent
SHADER=(ROOT/'light.glsl').read_text(encoding='utf8')
TYPES=['Точечный','Прожектор','Окно','Экран']
COLORS=['#ffc477','#ffb454','#ffcf7d','#74baff']


AREA=(2,3)
ASPECT={2:1.12,3:1.32}
MIN_SIZE,MAX_SIZE=.0005,32.


LOCATION_KEYS=('bounds','ambient','haze','fog','sky','lights','camera','title')
WINDOW=dict(bars=True,bar_y=0.,bar_height=.13,bar_count=1)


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
    if p['version'] not in (1,2,3):raise ValueError('Неизвестная версия проекта')
    p.setdefault('packs',[])
    p.setdefault('locations',[])
    p.setdefault('active',0)
    if not 0<=p['active']<=len(p['locations']):raise ValueError('Неверный номер локации')
    for row in [p,*p['locations']]:validate_location(row)
    p['version']=3
    return p


def validate_location(p):
    b=p['bounds']
    if len(b)!=6 or not all(type(x)==int and abs(x)<=30000000 for x in b):
        raise ValueError('Некорректные координаты локации')
    size=[b[i+3]-b[i]+1 for i in range(3)]
    if min(size)<1 or max(size)>96 or math.prod(size)>65536:raise ValueError('Неверный размер локации')
    p.setdefault('title','Область '+', '.join(map(str,b[:3])))
    if not isinstance(p['title'],str) or len(p['camera'])!=5 or not np.isfinite(p['camera']).all():
        raise ValueError('Неверная локация')
    p.setdefault('sky','#80b5ff')
    rgb(p['sky'])
    for l in p['lights']:
        if (type(l['kind'])!=int or l['kind'] not in range(4) or not isinstance(l['name'],str)
                or len(l['pos'])!=3 or len(l['target'])!=3):
            raise ValueError('Неверный источник')
        rgb(l['color'])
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
    params(dict(p,lights=[dict(l,enabled=True) for l in p['lights']]))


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
                power=power,radius=radius,width=width,volume=volume,color=COLORS[kind],enabled=True,**shape)


def project(folder,bounds,sample=False):
    low=np.array(bounds[:3])
    size=np.array(bounds[3:])-low+1
    mid=size*.5
    result=dict(version=3,world=str(folder),bounds=list(map(int,bounds)),ambient=.65,haze=.028,fog='#ffd68a',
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


def params(p):
    lights=p['lights']
    dims=np.subtract(p['bounds'][3:],p['bounds'][:3])+1
    data={'lcSize':dims,'lcEnv':[p['ambient'],p['haze']],'lcFog':rgb(p['fog'])}
    active=[l for l in lights if l['enabled']]
    for key in 'ABCDE':data['lc'+key]=np.zeros((len(active),4),'f4')
    for i,l in enumerate(active):
        if l['kind'] not in range(4):raise ValueError('Неизвестный источник')
        axis=np.subtract(l['target'],l['pos'])
        target=l['target'] if np.linalg.norm(axis)>.0001 else np.add(l['pos'],[0,-1,0])
        data['lcA'][i]=[*l['pos'],l['kind']]
        data['lcB'][i]=[*target,l['radius']]
        data['lcC'][i]=[*rgb(l['color']),l['power']]
        data['lcD'][i]=[l['width'],l['volume'],l.get('roll',0.),l.get('height',1.)]
        data['lcE'][i]=[l.get('legacy',False),l.get('bar_count',1) if l.get('bars') else 0,
                        l.get('bar_y',0.),l.get('bar_height',.13)]
    if not all(np.isfinite(v).all() for v in data.values()):raise ValueError('Некорректные параметры света')
    return len(active),data


def records(data):
    return np.stack([data['lc'+k] for k in 'ABCDE'],axis=1)


def shader(p=None):
    camera=',ivec3 cameraBlock' if p is not None else ''
    header='vec3 lcShade(vec3 albedo,vec3 p,vec3 eye'+camera+'){\n    vec3 n=normalize(cross(dFdx(p),dFdy(p)));\n'
    if p is None:
        return '''uniform int lcCount;
uniform vec3 lcSize,lcFog;
uniform vec2 lcEnv;
uniform sampler2D lcLights;
vec4 lcRead(int i,int k){
    int j=i*5+k,w=textureSize(lcLights,0).x;
    return texelFetch(lcLights,ivec2(j%w,j/w),0);
}
'''+SHADER+header+'''
    if(any(lessThan(p,vec3(-.001)))||any(greaterThan(p,lcSize+.001)))return albedo;
    return lcLocal(albedo,p,eye,n,lcSize,lcEnv,lcFog,0,lcCount);
}
'''
    def vec(v):return f'vec{len(v)}('+','.join(f'{t:.7f}' for t in v)+')'
    # Subtract block coordinates as integers before converting to local floats.
    # This keeps distant locations precise regardless of the active editor tab.
    values=[]
    cases=[]
    for row in locations(p):
        count,data=params(row)
        start=len(values)//5
        values.extend(vec(v) for v in records(data).reshape(-1,4))
        origin='ivec3('+','.join(str(int(x)) for x in row['bounds'][:3])+')'
        size=vec(data['lcSize'])
        cases.append(f'''    {{
        vec3 delta=vec3(cameraBlock-{origin}),localPos=p+delta;
        if(all(greaterThanEqual(localPos,vec3(-.001))) && all(lessThanEqual(localPos,{size}+.001)))
            return lcLocal(albedo,localPos,eye+delta,n,{size},{vec(data["lcEnv"])},{vec(data["lcFog"])},{start},{start+count});
    }}
''')
    table=',\n'.join(values or ['vec4(0.)'])
    src=f'const vec4 lcTable[{max(1,len(values))}]=vec4[]({table});\n'
    src+='vec4 lcRead(int i,int k){return lcTable[i*5+k];}\n'
    return src+SHADER+header+''.join(cases)+'    return albedo;\n}\n'


def once(text,needle,repl):
    if text.count(needle)!=1:raise ValueError('Несовместимый шейдер: '+needle)
    return text.replace(needle,repl)


def export(p,jar,dest):
    # No project strings or file paths are injected into shader source.
    code=shader(p)
    files={'pack.mcmeta':json.dumps({'pack':dict(min_format=104,max_format=104,description='LumenCraft Studio | Java 26.4'),
            'lumencraft':dict(version=3,locations=locations(p))},ensure_ascii=False,allow_nan=False)}
    with ZipFile(jar) as client:
        ver=json.loads(client.read('version.json'))
        if ver['id']!='26.4' or ver['pack_version']['resource_major']!=104:raise ValueError('Нужна Java 26.4')
        for kind in ('terrain','block','item','entity'):
            for ext in ('vsh','fsh'):
                path=f'assets/minecraft/shaders/core/{kind}.{ext}'
                src=client.read(path).decode()
                vertex=ext=='vsh'
                extra='layout(location=8) '+('out' if vertex else 'in')+' vec3 lcPosition;\n'
                if vertex:
                    pos='pos' if kind in ('terrain','block') else 'Position'
                    src=once(src,'    gl_Position =',f'    lcPosition={pos};\n    gl_Position =')
                else:
                    if kind!='terrain':extra+='#include <minecraft:globals.glsl>\n'
                    extra+=code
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
            for name in assets.overrides:z.writestr(name,assets.read(name))
        with ZipFile(tmp) as z:
            if z.testzip() or len(z.namelist())!=9+len(assets.overrides):raise IOError('Повреждён архив')
        tmp.replace(dest)
    finally:tmp.unlink(missing_ok=True)
