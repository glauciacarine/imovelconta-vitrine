# ImovelConta

Sistema web para administrar um prédio de apartamentos alugados: cadastro de apartamentos e
moradores(as), divisão da conta de água do prédio, cobrança mensal, contas de luz de cada
apartamento, pendências, acerto de saída e um painel para cada morador(a) ver só o que é seu.

Projeto real, em uso, feito por **Glaucia Carine** do levantamento de requisitos à publicação.
Este repositório é a versão de vitrine: o código é o mesmo, mas **todos os dados são fictícios**
(gerados por `python -m app.dados_demo`). Nenhuma pessoa, endereço, conta ou valor real aparece aqui.

## Demonstração online

**https://demo.imovelconta.com.br**

| Perfil | Usuário | Senha |
| --- | --- | --- |
| Administração | `admin` | `demo1234` |
| Moradoras | `ana`, `eduarda` ou `fernanda` | `demo1234` |

Os dados são fictícios e são recriados automaticamente todos os dias.

![Painel da administração com as pendências](docs/telas/01-painel-pendencias.png)

## O problema

Num prédio com vários apartamentos alugados e **uma só conta de água**, alguém precisa, todo mês:

- dividir a conta de água entre os apartamentos (taxa fixa em partes iguais, consumo pelo número de moradores, aceitando frações);
- juntar aluguel, água, condomínio e IPTU numa **cobrança única** e acompanhar quem pagou;
- guardar a conta de luz de cada apartamento e saber se ela foi paga na distribuidora;
- avisar os moradores, controlar itens emprestados, reajustes de aluguel e o acerto de contas na saída.

Antes, isso era feito numa planilha. O ImovelConta substitui a planilha e dá a cada morador(a)
um painel próprio, sem expor os dados dos outros.

## O que o sistema faz

**Administração**
- **Contas do mês:** gera as cobranças (aluguel, condomínio, IPTU e internet), lê o PDF da conta de água e mostra a divisão antes de lançar, recebe as contas de luz em lote (o apartamento é reconhecido pelo número da instalação no PDF), marca pagamentos.
- **Pendências:** cobranças em aberto, contas de luz não pagas na distribuidora, contas que faltam lançar, pedidos de nova senha e avisos de reajuste de aluguel.
- **Histórico** por apartamento, por mês ou por morador(a), com planilha para Excel e versão para imprimir.
- **Histórico de contas** em três abas: cobranças do mês e internet, **contas de luz** (valor, vencimento, situação na distribuidora, PDF e botão para excluir uma única conta) e **contas de água** do prédio. Filtros por mês, apartamento e morador(a); quem trocou de apartamento aparece com as contas dos dois. Apartamento vazio, de uso próprio e condomínio ficam "fora da soma", sem virar pendência.
- **Apartamentos**, com um menu próprio em quatro partes: **Dados** (com a área somada dos cômodos), **Valores** (com o **histórico do aluguel**, o mês em que cada valor passa a valer e o aviso do próximo reajuste), **Medidas** (m², 3 casas decimais) e **Itens emprestados** por categoria. A instalação de luz guarda também o **número antigo**, para as contas de antes da troca.
- **Moradores(as):** responsável, mudança (datas e leituras do relógio de luz), **Moradores antigos** e **acerto de saída**: mês de 30 dias, aluguel, condomínio e IPTU pagos adiantado (volta a parte dos dias não morados), água remanescente **sugerida pela última conta de água** (÷ 30 × dias morados, editável), luz pela **regra de 3 calculada na tela enquanto se digita**, pintura, limpeza e descontos; saldo arredondado para o real mais próximo; a administração escolhe se o acerto **aparece para o(a) morador(a)** ou fica só para ela; imprime ou salva em PDF.
- **Importação do histórico** de cada morador(a) a partir de arquivos Word em formatos diferentes (tabela e texto antigo), com modo de teste, sem duplicar nada ao rodar de novo.
- Avisos (mural), para todos ou só para os apartamentos marcados; redes Wi-Fi, prédio, administradores, "ver como o(a) morador(a) vê".

**Morador(a)**
- Painel com o apartamento, endereço, Wi-Fi, contas do mês, avisos e o acerto de saída.
- **Histórico de contas** e **itens emprestados**.
- Vê só o total da cobrança e só as cobranças com o seu nome: meses de outros moradores não aparecem.

<p>
  <img src="docs/telas/12-celular-painel-moradora.png" alt="Painel da moradora no celular" width="260">
  <img src="docs/telas/13-celular-historico-de-contas.png" alt="Histórico de contas no celular" width="260">
  <img src="docs/telas/14-celular-itens-emprestados.png" alt="Itens emprestados no celular" width="260">
</p>

![Histórico de contas: aba das contas de luz](docs/telas/05-historico-de-contas-luz.png)

![Acerto de saída com a regra de 3 da luz](docs/telas/09-acerto-de-saida.png)

Mais telas em [docs/telas](docs/telas).

## Decisões que valem destacar

