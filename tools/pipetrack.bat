@echo off
setlocal EnableExtensions
title PipeTrack 4D
rem =============================================================================
rem  PipeTrack 4D - etapas de inicializacao (chamado pelo iniciar_pipetrack.bat)
rem    1. cria o ambiente Python (.venv) e instala as dependencias, se faltarem;
rem    2. encerra um servidor PipeTrack antigo que ainda esteja na porta;
rem    3. inicia o servidor e abre o painel no navegador;
rem    4. ao fechar o servidor, envia o avanco lancado para o GitHub.
rem  Porta: 5000 (altere com:  set PIPETRACK_PORT=5050  antes de executar)
rem =============================================================================
cd /d "%~dp0.."
set "ROOT=%CD%"

if "%PIPETRACK_PORT%"=="" (set "PORT=5000") else (set "PORT=%PIPETRACK_PORT%")
set "URL=http://127.0.0.1:%PORT%"
set "PY=%ROOT%\.venv\Scripts\python.exe"

echo.
echo  ===============================================================
echo    PipeTrack 4D - Usiminas Mecanica
echo    Pasta: %ROOT%
echo  ===============================================================
echo.

rem ---------------------------------------------------------------- 1. ambiente Python
if exist "%PY%" goto :deps
echo  [1/3] Criando o ambiente Python (.venv)...
where py >nul 2>&1
if not errorlevel 1 (
    py -3 -m venv .venv
) else (
    python -m venv .venv
)
if not exist "%PY%" (
    echo.
    echo  ERRO: nao foi possivel criar o ambiente Python.
    echo  Instale o Python 3.10 ou superior ^(python.org^) marcando "Add python.exe to PATH".
    goto :falha
)

:deps
"%PY%" -c "import flask, openpyxl, reportlab, PIL, pypdfium2, numpy" >nul 2>&1
if not errorlevel 1 goto :porta
echo  [1/3] Instalando dependencias (requirements.txt)...
"%PY%" -m pip install --use-feature=truststore -r requirements.txt
if errorlevel 1 "%PY%" -m pip install -r requirements.txt
"%PY%" -c "import flask, openpyxl, reportlab, PIL, pypdfium2, numpy" >nul 2>&1
if errorlevel 1 (
    echo.
    echo  ERRO: dependencias nao instaladas. Verifique a conexao/proxy e rode:
    echo     .venv\Scripts\python.exe -m pip install -r requirements.txt
    goto :falha
)

rem ---------------------------------------------------------------- 2. porta livre
:porta
echo  [2/3] Verificando a porta %PORT%...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ids = (Get-NetTCPConnection -LocalPort %PORT% -State Listen -ErrorAction SilentlyContinue).OwningProcess | Select-Object -Unique;" ^
  "foreach ($i in $ids) { $p = Get-Process -Id $i -ErrorAction SilentlyContinue;" ^
  "  if ($p -and $p.ProcessName -like 'python*') { Stop-Process -Id $i -Force; Write-Host ('        servidor anterior encerrado (PID ' + $i + ')') }" ^
  "  elseif ($p) { Write-Host ('        porta ocupada por ' + $p.ProcessName); exit 2 } }"
if errorlevel 2 (
    echo.
    echo  ERRO: a porta %PORT% esta em uso por outro programa.
    echo  Use outra porta:  set PIPETRACK_PORT=5050  e execute novamente.
    goto :falha
)

rem ---------------------------------------------------------------- 3. servidor + navegador
echo  [3/3] Iniciando o servidor em %URL%
echo        O navegador abre sozinho quando o painel estiver pronto.
echo        Para encerrar: pressione CTRL+C (responda N) para enviar o avanco ao GitHub.
echo.
start "" /b powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command ^
  "for ($i = 0; $i -lt 90; $i++) { try { Invoke-WebRequest '%URL%/api/status' -UseBasicParsing -TimeoutSec 2 | Out-Null; Start-Process '%URL%'; break } catch { Start-Sleep -Seconds 1 } }"

"%PY%" app.py --port %PORT% %*
set "RC=%ERRORLEVEL%"

rem ---------------------------------------------------------------- 4. envio ao GitHub
rem  bloco unico: o cmd le tudo antes de executar (a sincronizacao pode atualizar este arquivo)
(
    echo.
    echo  Enviando o avanco lancado para o GitHub...
    powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\tools\sincronizar.ps1" sincronizar
    if not "%RC%"=="0" (
        echo.
        echo  O servidor foi encerrado com erro. Detalhes em logs\pipetrack.log
        pause
        exit /b 1
    )
    exit /b 0
)

:falha
echo.
pause
exit /b 1
