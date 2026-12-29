# Cria (ou troca) a tarefa do Windows que confere a luz dos dois últimos meses, nos dias 14 e 28 às 10:00.
# Se o computador estava desligado, ela roda quando você entrar no Windows.
#   .\agendar-conferencia.ps1            cria/atualiza
#   .\agendar-conferencia.ps1 -Remover   apaga a tarefa
param([switch]$Remover)

$nome = "ImovelConta - Conferencia da luz"
$dias = 14, 28          # os mesmos do conferencia_agendada.py
$hora = 10
$servico = New-Object -ComObject "Schedule.Service"
$servico.Connect()
$raiz = $servico.GetFolder("\")

if ($Remover) {
    try { $raiz.DeleteTask($nome, 0); Write-Host "Tarefa '$nome' apagada." -ForegroundColor Green }
    catch { Write-Host "Não havia tarefa '$nome'." -ForegroundColor Yellow }
    return
}

$usuario = "$env:USERDOMAIN\$env:USERNAME"

function Nova-Tarefa([bool]$AoEntrar) {
    $tarefa = $servico.NewTask(0)
    $tarefa.RegistrationInfo.Description = "Confere na RGE se as contas de luz dos dois últimos meses estão pagas e atualiza o ImovelConta. Não baixa PDF."
    $tarefa.Settings.Enabled = $true
    $tarefa.Settings.DisallowStartIfOnBatteries = $false
    $tarefa.Settings.StopIfGoingOnBatteries = $false
    $tarefa.Settings.StartWhenAvailable = $true     # perdeu a hora: roda assim que der
    $tarefa.Settings.MultipleInstances = 2          # 2 = não abre outra se já está rodando
    $tarefa.Settings.ExecutionTimeLimit = "PT8H"    # inclui esperar a vez e o seu login na RGE

    $mensal = $tarefa.Triggers.Create(4)            # 4 = mensal
    $mensal.DaysOfMonth = [int](($dias | ForEach-Object { [math]::Pow(2, $_ - 1) } | Measure-Object -Sum).Sum)
    $mensal.MonthsOfYear = 4095                     # todos os meses
    $mensal.StartBoundary = (Get-Date).Date.AddHours($hora).ToString("yyyy-MM-ddTHH:mm:ss")
    $mensal.Enabled = $true

    if ($AoEntrar) {
        $entrada = $tarefa.Triggers.Create(9)       # 9 = quando você entra no Windows
        $entrada.UserId = $usuario
        $entrada.Delay = "PT5M"                     # 5 minutos depois, para a internet conectar
        $entrada.Enabled = $true
    }

    $acao = $tarefa.Actions.Create(0)               # 0 = rodar um programa
    $acao.Path = "wscript.exe"
    $acao.Arguments = "`"$(Join-Path $PSScriptRoot 'conferencia-escondida.vbs')`""
    $acao.WorkingDirectory = $PSScriptRoot
    return $tarefa
}

# A contagem começa agora: a data que já passou não é cobrada
$logs = Join-Path $PSScriptRoot "logs"
New-Item -ItemType Directory -Force -Path $logs | Out-Null
$ultima = Join-Path $logs "ultima-conferencia.txt"
if (-not (Test-Path $ultima)) { Get-Date -Format "yyyy-MM-ddTHH:mm:ss" | Out-File -FilePath $ultima -Encoding ascii }

# 6 = cria ou troca; 3 = só com o seu Windows aberto (o Chrome precisa da sua sessão)
$aoEntrar = $true
try { $raiz.RegisterTaskDefinition($nome, (Nova-Tarefa $true), 6, $usuario, $null, 3) | Out-Null }
catch {
    $aoEntrar = $false
    try { $raiz.RegisterTaskDefinition($nome, (Nova-Tarefa $false), 6, $usuario, $null, 3) | Out-Null }
    catch { Write-Host "Não consegui criar a tarefa: $($_.Exception.Message)" -ForegroundColor Red; return }
}

Write-Host "Pronto: '$nome' roda nos dias 14 e 28 às 10:00, sem abrir janelas." -ForegroundColor Green
if ($aoEntrar) {
    Write-Host "Se o computador estiver desligado, ela roda uns 5 minutos depois que você entrar no Windows."
} else {
    Write-Host "ATENÇÃO: o Windows não deixou criar a parte que roda quando você entra. Me mande esta mensagem." -ForegroundColor Yellow
}
Write-Host "O resultado aparece numa notificação do Windows e fica em logs\conferencia-AAAA-MM.txt."
