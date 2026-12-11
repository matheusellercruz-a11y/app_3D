@echo off
rem =============================================================================
rem  PipeTrack 4D - duplo clique para abrir o painel.
rem    0. sincroniza com o GitHub: envia o avanco lancado neste computador e
rem       puxa a ultima versao (sem internet/Git, abre com a versao local);
rem    1-3. prepara o Python, libera a porta e abre o painel (tools\pipetrack.bat);
rem    4. ao fechar o servidor com CTRL+C, envia o avanco ao GitHub.
rem  Voltar para uma versao anterior: voltar_versao.bat
rem =============================================================================
rem  Tudo dentro de um bloco: o cmd le o bloco inteiro antes de executar, entao a
rem  atualizacao vinda do GitHub pode trocar estes arquivos sem quebrar a execucao.
cd /d "%~dp0"
(
    echo.
    echo  [0/3] Sincronizando com o GitHub...
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\sincronizar.ps1" sincronizar
    "%~dp0tools\pipetrack.bat" %*
)
