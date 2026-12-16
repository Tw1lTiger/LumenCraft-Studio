"""Read-only ZIP overlays. The application always owns the core shaders."""
from contextlib import ExitStack
from pathlib import Path
import re
from zipfile import ZipFile


ASSET=re.compile(r'assets/[a-z0-9_.-]+/(?:(?:models|blockstates|items|atlases)/[a-z0-9_./-]+\.json|textures/[a-z0-9_./-]+\.png(?:\.mcmeta)?)')


def limited(pack,name,limit=32<<20):
    if pack.getinfo(name).file_size>limit:
        raise ValueError('Слишком большой файл в паке: '+name)
    return pack.read(name)


def entries(pack):
    if 'pack.mcmeta' not in pack.NameToInfo:raise ValueError('В корне ZIP нет pack.mcmeta')
    return [name for name in pack.namelist() if ASSET.fullmatch(name)
            and not {'','.','..'}.intersection(name.split('/'))]


class Assets:
    def __init__(self,jar,paths):
        self.jar,self.paths=jar,paths
        self.overrides={}
        self.conflicts={}
        self.stack=ExitStack()

    def __enter__(self):
        with self.stack as stack:
            self.base=stack.enter_context(ZipFile(self.jar))
            for path in self.paths:
                pack=stack.enter_context(ZipFile(path))
                names=entries(pack)
                if not names:raise ValueError('Нет текстур или моделей: '+Path(path).name)
                replaced=len(self.overrides.keys() & set(names))
                if replaced:self.conflicts[Path(path).name]=replaced
                self.overrides.update(dict.fromkeys(names,pack))
            if sum(z.getinfo(k).file_size for k,z in self.overrides.items())>2**30:
                raise ValueError('Текстуры и модели занимают более 1 ГБ без сжатия')
            self.NameToInfo=self.base.NameToInfo.keys() | self.overrides.keys()
            self.stack=stack.pop_all()
        return self

    def read(self,name):
        if name in self.overrides:return limited(self.overrides[name],name)
        return self.base.read(name)

    def __exit__(self,*exc):
        self.stack.close()


def asset(folder,key,ext):
    namespace,_,path=key.rpartition(':')
    return f'assets/{namespace or "minecraft"}/{folder}/{path}.{ext}'
