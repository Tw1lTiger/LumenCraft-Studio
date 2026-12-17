"""Import numeric lighting data only; never run shader code from a ZIP."""
import json
import re
import numpy as np
from pathlib import Path
from zipfile import ZipFile

import lighting
from resources import limited,entries


def color(values):
    return '#'+''.join(f'{round(c*255):02x}' for c in values)


def legacy(source,title):
    def find(pattern):
        match=re.search(pattern,source)
        if not match:raise ValueError('Нет данных LumenCraft 0.3 или 0.4')
        return match[1]

    def vector(text):
        return [float(v) for v in text.split(',')]

    origin=vector(find(r'CameraOffset\s*-\s*vec3\(([^)]+)\)'))
    size=vector(find(r'lcSize\s*=\s*vec3\(([^)]+)\)'))
    env=vector(find(r'lcEnv\s*=\s*vec[23]\(([^)]+)\)'))
    fog=vector(find(r'lcFog\s*=\s*vec3\(([^)]+)\)'))
    count=int(find(r'const int lcCount\s*=\s*(\d+)'))
    if len(origin)!=3 or len(size)!=3 or count>8:raise ValueError('Повреждён старый ZIP')
    bounds=[int(v) for v in origin]+[int(x+s-1) for x,s in zip(origin,size)]
    arrays=[]
    for key in 'ABCD':
        line=find(r'const vec4 lc'+key+r'\[\d+\]\s*=\s*vec4\[\]\(([^;]+)\);')
        rows=[vector(s) for s in re.findall(r'vec4\(([^)]+)\)',line)]
        if len(rows)<count:raise ValueError('Неполная таблица света')
        arrays.append(rows)
    lights=[]
    for i in range(count):
        a,b,c,d=(arr[i] for arr in arrays)
        kind=int(a[3])
        if kind not in range(4):raise ValueError('Неизвестный тип света')
        name=f'{lighting.TYPES[kind]} {i+1}'
        l=lighting.light(kind,a[:3],b[:3],name,c[3],b[3],d[0],d[1])
        l.update(color=color(c[:3]),roll=d[2])
        if kind in lighting.AREA:
            l['legacy']=len(env)==2 or bool(int(env[2]) & (1<<i))
            if len(env)==3:l['height']=d[3]
        lights.append(l)
    return dict(title=title,bounds=bounds,ambient=env[0],haze=env[1],fog=color(fog),
                camera=[size[0]/2,size[1]/2,size[2]/2+max(size)*1.1,180.,-6.],lights=lights)


def read(path):
    with ZipFile(path) as pack:
        meta=json.loads(limited(pack,'pack.mcmeta',16<<20))
        if 'lumencraft' in meta:
            data=meta['lumencraft']
            if data['version'] not in (3,4):raise ValueError('Неизвестная версия пакета')
            rows=data['locations']
            remaining=16<<20
            for i,row in enumerate(rows):
                if 'binary_bake' in row:
                    raw=limited(pack,f'lumencraft/{i}.bin',remaining)
                    remaining-=len(raw)
                    row['bake']=dict(row.pop('binary_bake'),words=np.frombuffer(raw,dtype='<u4').tolist())
        else:
            shader='assets/minecraft/shaders/core/terrain.fsh'
            if shader not in pack.NameToInfo:raise ValueError('Нет освещения LumenCraft в этом ZIP')
            rows=[legacy(limited(pack,shader).decode(),Path(path).stem)]
        if not rows:raise ValueError('В ZIP нет локаций')
        for row in rows:lighting.validate_location(row)
        return [lighting.location(row) for row in rows],bool(entries(pack))
