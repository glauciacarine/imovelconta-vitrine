# Registro de mudanças

Tudo o que mudou no ImovelConta, das mudanças mais novas para as mais antigas.

## Dezembro de 2026

### Adicionado (v33)
- **Pix de cada cobrança** (Cobranças → Pix): tipo da chave (CPF, CNPJ, e-mail, celular ou aleatória), a chave conferida pelo tipo e o nome de quem recebe. No painel do(a) morador(a), a chave aparece em cada cobrança com o botão Copiar.
- **Avisar que paguei:** o(a) morador(a) informa o pagamento da cobrança do mês ou da internet, com o comprovante opcional (PDF ou foto). A administração vê nas Pendências e confirma (com ou sem a data) ou recusa. O comprovante fica no Histórico de contas.
- **Data do pagamento opcional:** ao lado do "Marcar paga", um calendário marca a cobrança como paga já com a data escolhida.
- **Gerar de novo** as cobranças de um mês (mês passado, atual e próximos): confere tudo com o cadastro e atualiza, sem desmarcar o que já foi pago.
- **Histórico em Word** de cada morador(a): Data, Referência, Aluguel, Água, Cond, IPTU, Internet e Total.
- **Planilha do mês em Excel (.xlsx)** e impressão no formato da planilha de controle: Início, Fim, Nome, Apto, Pessoas, Data, Referência, Aluguel, Água, Cond, IPTU, Internet e Total.
- **Coluna Total** (cobrança do mês + internet) no Resumo do mês.
- **Características do apartamento** no painel, montadas a partir das medidas ("possui 2 quartos, 1 banheiro... e mede aproximadamente 41,30 m²").
- **Conta de água para aprovar:** a automação manda a conta da Corsan para a aprovação da administração (Aprovar, Descartar ou Ver o PDF).
- **Geração automática no dia 28** (`python -m app.gerar_mes_automatico`, pelo cron) com aviso por e-mail (`app/notificar.py`).
- Automação: opção "Luz de um apartamento", só para conferir se está paga.
- Automação: opção "Luz, todas", só para conferir se estão pagas, sem baixar os PDFs.
- Automação: conferência da luz dos dois últimos meses sozinha, nos dias 14 e 28 às 10:00 (`agendar-conferencia.ps1`); se o computador estava desligado, roda quando ele é ligado.
- Automação: nas opções da luz, o Chrome trabalha minimizado e só aparece se a distribuidora pedir login.
- Automação: os PDFs da luz são salvos como "2026-12 - 101 - UC 123456789012.pdf" ("Cnd" no condomínio). Os antigos continuam reconhecidos, e o `renomear_contas_luz.py` troca o nome dos que já estão na pasta de um mês.

### Mudado (v33)
- **Tudo exato, com os centavos:** a cobrança do mês e o saldo do acerto de saída não são mais arredondados.
- Quem ainda vai chegar não aparece nas cobranças nem vê os meses de antes da chegada; o card do valor mensal mostra aluguel + condomínio + IPTU do mês da chegada.
- Os avisos aparecem só no painel dos(as) moradores(as), em cartões; o Wi-Fi fica alinhado ao número do apartamento.
- Na vitrine, os comprovantes de pagamento entram no mesmo limite de espaço dos PDFs (1 MB por arquivo, 20 MB no total).

### Corrigido (v33)
- Na tela de Avisos da administração, os botões de cada aviso não passam mais da largura do celular.
- Automação: a unidade que já está aberta no site da distribuidora (e some da lista) é reconhecida mesmo quando o topo da página não carrega; a busca também tenta os outros titulares e espera a lista que demora. As opções da luz começam pela unidade do condomínio.

### Adicionado (v32)
- **Limite de espaço para os PDFs da demonstração pública:** até 1 MB por arquivo e 20 MB no total. Passou disso, a vitrine recusa novos envios com a mensagem "Espaço de demonstração cheio" até a limpeza diária. Os limites mudam pelas variáveis `PDF_MAXIMO_MB` e `ESPACO_PDFS_MB` (`0` = sem limite).

