@echo off
cd /d "%~dp0"
"C:\Python315\python.exe" desktop.py --port COM6
if errorlevel 1 pause
