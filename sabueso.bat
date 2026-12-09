@echo off
rem Sabueso para Windows: lanza sabueso.ps1 sin cambiar la directiva de ejecucion del sistema.
rem   sabueso.bat instalar   (o doble clic: instala si hace falta y abre la web)
chcp 65001 >nul
if "%~1"=="" (
  set SABUESO_DOBLE_CLIC=1
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0sabueso.ps1" inicio
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0sabueso.ps1" %*
)
