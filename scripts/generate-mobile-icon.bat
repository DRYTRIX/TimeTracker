@echo off
REM Generate the mobile app icon sources. Requires Python with Pillow.
python "%~dp0generate-mobile-icon.py"
exit /b %errorlevel%
