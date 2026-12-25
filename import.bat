@echo off
chcp 65001 >nul
cd /d "%~dp0"
py -3 app\import_cli.py %*
pause
