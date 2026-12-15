@echo off
setlocal
cd /d "%~dp0digital-twin"

node -e "const major=Number(process.versions.node.split('.')[0]); if (major<24) { console.error('DigiTwin requires Node.js 24 or newer'); process.exit(1); }"
if errorlevel 1 exit /b 1

if not exist "node_modules" (
  echo Installing DigiTwin frontend dependencies...
  call npm.cmd ci
  if errorlevel 1 exit /b 1
)

echo Kanpur Digital Twin: http://127.0.0.1:5173/?demo=1
start "" "http://127.0.0.1:5173/?demo=1"
call npm.cmd run dev -- --host 127.0.0.1
