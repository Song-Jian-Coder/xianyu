@echo off
rem One-click launcher for Xianyu Workbench (backend + frontend).
rem Double-click this file to start; pass -Stop to stop services.

chcp 65001 >nul
cd /d "%~dp0.."

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_workbench.ps1" %*

rem Keep window open when double-clicked without arguments.
if "%~1"=="" pause
