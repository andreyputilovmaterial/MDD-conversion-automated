@ECHO OFF

SET "BUNDLE_NAME=mdmautoconversion_bundle.py"

ECHO Clear up dist\...
IF EXIST dist (
    RMDIR /S /Q dist
)
MKDIR dist

ECHO -
ECHO -
ECHO Produce distributable .py bundle - calling pinliner (with --main entry point)...
python src_dev_build\lib\pinliner\pinliner\pinliner.py src -o dist\%BUNDLE_NAME% --main src.launcher --main-attr main
if %ERRORLEVEL% NEQ 0 ( echo ERROR: Failure && pause && exit /b %errorlevel% )
ECHO Done

ECHO -
ECHO -
ECHO Bring LICENSE, README.md and requirements.txt to dist...
COPY /Y LICENSE dist\LICENSE
COPY /Y README.md dist\README.md
COPY /Y requirements.txt dist\requirements.txt
ECHO Done

ECHO -
ECHO -
ECHO Verify the bundle: run --program done...
python dist\%BUNDLE_NAME% --program done
if %ERRORLEVEL% NEQ 0 ( echo ERROR: Failure && pause && exit /b %errorlevel% )
ECHO Done

ECHO -
ECHO -
ECHO All done, the end