| Decisão | Por quê |
|---|---|
| Dinheiro guardado em **centavos (inteiros)** | Sem erro de arredondamento de ponto flutuante. Cada regra de arredondamento está escrita e testada. |
| **Cobrança exata**, com os centavos | Regra da administração. O valor cobrado é a soma das partes, sem arredondar o total. |
| A cobrança leva o **nome do mês do aluguel** (pago adiantado, vence no dia 5); a água entra no mês seguinte | É como o negócio funciona: a cobrança de dezembro tem o aluguel de dezembro e a água de novembro. Mudar isso exigiu uma migração dos dados já lançados, com proteção contra rodar duas vezes. |
| Cada cobrança **guarda o nome de quem morava** quando foi gerada | O histórico continua certo depois que a pessoa sai, e cada morador(a) só vê o que é seu (comparação sem acentos, por primeiro nome e sobrenome). |
| **Aluguel com vigência** por mês | Reajustes registrados com antecedência; cada mês usa o valor que vale naquele mês. |
| **Limite de espaço** nos PDFs da demonstração | Até 1 MB por arquivo e 20 MB no total (variáveis `PDF_MAXIMO_MB` e `ESPACO_PDFS_MB`), para uma demonstração pública não lotar o disco do servidor. |
| Trocar a senha **encerra o acesso** em todos os aparelhos | O login guarda uma marca que muda junto com a senha, sem precisar de uma tabela de sessões. |
| Permissões **conferidas no servidor** em toda rota | O front-end só esconde botões; quem decide é a API. PDFs ficam fora de pasta pública. |
| **Acesso encerrado** no dia seguinte à saída | Mesmo com a sessão aberta, a pessoa é desconectada. |
| Automação com **pessoa no circuito** | Os scripts baixam as contas nos sites das concessionárias, mas o login, o reCAPTCHA e o código por e-mail são sempre resolvidos por uma pessoa. Nada é contornado. |

## Arquitetura

```mermaid
flowchart LR
    subgraph Navegador
        A[Angular<br/>telas da administração e do morador]
    end
    subgraph Servidor
        B[FastAPI<br/>API JSON /api] --> C[(SQLite)]
        B --> D[PDFs das contas<br/>fora da pasta pública]
    end
    A -- HTTPS, cookie de sessão --> B
    E[Scripts de automação<br/>Python + Playwright] -- envia PDFs e situação --> B
    E -. pessoa faz o login .-> F[Sites das concessionárias]
```

- **Back-end:** Python 3.13, FastAPI, SQLAlchemy 2, Pydantic 2, Argon2 (senhas), pypdf (leitura das contas).
- **Front-end:** Angular 22 com componentes standalone e signals, responsivo (tabelas viram cartões no celular, sem rolagem lateral).
- **Banco:** SQLite, com atualização automática do esquema ao iniciar, sem perder dados.
- **Produção:** servidor próprio com Debian, publicado por Cloudflare Tunnel (HTTPS), backup diário e cópia externa, monitoramento de disponibilidade e publicação com um comando que confere arquivos proibidos antes do commit.
- **Automação** ([automacao](automacao)): scripts que baixam as contas de luz e de água, conferem se foram pagas (inclusive "conta mínima", que não vira atraso) e enviam ao sistema pela API, com o valor e o vencimento. Percorrem as páginas do histórico da distribuidora para meses antigos, aceitam o número antigo da instalação e pedem a senha de novo quando ela é digitada errada. Um **menu único** pede a senha do sistema uma vez e, na opção de luz, baixa, confere e envia as contas de uma vez; o PDF da conta de água é anexado também à conta que já tinha sido lançada sem ele.

## Qualidade

- **Mais de 300 testes automatizados** no back-end (pytest) e testes do front-end (Angular), rodando no GitHub Actions a cada envio.
- As regras de negócio ficam em `app/regras.py`, separadas das rotas, e cada uma tem teste com os exemplos combinados com a administração (por exemplo, um acerto de saída completo, com a luz pela regra de 3 e o saldo arredondado, dá exatamente R$ 887).
- [Especificação do produto](docs/especificacao.docx): visão, requisitos funcionais e não funcionais, regras de negócio, casos de uso, rastreabilidade, riscos e o registro do que mudou durante a construção.
- [CHANGELOG](CHANGELOG.md) com a evolução do sistema.

## Como rodar com os dados fictícios

Precisa de Python 3.12+ e Node 22+.

```bash
python -m venv .venv
source .venv/bin/activate            # no Windows: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
cp .env.example .env                 # e preencha SECRET_KEY (veja o comentário no arquivo)
python -m app.dados_demo             # cria o banco de demonstração
uvicorn app.main:app --reload        # API em http://127.0.0.1:8000 (documentação em /docs)
```

Em outro terminal:

```bash
cd frontend
npm install
npm start                            # telas em http://localhost:4200
```

Logins da demonstração (senha `demo1234`): `admin` (administração), `ana` (moradora do 101),
`eduarda` (201) e `fernanda` (202, de saída, com acerto). A `helena` é uma moradora antiga:
o acesso dela já foi encerrado.

Testes: `pytest -q` na raiz e `npx ng test --no-watch` na pasta `frontend`.

Mais detalhes, inclusive como manter uma demonstração publicada que se recria toda noite,
em [docs/demonstracao.md](docs/demonstracao.md).

## Estrutura

```
app/
├── api/              # rotas da API (uma por assunto) e esquemas Pydantic
├── regras.py         # regras de negócio (dinheiro, rateio, nomes, acerto, aluguel)
├── leitura_pdf.py    # leitura das contas de luz e de água (inclusive o vencimento sem rótulo)
├── importar_moradora.py  # importa o histórico de cada morador(a) de arquivos Word
├── models.py         # tabelas (SQLAlchemy)
├── database.py       # conexão e atualização do esquema
├── dados_demo.py     # banco de demonstração com dados fictícios
└── ...               # utilitários de linha de comando (criar admin, conferir banco, preencher vencimentos)
frontend/src/app/
├── core/             # serviços, modelos, formatos, regras de cobrança
├── compartilhado/    # componentes reutilizados
└── paginas/          # telas da administração e do morador
tests/                # testes do back-end
docs/                 # telas, especificação e demonstração
```

---

Código publicado para avaliação do meu trabalho. Todos os direitos reservados.
