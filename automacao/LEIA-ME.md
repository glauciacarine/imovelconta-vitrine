# Contas de luz automáticas

São dois scripts. Use o primeiro; o segundo fica de reserva.

| Script | Como pega as contas |
|---|---|
| `baixar_contas_cpfl.py` | **Recomendado.** Entra na Agência Virtual da CPFL (você faz o login) e baixa as contas de **todas as UCs** sozinho |
| `buscar_contas_luz.py` | Pelos e-mails da CPFL (anexo, ou modo guiado pelo link) |

Os dois usam o mesmo `config.ini` e o mesmo registro: uma conta baixada por um não é baixada pelo outro.

## baixar_contas_cpfl.py (Agência Virtual)

```powershell
python baixar_contas_cpfl.py --listar          # só mostra as UCs do seu login
python baixar_contas_cpfl.py                   # baixa as contas do mês passado
python baixar_contas_cpfl.py --mes 2026-11     # baixa as de um mês
python baixar_contas_cpfl.py --enviar          # baixa e envia ao ImovelConta
```

1. O Chrome abre no site da CPFL. **Você faz o login** (e-mail, senha e a verificação, se aparecer).
2. O script passa por todas as UCs ("Trocar Unidade Consumidora"), abre "Débito e segunda via"
   e baixa a conta completa do mês, paga ou em aberto.
3. Confere se o PDF é da UC e do mês certos e salva como `2026-11 - 101 - UC 123456789012.pdf`.

O Chrome do script tem um perfil próprio (`perfil-cpfl`): o site pode lembrar o login nos próximos
meses. Para não baixar alguma UC (por exemplo, a da sua casa), coloque o número em `[cpfl] ignorar`
no `config.ini`. Se algo der errado numa UC, ele segue para a próxima e salva uma imagem em `erros`.

## buscar_contas_luz.py (e-mails)

Este script encontra as contas da concessionária de energia nos seus e-mails, salva os PDFs
numa pasta (uma subpasta por mês) e, se você quiser, envia tudo para o ImovelConta. Lá, cada
conta é ligada ao apartamento certo pelo número da instalação (UC).

## Como funciona

- Se a conta vier **anexada** ao e-mail, ele salva o anexo sozinho.
- Se vier com o botão **"Acesse sua conta"** (modo guiado), ele abre a conta no **seu Chrome
  de sempre**. Você:
  1. clica em **Acesse sua conta**;
  2. digita os **4 primeiros dígitos do CPF** do titular (o script mostra qual);
  3. clica em **Veja sua conta** (se o PDF abrir numa aba, clique no ícone de baixar).

  O script percebe o PDF novo na pasta **Downloads**, confere se é da UC certa, guarda na pasta
  do mês com o nome da UC e abre a próxima conta.
- O site usa o reCAPTCHA do Google, por isso quem acessa a conta é você, e não um robô.
- O mês da conta vem do próprio e-mail ("Mês de referência").
- A mesma conta (mesma UC e mês) só é baixada uma vez, venha direto da concessionária ou encaminhada.
- Só **lê** os e-mails: não apaga nem marca nada como lido.

## Arquivos

| Arquivo | Para quê |
|---|---|
| `buscar_contas_luz.py` | o script |
| `config.exemplo.ini` | modelo da configuração |
| `config.ini` | a sua configuração, **com senhas**. Fica só no notebook |

## Como usar

```powershell
python buscar_contas_luz.py --listar     # só mostra os e-mails encontrados
python buscar_contas_luz.py              # baixa as contas novas
python buscar_contas_luz.py --enviar     # baixa e envia ao ImovelConta
python buscar_contas_luz.py --enviar --mes 2026-11
```

## Conta de água (CORSAN)

`baixar_conta_agua.py` baixa a conta de água do mês na área do cliente da CORSAN.
Com `--enviar`, também lança a conta no ImovelConta (depois de mostrar a divisão e você
confirmar) e manda se ela está paga.

```
python baixar_conta_agua.py --mes 2026-11
```

1. Abre o Chrome (perfil próprio, pasta `perfil-corsan`). Você faz o login: CPF/CNPJ e
   matrícula, login e senha, e o código de verificação que chega por e-mail.
2. O script abre "2ª Via da Fatura" > "Veja seu histórico de faturas", acha o cartão do
   mês (ex.: "NOVEMBRO/26") e baixa o PDF.
3. Salva como `Agua - 2026-11.pdf` direto na pasta (`[corsan] pasta` no config.ini, ou
   `contasCORSAN` ao lado da pasta das contas de luz). Se você apagar o PDF, ele baixa de novo.

