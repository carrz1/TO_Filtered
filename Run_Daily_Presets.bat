@echo off
REM Builds today's preset-matches page and Excel from the day's TO workbook.
REM Takes about 75 seconds, then opens the page in the browser.
cd /d "%~dp0"
echo.
echo  Daily preset matches - please wait about 75 seconds...
echo.
python daily_presets.py
echo.
pause
