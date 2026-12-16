@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "app=%LOCALAPPDATA%\Programs\LumenCraft Studio"
set "menu=%APPDATA%\Microsoft\Windows\Start Menu\Programs"
set "exe=%app%\LumenCraft.exe"
set "tempfile=%app%\LumenCraft-%RANDOM%-%RANDOM%.tmp"
if not exist "%~dp0LumenCraft.exe" goto fail
if not exist "%app%\" mkdir "%app%" || goto fail
if not exist "%menu%\" mkdir "%menu%" || goto fail
copy /b /y "%~dp0LumenCraft.exe" "%tempfile%" >nul || goto fail
fc /b "%~dp0LumenCraft.exe" "%tempfile%" >nul || goto fail
if exist "%exe%" copy /b /y "%exe%" "%exe%.bak" >nul || goto fail
move /y "%tempfile%" "%exe%" >nul || goto fail
powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $sh=New-Object -ComObject WScript.Shell; $link=$sh.CreateShortcut((Join-Path $env:menu 'LumenCraft Studio.lnk')); $link.TargetPath=$env:exe; $link.WorkingDirectory=$env:app; $link.Save()" || goto fail
echo LumenCraft Studio installed. Launch from Start.
exit /b 0
:fail
echo Installation failed. Close LumenCraft Studio or launch LumenCraft.exe directly.
exit /b 1