### Adicionado (v31)
- **Acerto de saída visível só quando a administração quer:** a caixa "Mostrar este acerto para o(a) morador(a) no painel". Sem marcar, o acerto fica salvo e só a administração vê. Os acertos que já existiam continuam visíveis.
- **Água remanescente sugerida:** a parte do apartamento na última conta de água ÷ 30 × dias morados, com o botão "Usar a sugestão". O valor pode ser ajustado.
- **PDF da conta de água anexado depois:** a conta lançada sem o PDF recebe o arquivo, conferindo o mês da fatura (`POST /admin/contas/agua/anexar-pdf`). A automação faz isso sozinha quando a conta já estava lançada, e `anexar_pdfs_agua.py` envia os PDFs que já estavam na pasta.
- **Menu único da automação** (`menu_contas.py`): pede a senha do sistema uma vez e fica conectado enquanto a janela estiver aberta (entra de novo sozinho se a sessão cair). A opção de luz baixa, confere e envia as contas de uma vez.

### Mudado (v31)
- A internet não entra mais no acerto de saída.

### Adicionado (v30)
- **Histórico de contas da administração**, em três abas: cobranças do mês e internet, contas de luz (valor, vencimento, situação e PDF) e contas de água do prédio (com o mês do consumo). Filtros por mês, apartamento e morador(a). A cobrança sem aluguel e sem Morador(a) aparece como "Fora da soma" (ou "Vazio · fora da soma") e não entra no total em aberto.
- **Menu Apartamentos** com quatro partes: Dados (com a coluna Área, a soma dos cômodos com duas casas), Valores, Medidas e Itens emprestados. O lápis de cada parte abre o apartamento só naquela parte.
- **UC anterior** no cadastro do apartamento: as contas de luz antigas, com o número de antes da troca, entram no apartamento certo (PDF, envio da automação e conferência). O mesmo número não pode estar em dois apartamentos.
- **Vencimento da conta de luz lido do PDF** mesmo quando o rótulo é desenho (pela linha "mês/ano vencimento R$ total"), e `python -m app.preencher_vencimento_luz` para as contas que já estavam no sistema.
- **Valor e vencimento da conta de luz** no painel do(a) morador(a) e nas pendências; **conta mínima** com selo próprio, sem virar pendência nem atraso.
- **Importação do histórico** de cada morador(a) a partir de arquivos Word (`python -m app.importar_moradora`, com `--testar`): tabela ou texto antigo, ano com 2 ou 4 dígitos, mês do aluguel pelo rótulo, linha "Saída" com o acerto, nome pelo arquivo quando o documento lista várias pessoas, troca de apartamento sem mexer no cadastro e proteção para o aluguel de hoje não mudar. Nada é duplicado ao rodar de novo.
- `python -m app.trocar_nome_cobrancas`: passa as cobranças de um apartamento para o nome que está no cadastro.

### Mudado (v30)
- **Acerto de saída:** o mês conta como 30 dias; aluguel, condomínio e IPTU são pagos adiantado e volta a parte dos dias não morados; aparece o valor do aluguel dos dias morados; a água é a remanescente (inteira); a luz tem os campos na ordem da regra de 3, com a conta feita na tela; o saldo é arredondado para o real mais próximo.
- Itens emprestados e medidas aparecem um por linha, agrupados por apartamento.
- Automação: percorre as páginas de "contas pagas" da distribuidora, aceita a UC anterior e pede a senha de novo quando ela é digitada errada (até 3 vezes).

### Adicionado (v29)
- **Mudança do(a) Morador(a) responsável**: data de chegada e de saída e a leitura do relógio de luz em cada uma (kWh). Só a administração vê. Base para o acerto de saída.
- **Moradores antigos** (em Cadastros): quem tem data de saída já passada sai da lista de Moradores(as) e aparece lá, com o período em que morou. O nome dessa pessoa não entra mais nas cobranças novas.
- `python -m app.conferir_banco`: confere as tabelas e colunas do banco com as que o sistema usa (só lê).
- **Medidas do apartamento**: área total e a área de cada cômodo (Cozinha, Sala, Quarto 1, Quarto 2, Banheiro, Área de Serviço, Sacada e outros), em m², no cadastro do apartamento, com a soma dos cômodos.
- **Contas lançadas**: ver um período (de um mês até outro) e marcar todas as linhas de uma vez.
- No Histórico, a internet aparece pintada: verde = paga, amarelo = em aberto.

