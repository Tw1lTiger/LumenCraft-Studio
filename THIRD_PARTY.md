# Third-party notices

Windows builds use Python, NumPy, Pillow, nbtlib, ModernGL and glcontext.
Their notices and the font licenses for Inter, JetBrains Mono and Press
Start 2P are in the distribution's `licenses` folder.

Qt, PySide6 Essentials and Shiboken6 are distributed under GNU LGPL v3.
See `licenses/LGPL-3.0.txt` and `licenses/GPL-3.0.txt`. Their upstream
source archives are available from [Qt](https://download.qt.io/archive/qt/)
and [Qt for Python](https://download.qt.io/official_releases/QtForPython/).
For this build use version 6.12.1. To use a modified compatible library,
install the dependencies in a Python 3.12 virtual environment, replace
the corresponding modules or DLLs, then run `python main.py` or rebuild
the executable with `python build.py`. PyInstaller is used under its
[bootloader exception](https://pyinstaller.org/en/stable/license.html).

Minecraft is a trademark of Mojang Studios and Microsoft. This is an
independent, unofficial tool. No game client or world is distributed.
