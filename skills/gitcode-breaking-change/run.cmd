@echo off
rem Thin launcher for scripts\bcr.py.
rem Probe order: %PYTHON% -> python -> py -3 -> python3 -> uv.
rem The Microsoft Store `python` alias starts, exits non-zero and prints
rem "Microsoft Store"; the probe treats that as "not found" and continues.
setlocal EnableExtensions

set "HERE=%~dp0"
set "SCRIPT=%HERE%scripts\bcr.py"
set "PROBE=%TEMP%\bcr-probe-%RANDOM%.txt"

if not defined PYTHON goto try_python
call :probe_path "%PYTHON%" || goto try_python
"%PYTHON%" "%SCRIPT%" %*
exit /b %errorlevel%

:try_python
where python >nul 2>nul
if errorlevel 1 goto try_py
call :probe_cmd python || goto try_py
python "%SCRIPT%" %*
exit /b %errorlevel%

:try_py
where py >nul 2>nul
if errorlevel 1 goto try_python3
call :probe_py || goto try_python3
py -3 "%SCRIPT%" %*
exit /b %errorlevel%

:try_python3
where python3 >nul 2>nul
if errorlevel 1 goto try_uv
call :probe_cmd python3 || goto try_uv
python3 "%SCRIPT%" %*
exit /b %errorlevel%

:try_uv
where uv >nul 2>nul
if errorlevel 1 goto no_python
call :probe_uv || goto no_python
uv run --no-project --python 3.12 python "%SCRIPT%" %*
exit /b %errorlevel%

:no_python
echo [gitcode-breaking-change] No usable Python interpreter found. 1>&2
echo   - Tried in order: %%PYTHON%%, python, py -3, python3, uv 1>&2
echo   - On Windows, 'python' may be a Microsoft Store alias; the probe skips it. 1>&2
echo   - Install uv and retry: winget install astral-sh.uv 1>&2
exit /b 127

rem ---------------------------------------------------------------- probes

:probe_path
"%~1" -c "import sys;print(sys.executable)" >"%PROBE%" 2>&1
if errorlevel 1 (
    del "%PROBE%" >nul 2>nul
    exit /b 1
)
call :not_store
exit /b %errorlevel%

:probe_cmd
%~1 -c "import sys;print(sys.executable)" >"%PROBE%" 2>&1
if errorlevel 1 (
    del "%PROBE%" >nul 2>nul
    exit /b 1
)
call :not_store
exit /b %errorlevel%

:probe_py
py -3 -c "import sys;print(sys.executable)" >"%PROBE%" 2>&1
if errorlevel 1 (
    del "%PROBE%" >nul 2>nul
    exit /b 1
)
call :not_store
exit /b %errorlevel%

:probe_uv
uv run --no-project --python 3.12 python -c "import sys;print(sys.executable)" >"%PROBE%" 2>&1
if errorlevel 1 (
    del "%PROBE%" >nul 2>nul
    exit /b 1
)
call :not_store
exit /b %errorlevel%

:not_store
findstr /i /c:"Microsoft Store" "%PROBE%" >nul 2>nul
if not errorlevel 1 goto store_alias
findstr /i /c:"Windows Store" "%PROBE%" >nul 2>nul
if not errorlevel 1 goto store_alias
del "%PROBE%" >nul 2>nul
exit /b 0

:store_alias
del "%PROBE%" >nul 2>nul
exit /b 1