### Mudado (v28)
- **A cobrança tem o nome do mês do aluguel**, pago adiantado, e vence no dia 5 desse mês: a cobrança de dezembro vence em 05/12. Ela leva o aluguel e o IPTU de dezembro e a água, a internet e o condomínio de novembro. Antes ela se chamava "novembro". As cobranças que já existiam são ajustadas uma vez com `python -m app.ajustar_meses`.
- Ao ler o PDF da CORSAN, a fatura de um mês já entra na cobrança do mês seguinte.
- As telas abrem no mês de hoje. A conta de luz continua com o mês da conta da RGE.

### Adicionado (v28)
- **Nome do(a) Morador(a) em cada cobrança**, guardado na hora em que a cobrança é feita: o histórico continua mostrando quem pagou, mesmo depois que a pessoa sai.
- **Cada Morador(a) vê só as cobranças com o seu nome**: os meses em que o apartamento estava vazio, ou era de outra pessoa, não aparecem no painel dele(a). O nome é comparado sem acentos e sem abreviações.
- **Contas lançadas**: só o mês atual e o anterior, em uma linha por grupo (Aluguel + taxas, Internet, Contas de luz), com as contas de cada grupo ao abrir. Dá para marcar várias e excluir de uma vez.
- **Pendências** mostram as contas de luz e água que a concessionária mostra em aberto ou em atraso.
- No Resumo do mês e nas Pendências, o apartamento de uso próprio e o condomínio (sem aluguel e sem Morador(a)) ficam fora da soma, e nenhum valor aparece com centavos.
- **Histórico por Morador(a)**, além de por apartamento e por mês, e a coluna Morador(a) nas tabelas e na planilha.
- No Histórico, a lista de cobranças tem duas linhas por apartamento: **Aluguel + taxas** e **Internet**.
- No Histórico, linhas sem aluguel e sem Morador(a) (o apartamento de uso próprio, o condomínio) ficam **fora da soma**, como os apartamentos vazios.
- O Histórico usa mais da largura da tela, sem barra de rolagem.
- No Histórico, nenhuma parte aparece com centavos (na tela e na planilha): a água fica com o que sobra da cobrança do mês, e a linha fecha com o total.
- O importador de histórico guarda os nomes da planilha e preenche os nomes nas cobranças que já existiam.

### Adicionado
- **Situação das contas na concessionária**: selo *Paga*, *Em aberto* ou *Em atraso* nas contas de luz e de água, enviado pelos scripts de automação que conferem os sites da RGE e da CORSAN. Os Moradores(as) veem o selo da luz do seu apartamento; as contas em atraso aparecem nas Pendências do administrador.
- **Cobrança única do mês**: aluguel + água + condomínio + IPTU numa cobrança só, paga de uma vez, sem os centavos (arredondada para baixo). A internet é cobrada separada.
- **Vencimento padrão no dia 5** do mês seguinte ao mês de consumo (novembro vence em 05/12).
- **Conta de água pelo PDF da Corsan**: o sistema lê água, esgoto, serviço básico, total e vencimento, e mostra o rateio antes de lançar.
- **Contas de luz em lote**: vários PDFs da RGE de uma vez, com o apartamento reconhecido pelo número da instalação (inclusive apartamentos inativos).
- **Histórico** por apartamento ou por mês, com planilha para o Excel e opção de imprimir ou salvar em PDF. A internet tem total separado.
- **Pendências** no painel do administrador: cobranças e internet em aberto, contas do mês que faltam lançar e pedidos de nova senha.
- **Aba "Itens emprestados"** para as moradoras, só para leitura.
- **Botão "Baixar PDF"** na conta de luz da moradora.
- Página de **Privacidade** (LGPD).
- **Testes automáticos** das regras de dinheiro e da leitura dos PDFs, rodando no GitHub a cada envio.
- Importador de histórico de planilhas antigas (`python -m app.importar_historico`).

### Mudado
- Menu do administrador agrupado: **Painel · Cobranças · Cadastros · Avisos**.
- Confirmações e avisos de sucesso no estilo do site, no lugar das caixas do navegador.
- Tabelas viram cartões no celular.
- A moradora vê a água como **CORSAN**, num valor só, sem o PDF da conta do prédio (bloqueado também no servidor).
- O rateio da taxa de serviço da água inclui todos os apartamentos marcados para dividir a taxa, ativos ou não.

### Antes disso
- Cadastro de apartamentos, moradores(as), avisos, prédio e redes Wi-Fi.
- Administradores com os mesmos acessos e botão "Ver painel" para ver como a moradora vê.
- Publicação na internet com Cloudflare Tunnel, HTTPS, limite de tentativas de login e backups diários.