## Conferir se as contas estão pagas

O ImovelConta mostra um selo **Paga**, **Em aberto** ou **Em atraso** em cada conta de luz e
de água. Quem manda essa situação são os scripts, com `--enviar`. A conta do mês precisa
já estar lançada no ImovelConta.

**Luz (as 11 UCs):** não baixa nada, só confere.

```
python conferir_contas_cpfl.py --mes 2026-11 --enviar
```

Mostra a situação de cada UC no terminal, salva a planilha `situacao-luz 2026-11.csv` e,
com `--enviar`, manda ao ImovelConta (o apartamento é achado pelo número da instalação).

**Água:** o mesmo script que baixa a conta também lê a situação do cartão do mês.
Se o PDF já foi baixado, ele só confere.

```
python baixar_conta_agua.py --mes 2026-11 --enviar
```

Boa hora para conferir: alguns dias depois do vencimento, para o pagamento já aparecer no site.

## Atalho na Área de Trabalho (sem VS Code)

`Contas.bat` abre o menu (`menu-contas.ps1`, que roda o `menu_contas.py`). Ao abrir, ele pede a
senha do ImovelConta **uma vez** e fica conectado enquanto a janela estiver aberta (a senha fica
só na memória; se o site derrubar a sessão, ele entra de novo sozinho):

1. **Luz, todas:** baixa as contas do mês, confere se estão pagas e manda tudo ao ImovelConta (os
   PDFs e a situação de cada uma), com o Chrome aberto uma vez só. Pode rodar o mesmo mês de novo,
   uns dias depois: o que já foi baixado não é baixado outra vez; ele só confere e envia;
2. **Luz de um apartamento, baixar:** pergunta o apartamento e o mês, baixa só aquela conta na
   RGE, confere se está paga e manda ao ImovelConta (lista também os apartamentos inativos, porque
   apartamento vazio também recebe conta de luz). Se o mês não estiver na UC atual, tenta a anterior;
3. **Luz de um apartamento, só conferir:** pergunta o apartamento e o mês, confere na RGE se a
   conta está paga e atualiza a situação no ImovelConta. Não baixa nem envia o PDF (a conta já
   precisa estar lançada). Se o mês não estiver na UC atual, procura na UC anterior do cadastro;
4. **Luz, todas, só conferir:** pergunta o mês, confere na RGE se as contas de todas as unidades
   (as mesmas da opção 1) estão pagas e atualiza a situação de cada uma no ImovelConta. Não baixa
   nem envia nenhum PDF (as contas já precisam estar lançadas);
5. **Água:** baixa a conta e manda ao ImovelConta, que mostra a divisão e deixa a conta
   **aguardando a sua aprovação** em Contas do mês (a fatura de novembro entra na cobrança de
   dezembro). Ela só entra nas cobranças quando você clicar em Aprovar. Depois manda a situação;
6. **Água, só conferir:** pergunta o mês da fatura, confere na CORSAN se a conta está paga e
   atualiza a situação no ImovelConta. Não baixa nem envia o PDF (a conta já precisa estar lançada);
7. abre a pasta das contas;
0. sai.

Os PDFs da luz ficam como `2026-12 - 101 - UC 123456789012.pdf` (com o apto, pelo cadastro; o
condomínio fica `Cnd`). Os que já estavam na pasta com o nome antigo continuam valendo como estão:
não são baixados nem enviados de novo. Para trocar o nome dos que já estão na pasta de um mês:
`python renomear_contas_luz.py 2026-12` (mostra a lista e só troca se você digitar sim).

**Luz: o Chrome trabalha minimizado.** Nas opções da luz, ele só aparece se a RGE pedir login ou
"não sou um robô", e se minimiza de novo depois.

**Luz: começa pelo condomínio.** O site da RGE abre sozinho na última unidade usada e a esconde da
lista. Por isso, em todas as opções da luz (e na luz automática), o programa abre primeiro a unidade
do condomínio, pela UC do "Cond" no cadastro de Apartamentos, e só depois procura as outras. Não sai
do login. Se não conseguir, avisa e segue com a busca normal.

Em qualquer pergunta depois de escolher a opção (o mês, o apartamento), digite **0** para
voltar ao menu sem fazer nada.

