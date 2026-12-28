@echo off
title Nodo - Analisis de Sistemas de Potencia
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0iniciar_nodo.ps1"
if errorlevel 1 (
    echo.
    echo El programa termino con errores. Revisa el mensaje anterior.
    pause
)
