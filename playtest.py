"""Run the exported pack in a private, disposable Java 26.4 instance."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import uuid

import nbtlib as nbt
import world


def runtime():
    meta=world.BASE/'meta'
    java=next(meta.glob('java_versions/*25*/bin/javaw.exe'),None)
    jar=next((f for f in meta.glob('versions/26.4*/*.jar')
              if (f.parent.name=='26.4' or f.parent.name.startswith('26.4-'))
              and f.with_suffix('.json').is_file()),None)
    if not java or not jar:
        raise ValueError('Для F9 запустите Minecraft 26.4 один раз через Modrinth с Java 25.')
    manifest=json.loads(jar.with_suffix('.json').read_text('utf8'))
    libs=[]
    for entry in manifest['libraries']:
        path=entry.get('downloads',{}).get('artifact',{}).get('path')
        if not path or entry['name'].startswith('net.fabricmc'):continue
        file=(meta/'libraries'/path).resolve()
        if file.is_relative_to((meta/'libraries').resolve()) and file.is_file():
            libs.append(str(file))
    if not (meta/'assets/indexes'/f"{manifest['assets']}.json").is_file():
        raise ValueError('Нет индекса ресурсов 26.4. Восстановите установку в Modrinth.')
    return [str(java),'-Xmx3G','-XX:StackShadowPages=32','--enable-native-access=ALL-UNNAMED',
            '--add-exports','java.base/jdk.internal.misc=ALL-UNNAMED','-cp',os.pathsep.join(libs+[str(jar)]),
            'net.minecraft.client.main.Main','--username','LightTest','--accessToken','0','--version','26.4',
            '--assetsDir',str(meta/'assets'),'--assetIndex',str(manifest['assets']),
            '--quickPlaySingleplayer','LightTest','--width','1280','--height','720']


def prepare(root,p,report):
    source=Path(p['world']).resolve()
    if root.resolve().is_relative_to(source) or not (source/'level.dat').is_file():
        raise ValueError('Для F9 выберите сохранение мира Java 26.4.')
    world.player(source)
    target=root/'saves/LightTest'
    def ignore(folder,names):
        report(0)
        skipped=set()
        for name in names:
            file=Path(folder)/name
            if file.is_symlink() or file.is_junction() or name.lower() in {
                    'session.lock','resources.zip','datapacks','players','tex'}:
                skipped.add(name)
        return skipped
    shutil.copytree(source,target,ignore=ignore)
    level=nbt.load(target/'level.dat')['Data']
    uid=level.get('singleplayer_uuid')
    if uid is None:raise ValueError('Сначала войдите в мир в одиночной игре и сохраните его.')
    name=str(uuid.UUID(hex=''.join(f'{int(v)&0xffffffff:08x}' for v in uid)))+'.dat'
    path=source/'players/data'/name
    if not path.is_file() or not path.resolve().is_relative_to(source):
        raise ValueError('Не найдены данные владельца мира. Откройте мир в одиночной игре и сохраните его.')
    player=nbt.load(path)
    x,y,z,az,el=p['camera']
    a,b,c=p['bounds'][:3]
    player['Pos']=nbt.List[nbt.Double]([a+x,b+y-1.62,c+z])
    player['Rotation']=nbt.List[nbt.Float]([(-az+180)%360-180,-el])
    player['Motion']=nbt.List[nbt.Double]([0.,0.,0.])
    player['Dimension']=nbt.String('minecraft:'+p['dimension'])
    player['playerGameType']=nbt.Int(3)
    folder=target/'players/data'
    folder.mkdir(parents=True)
    player.save(folder/name)
    (root/'options.txt').write_text('resourcePacks:["vanilla","file/Scene.zip"]\nrenderDistance:8\n'
        'simulationDistance:5\nmaxFps:60\npauseOnLostFocus:false\nsoundCategory_master:0.0\n'
        'skipMultiplayerWarning:true\nonboardAccessibility:false\ntutorialStep:none\n','utf8')
    report(0)


def launch(root,args):
    with (root/'run.log').open('wb') as log:
        return subprocess.Popen([*args,'--gameDir',str(root)],cwd=root,stdout=log,stderr=log)


def diagnose(text,code=None):
    log=text.lower()
    if 'vk_error_device_lost' in log or 'gpudevicelossexception' in log:
        return 'Сбой GPU. Выберите «Приоритет FPS» и сократите число объёмных лучей.'
    for line in log.splitlines():
        if 'post effect' in line and ('failed' in line or 'error' in line):
            return 'Не загрузилась постобработка. Проверьте end_of_frame и совместимость паков.'
        if ('shader' in line or 'pipeline' in line) and any(s in line for s in ('failed','error','could not')):
            return 'Ошибка шейдера. Проверьте ZIP в F8 и отключите конфликтующие паки.'
        if 'failed to reload' in line or 'resource reload failed' in line:
            return 'Minecraft не смог загрузить ресурсы. Проверьте сторонние паки.'
    if code:return f'Minecraft завершился с кодом {code}. Проверьте журнал запуска и Java 25.'
    reloads=[line for line in log.splitlines() if 'reloading resourcemanager:' in line]
    if reloads and 'file/scene.zip' not in reloads[-1]:
        return 'Minecraft загрузил ресурсы без Scene.zip.'
    if reloads and 'lighttest joined the game' in log:
        if code==0 and 'stopping!' not in log:return 'Вход подтверждён, штатный выход не зафиксирован.'
        return 'Мир открыт с Scene.zip.' if code is None else 'Проверка пройдена: вход с Scene.zip и штатный выход.'
    return 'Ожидание входа в мир…' if code is None else 'Вход в мир с Scene.zip не подтверждён.'