**Avisos novos nos sites:** o `avisos.py` fecha sozinho qualquer janela que a RGE ou a CORSAN
colocarem por cima da página (pelo "X", "Fechar", "Agora não"... ou com Esc), sem clicar em
botões que fazem alguma coisa (pagar, cadastrar, aceitar). Se mesmo assim não conseguir, o
programa escreve **"O que vi na tela da RGE/CORSAN: ..."** com o título do aviso e os nomes dos
botões, sem nenhum número.

Ele usa o Python do projeto (`..\imovelconta\.venv`) e pergunta o mês (Enter = mês passado).
Os scripts continuam funcionando sozinhos, pela linha de comando (veja acima).

Para criar o atalho na Área de Trabalho, rode uma vez no PowerShell, nesta pasta:

```
$atalho = (New-Object -ComObject WScript.Shell).CreateShortcut("$([Environment]::GetFolderPath('Desktop'))\ImovelConta - Contas.lnk")
$atalho.TargetPath = "$PWD\Contas.bat"
$atalho.WorkingDirectory = "$PWD"
$atalho.IconLocation = "$PWD\imovelconta.ico"
$atalho.Save()
```

## Usar em outro computador

O código vem do GitHub; o `config.ini` (com senhas) **não**: copie do notebook por um pen drive.

1. Instale o **Python** (python.org, marque "Add python.exe to PATH"), o **Git** e o **Google Chrome**.
2. No PowerShell, na pasta onde quer guardar (ex.: Documentos):
   ```
   git clone https://github.com/SEU_USUARIO/SEU_REPOSITORIO_DA_AUTOMACAO.git automacao-contas
   cd automacao-contas
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
3. Copie o `config.ini` do notebook para esta pasta e ajuste as pastas dele (`pasta =`) para este computador.
4. Crie o atalho (comando da seção acima, nesta pasta).
5. Na primeira vez, o Chrome abre sem login: entre nos sites da RGE e da CORSAN normalmente.

Para atualizar depois: `git pull` nesta pasta.

## Luz sozinha, todo dia 26 às 13:30

O Agendador de Tarefas do Windows abre o `luz-agendada.ps1`, que faz o mesmo que a opção 1 do
menu para as contas **do próprio mês** (no dia 26/12, as de 2026-12), sem perguntar nada:
baixa, confere se estão pagas e manda ao ImovelConta. Pelo agendamento, **nada aparece na tela**: o Chrome abre minimizado, tudo vai para o
registro `logs\luz-AAAA-MM.txt` e, no fim, uma notificação do Windows mostra o resumo. Se a RGE
pedir login ou "não sou um robô", o Chrome aparece na tela e uma notificação te avisa.
A pasta `logs` tem números de UC: ela fica fora do GitHub (`.gitignore`).

- **Senha do ImovelConta:** fica no cofre do Windows (Gerenciador de Credenciais,
  "ImovelConta - automação"). Guarde uma vez com `guardar-senha.ps1` (botão direito >
  Executar com o PowerShell) e de novo só se trocar a senha.
- **Login da RGE:** se ela pedir login ou "não sou um robô", o Chrome fica esperando você por até 2 horas.
- **Precisa:** o computador ligado e o seu Windows aberto às 13:30.
- **Criar/trocar o horário:** `.\agendar-luz.ps1` (ou `.\agendar-luz.ps1 -Dia 27 -Hora 09:00`).
  **Apagar:** `.\agendar-luz.ps1 -Remover`.
- **Rodar agora, à mão (com janela):** botão direito em `luz-agendada.ps1` > Executar com o PowerShell.
- **Rodar agora, escondido:** dois cliques em `luz-escondida.vbs`.

## Conferência da luz sozinha, nos dias 14 e 28 às 10:00

Outra tarefa do Windows faz o mesmo que a opção 4 do menu, para os **dois meses mais recentes com
conta de luz lançada** no ImovelConta: confere na RGE e atualiza a situação, sem baixar PDF.

- **Criar:** `.\agendar-conferencia.ps1`. **Apagar:** `.\agendar-conferencia.ps1 -Remover`.
- **Rodar agora:** `.\conferencia-agendada.ps1`.
- **Computador desligado na hora:** ela roda uns 5 minutos depois que você entrar no Windows. Se passou
  mais de uma data, roda uma vez só. Se der errado, tenta de novo na próxima entrada no Windows.
- **Resultado:** notificação do Windows e registro em `logs\conferencia-AAAA-MM.txt`.
- Usa a mesma senha do cofre e o mesmo login da RGE da luz do dia 26. As duas tarefas e o menu nunca
  usam a RGE ao mesmo tempo: a tarefa espera a vez, e o menu avisa.

