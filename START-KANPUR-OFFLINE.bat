@echo off
setlocal
cd /d "%~dp0digital-twin"
node scripts/preview-offline.mjs
if errorlevel 1 pause
