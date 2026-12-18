<div align="center">

# LumenCraft Studio

**Редактор освещения для Minecraft Java 26.4**

Расставьте свет в 3D, настройте тени и экспортируйте ресурс-пак.  
Для просмотра результата в игре не нужны клиентские моды.

[![Скачать установщик для Windows x64](https://img.shields.io/badge/Windows_x64-Скачать_EXE-ffbf58?style=for-the-badge)](https://github.com/Tw1lTiger/LumenCraft-Studio/releases/latest/download/LumenCraft-Setup.exe)
[![Скачать ZIP](https://img.shields.io/badge/Portable-ZIP-353942?style=for-the-badge)](https://github.com/Tw1lTiger/LumenCraft-Studio/releases/latest/download/LumenCraft-Windows.zip)
[![Telegram](https://img.shields.io/badge/Telegram-@tw1lti-2481cc?style=for-the-badge)](https://t.me/tw1lti)

[Все версии](https://github.com/Tw1lTiger/LumenCraft-Studio/releases) · [Руководство](GUIDE.md) · [Сообщить об ошибке](https://github.com/Tw1lTiger/LumenCraft-Studio/issues)

![Редактор LumenCraft Studio с прожектором в зале](studio-rc5.jpg)

</div>

## Скачать и запустить

**1.0 RC5** — кандидат в релиз. Нужны Windows 10/11 x64, OpenGL 3.3 или новее и установленная Minecraft Java **26.4**. Python для готовых сборок не требуется.

| Вариант | Что делать |
|---|---|
| [Установщик EXE](https://github.com/Tw1lTiger/LumenCraft-Studio/releases/latest/download/LumenCraft-Setup.exe) | Запустите установщик, затем откройте LumenCraft Studio через «Пуск». Удаление — через «Установленные приложения» Windows. |
| [Без установки](https://github.com/Tw1lTiger/LumenCraft-Studio/releases/latest/download/LumenCraft-Windows.zip) | Распакуйте архив и запустите `LumenCraft.exe`. |

## Первое освещение

1. Выберите сохранение в библиотеке или укажите папку мира. Если редактор не нашёл игру, выберите клиентский JAR версии 26.4.
2. Выделите область на карте. Ползунками высоты и глубины можно убрать крышу и лишние этажи.
3. Добавьте прожектор. **G** перемещает, **R** вращает, **T** направляет луч на цель. Настройте цвет, мощность и дальность.
4. Нажмите **F8** для предпросмотра, затем **Ctrl+E** для сборки ZIP. Поместите ZIP в `resourcepacks` и включите его в настройках игры. Откройте тот же мир в тех же координатах.

| Без ресурс-пака | С освещением LumenCraft |
|:---:|:---:|
| ![Зал до включения пака](hall-before.jpg) | ![Тот же ракурс с паком](hall-after.jpg) |

## Что умеет редактор

- Окна, экраны, точечный свет и прожекторы с настройкой направления и формы луча.
- Локальные области тумана и окружения, материалы блоков, блики и свечение.
- Несколько локаций в одном ZIP, слои, варианты сцены и анимация по ключевым кадрам.
- **F9** запускает проверку на временной копии мира. Для этого нужен клиент 26.4 с Java 25 в Modrinth. Для запекания света нужен Blender.

Сохраняйте `.lumen` для дальнейшего редактирования. Для передачи результата игрокам достаточно ресурс-пака. Другие паки, заменяющие те же шейдеры, могут конфликтовать.

## Из исходников

Python 3.12 x64. Из корня репозитория в Windows:

```bat
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python main.py
```

Сборка EXE и ZIP, затем установщика (последняя команда требует NSIS 3 с `makensis` в PATH):

```bat
.venv\Scripts\python -m pip install PyInstaller==6.22.3
.venv\Scripts\python build.py
makensis /INPUTCHARSET UTF8 setup.nsi
```

Файлы появятся в `dist`. Переменная `LUMENCRAFT_BLENDER` задаёт путь к Blender, `LUMENCRAFT_SAMPLE` — каталог контрольного мира для тестов, зависящих от конкретной сцены. Мир и файлы игры в репозиторий не входят.

## Автор и лицензия

**Tw1lTiger** · [Новости и связь в Telegram](https://t.me/tw1lti)

Можно бесплатно использовать, изменять и распространять программу с указанием **Tw1lTiger**, ссылкой на репозиторий и копией [лицензии](LICENSE). Изменённые версии нужно отметить и распространять на тех же условиях. Продажа программы и её модификаций без письменного разрешения автора запрещена. Ограничение не распространяется на ваши карты, рендеры и созданные ресурс-паки.

[Сторонние компоненты](THIRD_PARTY.md) сохраняют свои лицензии. Неофициальный проект, не связан с Mojang Studios или Microsoft.
