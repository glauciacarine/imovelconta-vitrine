"""Limpa a base real e mantém o cadastro das pessoas atuais e dos apartamentos.

APAGA:
- todas as contas e cobranças (água, luz, aluguel, condomínio, IPTU, internet) e os PDFs delas;
- as contas de água aguardando aprovação e os PDFs delas;
- os acertos de saída (menos os das pessoas mantidas com --manter);
- os avisos;
- o histórico do aluguel ANTIGO (fica o aluguel que vale hoje e os reajustes futuros já marcados,
  para as cobranças do dia 28 continuarem saindo com o aluguel);
- os moradores antigos (quem já saiu: data de saída até hoje), com os pedidos de senha deles,
  MENOS os indicados com --manter "APTO:Nome" (ficam em Moradores antigos, com o acerto de saída).
  Administradores nunca são apagados.

MANTÉM: moradores atuais (inclusive com saída marcada para o futuro), administradores,
apartamentos (dados, valores, medidas, cômodos, itens emprestados), Wi-Fi e dados do prédio.

Faça o backup do banco e dos PDFs ANTES (o passo a passo mostra como).

Uso no servidor:
    .venv/bin/python -m app.limpar_base --manter "201:Ana" --manter "104:Bia"            # só mostra
    .venv/bin/python -m app.limpar_base --manter "201:Ana" --manter "104:Bia" --apagar   # apaga

--manter: o número do apartamento e o nome (ou o começo do nome) de um morador antigo que deve
ficar. Sem acento e maiúsculas não importam. Se o nome não bater com exatamente uma pessoa
antiga daquele apartamento, nada é apagado.
"""

import argparse
import calendar
import sys
import unicodedata
from datetime import date

from app import models  # noqa: F401  (registra as tabelas)
from app.config import PASTA_COMPROVANTES, PASTA_CONTAS
from app.database import SessionLocal
from app.models import (
    AcertoItem, AcertoSaida, AguaPendente, AluguelHistorico, Apartamento, Aviso, Cobranca, Conta, PedidoSenha,
    MoradiaAnterior, PagamentoInformado, SugestaoIgnorada, Usuario, UsuarioApartamento, avisos_apartamentos,
)
from app.regras import aluguel_vigente, sincronizar_aluguel_atual


def _fim_do_mes(hoje: date) -> date:
    return date(hoje.year, hoje.month, calendar.monthrange(hoje.year, hoje.month)[1])


def alugueis_antigos(apartamento: Apartamento, hoje: date) -> list[AluguelHistorico]:
    """As linhas do histórico que podem sair: fica a que vale hoje e as que começam depois deste mês."""
    atual = aluguel_vigente(apartamento.alugueis, hoje.strftime("%Y-%m"))
    fim = _fim_do_mes(hoje)
    return [linha for linha in apartamento.alugueis
            if linha is not atual and not (linha.desde is not None and linha.desde > fim)]


def moradores_antigos(db, hoje: date) -> list[Usuario]:
    return (db.query(Usuario)
            .filter(Usuario.administrador.is_(False), Usuario.data_saida.is_not(None), Usuario.data_saida <= hoje)
            .all())


def _simples(texto: str) -> str:
    """Sem acento, minúsculo e com um espaço só entre as palavras."""
    sem_acento = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return " ".join(sem_acento.lower().split())


def iniciais(nome: str) -> str:
    return " ".join(f"{parte[0].upper()}." for parte in (nome or "").split() if parte)


def _apartamentos_da_pessoa(db, usuario: Usuario) -> set[str]:
    numeros = {str(a.numero).strip().lower()
               for ua in db.query(UsuarioApartamento).filter(UsuarioApartamento.usuario_id == usuario.id)
               for a in [db.get(Apartamento, ua.apartamento_id)] if a}
    acerto = db.query(AcertoSaida).filter(AcertoSaida.usuario_id == usuario.id).first()
    if acerto and acerto.apartamento_id:
        apto = db.get(Apartamento, acerto.apartamento_id)
        if apto:
            numeros.add(str(apto.numero).strip().lower())
    return numeros


def escolher_mantidos(db, antigos: list[Usuario], manter: list[tuple[str, str]]) -> list[Usuario]:
    """Acha, entre os moradores antigos, cada pessoa de --manter. Erro se não achar exatamente uma."""
    escolhidos = []
    for apto, nome in manter:
        procurado = _simples(nome)
        achados = [u for u in antigos
                   if procurado and procurado in _simples(u.nome)
                   and apto.strip().lower() in _apartamentos_da_pessoa(db, u)]
        if len(achados) != 1:
            raise ValueError(f"Apartamento {apto}, nome \"{nome}\": achei {len(achados)} morador(es) antigo(s). "
                             "Confira o número do apartamento e o nome. Nada foi apagado.")
        escolhidos.append(achados[0])
    return escolhidos


