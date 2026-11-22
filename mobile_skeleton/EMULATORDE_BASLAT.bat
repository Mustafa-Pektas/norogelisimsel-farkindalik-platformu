@echo off
setlocal
powershell -NoProfile -File "%~dp0..\UYGULAMAYI_BASLAT.ps1" %*
exit /b %ERRORLEVEL%
