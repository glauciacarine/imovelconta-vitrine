# Cria (ou troca) a tarefa do Windows que roda a luz do mês sozinha, todo dia 26 às 13:30.
#   .\agendar-luz.ps1                      cria/atualiza (dia 26, 13:30)
#   .\agendar-luz.ps1 -Dia 27 -Hora 09:00  outro dia e hora
#   .\agendar-luz.ps1 -Remover             apaga a tarefa
param([int]$Dia = 26, [string]$Hora = "13:30", [switch]$Remover)

$nome = "ImovelConta - Luz do mes"
$servico = New-Object -ComObject "Schedule.Service"
$servico.Connect()
$raiz = $servico.GetFolder("\")

if ($Remover) {
    try { $raiz.DeleteTask($nome, 0); Write-Host "Tarefa '$nome' apagada." -ForegroundColor Green }
    catch { Write-Host "Não havia tarefa '$nome'." -ForegroundColor Yellow }
    return
}
if ($Dia -lt 1 -or $Dia -gt 28) { Write-Host "Use um dia de 1 a 28." -ForegroundColor Red; return }
if ($Hora -notmatch '^\d{2}:\d{2}$') { Write-Host "Use a hora no formato 13:30." -ForegroundColor Red; return }

$script = Join-Path $PSScriptRoot "luz-escondida.vbs"   # roda sem abrir janela nenhuma
$tarefa = $servico.NewTask(0)
$tarefa.RegistrationInfo.Description = "Baixa as contas de luz do mês na RGE, confere se estão pagas e manda ao ImovelConta."
$tarefa.Settings.Enabled = $true
$tarefa.Settings.DisallowStartIfOnBatteries = $false
$tarefa.Settings.StopIfGoingOnBatteries = $false
$tarefa.Settings.ExecutionTimeLimit = "PT4H"   # até 4 horas (inclui a espera do seu login na RGE)

$gatilho = $tarefa.Triggers.Create(4)          # 4 = mensal
$gatilho.DaysOfMonth = [int][math]::Pow(2, $Dia - 1)
$gatilho.MonthsOfYear = 4095                   # todos os meses
$inicio = (Get-Date).Date.AddHours([int]$Hora.Split(":")[0]).AddMinutes([int]$Hora.Split(":")[1])
$gatilho.StartBoundary = $inicio.ToString("yyyy-MM-ddTHH:mm:ss")
$gatilho.Enabled = $true

$acao = $tarefa.Actions.Create(0)              # 0 = rodar um programa
$acao.Path = "wscript.exe"
$acao.Arguments = "`"$script`""
$acao.WorkingDirectory = $PSScriptRoot

# 3 = só quando você está com o Windows aberto (o Chrome precisa aparecer na tela)
$usuario = "$env:USERDOMAIN\$env:USERNAME"
$raiz.RegisterTaskDefinition($nome, $tarefa, 6, $usuario, $null, 3) | Out-Null

Write-Host "Pronto: '$nome' roda todo dia $Dia às $Hora, sem abrir janelas (com o seu Windows aberto)." -ForegroundColor Green
Write-Host "O resultado aparece numa notificação do Windows e fica em logs\luz-AAAA-MM.txt."
Write-Host "Para ver: Agendador de Tarefas > Biblioteca do Agendador de Tarefas > '$nome'."
