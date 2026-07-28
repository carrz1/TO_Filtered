@echo off
REM Starts the Filtered Connections page. Keep this window open while using it.
REM The pause at the end holds any startup error on screen instead of letting
REM the window close before it can be read.

cd /d "%~dp0"

echo.
echo  Filtered Connections
echo  --------------------
echo  Starting server. Leave this window open.
echo  Then open http://localhost:5001 in your browser.
echo  Press CTRL+C here to stop.
echo.

python app.py

echo.
echo  Server has stopped. Any error is shown above.
pause
