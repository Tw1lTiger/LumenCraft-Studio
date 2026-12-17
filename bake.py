"""Static lighting snapshots. Only numeric data crosses the Blender boundary."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import numpy as np
import sequence

WORKER=Path(__file__).with_name('cycles_worker.py')
PRESETS={'Черновик':(24,2),'Обычный':(48,8),'Крупный план':(80,24)}


def executable():
    candidates=[os.getenv('LUMENCRAFT_BLENDER'),shutil.which('blender')]
    for key in ('ProgramW6432','ProgramFiles','ProgramFiles(x86)'):
        if os.getenv(key):
            folder=Path(os.environ[key])
            candidates.extend(sorted((folder/'Blender Foundation').glob('Blender */blender.exe'),reverse=True))
            candidates.append(folder/'Steam/steamapps/common/Blender/blender.exe')
    if os.name=='nt':
        import string
        candidates.extend(Path(letter+':/')/'SteamLibrary/steamapps/common/Blender/blender.exe'
                          for letter in string.ascii_uppercase[2:])
    return next((str(p) for p in candidates if p and Path(p).is_file()),'')


def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,allow_nan=False).encode()).hexdigest()


def sources(row):
    return [l for l in sequence.active(row) if l['kind']<6]


def signature(row):
    exclude={'name','visible','linked','volume','scatter','group','locked','pulse','speed','softness','anchor','anchor_center','keys','layer'}
    return digest([row['bounds'],[{k:v for k,v in l.items() if k not in exclude}
                   for l in sources(row)]])


def active(row):
    data=row.get('bake')
    return data if data and data['signature']==signature(row) else None


def validate(row):
    data=row.get('bake')
    if data is None:return
    if not isinstance(data,dict) or data.get('quality') not in PRESETS:
        raise ValueError('Неизвестное качество запекания')
    n=data['resolution']
    grid=data['grid']
    if (type(n)!=int or n not in (24,48,80) or len(grid)!=3 or
        not all(type(i)==int and 0<i<=96 for i in grid) or
        not all(type(i)==int and 0<=i<=0xffffffff for i in data['words'])):
        raise ValueError('Повреждена карта света')
    if active(row):
        count=sum(1 if l['kind'] in (2,4) else 6 for l in sources(row))
        if len(data['words'])!=int(np.prod(grid))+count*n*n//2:
            raise ValueError('Размер карты света не совпадает с областью')


def geometry(data):
    mesh,images,objects=data[:3]
    # Ignore transparent panes and holes rather than treating every sprite as a wall.
    opaque=np.array([not any(k in name for k in ('glass','water','ice_pane','portal','text_display'))
                     for name,_,_ in objects])
    layer=mesh[:,0,5].astype(int)
    coverage=(images[:,:,:,3]>=160).mean((1,2))
    mask=opaque[mesh[:,0,6].astype(int)] & (coverage[layer]>.48)
    faces=mesh[mask,:,:3].copy()
    colors=np.mean((images[:,:,:,:3].astype('f4')/255.)**2.2,axis=(1,2))
    return faces,colors[layer[mask]]


def prepare(folder,row,data,quality,gpu):
    faces,colors=geometry(data)
    if not len(faces):raise ValueError('Нет непрозрачных граней')
    n,samples=PRESETS[quality]
    size=np.subtract(row['bounds'][3:],row['bounds'][:3])+1
    if not sources(row):raise ValueError('Включите хотя бы один источник света')
    spec=dict(lights=sources(row),size=size.tolist(),
              resolution=n,samples=samples,gpu=gpu)
    faces.astype('<f4').tofile(folder/'faces.bin')
    colors.astype('<f4').tofile(folder/'colors.bin')
    (folder/'job.json').write_text(json.dumps(spec),encoding='utf8')
    return digest([signature(row),quality,gpu,hashlib.sha256(faces).hexdigest(),
                   hashlib.sha256(colors).hexdigest(),hashlib.sha256(WORKER.read_bytes()).hexdigest()])


def run(row,data,exe,quality,gpu,progress,cancelled):
    if gpu:
        try:
            return attempt(row,data,exe,quality,True,progress,cancelled)
        except RuntimeError:
            if cancelled():raise InterruptedError('Расчёт отменён')
            progress('Ошибка GPU · повторный расчёт на CPU')
    return attempt(row,data,exe,quality,False,progress,cancelled)


def attempt(row,data,exe,quality,gpu,progress,cancelled):
    cache=Path(os.getenv('LOCALAPPDATA',tempfile.gettempdir()))/'LumenCraft'/'bakes'
    cache.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        folder=Path(tmp)
        key=prepare(folder,row,data,quality,gpu)
        entry=cache/(key+'.json')
        if entry.exists():
            try:
                result=json.loads(entry.read_text('utf8'))
                validate(dict(row,bake=result))
                if result['signature']==signature(row):return result,True
            except (ValueError,KeyError,TypeError):pass
        log=folder/'cycles.log'
        cmd=[exe,'--background','--factory-startup','--disable-autoexec','--python-exit-code','1',
             '--python',str(WORKER),'--',str(folder)]
        with log.open('wb') as output:
            with subprocess.Popen(cmd,stdout=output,stderr=subprocess.STDOUT,
                                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
                last=''
                while proc.poll() is None:
                    if cancelled():
                        proc.kill()
                        raise InterruptedError('Расчёт отменён')
                    try:proc.wait(timeout=.25)
                    except subprocess.TimeoutExpired:pass
                    status=folder/'stage.txt'
                    if status.exists():
                        text=status.read_text('utf8',errors='replace')
                        if text and text!=last:progress(text)
                        last=text
        output=log.read_text('utf8',errors='replace')
        # Cycles can return FINISHED and a black image after a device error.
        failed=any('cycles' in line.lower() and 'ERROR' in line for line in output.splitlines())
        if failed or proc.returncode or not (folder/'result.json').exists():
            raise RuntimeError('Ошибка Blender:\n'+output[-1100:])
        result=json.loads((folder/'result.json').read_text('utf8'))
        result.update(signature=signature(row),quality=quality)
        validate(dict(row,bake=result))
        part=folder/'cache.json'
        part.write_text(json.dumps(result),encoding='utf8')
        part.replace(entry)
        return result,False
