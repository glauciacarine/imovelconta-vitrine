"""Cria um banco de DEMONSTRAÇÃO, só com dados inventados.

Prédio, pessoas, valores, números de instalação e PDFs são todos fictícios: servem
para mostrar o sistema sem expor ninguém. Os meses acompanham a data de hoje
(os três últimos meses e o atual), então a demonstração está sempre "em dia".

Uso, na pasta do projeto, com o ambiente ativado:

    python -m app.dados_demo            # cria o banco (recusa se ele já existir)
    python -m app.dados_demo --apagar   # apaga o banco e os PDFs e cria de novo

Logins (senha de todos: demo1234):
    admin  - Administrador(a)
    ana    - moradora do 101
    eduarda- moradora do 201
    fernanda - moradora do 202, de saída (tem acerto de saída)
"""

import os
import shutil
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from app import models  # noqa: F401 (registra as tabelas)
from app.config import DATABASE_URL, PASTA_COMPROVANTES, PASTA_CONTAS
from app.database import Base, SessionLocal, atualizar_banco, engine
from app.models import (
    AluguelHistorico,
    Apartamento,
    Aviso,
    ChavePix,
    Cobranca,
    Comodo,
    Conta,
    ItemEmprestado,
    MoradiaAnterior,
    PagamentoInformado,
    PedidoSenha,
    Predio,
    RedeWifi,
    Usuario,
    UsuarioApartamento,
)
from app.regras import dividir_conta_de_agua, mes_seguinte, sincronizar_aluguel_atual
from app.security import gerar_hash_senha

SENHA = "demo1234"


# ---------- datas relativas a hoje ----------

def _mes(ref: str, delta: int) -> str:
    ano, mes = map(int, ref.split("-"))
    total = ano * 12 + (mes - 1) + delta
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def _dia(ref: str, dia: int) -> date:
    ano, mes = map(int, ref.split("-"))
    return date(ano, mes, dia)


def _ultimo_dia(ref: str) -> date:
    return _dia(_mes(ref, 1), 1) - timedelta(days=1)


# ---------- PDF fictício ----------

