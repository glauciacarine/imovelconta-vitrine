# ImovelConta – front-end em Angular

Interface do ImovelConta feita em **Angular**, consumindo a **API JSON do FastAPI** (`/api`).
O back-end (pasta `app/`) cuida das regras de negócio, do login e do banco de dados.

## Como rodar (desenvolvimento)

São dois terminais abertos ao mesmo tempo.

**Terminal 1, o back-end (na pasta `imovelconta`):**

```powershell
.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

**Terminal 2, o Angular (na pasta `imovelconta\frontend`):**

```powershell
npm start
```

Acesse **http://localhost:4200**.

O arquivo `proxy.conf.json` faz o Angular repassar tudo o que começa com `/api` para o FastAPI
(porta 8000). Assim os dois parecem um site só, e o cookie de login funciona sem configuração extra.

## Testes

```powershell
npm test
```

## Versão compilada (para publicar)

```powershell
npm run build
```

Depois disso, basta o FastAPI rodando: o sistema completo abre em http://127.0.0.1:8000
(o `app/main.py` entrega os arquivos da pasta `dist`). É assim que ele vai funcionar publicado.

## Arquitetura

```
src/app/
├── app.ts / app.html      # componente raiz: topo, página atual e rodapé
├── app.config.ts          # configuração: rotas, HttpClient, interceptor, zoneless
├── app.routes.ts          # rotas com lazy loading e guards
├── core/                  # o que não é tela
│   ├── modelos.ts         # interfaces TypeScript dos dados da API
│   ├── api.service.ts     # todas as chamadas HTTP
│   ├── auth.service.ts    # quem está logado (signals)
│   ├── guards.ts          # quem pode abrir cada rota
│   ├── sessao.interceptor.ts  # 401 → volta para o login
│   ├── erros.ts           # transforma erro da API em mensagem
│   ├── ordenacao.ts       # ordenação das tabelas (guardada no localStorage)
│   └── formatos.ts        # pipes numeroBr (1,5) e dataBr (10/01/2026)
├── compartilhado/         # componentes reutilizáveis (coluna ordenável, ícones, logotipo)
├── layout/                # topo com o menu
└── paginas/               # uma pasta por tela
    ├── inicio, login, painel, nao-encontrada
    └── admin/ apartamentos, apartamento-editar, moradores, morador-editar, avisos, predio
```

## Recursos do Angular usados

- **Standalone components** (sem NgModule)
- **Signals** (`signal`, `computed`, `input`) para o estado das telas
- **Zoneless change detection** com `ChangeDetectionStrategy.OnPush`
- **Novo controle de fluxo** nos templates (`@if`, `@for`, `@switch`)
- **Reactive Forms** tipados, com validações
- **HttpClient** com **interceptor funcional**
- **Router** com **lazy loading** (`loadComponent`), **guards funcionais** e parâmetros de rota como `input()`
- **Pipes** próprios
- **Angular CDK Drag and Drop** para reordenar os avisos
- Testes unitários
