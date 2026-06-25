@echo off
setlocal

title LocalOCR Studio Launcher
color 0A

set "APP_NAME=LocalOCR Studio"
set "IMAGE_NAME=localocr-studio"
set "COMPOSE_IMAGE_NAME=localocr-studio-localocr-studio"
set "CONTAINER_NAME=localocr-studio"
set "VL_CONTAINER_NAME=paddleocr-vl"
set "APP_LABEL=localocr.app=localocr-studio"
set "HOST_PORT=8502"
set "VL_HOST_PORT=8503"
set "CONTAINER_PORT=8501"
set "APP_URL=http://127.0.0.1:%HOST_PORT%"
set "DATA_DIR=%USERPROFILE%\Documents\LocalOCRStudio"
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

if not exist "%DATA_DIR%\input" mkdir "%DATA_DIR%\input"
if not exist "%DATA_DIR%\output" mkdir "%DATA_DIR%\output"

echo [1/6] Removing old LocalOCR containers, if any...
docker rm -f "%CONTAINER_NAME%" >nul 2>nul
docker rm -f "%VL_CONTAINER_NAME%" >nul 2>nul
for /f "usebackq delims=" %%c in (`docker ps -aq --filter "label=%APP_LABEL%" 2^>nul`) do (
    docker rm -f "%%c" >nul 2>nul
)
for /f "usebackq delims=" %%c in (`docker ps -aq --filter "label=com.docker.compose.project=localocr-studio" 2^>nul`) do (
    docker rm -f "%%c" >nul 2>nul
)

set "OLD_IMAGE_ID="
for /f "usebackq delims=" %%i in (`docker image inspect "%IMAGE_NAME%" --format "{{.Id}}" 2^>nul`) do (
    set "OLD_IMAGE_ID=%%i"
)
set "OLD_COMPOSE_IMAGE_ID="
for /f "usebackq delims=" %%i in (`docker image inspect "%COMPOSE_IMAGE_NAME%" --format "{{.Id}}" 2^>nul`) do (
    set "OLD_COMPOSE_IMAGE_ID=%%i"
)

echo [2/6] Building latest Docker image...
docker build --label "%APP_LABEL%" -t "%IMAGE_NAME%" .
if errorlevel 1 (
    echo [ERROR] Docker image build failed.
    goto failed
)

echo [3/6] Starting LocalOCR Studio and PaddleOCR-VL...
docker compose up -d --no-build
if errorlevel 1 (
    echo [ERROR] Docker services failed to start.
    goto failed
)

set "NEW_IMAGE_ID="
for /f "usebackq delims=" %%i in (`docker image inspect "%IMAGE_NAME%" --format "{{.Id}}" 2^>nul`) do (
    set "NEW_IMAGE_ID=%%i"
)
echo [4/6] Cleaning previous Docker image...
if defined OLD_IMAGE_ID (
    if defined NEW_IMAGE_ID (
        if /i not "%OLD_IMAGE_ID%"=="%NEW_IMAGE_ID%" (
            docker image rm "%OLD_IMAGE_ID%" >nul 2>nul
        ) else (
            echo       Docker image is unchanged.
        )
    ) else (
        echo       New Docker image id was not found.
    )
) else (
    echo       No previous Docker image found.
)
if defined OLD_COMPOSE_IMAGE_ID (
    if defined NEW_IMAGE_ID (
        if /i not "%OLD_COMPOSE_IMAGE_ID%"=="%NEW_IMAGE_ID%" (
            docker image rm "%OLD_COMPOSE_IMAGE_ID%" >nul 2>nul
        )
    )
)

echo [5/6] Waiting for web service...
for /l %%i in (1,1,45) do (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri '%APP_URL%' -TimeoutSec 2; if ($r.StatusCode -ge 200) { exit 0 } } catch { exit 1 }" >nul 2>nul
    if not errorlevel 1 goto web_ready
    timeout /t 1 /nobreak >nul
)

echo [WARN] The container started, but the web page did not respond in time.
echo        Opening the browser anyway: %APP_URL%
start "" "%APP_URL%"
goto done

:web_ready
echo [OK] LocalOCR Studio is ready.
echo [6/6] Waiting for PaddleOCR-VL model service...
for /l %%i in (1,1,300) do (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:%VL_HOST_PORT%/health' -TimeoutSec 3; if ($r.StatusCode -ge 200) { exit 0 } } catch { exit 1 }" >nul 2>nul
    if not errorlevel 1 goto ready
    timeout /t 2 /nobreak >nul
)

echo [WARN] LocalOCR Studio is ready, but PaddleOCR-VL is still warming up.
echo        Check with: docker compose logs -f paddleocr-vl
start "" "%APP_URL%"
goto done

:ready
echo [OK] PaddleOCR-VL is ready.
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
echo   Input folder:  %DATA_DIR%\input
echo   Output folder: %DATA_DIR%\output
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
