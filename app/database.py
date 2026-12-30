from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker, DeclarativeBase

from app.config import DATABASE_URL

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def atualizar_banco():
    """Acrescenta colunas novas em bancos criados antes delas existirem."""
    # Água aguardando aprovação: a situação na CORSAN fica guardada até a conta ser aprovada
    if "agua_pendente" in inspect(engine).get_table_names():
        colunas = {c["name"] for c in inspect(engine).get_columns("agua_pendente")}
        for coluna, tipo in (("situacao", "VARCHAR(10)"), ("situacao_vencimento", "DATE"),
                             ("situacao_paga_em", "DATE"), ("situacao_conferida_em", "DATETIME")):
            if coluna not in colunas:
                with engine.begin() as conexao:
                    conexao.execute(text(f"ALTER TABLE agua_pendente ADD COLUMN {coluna} {tipo}"))
    # Aviso para vários apartamentos: os que eram de um só passam para a lista nova
    if {"avisos", "avisos_apartamentos"} <= set(inspect(engine).get_table_names()):
        with engine.begin() as conexao:
            conexao.execute(text(
                "INSERT INTO avisos_apartamentos (aviso_id, apartamento_id) "
                "SELECT id, apartamento_id FROM avisos WHERE apartamento_id IS NOT NULL "
                "AND id NOT IN (SELECT aviso_id FROM avisos_apartamentos)"
            ))
    if "master" not in {c["name"] for c in inspect(engine).get_columns("usuarios")}:
        with engine.begin() as conexao:
            conexao.execute(text("ALTER TABLE usuarios ADD COLUMN master BOOLEAN NOT NULL DEFAULT 0"))
    # Moradia guardada na pessoa: nº de pessoas e quem morava junto (o apartamento muda de gente;
    # o histórico de quem saiu, não). Na primeira vez, quem mora hoje recebe o número do apartamento
    # e os nomes do antigo campo "Outros moradores" do apartamento.
    if "pessoas_no_apartamento" not in {c["name"] for c in inspect(engine).get_columns("usuarios")}:
        colunas_apto = {c["name"] for c in inspect(engine).get_columns("apartamentos")}
        with engine.begin() as conexao:
            conexao.execute(text("ALTER TABLE usuarios ADD COLUMN pessoas_no_apartamento FLOAT"))
            conexao.execute(text("ALTER TABLE usuarios ADD COLUMN moradores_junto VARCHAR(300)"))
            atual = ("administrador = 0 AND (data_saida IS NULL OR data_saida > date('now', 'localtime'))")
            conexao.execute(text(
                "UPDATE usuarios SET pessoas_no_apartamento = (SELECT a.qtd_moradores FROM apartamentos a "
                "JOIN usuarios_apartamentos ua ON ua.apartamento_id = a.id WHERE ua.usuario_id = usuarios.id) "
                f"WHERE {atual}"
            ))
            if "outros_moradores" in colunas_apto:
                conexao.execute(text(
                    "UPDATE usuarios SET moradores_junto = (SELECT a.outros_moradores FROM apartamentos a "
                    "JOIN usuarios_apartamentos ua ON ua.apartamento_id = a.id WHERE ua.usuario_id = usuarios.id) "
                    f"WHERE principal = 1 AND {atual}"
                ))
    # Chaves Pix que chegaram a ser cadastradas no Prédio passam para a lista de chaves
    # (sem tipo e sem nome: a administração completa em Cobranças → Pix)
    colunas = {coluna["name"] for coluna in inspect(engine).get_columns("predio")}
    if "pix_mes" in colunas:
        with engine.begin() as conexao:
            if not conexao.execute(text("SELECT COUNT(*) FROM chaves_pix")).scalar():
                linha = conexao.execute(text("SELECT pix_mes, pix_internet FROM predio WHERE id = 1")).first()
                for cobranca, chave in zip(("mes", "internet"), linha or ()):
                    if chave:
                        conexao.execute(text(
                            "INSERT INTO chaves_pix (cobranca, tipo, chave, nome) VALUES (:c, '', :k, '')"
                        ), {"c": cobranca, "k": chave})

    colunas = {coluna["name"] for coluna in inspect(engine).get_columns("usuarios")}

    if "login" not in colunas:
        with engine.begin() as conexao:
            conexao.execute(text("ALTER TABLE usuarios ADD COLUMN login VARCHAR(30)"))
            conexao.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_usuarios_login ON usuarios (login)"
            ))

    # O SQLite não deixa tirar o "obrigatório" de uma coluna direto.
    # Por isso a tabela de usuários é recriada, copiando todos os dados.
    email = next(c for c in inspect(engine).get_columns("usuarios") if c["name"] == "email")
    if not email["nullable"]:
        with engine.begin() as conexao:
            conexao.execute(text("""
                CREATE TABLE usuarios_novo (
                    id INTEGER NOT NULL PRIMARY KEY,
                    nome VARCHAR(100) NOT NULL,
                    email VARCHAR(150) UNIQUE,
                    senha_hash VARCHAR(255) NOT NULL,
                    ativo BOOLEAN,
                    administrador BOOLEAN,
                    login VARCHAR(30) UNIQUE
                )
            """))
            conexao.execute(text("""
                INSERT INTO usuarios_novo (id, nome, email, senha_hash, ativo, administrador, login)
                SELECT id, nome, email, senha_hash, ativo, administrador, login FROM usuarios
            """))
            conexao.execute(text("DROP TABLE usuarios"))
            conexao.execute(text("ALTER TABLE usuarios_novo RENAME TO usuarios"))
            
    colunas = {coluna["name"] for coluna in inspect(engine).get_columns("apartamentos")}

    if "instalacao_rge" not in colunas:
        with engine.begin() as conexao:
            conexao.execute(text("ALTER TABLE apartamentos ADD COLUMN instalacao_rge VARCHAR(30)"))
            conexao.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_apartamentos_instalacao_rge "
                "ON apartamentos (instalacao_rge)"
            ))

    colunas = {coluna["name"] for coluna in inspect(engine).get_columns("apartamentos")}
    if "instalacao_rge_anterior" not in colunas:
        with engine.begin() as conexao:
            conexao.execute(text("ALTER TABLE apartamentos ADD COLUMN instalacao_rge_anterior VARCHAR(30)"))

    # Quantidade de moradores no apartamento
    colunas = {coluna["name"] for coluna in inspect(engine).get_columns("apartamentos")}
    if "qtd_moradores" not in colunas:
        with engine.begin() as conexao:
            conexao.execute(text("ALTER TABLE apartamentos ADD COLUMN qtd_moradores INTEGER"))

    # Morador(a) responsável pelo apartamento
    colunas = {coluna["name"] for coluna in inspect(engine).get_columns("usuarios")}
    if "principal" not in colunas:
        with engine.begin() as conexao:
            conexao.execute(text("ALTER TABLE usuarios ADD COLUMN principal BOOLEAN DEFAULT 0"))

    # Senha provisória: obriga a pessoa a trocar a senha no próximo login
    colunas = {coluna["name"] for coluna in inspect(engine).get_columns("usuarios")}
    if "trocar_senha" not in colunas:
        with engine.begin() as conexao:
            conexao.execute(text("ALTER TABLE usuarios ADD COLUMN trocar_senha BOOLEAN NOT NULL DEFAULT 0"))

    # Quantidade nos itens emprestados (ex.: 2 cópias de chave)
    if "itens_emprestados" in inspect(engine).get_table_names():
        colunas = {coluna["name"] for coluna in inspect(engine).get_columns("itens_emprestados")}
        if "quantidade" not in colunas:
            with engine.begin() as conexao:
                conexao.execute(text("ALTER TABLE itens_emprestados ADD COLUMN quantidade INTEGER NOT NULL DEFAULT 1"))

    # Ordem dos avisos (para poder arrastar). Na primeira vez, mantém a ordem
    # que já existia: mais recentes primeiro.
    if "avisos" in inspect(engine).get_table_names():
        colunas = {coluna["name"] for coluna in inspect(engine).get_columns("avisos")}
        if "posicao" not in colunas:
            with engine.begin() as conexao:
                conexao.execute(text("ALTER TABLE avisos ADD COLUMN posicao INTEGER NOT NULL DEFAULT 0"))
                ids = [linha[0] for linha in conexao.execute(
                    text("SELECT id FROM avisos ORDER BY criado_em DESC, id DESC")
                )]
                for posicao, aviso_id in enumerate(ids):
                    conexao.execute(
                        text("UPDATE avisos SET posicao = :p WHERE id = :i"),
                        {"p": posicao, "i": aviso_id},
                    )

    # Taxa de serviço da água (na conta e na parte de cada apartamento)
    tabelas = inspect(engine).get_table_names()
    if "contas" in tabelas:
        colunas = {coluna["name"] for coluna in inspect(engine).get_columns("contas")}
        if "taxa_servico_centavos" not in colunas:
            with engine.begin() as conexao:
                conexao.execute(text(
                    "ALTER TABLE contas ADD COLUMN taxa_servico_centavos INTEGER NOT NULL DEFAULT 0"
                ))
    if "cobrancas" in tabelas:
        colunas = {coluna["name"] for coluna in inspect(engine).get_columns("cobrancas")}
        if "taxa_centavos" not in colunas:
            with engine.begin() as conexao:
                conexao.execute(text(
                    "ALTER TABLE cobrancas ADD COLUMN taxa_centavos INTEGER NOT NULL DEFAULT 0"
                ))

    # Mudança do(a) Morador(a): datas e leituras do relógio de luz
    if "usuarios" in tabelas:
        colunas = {coluna["name"] for coluna in inspect(engine).get_columns("usuarios")}
        for coluna, tipo in (
            ("data_chegada", "DATE"),
            ("leitura_luz_chegada", "FLOAT"),
            ("data_saida", "DATE"),
            ("leitura_luz_saida", "FLOAT"),
        ):
            if coluna not in colunas:
                with engine.begin() as conexao:
                    conexao.execute(text(f"ALTER TABLE usuarios ADD COLUMN {coluna} {tipo}"))

    # Área total do apartamento (os cômodos ficam numa tabela nova, criada sozinha)
    if "apartamentos" in tabelas:
        colunas = {coluna["name"] for coluna in inspect(engine).get_columns("apartamentos")}
        if "area_total_m2" not in colunas:
            with engine.begin() as conexao:
                conexao.execute(text("ALTER TABLE apartamentos ADD COLUMN area_total_m2 FLOAT"))

    # Nome de quem morava no apartamento em cada cobrança
    if "cobrancas" in tabelas:
        colunas = {coluna["name"] for coluna in inspect(engine).get_columns("cobrancas")}
        if "morador_nome" not in colunas:
            with engine.begin() as conexao:
                conexao.execute(text("ALTER TABLE cobrancas ADD COLUMN morador_nome VARCHAR(200)"))

    # Situação das contas de luz e água na concessionária (scripts de automação)
    if "contas" in tabelas:
        colunas = {coluna["name"] for coluna in inspect(engine).get_columns("contas")}
        for coluna, tipo in (
            ("situacao", "VARCHAR(10)"),
            ("situacao_vencimento", "DATE"),
            ("situacao_paga_em", "DATE"),
            ("situacao_conferida_em", "DATETIME"),
        ):
            if coluna not in colunas:
                with engine.begin() as conexao:
                    conexao.execute(text(f"ALTER TABLE contas ADD COLUMN {coluna} {tipo}"))

    # Valores mensais de cada apartamento (aluguel, condomínio, IPTU, internet)
    colunas = {coluna["name"] for coluna in inspect(engine).get_columns("apartamentos")}
    for coluna in ("valor_aluguel_centavos", "valor_condominio_centavos", "valor_iptu_centavos", "valor_internet_centavos"):
        if coluna not in colunas:
            with engine.begin() as conexao:
                conexao.execute(text(f"ALTER TABLE apartamentos ADD COLUMN {coluna} INTEGER"))

    # Se o apartamento divide a taxa de serviço da água (todos dividiam antes desta coluna)
    colunas = {coluna["name"] for coluna in inspect(engine).get_columns("apartamentos")}
    if "divide_taxa_agua" not in colunas:
        with engine.begin() as conexao:
            conexao.execute(text("ALTER TABLE apartamentos ADD COLUMN divide_taxa_agua BOOLEAN NOT NULL DEFAULT 1"))

    # Desde quando o aluguel está com o valor atual
    colunas = {coluna["name"] for coluna in inspect(engine).get_columns("apartamentos")}
    if "aluguel_desde" not in colunas:
        with engine.begin() as conexao:
            conexao.execute(text("ALTER TABLE apartamentos ADD COLUMN aluguel_desde DATE"))

    # Acerto de saída: "mostrar para o(a) morador(a)". Os acertos que já existiam continuam
    # visíveis, como eram antes desta opção
    if inspect(engine).has_table("acertos_saida"):
        colunas = {coluna["name"] for coluna in inspect(engine).get_columns("acertos_saida")}
        if "visivel_morador" not in colunas:
            with engine.begin() as conexao:
                conexao.execute(text("ALTER TABLE acertos_saida ADD COLUMN visivel_morador BOOLEAN NOT NULL DEFAULT 0"))
                conexao.execute(text("UPDATE acertos_saida SET visivel_morador = 1"))

    # Reajuste do aluguel (data informada pela administração)
    colunas = {coluna["name"] for coluna in inspect(engine).get_columns("apartamentos")}
    if "proximo_reajuste" not in colunas:
        with engine.begin() as conexao:
            conexao.execute(text("ALTER TABLE apartamentos ADD COLUMN proximo_reajuste DATE"))
    if "reajuste_resolvido" not in colunas:
        with engine.begin() as conexao:
            conexao.execute(text("ALTER TABLE apartamentos ADD COLUMN reajuste_resolvido BOOLEAN NOT NULL DEFAULT 0"))

    # Histórico do aluguel: o valor que já estava no apartamento vira a primeira linha
    # (só para apartamentos que ainda não têm nenhuma linha no histórico).
    if "alugueis_historico" in inspect(engine).get_table_names():
        with engine.begin() as conexao:
            conexao.execute(text(
                "INSERT INTO alugueis_historico (apartamento_id, valor_centavos, desde, criado_em) "
                "SELECT id, valor_aluguel_centavos, aluguel_desde, CURRENT_TIMESTAMP FROM apartamentos "
                "WHERE valor_aluguel_centavos IS NOT NULL AND valor_aluguel_centavos > 0 "
                "AND id NOT IN (SELECT apartamento_id FROM alugueis_historico)"
            ))

    # Wi-Fi antigo (nome e senha no próprio apartamento) vira rede na aba Wi-Fi.
    # Só roda enquanto não existe nenhuma rede cadastrada e enquanto as colunas antigas
    # existem (python -m app.limpar_antigos apaga essas colunas).
    colunas = {coluna["name"] for coluna in inspect(engine).get_columns("apartamentos")}
    if "wifi_rede" not in colunas:
        return
    with engine.begin() as conexao:
        ja_tem_rede = conexao.execute(text("SELECT COUNT(*) FROM redes_wifi")).scalar()
        if not ja_tem_rede:
            antigos = conexao.execute(text(
                "SELECT id, wifi_rede, wifi_senha FROM apartamentos "
                "WHERE wifi_rede IS NOT NULL AND wifi_rede != ''"
            )).all()
            redes = {}
            for apartamento_id, nome, senha in antigos:
                chave = (nome, senha)
                if chave not in redes:
                    redes[chave] = conexao.execute(
                        text("INSERT INTO redes_wifi (nome, senha) VALUES (:nome, :senha)"),
                        {"nome": nome, "senha": senha},
                    ).lastrowid
                conexao.execute(
                    text("INSERT INTO apartamentos_redes_wifi (apartamento_id, rede_id) VALUES (:a, :r)"),
                    {"a": apartamento_id, "r": redes[chave]},
                )
