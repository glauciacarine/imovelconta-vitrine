"""Importa o histórico de cobranças de uma planilha antiga (já convertida em JSON).

Uso, na pasta do projeto, com o ambiente do Python ativado:

    python -m app.importar_historico ~/importacao/historico-2024.json --testar
    python -m app.importar_historico ~/importacao/historico-2024.json

Com --testar, só mostra o que seria importado e não grava nada.

Regras:
- Cada mês (cada aba da planilha) vira as contas de aluguel, água, condomínio, IPTU e
  internet, como se tivessem sido geradas no sistema. O vencimento é o dia 5 do próprio mês
  (a aba Dez é a cobrança de dezembro, que vence em 05/12).
- Todas entram como pagas (é histórico), sem data de pagamento.
- Um tipo de conta que já existe naquele mês é pulado: dá para rodar de novo sem duplicar.
- A linha marcada como "proprio" (o apartamento da dona + condomínio) não é cobrança
  de moradora e fica de fora; a conta de água continua com o valor total da fatura.
- Um mês marcado com "somente_nomes": true (o mês atual, que já está no sistema) não cria
  nenhuma conta: só preenche os nomes nas cobranças que já existem.
- Se a linha tiver "morador" (o nome de quem morava no apartamento naquele mês), o nome
  fica guardado em cada cobrança. Nas contas que já existiam, o nome é preenchido nas
  cobranças que ainda estavam sem nome (os valores não mudam).
"""

import argparse
import json
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from app.database import SessionLocal
from app.models import Apartamento, Cobranca, Conta
from app.regras import vencimento_do_mes

TIPOS = ("aluguel", "agua", "condominio", "iptu", "internet")


def centavos(valor: float) -> int:
    """33.138 → 3314 (arredonda para o centavo mais próximo, como na planilha)."""
    return int((Decimal(str(valor)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def importar(arquivo: Path, testar: bool) -> int:
    dados = json.loads(arquivo.read_text(encoding="utf-8"))
    db = SessionLocal()
    try:
        apartamentos = {a.numero: a for a in db.query(Apartamento).all()}
        faltando = sorted({
            linha["apartamento"]
            for mes in dados["meses"]
            for linha in mes["apartamentos"]
            if not linha.get("proprio") and linha["apartamento"] not in apartamentos
        })
        if faltando:
            print("Estes apartamentos não estão cadastrados no sistema:", ", ".join(faltando))
            print("Cadastre-os em Apartamentos e rode de novo. Nada foi gravado.")
            return 1

        criadas = puladas = nomes_preenchidos = 0
        for mes in dados["meses"]:
            referencia = mes["referencia"]
            vencimento = vencimento_do_mes(referencia)
            linhas = [l for l in mes["apartamentos"] if not l.get("proprio")]
            resumo = []

            for tipo in TIPOS:
                partes = [(l, l.get(tipo)) for l in linhas if l.get(tipo)]
                if not partes:
                    continue
                existe = (
                    db.query(Conta)
                    .filter(Conta.tipo == tipo, Conta.referencia == referencia, Conta.apartamento_id.is_(None))
                    .first()
                )
                if existe or mes.get("somente_nomes"):
                    if not existe:
                        resumo.append(f"{tipo}: não existe no sistema, não criado (mês só para nomes)")
                        continue
                    puladas += 1
                    nomeadas = 0
                    for linha, _ in partes:
                        nome = (linha.get("morador") or "").strip()[:200]
                        if not nome:
                            continue
                        for cobranca in existe.cobrancas:
                            if cobranca.apartamento.numero == linha["apartamento"] and not cobranca.morador_nome:
                                cobranca.morador_nome = nome
                                nomeadas += 1
                    nomes_preenchidos += nomeadas
                    extra = f", nome preenchido em {nomeadas}" if nomeadas else ""
                    resumo.append(f"{tipo}: já existia, pulado{extra}")
                    continue

                if tipo == "agua":
                    taxa_total = centavos(mes["servico"] or 0)
                    total = taxa_total + centavos(mes["agua_esgoto"] or 0)  # a fatura inteira
                    # a taxa era dividida por todos os apartamentos (inclusive o da dona)
                    taxa_cada = centavos((mes["servico"] or 0) / len(mes["apartamentos"]))
                else:
                    taxa_total = 0
                    total = sum(centavos(valor) for _, valor in partes)
                    taxa_cada = 0

                conta = Conta(
                    tipo=tipo,
                    referencia=referencia,
                    vencimento=vencimento,
                    valor_total_centavos=total,
                    taxa_servico_centavos=taxa_total,
                    arquivo="",  # sem PDF
                    nome_original=None,
                    apartamento_id=None,
                )
                for linha, valor in partes:
                    valor_c = centavos(valor)
                    conta.cobrancas.append(
                        Cobranca(
                            apartamento_id=apartamentos[linha["apartamento"]].id,
                            valor_centavos=valor_c,
                            taxa_centavos=min(taxa_cada, valor_c) if tipo == "agua" else 0,
                            qtd_moradores=linha.get("pessoas") if tipo == "agua" else None,
                            morador_nome=(linha.get("morador") or "").strip()[:200] or None,
                            paga=True,
                            paga_em=None,  # a planilha não tem a data do pagamento
                        )
                    )
                db.add(conta)
                criadas += 1
                soma = sum(c.valor_centavos for c in conta.cobrancas) / 100
                resumo.append(f"{tipo}: {len(conta.cobrancas)} apto(s), R$ {soma:.2f}")

            print(f"{mes.get('aba', referencia)} ({referencia}, vence {vencimento:%d/%m/%Y}): " + "; ".join(resumo))

        if testar:
            db.rollback()
            print(f"\nTESTE: seriam criadas {criadas} contas ({puladas} já existiam; nome preenchido em "
                  f"{nomes_preenchidos} cobrança(s) delas). Nada foi gravado.")
        else:
            db.commit()
            print(f"\nPronto: {criadas} contas criadas ({puladas} já existiam e foram puladas; "
                  f"nome preenchido em {nomes_preenchidos} cobrança(s) delas).")
        return 0
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Importa o histórico de cobranças de um arquivo JSON.")
    parser.add_argument("arquivo", type=Path, help="o arquivo .json com o histórico")
    parser.add_argument("--testar", action="store_true", help="só mostra o que seria importado, sem gravar")
    args = parser.parse_args()
    if not args.arquivo.is_file():
        print(f"Arquivo não encontrado: {args.arquivo}")
        sys.exit(1)
    sys.exit(importar(args.arquivo, args.testar))


if __name__ == "__main__":
    main()
