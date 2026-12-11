@echo off
rem =============================================================================
rem  PipeTrack 4D - voltar o codigo para uma versao anterior salva no GitHub.
rem  Mostra as versoes (versao-AAAAMMDD-HHMM), pergunta qual e confirma.
rem  A planilha de avanco NAO muda. A versao atual fica guardada na tag backup-*.
rem =============================================================================
cd /d "%~dp0"
title PipeTrack 4D - voltar versao
(
    echo.
    echo  Versoes salvas do PipeTrack 4D:
    echo.
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\sincronizar.ps1" voltar
    echo.
    pause
)