def limpar(db, hoje: date | None = None, apagar: bool = False, manter: list[tuple[str, str]] | None = None) -> dict:
    """Conta (e, com apagar=True, apaga) o que sai da base. Devolve as quantidades."""
    hoje = hoje or date.today()
    contas = db.query(Conta).all()
    pendentes = db.query(AguaPendente).all()
    todos_antigos = moradores_antigos(db, hoje)
    mantidos = escolher_mantidos(db, todos_antigos, manter or [])
    ids_mantidos = {u.id for u in mantidos}
    antigos = [u for u in todos_antigos if u.id not in ids_mantidos]
    ids_antigos = [u.id for u in antigos]
    acertos = db.query(AcertoSaida).filter(AcertoSaida.usuario_id.not_in(ids_mantidos)).all()
    apartamentos = db.query(Apartamento).all()
    alugueis = [linha for apto in apartamentos for linha in alugueis_antigos(apto, hoje)]

    resumo = {
        "contas": len(contas),
        "cobrancas": db.query(Cobranca).count(),
        "agua_aguardando": len(pendentes),
        "acertos": len(acertos),
        "acertos_mantidos": db.query(AcertoSaida).count() - len(acertos),
        "mantidos": [f"apto {sorted(_apartamentos_da_pessoa(db, u))[0] if _apartamentos_da_pessoa(db, u) else '?'}: "
                     f"{iniciais(u.nome)}" for u in mantidos],
        "avisos": db.query(Aviso).count(),
        "alugueis_antigos": len(alugueis),
        "moradores_antigos": len(antigos),
        "pdfs": len({c.arquivo for c in contas if c.arquivo} | {p.arquivo for p in pendentes}),
    }
    if not apagar:
        return resumo

    arquivos = {c.arquivo for c in contas if c.arquivo} | {p.arquivo for p in pendentes}
    # Pagamentos informados: são das cobranças que saem junto com as contas
    informados = db.query(PagamentoInformado).all()
    comprovantes = {i.arquivo for i in informados if i.arquivo}
    for informado in informados:
        db.delete(informado)
    for conta in contas:
        db.delete(conta)  # as cobranças vão junto
    for pendente in pendentes:
        db.delete(pendente)
    for acerto in acertos:
        db.query(AcertoItem).filter(AcertoItem.acerto_id == acerto.id).delete(synchronize_session=False)
        db.delete(acerto)
    db.execute(avisos_apartamentos.delete())
    db.query(Aviso).delete(synchronize_session=False)
    for linha in alugueis:
        db.delete(linha)
    if ids_antigos:
        db.query(PedidoSenha).filter(PedidoSenha.usuario_id.in_(ids_antigos)).delete(synchronize_session=False)
        db.query(MoradiaAnterior).filter(MoradiaAnterior.usuario_id.in_(ids_antigos)).delete(synchronize_session=False)
        db.query(SugestaoIgnorada).filter(SugestaoIgnorada.usuario_id.in_(ids_antigos)).delete(synchronize_session=False)
        db.query(UsuarioApartamento).filter(UsuarioApartamento.usuario_id.in_(ids_antigos)).delete(
            synchronize_session=False)
        for usuario in antigos:
            db.delete(usuario)
    db.flush()
    for apto in apartamentos:
        db.refresh(apto)
        sincronizar_aluguel_atual(apto, hoje)
    db.commit()

    # Os PDFs só saem depois que o banco gravou (se algo falhar antes, nenhum PDF some)
    for nome in arquivos:
        (PASTA_CONTAS / nome).unlink(missing_ok=True)
    for nome in comprovantes:
        (PASTA_COMPROVANTES / nome).unlink(missing_ok=True)
    return resumo


ROTULOS = [
    ("contas", "contas (água, luz, aluguel, condomínio, IPTU, internet)"),
    ("cobrancas", "cobranças dos apartamentos"),
    ("pdfs", "PDFs de contas"),
    ("agua_aguardando", "contas de água aguardando aprovação"),
    ("acertos", "acertos de saída (os das pessoas mantidas ficam)"),
    ("avisos", "avisos"),
    ("alugueis_antigos", "valores antigos do histórico do aluguel"),
    ("moradores_antigos", "moradores antigos (já saíram)"),
]


def main() -> None:
    parser = argparse.ArgumentParser(description="Limpa a base, mantendo pessoas atuais e apartamentos.")
    parser.add_argument("--apagar", action="store_true", help="Apaga de verdade (pede para digitar APAGAR).")
    parser.add_argument("--manter", action="append", default=[], metavar="APTO:Nome",
                        help="Morador antigo que fica (pode repetir). Ex.: --manter \"201:Ana\"")
    args = parser.parse_args()
    manter = []
    for item in args.manter:
        if ":" not in item:
            sys.exit(f"Use --manter \"APTO:Nome\" (faltou o dois-pontos em \"{item}\").")
        apto, nome = item.split(":", 1)
        manter.append((apto.strip(), nome.strip()))

    db = SessionLocal()
    try:
        try:
            resumo = limpar(db, manter=manter)
        except ValueError as problema:
            sys.exit(str(problema))
        print("Vai sair da base:" if args.apagar else "Seria apagado (nada foi apagado ainda):")
        for chave, rotulo in ROTULOS:
            print(f"  {resumo[chave]:>5}  {rotulo}")
        print(f"  {resumo['acertos_mantidos']:>5}  acertos de saída que ficam")
        print("Moradores antigos que ficam: " + (", ".join(resumo["mantidos"]) or "nenhum"))
        print("Fica também: moradores atuais, administradores, apartamentos (com itens emprestados), "
              "Wi-Fi e dados do prédio.")
        if not args.apagar:
            print("\nPara apagar de verdade, rode de novo com --apagar.")
            return
        if input("\nIsso não tem volta sem o backup. Digite APAGAR para continuar: ").strip() != "APAGAR":
            sys.exit("Cancelado. Nada foi apagado.")
        limpar(db, apagar=True, manter=manter)
        print("\nPronto: base limpa.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
