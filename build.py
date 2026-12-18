"""Build a standalone Windows executable with PyInstaller.

Run from this folder:  python build.py
Result:               dist/LumenCraft.exe
"""
import subprocess
import sys
import shutil
from importlib.metadata import distribution
from zipfile import ZipFile,ZIP_DEFLATED
from pathlib import Path

from PIL import Image, ImageDraw

import skin

ROOT = Path(__file__).resolve().parent
PALETTE = dict(w='#f1f1ef', W='#fff4ae', A='#ffca68', B='#a16129',
               s='#797e89', S='#bdc6cd', g='#69a73d', G='#9ad361',
               b='#a67551', y='#79d7ff', Y='#4899dd', r='#ff6967')
DATA = ['light.glsl', 'faces.json', 'special.json', 'cycles_worker.py']


def make_icon(path=ROOT / 'LumenCraft.ico'):
    """Render the lamp pixel art on a coal plate, one file for every size."""
    base = Image.new('RGBA', (256, 256), '#151618')
    draw = ImageDraw.Draw(base)
    draw.rectangle([0, 0, 255, 255], outline='#33363a', width=4)
    draw.rectangle([6, 6, 249, 249], outline='#ffca68', width=3)
    art = skin.ART['lamp']
    cell = 18
    left = (256 - len(art[0]) * cell) // 2
    top = (256 - len(art) * cell) // 2
    for j, line in enumerate(art):
        for i, c in enumerate(line):
            if c != '.':
                x, y = left + i * cell, top + j * cell
                draw.rectangle([x, y, x + cell - 1, y + cell - 1], fill=PALETTE[c])
    base.save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48),
                           (64, 64), (128, 128), (256, 256)])
    return path


def main(dist='dist'):
    icon = make_icon()
    if not all((ROOT / name).exists() for name in DATA):
        raise SystemExit('Нет файлов ресурсов: ' + ', '.join(DATA))
    command = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean',
               '--onefile', '--windowed', '--name', 'LumenCraft',
               '--icon', str(icon), '--exclude-module', 'tkinter',
               '--exclude-module', 'sqlite3', '--exclude-module', 'matplotlib']
    for name in DATA:
        command += ['--add-data', f'{name};.']
    command += ['--distpath',str(dist),'--add-data','fonts;fonts','main.py']
    print(' '.join(command))
    subprocess.run(command, cwd=ROOT, check=True)
    exe = ROOT / dist / 'LumenCraft.exe'
    package(exe)
    print(f'\nГотово: {exe}  ({exe.stat().st_size / 2**20:.1f} МБ)')


def package(exe):
    installer=exe.parent/'install.cmd'
    shutil.copy2(ROOT/'install.cmd',installer)
    notices=exe.parent/'licenses'
    notices.mkdir(exist_ok=True)
    shutil.copy2(Path(sys.base_prefix)/'LICENSE.txt',notices/'Python.txt')
    for name in ('numpy','Pillow','nbtlib','moderngl','glcontext'):
        pkg=distribution(name)
        for file in pkg.files:
            if '.dist-info/' in str(file) and file.name.upper().startswith(('LICENSE','COPYING','NOTICE')):
                target=notices/name/Path(*file.parts[1:])
                target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(pkg.locate_file(file),target)
    for file in (ROOT/'fonts').glob('*.txt'):
        shutil.copy2(file,notices/file.name)
    for file in (ROOT/'licenses').glob('*.txt'):
        shutil.copy2(file,notices/file.name)
    with ZipFile(exe.parent/'LumenCraft-Windows.zip','w',ZIP_DEFLATED) as archive:
        for path in (exe,installer,ROOT/'README.md',ROOT/'LICENSE',ROOT/'THIRD_PARTY.md'):
            archive.write(path,path.name)
        for path in notices.rglob('*'):
            if path.is_file():archive.write(path,path.relative_to(exe.parent))


if __name__ == '__main__':
    main()
