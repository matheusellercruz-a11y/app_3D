# =============================================================================
#  PipeTrack 4D - sincronizacao com o GitHub (casa <-> empresa)
#
#  sincronizar  (padrao) envia o avanco lancado neste computador e puxa a
#               ultima versao do GitHub. Chamado pelo iniciar_pipetrack.bat
#               ao abrir e ao fechar o app.
#  versoes      lista as versoes salvas (tags versao-AAAAMMDD-HHMM).
#  voltar       volta o codigo para uma versao anterior (a planilha de avanco
#               fica como esta). Antes, salva a versao atual na tag backup-*.
#  marcar       cria a tag de versao do estado atual e envia (usado a cada
#               melhoria).
#
#  Sem Git ou sem internet o app abre normalmente com a versao local.
# =============================================================================
param(
    [ValidateSet('sincronizar', 'versoes', 'voltar', 'marcar')]
    [string]$Acao = 'sincronizar',
    [string]$Versao = '',
    [string]$Mensagem = ''
)
$ErrorActionPreference = 'Continue'
$Raiz = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Raiz

$Planilha = 'APP_3D/controle_avanco.xlsx'
$Dados = @($Planilha, 'APP_3D/modelos_3d')
$PastaBackup = Join-Path $Raiz 'uploads\backup'
$Remoto = 'origin'
$Ramo = 'main'

function Write-Msg([string]$Texto, [string]$Cor = 'Gray') { Write-Host "        $Texto" -ForegroundColor $Cor }

function Find-Git {
    $c = Get-Command git.exe -ErrorAction SilentlyContinue
    if ($c) { return $c.Source }
    foreach ($p in @("$env:LOCALAPPDATA\Programs\PortableGit\cmd\git.exe", "$env:ProgramFiles\Git\cmd\git.exe",
                     "${env:ProgramFiles(x86)}\Git\cmd\git.exe", "$env:LOCALAPPDATA\Programs\Git\cmd\git.exe")) {
        if ($p -and (Test-Path -LiteralPath $p)) { return $p }
    }
    return $null
}
$GitExe = Find-Git

# git com tempo limite para rede lenta/sem rede (nao trava a abertura do app)
function Invoke-Git { & $script:GitExe -c http.lowSpeedLimit=1000 -c http.lowSpeedTime=20 @args }

function Test-Arquivo-Aberto([string]$Caminho) {
    $full = Join-Path $Raiz $Caminho
    if (-not (Test-Path -LiteralPath $full)) { return $false }
    try { $f = [System.IO.File]::Open($full, 'Open', 'ReadWrite', 'None'); $f.Close(); return $false } catch { return $true }
}

function Initialize-Repo {
    if (-not $GitExe) { Write-Msg 'Git nao encontrado: sincronizacao com o GitHub ignorada (usando a versao local).' Yellow; return $false }
    if (-not (Test-Path -LiteralPath (Join-Path $Raiz '.git'))) { Write-Msg 'Pasta sem repositorio Git: sincronizacao ignorada.' Yellow; return $false }
    # configuracao local (vale para qualquer computador que clonar o repositorio)
    $nome = Invoke-Git config user.name
    $email = Invoke-Git config user.email
    if (-not $nome) { Invoke-Git config user.name 'matheusellercruz-a11y' | Out-Null }
    if (-not $email) { Invoke-Git config user.email '367060322+matheusellercruz-a11y@users.noreply.github.com' | Out-Null }
    Invoke-Git config http.sslBackend schannel | Out-Null
    Invoke-Git config core.autocrlf false | Out-Null
    Invoke-Git config core.quotepath false | Out-Null
    return $true
}

function Save-Dados([string]$Texto) {
    Invoke-Git add -- @Dados
    Invoke-Git diff --cached --quiet -- @Dados
    if ($LASTEXITCODE -ne 0) { Invoke-Git commit -q -m $Texto -- @Dados; return $true }
    return $false
}

function Backup-Planilha([string]$Motivo) {
    $src = Join-Path $Raiz $Planilha
    if (-not (Test-Path -LiteralPath $src)) { return }
    New-Item -ItemType Directory -Force -Path $PastaBackup | Out-Null
    $dst = Join-Path $PastaBackup ("controle_avanco_{0}_{1}.xlsx" -f $Motivo, (Get-Date -Format 'yyyyMMdd_HHmmss'))
    Copy-Item -LiteralPath $src -Destination $dst -Force
    return $dst
}

