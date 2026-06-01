@echo off
setlocal

title LocalOCR Studio Launcher
color 0A

set "APP_NAME=LocalOCR Studio"
set "IMAGE_NAME=localocr-studio"
set "CONTAINER_NAME=localocr-studio"
set "HOST_PORT=8502"
set "CONTAINER_PORT=8501"
set "APP_URL=http://localhost:%HOST_PORT%"
set "DOCKER_DESKTOP_EXE=%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
set "TAILSCALE_EXE="
set "TAILSCALE_URL="

pushd "%~dp0"

echo =========================================
echo   Starting %APP_NAME%
echo =========================================
echo.

where docker >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Docker was not found. Please install Docker Desktop first.
    goto failed
)

docker info >nul 2>nul
if errorlevel 1 (
    echo Docker Desktop is not ready. Trying to start it...
    if exist "%DOCKER_DESKTOP_EXE%" (
        start "" "%DOCKER_DESKTOP_EXE%"
    ) else (
        echo [ERROR] Docker Desktop was not found at:
        echo         %DOCKER_DESKTOP_EXE%
        echo         Please start Docker Desktop manually, then run this launcher again.
        goto failed
    )

    echo Waiting for Docker Desktop to become ready. This may take a minute...
    for /l %%i in (1,1,90) do (
        docker info >nul 2>nul
        if not errorlevel 1 goto docker_ready
        timeout /t 2 /nobreak >nul
    )

    echo [ERROR] Docker Desktop was started, but the Docker engine did not become ready in time.
    echo         Please check Docker Desktop, wait until it says it is running, then try again.
    goto failed
)

:docker_ready

if not exist "%cd%\input" mkdir "%cd%\input"
if not exist "%cd%\output" mkdir "%cd%\output"

echo [1/4] Removing old container, if any...
docker rm -f "%CONTAINER_NAME%" >nul 2>nul

echo [2/4] Building latest Docker image...
docker build -t "%IMAGE_NAME%" .
if errorlevel 1 (
    echo [ERROR] Docker image build failed.
    goto failed
)

echo [3/4] Starting container...
docker run -d ^
    -p %HOST_PORT%:%CONTAINER_PORT% ^
    --name "%CONTAINER_NAME%" ^
    -v "%cd%\input:/app/input" ^
    -v "%cd%\output:/app/output" ^
    "%IMAGE_NAME%"
if errorlevel 1 (
    echo [ERROR] Docker container start failed.
    goto failed
)

echo [4/4] Waiting for web service...
for /l %%i in (1,1,45) do (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri '%APP_URL%' -TimeoutSec 2; if ($r.StatusCode -ge 200) { exit 0 } } catch { exit 1 }" >nul 2>nul
    if not errorlevel 1 goto ready
    timeout /t 1 /nobreak >nul
)

echo [WARN] The container started, but the web page did not respond in time.
echo        Opening the browser anyway: %APP_URL%
start "" "%APP_URL%"
goto done

:ready
echo [OK] Service is ready.
echo Opening browser: %APP_URL%
start "" "%APP_URL%"

:done
echo.
echo =========================================
echo   %APP_NAME% is running
echo   URL: %APP_URL%
where tailscale >nul 2>nul
if not errorlevel 1 set "TAILSCALE_EXE=tailscale"
if not defined TAILSCALE_EXE if exist "%ProgramFiles%\Tailscale\tailscale.exe" set "TAILSCALE_EXE=%ProgramFiles%\Tailscale\tailscale.exe"
if defined TAILSCALE_EXE (
    for /f "usebackq delims=" %%a in (`"%TAILSCALE_EXE%" ip -4 2^>nul`) do (
        if not defined TAILSCALE_URL set "TAILSCALE_URL=http://%%a:%HOST_PORT%"
    )
)
if defined TAILSCALE_URL (
    echo   Tailscale URL: %TAILSCALE_URL%
) else (
    echo   Tailscale URL: install and log in to Tailscale, then restart this launcher.
)
echo   Input folder:  %cd%\input
echo   Output folder: %cd%\output
echo =========================================
echo.
echo You can close this window. The Docker container will keep running.
popd
pause
exit /b 0

:failed
echo.
echo Startup failed. See the message above.
popd
pause
exit /b 1
