import json
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
import tempfile
import math
import numpy as np

ROOT=Path(__file__).resolve().parent
SHADER=(ROOT/'light.glsl').read_text(encoding='utf8')
LIMIT=8
TYPES=['Точечный','Прожектор','Окно','Экран']
COLORS=['#ffc477','#ffb454','#ffcf7d','#74baff']


AREA=(2,3)
ASPECT={2:1.12,3:1.32}
MIN_SIZE,MAX_SIZE=.0005,32.


def migrate(p):
    if p['version'] not in (1,2):raise ValueError('Неизвестная версия проекта')
    p.setdefault('sky','#80b5ff')
    rgb(p['sky'])
    for l in p['lights']:
        if l['kind'] in AREA:
            if 'height' not in l:
                l['height']=l['width']/ASPECT[l['kind']]
                l['legacy']=True
            l.setdefault('legacy',False)
            l.setdefault('linked',False)
            if not all(MIN_SIZE<=l[k]<=MAX_SIZE for k in ('width','height')):
                raise ValueError('Размер источника вне диапазона')
    p['version']=2
    return p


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
    return dict(name=name or TYPES[kind],kind=kind,pos=list(pos),target=list(target),
                power=power,radius=radius,width=width,volume=volume,color=COLORS[kind],enabled=True,**shape)


def project(folder,bounds,sample=False):
    low=np.array(bounds[:3])
    size=np.array(bounds[3:])-low+1
    mid=size*.5
    result=dict(version=2,world=str(folder),bounds=list(map(int,bounds)),ambient=.65,haze=.028,fog='#ffd68a',
                lights=[light(0,mid+[0,1,0],mid)],camera=[*(mid+[0,1,max(size)*1.1]),180.,-6.])
    if sample:
        def at(x,y,z):return (np.array([x-27,y-60,z-31])-low).tolist()
        result.update(lights=[
            light(2,at(5.42,2,5),at(1,.2,4.15),'Большое окно',2.5,7,1.04,.68),
            light(2,at(3.5,4.5,-2.43),at(2.5,3,1),'Мансарда',2.1,4,.54,.53),
            light(1,at(4.31,4.55,.72),at(3.66,4,-.025),'Настольная лампа',3.1,1.85,.55,.59),
            light(3,at(.658,4.387,-1.306),at(.658,4.387,-.6),'Монитор',1.65,1.45,.248,0)
        ],camera=[*at(1.06,2.23,6.82),151.,-14.])
    return result


def rgb(s):
    if len(s)!=7 or s[0]!='#':raise ValueError('Цвет должен быть в формате #RRGGBB')
    return [int(s[j:j+2],16)/255 for j in (1,3,5)]


def params(p):
    lights=p['lights']
    if len(lights)>LIMIT:raise ValueError('До 8 источников в первом профиле')
    dims=np.subtract(p['bounds'][3:],p['bounds'][:3])+1
    # Eight compatibility bits preserve the original radial spill of v1 lights.
    data={'lcSize':dims,'lcEnv':[p['ambient'],p['haze'],0],'lcFog':rgb(p['fog'])}
    for key in 'ABCD':data['lc'+key]=np.zeros((LIMIT,4),'f4')
    active=[l for l in lights if l['enabled']]
    for i,l in enumerate(active):
        if l['kind'] not in range(4):raise ValueError('Неизвестный источник')
        axis=np.subtract(l['target'],l['pos'])
        target=l['target'] if np.linalg.norm(axis)>.0001 else np.add(l['pos'],[0,-1,0])
        data['lcA'][i]=[*l['pos'],l['kind']]
        data['lcB'][i]=[*target,l['radius']]
        data['lcC'][i]=[*rgb(l['color']),l['power']]
        if l.get('legacy'):data['lcEnv'][2]|=1<<i
        data['lcD'][i]=[l['width'],l['volume'],l.get('roll',0.),l.get('height',1.)]
    if not all(np.isfinite(v).all() for v in data.values()):raise ValueError('Некорректные параметры света')
    return len(active),data


def shader(p=None):
    if p is None:
        return ('uniform int lcCount;\nuniform vec3 lcSize,lcFog,lcEnv;\n'+
                ''.join(f'uniform vec4 lc{k}[{LIMIT}];\n' for k in 'ABCD')+SHADER)
    n,data=params(p)
    def vec(v):return f'vec{len(v)}('+','.join(f'{t:.7f}' for t in v)+')'
    src=f'const int lcCount={n};\n'
    for k,val in data.items():
        if np.ndim(val)==1:src+=f'const vec{len(val)} {k}={vec(val)};\n'
        else:
            m=max(1,n)
            src+=f'const vec4 {k}[{m}]=vec4[]('+','.join(map(vec,val[:m]))+');\n'
    return src+SHADER


def once(text,needle,repl):
    if text.count(needle)!=1:raise ValueError('Несовместимый шейдер: '+needle)
    return text.replace(needle,repl)


def export(p,jar,dest):
    # No project strings or file paths are injected into shader source.
    code=shader(p)
    origin=','.join(f'{int(i)}.' for i in p['bounds'][:3])
    files={'pack.mcmeta':json.dumps({'pack':dict(min_format=104,max_format=104,description='LumenCraft Studio | Java 26.4')})}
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
    vec3 eye=vec3(CameraBlockPos)-CameraOffset-vec3({origin});
    fragColor.rgb=lcShade(fragColor.rgb,lcPosition+eye,eye);''')
                files[path]=once(src,'void main() {',extra+'\nvoid main() {')
    with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as f:tmp=Path(f.name)
    try:
        with ZipFile(tmp,'w',ZIP_DEFLATED) as z:
            for name,body in files.items():z.writestr(name,body)
        with ZipFile(tmp) as z:
            if z.testzip() or len(z.namelist())!=9:raise IOError('Повреждён архив')
        tmp.replace(dest)
    finally:tmp.unlink(missing_ok=True)