function Sync-Repo {
    if (-not (Initialize-Repo)) { return }
    Invoke-Git fetch -q --tags $Remoto
    if ($LASTEXITCODE -ne 0) { Write-Msg 'Sem conexao com o GitHub: usando a versao local.' Yellow; return }

    if (Test-Arquivo-Aberto $Planilha) {
        Write-Msg 'A planilha controle_avanco.xlsx esta aberta no Excel: feche-a para sincronizar.' Yellow
        Write-Msg 'O app abre com a versao local.' Yellow
        return
    }
    if (Save-Dados ("Avanco lancado - " + (Get-Date -Format 'dd/MM/yyyy HH:mm'))) { Write-Msg 'Avanco lancado neste computador salvo para envio.' }

    $pendente = Invoke-Git status --porcelain --untracked-files=no
    if ($pendente) {
        Write-Msg 'Ha alteracoes de codigo ainda nao salvas nesta pasta: atualizacao adiada.' Yellow
        return
    }

    $atras = [int](Invoke-Git rev-list --count "HEAD..$Remoto/$Ramo")
    if ($atras -gt 0) {
        $bk = Backup-Planilha 'antes_atualizar'
        Invoke-Git merge -q --no-edit "$Remoto/$Ramo" 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) {
            $conflitos = @(Invoke-Git diff --name-only --diff-filter=U)
            if ($conflitos.Count -eq 1 -and $conflitos[0] -eq $Planilha) {
                # avanco lancado nos dois computadores: fica a versao do GitHub, a local vai para o backup
                Invoke-Git checkout -q --theirs -- $Planilha 2>$null | Out-Null
                Invoke-Git add -- $Planilha
                Invoke-Git commit -q --no-edit
                Write-Msg 'ATENCAO: houve lancamento de avanco nos dois computadores.' Red
                Write-Msg 'Ficou a planilha do GitHub; a planilha deste computador foi guardada em:' Red
                Write-Msg $bk Red
            } else {
                Invoke-Git merge --abort 2>$null | Out-Null
                Write-Msg ('Conflito em arquivos de codigo (' + ($conflitos -join ', ') + '): atualizacao cancelada.') Red
                return
            }
        }
        Write-Msg "Atualizado para a ultima versao do GitHub ($atras alteracao(oes) recebida(s))." Green
    } else {
        Write-Msg 'Ja esta na ultima versao do GitHub.' Green
    }

    $frente = [int](Invoke-Git rev-list --count "$Remoto/$Ramo..HEAD")
    if ($frente -gt 0) {
        Invoke-Git push -q $Remoto "HEAD:$Ramo"
        if ($LASTEXITCODE -eq 0) { Write-Msg 'Avanco/alteracoes deste computador enviados ao GitHub.' Green }
        else { Write-Msg 'Nao foi possivel enviar ao GitHub agora; sera enviado na proxima sincronizacao.' Yellow }
    }
}

function Get-Versoes {
    Invoke-Git fetch -q --tags $Remoto 2>$null
    return @(Invoke-Git tag -l 'versao-*' --sort=-creatordate --format='%(refname:short)|%(creatordate:format:%d/%m/%Y %H:%M)|%(contents:subject)')
}

function Show-Versoes {
    if (-not (Initialize-Repo)) { return @() }
    $v = Get-Versoes
    if (-not $v) { Write-Msg 'Nenhuma versao salva ainda.' Yellow; return @() }
    $atual = Invoke-Git rev-parse HEAD
    for ($i = 0; $i -lt $v.Count; $i++) {
        $p = $v[$i].Split('|', 3)
        $marca = if ((Invoke-Git rev-parse "$($p[0])^{commit}") -eq $atual) { ' <- atual' } else { '' }
        Write-Host ("  [{0}] {1}  ({2})  {3}{4}" -f ($i + 1), $p[0], $p[1], $p[2], $marca)
    }
    return $v
}

function Restore-Versao {
    if (-not (Initialize-Repo)) { return }
    Sync-Repo
    if (Invoke-Git status --porcelain --untracked-files=no) { Write-Msg 'Ha alteracoes nao salvas: resolva antes de voltar de versao.' Red; return }
    $v = Show-Versoes
    if (-not $v) { return }
    $tag = $Versao
    if (-not $tag) {
        $padrao = [Math]::Min(2, $v.Count)
        $r = Read-Host "`n  Numero da versao para voltar (Enter = $padrao, a anterior)"
        if (-not $r) { $r = "$padrao" }
        $n = 0
        if (-not [int]::TryParse($r, [ref]$n) -or $n -lt 1 -or $n -gt $v.Count) { Write-Msg 'Opcao invalida.' Red; return }
        $tag = $v[$n - 1].Split('|')[0]
    }
    Invoke-Git rev-parse -q --verify "refs/tags/$tag" | Out-Null
    if ($LASTEXITCODE -ne 0) { Write-Msg "Versao $tag nao encontrada." Red; return }
    $ok = Read-Host "  Voltar o codigo para $tag? A planilha de avanco nao muda. (S/N)"
    if ($ok -notmatch '^[sS]') { Write-Msg 'Cancelado.' Yellow; return }

    $bkTag = 'backup-' + (Get-Date -Format 'yyyyMMdd-HHmm')
    Invoke-Git tag -a $bkTag -m "Estado antes de voltar para $tag"
    # a planilha (dados) e os arquivos de inicializacao/sincronizacao continuam na versao atual
    Invoke-Git restore "--source=$tag" --staged --worktree -- . ":(exclude)$Planilha" ":(exclude)tools" `
        ":(exclude)iniciar_pipetrack.bat" ":(exclude)voltar_versao.bat" ":(exclude).gitattributes" ":(exclude).gitignore"
    Invoke-Git commit -q -m "Voltar o codigo para a versao $tag"
    if ($LASTEXITCODE -ne 0) { Write-Msg "O codigo ja e igual ao de $tag." Green; return }
    Invoke-Git push -q $Remoto "HEAD:$Ramo" "refs/tags/$bkTag"
    Write-Msg "Codigo voltou para $tag e foi enviado ao GitHub." Green
    Write-Msg "A versao de antes ficou guardada na tag $bkTag (da para retornar a ela)." Green
}

function New-Marca {
    if (-not (Initialize-Repo)) { return }
    $tag = 'versao-' + (Get-Date -Format 'yyyyMMdd-HHmm')
    if (-not $Mensagem) { $Mensagem = (Invoke-Git log -1 --format=%s) }
    Invoke-Git tag -a $tag -m $Mensagem
    Invoke-Git push -q $Remoto "HEAD:$Ramo" "refs/tags/$tag"
    if ($LASTEXITCODE -eq 0) { Write-Msg "Versao $tag salva no GitHub." Green } else { Write-Msg "Tag $tag criada, mas o envio falhou." Red; exit 1 }
}

switch ($Acao) {
    'sincronizar' { Sync-Repo }
    'versoes'     { Show-Versoes | Out-Null }
    'voltar'      { Restore-Versao }
    'marcar'      { New-Marca }
}
exit 0
