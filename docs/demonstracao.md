# Demonstração com dados fictícios

O script `app/dados_demo.py` cria um banco completo, só com dados inventados, para mostrar
o sistema sem expor ninguém:

- um prédio fictício com 8 apartamentos e a área comum ("Cond"), incluindo um apartamento vazio,
  um de uso próprio (fora da soma) e um com 1,5 morador (fins de semana);
- moradores(as) fictícios, uma moradora de saída (com acerto) e uma moradora antiga (acesso encerrado);
- cobranças dos três últimos meses e do mês atual, com pagamentos e pendências;
- contas de água e de luz com PDFs gerados na hora, marcados como **EXEMPLO FICTÍCIO**;
- histórico do aluguel com um reajuste futuro e um aviso de reajuste nas Pendências;
- Wi-Fi, avisos, itens emprestados e medidas dos cômodos.

Os meses acompanham a data de hoje, então a demonstração está sempre "em dia".

## Rodar no computador

```bash
pip install -r requirements-dev.txt
python -m app.dados_demo            # cria imovelconta.db (recusa se já existir)
python -m app.dados_demo --apagar   # apaga o banco e os PDFs e cria de novo
uvicorn app.main:app --reload
```

Logins (senha `demo1234`): `admin`, `ana`, `eduarda`, `fernanda`.

## Manter uma demonstração publicada

Para mostrar a recrutadores sem dar acesso ao sistema real:

1. **Cópia separada:** clone este repositório numa pasta própria, com outro `.env`
   (outra `SECRET_KEY`) e outro banco. A demonstração nunca usa o banco de produção.
2. **Outra porta:** rode a cópia numa porta diferente, por exemplo
   `uvicorn app.main:app --port 8010`, e compile o front-end com `npm run build`
   (o FastAPI passa a entregar as telas).
3. **Endereço próprio:** aponte um subdomínio só para a demonstração.
4. **Recriar toda noite:** agende o comando abaixo (por exemplo no cron, às 3h) e reinicie o serviço,
   para que o que um visitante mudar seja desfeito:

   ```bash
   python -m app.dados_demo --apagar
   ```

## Prints

As telas em [telas](telas) foram tiradas desse banco fictício, com o sistema rodando localmente.