def _pdf(titulo: str, linhas: list[str], pasta: Path | None = None) -> str:
    """Gera um PDF simples, marcado como EXEMPLO FICTÍCIO, e devolve o nome do arquivo."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    pasta = pasta or PASTA_CONTAS
    pasta.mkdir(parents=True, exist_ok=True)
    nome = f"demo-{titulo.lower().replace(' ', '-')}.pdf"
    c = canvas.Canvas(str(pasta / nome), pagesize=A4)
    largura, altura = A4
    c.setFont("Helvetica-Bold", 16)
    c.drawString(60, altura - 80, titulo)
    c.setFont("Helvetica", 11)
    y = altura - 115
    for linha in linhas:
        c.drawString(60, y, linha)
        y -= 18
    c.setFont("Helvetica-Bold", 28)
    c.setFillGray(0.8)
    c.drawCentredString(largura / 2, altura / 2, "EXEMPLO FICTÍCIO")
    c.save()
    return nome


def _reais(centavos: int) -> str:
    return f"R$ {centavos / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


# ---------- dados ----------

APARTAMENTOS = [
    # numero, moradores, aluguel, cond, iptu, internet, divide taxa da água
    ("101", 2, 120000, 15000, 6000, 8000, True),
    ("102", 1, 95000, 15000, 5000, 8000, True),
    ("103", 0, None, None, None, None, True),        # vazio: fora da soma
    ("104", 2, 130000, 15000, 6500, 8000, True),
    ("201", 1, 100000, 15000, 5500, 8000, True),
    ("202", 1, 98000, 15000, 5000, 8000, True),
    ("203", 2, None, None, None, None, True),        # uso próprio: sem aluguel e sem morador(a)
    ("204", 1.5, 105000, 15000, 5500, 8000, True),   # moradores fracionados (fins de semana)
    ("Cond", 0.5, None, None, None, None, False),    # área comum: não divide a taxa
]

PESSOAS = [
    # login, nome, apartamento, responsável
    ("ana", "Ana Souza", "101", True),
    ("joao", "João Souza", "101", False),
    ("bruno", "Bruno Lima", "102", True),
    ("carla", "Carla Mendes", "104", True),
    ("diego", "Diego Mendes", "104", False),
    ("eduarda", "Eduarda Rocha", "201", True),
    ("fernanda", "Fernanda Alves", "202", True),
    ("gustavo", "Gustavo Pereira", "204", True),
]

ITENS = [
    ("101", "Geladeira", "eletrodomestico", 1, "Frost free, 300 litros"),
    ("101", "Cadeiras estofadas", "movel", 4, "Assento redondo"),
    ("101", "Chave do apartamento", "chave", 2, None),
    ("101", "Controle do portão", "controle", 1, None),
    ("101", "Cortinas da sala", "cortina", 2, "Com trilho"),
    ("101", "Kit para banheiro", "banheiro", 1, "Lixeira, porta-papel e saboneteira"),
    ("201", "Modem Wi-Fi", "modem", 1, None),
    ("201", "Armário de cozinha", "movel", 1, "Três portas"),
    ("202", "Fogão", "eletrodomestico", 1, "Quatro bocas"),
    ("202", "Chave do apartamento", "chave", 2, None),
]


def criar(db) -> None:
    hoje = date.today()
    atual = hoje.strftime("%Y-%m")
    meses = [_mes(atual, -2), _mes(atual, -1), atual]  # cobranças
    db.add(Predio(nome="Residencial Exemplo", logradouro="Rua das Palmeiras", numero="250", bairro="Centro",
                  cidade="Cidade Exemplo", uf="SP", cep="01000000"))

    # Apartamentos, aluguel com histórico e medidas
    aptos: dict[str, Apartamento] = {}
    for i, (numero, pessoas, aluguel, cond, iptu, internet, divide) in enumerate(APARTAMENTOS):
        apto = Apartamento(
            numero=numero, qtd_moradores=pessoas, ativo=True, divide_taxa_agua=divide,
            instalacao_rge=f"9000000{i + 1:05d}" if numero != "Cond" else "900000000099",
            valor_condominio_centavos=cond, valor_iptu_centavos=iptu, valor_internet_centavos=internet,
        )
        if aluguel:
            apto.alugueis = [
                AluguelHistorico(valor_centavos=aluguel - 10000, desde=_dia(_mes(atual, -21), 1)),
                AluguelHistorico(valor_centavos=aluguel, desde=_dia(_mes(atual, -9), 1)),
            ]
        db.add(apto)
        aptos[numero] = apto
    db.flush()

    a101 = aptos["101"]
    a101.alugueis.insert(0, AluguelHistorico(valor_centavos=105000, desde=_dia(_mes(atual, -33), 1)))
    a101.alugueis.append(AluguelHistorico(valor_centavos=130000, desde=_dia(_mes(atual, 3), 1)))  # reajuste futuro
    aptos["104"].proximo_reajuste = _dia(_mes(atual, 1), 10)  # aviso nas Pendências
    a101.area_total_m2 = 46.985
    for pos, (nome, area) in enumerate([("Cozinha", 8.175), ("Sala", 17.375), ("Quarto 1", 11.72),
                                        ("Banheiro", 3.28), ("Área de Serviço", 3.27), ("Sacada", 3.165)]):
        a101.comodos.append(Comodo(nome=nome, area_m2=area, posicao=pos))
    # Medidas dos outros apartamentos com gente: aparecem como características no painel
    for numero, area, comodos in [
        ("102", 38.4, [("Quarto", 10.2), ("Banheiro", 3.1), ("Sala e cozinha", 19.6), ("Área de serviço", 2.9)]),
        ("104", 52.75, [("Quarto 1", 11.0), ("Quarto 2", 9.4), ("Banheiro", 3.4), ("Sala", 15.2), ("Cozinha", 8.6)]),
        ("201", 41.3, [("Quarto", 11.5), ("Banheiro", 3.2), ("Sala/cozinha", 21.1), ("Sacada", 3.0)]),
        ("202", 41.3, [("Quarto", 11.5), ("Banheiro", 3.2), ("Sala/cozinha", 21.1), ("Sacada", 3.0)]),
        ("204", 50.0, [("Quarto 1", 10.8), ("Quarto 2", 9.0), ("Banheiro", 3.3), ("Sala", 14.9), ("Cozinha", 8.2)]),
    ]:
        aptos[numero].area_total_m2 = area
        for pos, (nome, m2) in enumerate(comodos):
            aptos[numero].comodos.append(Comodo(nome=nome, area_m2=m2, posicao=pos))
    for apto in aptos.values():
        sincronizar_aluguel_atual(apto)

    # Pessoas
    hash_senha = gerar_hash_senha(SENHA)
    db.add(Usuario(nome="Administração Demo", login="admin", email="admin@exemplo.com", senha_hash=hash_senha,
                   ativo=True, administrador=True, principal=False, trocar_senha=False))
    # Usuário master da vitrine (só o dono do site): vem do ambiente do servidor, nunca do código.
    # É recriado a cada limpeza diária; o login "admin" da demonstração não vê nem mexe nele.
    login_master, senha_master = os.getenv("MASTER_LOGIN", "").strip().lower(), os.getenv("MASTER_SENHA", "")
    if login_master and len(senha_master) >= 8:
        db.add(Usuario(nome=os.getenv("MASTER_NOME", "Master"), login=login_master, email=None,
                       senha_hash=gerar_hash_senha(senha_master), ativo=True, administrador=True, master=True,
                       principal=False, trocar_senha=False))
    pessoas: dict[str, Usuario] = {}
    for login, nome, numero, principal in PESSOAS:
        u = Usuario(nome=nome, login=login, email=f"{login}@exemplo.com", senha_hash=hash_senha, ativo=True,
                    administrador=False, principal=principal, trocar_senha=False,
                    data_chegada=_dia(_mes(atual, -14), 1) if principal else None,
                    leitura_luz_chegada=10250.0 if principal else None)
        db.add(u)
        db.flush()
        db.add(UsuarioApartamento(usuario_id=u.id, apartamento_id=aptos[numero].id))
        pessoas[login] = u
    pessoas["bruno"].data_chegada = _dia(meses[0], 1)
    # Fernanda sai daqui a 10 dias: ainda entra e vê o acerto de saída
    pessoas["fernanda"].data_saida = hoje + timedelta(days=10)
    pessoas["fernanda"].leitura_luz_saida = 12480.0
    # Moradora antiga do 102 (acesso já encerrado)
    helena = Usuario(nome="Helena Castro", login="helena", email="helena@exemplo.com", senha_hash=hash_senha,
                     ativo=True, administrador=False, principal=True, trocar_senha=False,
                     data_chegada=_dia(_mes(atual, -20), 1), leitura_luz_chegada=8100.0,
                     data_saida=_ultimo_dia(_mes(atual, -3)), leitura_luz_saida=9890.0,
                     pessoas_no_apartamento=2, moradores_junto="Rui Castro")  # histórico da moradia
    db.add(helena)
    db.flush()
    db.add(UsuarioApartamento(usuario_id=helena.id, apartamento_id=aptos["102"].id))
    # Troca de apartamento: Carla morou no 103 antes de ir para o 104 (fica no histórico dela)
    carla = pessoas["carla"]
    db.add(MoradiaAnterior(usuario_id=carla.id, apartamento_id=aptos["103"].id, principal=True,
                           data_chegada=_dia(_mes(atual, -30), 1), data_saida=carla.data_chegada - timedelta(days=1),
                           leitura_luz_chegada=3100.0, leitura_luz_saida=4870.0, pessoas_no_apartamento=1))
    db.add(PedidoSenha(usuario_id=pessoas["gustavo"].id))
    db.flush()

    # Wi-Fi, avisos, itens
    andar1 = RedeWifi(nome="Palmeiras_1andar", senha="exemplo-1234")
    andar2 = RedeWifi(nome="Palmeiras_2andar", senha="exemplo-5678")
    andar1.apartamentos = [aptos[n] for n in ("101", "102", "103", "104")]
    andar2.apartamentos = [aptos[n] for n in ("201", "202", "203", "204")]
    db.add_all([andar1, andar2])
    db.add(Aviso(titulo="Limpeza da caixa d'água", visivel=True, criado_em=hoje, posicao=0,
                 texto="Na próxima segunda-feira, das 8h às 12h, a água será desligada para a limpeza da caixa."))
    db.add(Aviso(titulo="Coleta seletiva", visivel=True, criado_em=hoje, posicao=1,
                 texto="O lixo reciclável é recolhido às quintas-feiras. Deixe separado na lixeira azul."))
    # Chaves Pix (Cobranças → Pix): fictícias
    db.add(ChavePix(cobranca="mes", tipo="email", chave="aluguel@exemplo.com", nome="Residencial Exemplo"))
    db.add(ChavePix(cobranca="internet", tipo="aleatoria", chave="00000000-0000-4000-8000-000000000000",
                    nome="Residencial Exemplo"))
    for numero, nome, tipo, qtd, descricao in ITENS:
        db.add(ItemEmprestado(apartamento_id=aptos[numero].id, nome=nome, tipo=tipo, quantidade=qtd,
                              descricao=descricao, data_entrega=_dia(_mes(atual, -14), 2)))
    db.commit()

    # Cobranças do mês (aluguel, condomínio, IPTU e internet) pela mesma regra do sistema
    from app.api import esquemas
    from app.api.contas import gerar_cobrancas_do_mes

    for ref in meses:
        gerar_cobrancas_do_mes(esquemas.GerarMes(referencia=ref), db)

    # Água: a conta da Corsan do mês M entra na cobrança de M+1
    totais = {meses[0]: (142037, 38000), meses[1]: (151290, 38000), meses[2]: (138811, 38000)}
    for ref, (total, taxa) in totais.items():
        consumo = _mes(ref, -1)
        arquivo = _pdf(f"Agua {consumo}", [
            "Companhia de água (fictícia)", f"Mês de consumo: {consumo}", f"Total: {_reais(total)}",
            f"Serviço básico: {_reais(taxa)}",
        ])
        divisao, _ = dividir_conta_de_agua(total, taxa, db.query(Apartamento).all())
        conta = Conta(tipo="agua", referencia=ref, vencimento=_dia(ref, 10), valor_total_centavos=total,
                      taxa_servico_centavos=taxa, arquivo=arquivo, nome_original=f"Agua - {consumo}.pdf",
                      situacao="paga", situacao_paga_em=_dia(ref, 8),
                      situacao_conferida_em=datetime.now())
        from app.api.contas import nome_dos_moradores

        for apto, parte_taxa, parte_consumo in divisao:
            conta.cobrancas.append(Cobranca(
                apartamento_id=apto.id, valor_centavos=parte_taxa + parte_consumo, taxa_centavos=parte_taxa,
                qtd_moradores=apto.qtd_moradores, morador_nome=nome_dos_moradores(db, apto.id, ref)))
        db.add(conta)
    db.commit()

    # Pagamentos: os dois meses anteriores pagos (menos o 204 no mês passado); no mês atual, 101 e 104
    for cobranca in db.query(Cobranca).join(Conta).all():
        ref, numero = cobranca.conta.referencia, cobranca.apartamento.numero
        pago = ref == meses[0] or (ref == meses[1] and numero != "204") or (ref == meses[2] and numero in ("101", "102", "104", "201"))
        if pago:
            cobranca.paga = True
            cobranca.paga_em = _dia(ref, 5)
    db.commit()

    # Contas de luz (PDF por apartamento, mês de consumo) com a situação na concessionária
    for ref in (_mes(atual, -2), _mes(atual, -1)):
        for numero in aptos:
            apto = aptos[numero]
            valor = 4500 + int(apto.qtd_moradores * 4200) + (sum(map(ord, numero)) * 731) % 1500
            arquivo = _pdf(f"Luz {numero} {ref}", [
                "Distribuidora de energia (fictícia)", f"Instalação: {apto.instalacao_rge}",
                f"Mês de consumo: {ref}", f"Valor: {_reais(valor)}", "Consumo: 150 kWh",
            ])
            ultimo = ref == _mes(atual, -1)
            situacao = "paga"
            if ultimo:
                situacao = "atraso" if numero == "204" else ("aberto" if numero in ("102", "201") else "paga")
            vencimento = _dia(_mes(ref, 1), 4)
            if ultimo and situacao == "aberto":
                vencimento = hoje + timedelta(days=6)  # ainda no prazo
            db.add(Conta(tipo="energia", referencia=ref, vencimento=vencimento, valor_total_centavos=valor,
                         taxa_servico_centavos=0, arquivo=arquivo, nome_original=f"Luz {numero} - {ref}.pdf",
                         apartamento_id=apto.id, situacao=situacao, situacao_vencimento=vencimento,
                         situacao_paga_em=vencimento - timedelta(days=2) if situacao == "paga" else None,
                         situacao_conferida_em=datetime.now()))
    db.commit()

    # Pagamentos informados pelos(as) moradores(as), aguardando a confirmação (Pendências)
    comprovante = _pdf("Comprovante Pix 204", [
        "Banco fictício", "Pix para: Residencial Exemplo", f"Referência: {meses[2]}", "Valor: conforme a cobrança",
    ], pasta=PASTA_COMPROVANTES)
    db.add(PagamentoInformado(usuario_id=pessoas["gustavo"].id, apartamento_id=aptos["204"].id, referencia=meses[2],
                              tipo="internet", arquivo=comprovante, nome_original="comprovante.pdf"))
    db.add(PagamentoInformado(usuario_id=pessoas["fernanda"].id, apartamento_id=aptos["202"].id,
                              referencia=meses[2], tipo="mes"))
    db.commit()

    # Acerto de saída: Fernanda (de saída, ainda vê) e Helena (antiga, acesso encerrado)
    from app.api.acerto import salvar_acerto

    for pessoa, leitura in ((pessoas["fernanda"], "12.390"), (helena, "9.800")):
        salvar_acerto(pessoa.id, esquemas.AcertoEntrada(
            leitura_ultima_conta=leitura, kwh_ultima_conta="150", valor_ultima_conta="120,00",
            aluguel=f"{(aptos['202'] if pessoa is not helena else aptos['102']).valor_aluguel:.2f}".replace(".", ","),
            iptu="50,00", condominio="150,00", agua="95,40",
            observacao="Valores combinados na vistoria de saída.",
            visivel_morador=True,  # marcado "mostrar para o(a) morador(a)"
            itens=[{"descricao": "Material de pintura", "valor": "250,00"},
                   {"descricao": "Mão de obra", "valor": "300,00"},
                   {"descricao": "Taxa de limpeza", "valor": "150,00"}],
        ), db)


def main() -> None:
    if not DATABASE_URL.startswith("sqlite:///"):
        sys.exit("A demonstração usa SQLite (DATABASE_URL=sqlite:///...).")
    banco = Path(DATABASE_URL.removeprefix("sqlite:///"))
    if banco.exists():
        if "--apagar" not in sys.argv:
            sys.exit(f"O banco {banco} já existe. Use --apagar para recriar (os dados dele serão perdidos).")
        banco.unlink()
        shutil.rmtree(PASTA_CONTAS, ignore_errors=True)
        shutil.rmtree(PASTA_COMPROVANTES, ignore_errors=True)

    Base.metadata.create_all(bind=engine)
    atualizar_banco()
    with SessionLocal() as db:
        criar(db)
    print(f"Banco de demonstração criado em {banco}. Logins: admin, ana, eduarda, fernanda (senha {SENHA}).")


if __name__ == "__main__":
    main()
