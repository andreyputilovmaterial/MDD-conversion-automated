@ECHO OFF

SET "BUNDLE_NAME=mdmautoconversion_bundle.py"

ECHO Clear up dist\...
IF EXIST dist (
    RMDIR /S /Q dist
    IF ERRORLEVEL 1 GOTO fail_dist
)
IF EXIST dist GOTO fail_dist
MKDIR dist
IF ERRORLEVEL 1 GOTO fail_dist

ECHO -
ECHO -
ECHO Produce distributable .py bundle - calling pinliner (with --main entry point)...
python src_dev_build\lib\pinliner\pinliner\pinliner.py src -o dist\%BUNDLE_NAME% --main src.launcher --main-attr main
IF ERRORLEVEL 1 GOTO fail
ECHO Done

ECHO -
ECHO -
ECHO Bring LICENSE, README.md and requirements.txt to dist...
COPY /Y LICENSE dist\LICENSE
IF ERRORLEVEL 1 GOTO fail
COPY /Y README.md dist\README.md
IF ERRORLEVEL 1 GOTO fail
COPY /Y requirements.txt dist\requirements.txt
IF ERRORLEVEL 1 GOTO fail
ECHO Done

ECHO -
ECHO -
ECHO Verify the bundle: run --program done...
python dist\%BUNDLE_NAME% --program done
IF ERRORLEVEL 1 GOTO fail
ECHO Done

ECHO -
ECHO -
ECHO All done, the end
EXIT /B 0

:fail_dist
ECHO ERROR: Could not clear or create the dist\ folder.
ECHO If dist\ already exists, a file or folder in it is probably locked
ECHO (for example, the bundle is running or open in an editor).
ECHO Close it and run build.bat again.
PAUSE
EXIT /B 1

:fail
ECHO ERROR: Failure
PAUSE
EXIT /B 1
