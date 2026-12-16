# Menu das automações das contas (luz e água) - aberto pelo atalho "ImovelConta - Contas".
# Não precisa do VS Code: ativa o Python do projeto e roda os scripts desta pasta.

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$Host.UI.RawUI.WindowTitle = "ImovelConta - Contas"

$pasta = $PSScriptRoot
# O Python: o .venv desta pasta (outro computador) ou o do projeto ImovelConta ao lado
$python = Join-Path $pasta ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    $python = Join-Path (Split-Path $pasta -Parent) "imovelconta\.venv\Scripts\python.exe"
}
Set-Location $pasta

if (-not (Test-Path $python)) {
    Write-Host "Não achei o Python das automações." -ForegroundColor Red
    Write-Host "Crie o .venv nesta pasta (veja 'Usar em outro computador' no LEIA-ME.md)"
    Write-Host "ou deixe a pasta 'imovelconta' (com o .venv) ao lado desta pasta."
    Read-Host "Aperte Enter para fechar"
    exit 1
}

function Pedir-Mes {
    # O mês da conta na RGE ou na CORSAN (o consumo): em dezembro, a de novembro
    $padrao = (Get-Date).AddMonths(-1).ToString("yyyy-MM")
    while ($true) {
        $mes = Read-Host "Mês da conta na RGE/CORSAN (AAAA-MM) [Enter = $padrao]"
        if ([string]::IsNullOrWhiteSpace($mes)) { return $padrao }
        if ($mes -match '^\d{4}-(0[1-9]|1[0-2])$') { return $mes }
        Write-Host "Use o formato AAAA-MM, por exemplo $padrao." -ForegroundColor Yellow
    }
}

function Rodar([string[]]$argumentos) {
    Write-Host ""
    & $python @argumentos
    Write-Host ""
    if ($LASTEXITCODE -eq 0) {
        Write-Host "Terminou." -ForegroundColor Green
    } else {
        Write-Host "Terminou com erro (veja as mensagens acima)." -ForegroundColor Yellow
    }
    Read-Host "Aperte Enter para voltar ao menu"
}

while ($true) {
    Clear-Host
    Write-Host "==============================================" -ForegroundColor Cyan
    Write-Host "  ImovelConta - Contas de luz e água" -ForegroundColor Cyan
    Write-Host "==============================================" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "  1 - Baixar as contas de luz do mês e mandar ao ImovelConta"
    Write-Host "  2 - Conferir se as contas de luz estão pagas (e mandar ao ImovelConta)"
    Write-Host "  3 - Baixar a conta de água, lançar no ImovelConta e conferir se está paga"
    Write-Host "  4 - Abrir a pasta das contas"
    Write-Host "  0 - Sair"
    Write-Host ""
    $opcao = Read-Host "Escolha"
    switch ($opcao.Trim()) {
        "1" { $mes = Pedir-Mes; Rodar @("baixar_contas_cpfl.py", "--mes", $mes, "--enviar") }
        "2" { $mes = Pedir-Mes; Rodar @("conferir_contas_cpfl.py", "--mes", $mes, "--enviar") }
        "3" { $mes = Pedir-Mes; Rodar @("baixar_conta_agua.py", "--mes", $mes, "--enviar") }
        "4" { Start-Process explorer.exe (Split-Path $pasta -Parent) }
        "0" { exit 0 }
        default { Write-Host "Opção inválida." -ForegroundColor Yellow; Start-Sleep -Seconds 1 }
    }
}
