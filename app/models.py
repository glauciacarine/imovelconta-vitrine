from datetime import date, datetime

from sqlalchemy import Column, String, Boolean, ForeignKey, Date, DateTime, Float, Integer, Table
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

class Apartamento(Base):
    __tablename__ = "apartamentos"

    id: Mapped[int] = mapped_column(
        primary_key=True,
        autoincrement=True
    )

    numero: Mapped[str] = mapped_column(
        String(20),
        nullable=False
    )

    descricao: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True
    )

    # Quantas pessoas moram no apartamento (usado na divisão da água).
    # Aceita frações: quem fica metade do mês conta como 0,5.
    qtd_moradores: Mapped[float | None] = mapped_column(
        Float,
        nullable=True
    )

    # Número da instalação na RGE (identifica o relógio de luz)
    instalacao_rge: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
        unique=True
    )

    # UC antiga da RGE, de antes da troca: as contas antigas vêm com esse número
    instalacao_rge_anterior: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True
    )

    ativo: Mapped[bool] = mapped_column(
        Boolean,
        default=True
    )

    # Entra na divisão da taxa de serviço da água (o consumo é sempre pelos moradores).
    # Ex.: o condomínio paga parte do consumo, mas não divide a taxa.
    divide_taxa_agua: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Colunas antigas do Wi-Fi (antes da aba Wi-Fi). Não são mais usadas:
    # na primeira vez que a API liga, os dados delas viram redes na aba Wi-Fi.

    redes_wifi: Mapped[list["RedeWifi"]] = relationship(
        secondary="apartamentos_redes_wifi",
        back_populates="apartamentos",
    )

    # Valores cobrados todo mês, em centavos (vazio = não cobra).
    # O IPTU é a parcela mensal.
    valor_aluguel_centavos: Mapped[int | None] = mapped_column(Integer, nullable=True)
    aluguel_desde: Mapped[date | None] = mapped_column(Date, nullable=True)  # desde quando vale este valor
    valor_condominio_centavos: Mapped[int | None] = mapped_column(Integer, nullable=True)
    valor_iptu_centavos: Mapped[int | None] = mapped_column(Integer, nullable=True)
    valor_internet_centavos: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # valor_aluguel_centavos e aluguel_desde guardam o aluguel que vale HOJE (cópia do
    # histórico, atualizada por regras.sincronizar_aluguel_atual). O histórico é a fonte.

    # Reajuste do aluguel: data informada pela administração. O aviso aparece nas
    # Pendências a partir do mês anterior, até registrar o novo valor ou clicar "Já resolvi".
    proximo_reajuste: Mapped[date | None] = mapped_column(Date, nullable=True)
    reajuste_resolvido: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    alugueis: Mapped[list["AluguelHistorico"]] = relationship(
        back_populates="apartamento", cascade="all, delete-orphan"
    )

    @property
    def valor_aluguel(self) -> float | None:
        return None if self.valor_aluguel_centavos is None else self.valor_aluguel_centavos / 100

    @property
    def valor_condominio(self) -> float | None:
        return None if self.valor_condominio_centavos is None else self.valor_condominio_centavos / 100

    @property
    def valor_iptu(self) -> float | None:
        return None if self.valor_iptu_centavos is None else self.valor_iptu_centavos / 100

    @property
    def valor_internet(self) -> float | None:
        return None if self.valor_internet_centavos is None else self.valor_internet_centavos / 100

    itens: Mapped[list["ItemEmprestado"]] = relationship(
        back_populates="apartamento",
        order_by="ItemEmprestado.nome",
    )

    # Medidas, em metros quadrados: a área total e a de cada cômodo
    area_total_m2: Mapped[float | None] = mapped_column(Float, nullable=True)
    comodos: Mapped[list["Comodo"]] = relationship(
        back_populates="apartamento",
        order_by="Comodo.posicao",
        cascade="all, delete-orphan",
    )

class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(
        primary_key=True,
        autoincrement=True
    )

    nome: Mapped[str] = mapped_column(
        String(100),
        nullable=False
    )

    email: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
        unique=True
    )

    # Nome de usuário opcional, para entrar sem digitar o e-mail
    login: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
        unique=True
    )

    senha_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    ativo: Mapped[bool] = mapped_column(
        Boolean,
        default=True
    )

    administrador: Mapped[bool] = mapped_column(
        Boolean,
        default=False
    )

    # Morador(a) responsável pelo apartamento (um por apartamento)
    # Usuário master (só por comando no servidor: python -m app.tornar_master): vê Acessos e visitas
    master: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Moradia, guardada na própria pessoa: não muda quando o apartamento muda de gente
    pessoas_no_apartamento: Mapped[float | None] = mapped_column(Float, nullable=True)
    moradores_junto: Mapped[str | None] = mapped_column(String(500), nullable=True)  # nomes, um por linha

    principal: Mapped[bool] = mapped_column(
        Boolean,
        default=False
    )

    # A senha foi definida pela administração (provisória):
    # no próximo login, a pessoa é obrigada a criar uma senha própria
    trocar_senha: Mapped[bool] = mapped_column(
        Boolean,
        default=False
    )

    # Mudança (só a administração vê): datas e leituras do relógio de luz (kWh),
    # para o acerto na saída
    data_chegada: Mapped[date | None] = mapped_column(Date, nullable=True)
    leitura_luz_chegada: Mapped[float | None] = mapped_column(Float, nullable=True)
    data_saida: Mapped[date | None] = mapped_column(Date, nullable=True)
    leitura_luz_saida: Mapped[float | None] = mapped_column(Float, nullable=True)


class UsuarioApartamento(Base):
    __tablename__ = "usuarios_apartamentos"

    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id"),
        primary_key=True
        )

    apartamento_id: Mapped[int] = mapped_column(
        ForeignKey("apartamentos.id"),
        primary_key=True
        )


class Predio(Base):
    """Dados do prédio (uma linha só). O endereço é o mesmo para todos os apartamentos."""
    __tablename__ = "predio"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str | None] = mapped_column(String(100), nullable=True)
    logradouro: Mapped[str | None] = mapped_column(String(150), nullable=True)
    numero: Mapped[str | None] = mapped_column(String(20), nullable=True)
    bairro: Mapped[str | None] = mapped_column(String(100), nullable=True)
    cidade: Mapped[str | None] = mapped_column(String(100), nullable=True)
    uf: Mapped[str | None] = mapped_column(String(2), nullable=True)
    cep: Mapped[str | None] = mapped_column(String(8), nullable=True)

    @property
    def cep_formatado(self) -> str:
        if self.cep and len(self.cep) == 8:
            return f"{self.cep[:5]}-{self.cep[5:]}"
        return self.cep or ""

    @property
    def preenchido(self) -> bool:
        return bool(self.logradouro and self.cidade)


# Tipos de item emprestado: código guardado no banco -> nome mostrado na tela
TIPOS_ITEM = {
    "movel": "Móvel",
    "eletrodomestico": "Eletrodoméstico",
    "modem": "Modem / internet",
    "chave": "Cópia de chave",
    "controle": "Controle de portão",
    "lampada": "Lâmpada",
    "cortina": "Cortinas e trilho de cortina",
    "banheiro": "Kit para banheiro",
    "outro": "Outro",
}


class ItemEmprestado(Base):
    """Móvel, eletrodoméstico, modem etc. emprestado para um apartamento."""
    __tablename__ = "itens_emprestados"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    apartamento_id: Mapped[int] = mapped_column(ForeignKey("apartamentos.id"), nullable=False)
    nome: Mapped[str] = mapped_column(String(100), nullable=False)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False, default="outro")
    descricao: Mapped[str | None] = mapped_column(String(200), nullable=True)
    numero_serie: Mapped[str | None] = mapped_column(String(60), nullable=True)
    data_entrega: Mapped[date | None] = mapped_column(Date, nullable=True)
    quantidade: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    apartamento: Mapped["Apartamento"] = relationship(back_populates="itens")

    @property
    def tipo_nome(self) -> str:
        return TIPOS_ITEM.get(self.tipo, "Outro")


# Para quais apartamentos vai cada aviso (sem nenhuma linha = para todos)
avisos_apartamentos = Table(
    "avisos_apartamentos",
    Base.metadata,
    Column("aviso_id", ForeignKey("avisos.id"), primary_key=True),
    Column("apartamento_id", ForeignKey("apartamentos.id"), primary_key=True),
)


class Aviso(Base):
    """Aviso mostrado no topo do painel dos moradores(as)."""
    __tablename__ = "avisos"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    titulo: Mapped[str] = mapped_column(String(150), nullable=False)
    texto: Mapped[str] = mapped_column(String(5000), nullable=False)

    # Vazio = aviso para todos os apartamentos. Preenchido = só para os apartamentos da
    # lista abaixo (aqui fica o primeiro deles; quem vale é a lista).
    apartamento_id: Mapped[int | None] = mapped_column(ForeignKey("apartamentos.id"), nullable=True)

    visivel: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)

    # Ordem de exibição (menor = mais acima). A administradora muda arrastando.
    posicao: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    apartamentos: Mapped[list["Apartamento"]] = relationship(secondary=avisos_apartamentos)


class PedidoSenha(Base):
    """Pedido de nova senha feito pela tela de login ("Esqueci minha senha")."""
    __tablename__ = "pedidos_senha"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)

    criado_em: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    # Fica True quando a administração gera a senha provisória ou descarta o pedido
    atendido: Mapped[bool] = mapped_column(Boolean, default=False)

    usuario: Mapped["Usuario"] = relationship()


# Tipos de conta: código guardado no banco -> nome mostrado na tela
TIPOS_CONTA = {
    "energia": "Energia",
    "agua": "Água",
    "aluguel": "Aluguel",
    "condominio": "Condomínio",
    "iptu": "IPTU",
    "internet": "Internet",
}

# Itens que formam a cobrança única do mês (pagos juntos, de uma vez).
# A internet é cobrada separada; a luz é paga direto à RGE.
TIPOS_COBRANCA_DO_MES = ("aluguel", "agua", "condominio", "iptu")

# Contas de consumo: lançadas com o PDF da empresa
TIPOS_CONSUMO = ("energia", "agua")

# Cobranças mensais fixas: tipo -> coluna do apartamento com o valor
TIPOS_FIXOS = {
    "aluguel": "valor_aluguel_centavos",
    "condominio": "valor_condominio_centavos",
    "iptu": "valor_iptu_centavos",
    "internet": "valor_internet_centavos",
}


class AguaPendente(Base):
    """Conta de água que a automação baixou e leu, esperando a aprovação da administração.

    Ainda não é uma conta: não aparece nas cobranças nem para os moradores. Ao aprovar,
    vira uma Conta de água (com a divisão entre os apartamentos) e esta linha é apagada;
    ao descartar, a linha e o PDF são apagados. Uma por mês de cobrança.
    """
    __tablename__ = "agua_pendente"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    referencia: Mapped[str] = mapped_column(String(7), nullable=False, unique=True)  # mês da cobrança
    referencia_fatura: Mapped[str | None] = mapped_column(String(7), nullable=True)  # mês impresso na fatura
    valor_total_centavos: Mapped[int] = mapped_column(Integer, nullable=False)
    taxa_servico_centavos: Mapped[int] = mapped_column(Integer, nullable=False)
    vencimento: Mapped[date | None] = mapped_column(Date, nullable=True)
    arquivo: Mapped[str] = mapped_column(String(64), nullable=False)
    nome_original: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # Situação na CORSAN, se a automação conferiu antes da aprovação (passa para a conta ao aprovar)
    situacao: Mapped[str | None] = mapped_column(String(10), nullable=True)
    situacao_vencimento: Mapped[date | None] = mapped_column(Date, nullable=True)
    situacao_paga_em: Mapped[date | None] = mapped_column(Date, nullable=True)
    situacao_conferida_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Conta(Base):
    """Uma conta ou cobrança do mês.

    Energia: é de um apartamento só (apartamento_id preenchido), com o PDF.
    Água: é do prédio todo (apartamento_id vazio), com o PDF, e é dividida entre os apartamentos.
    Aluguel, condomínio, IPTU e internet: uma por tipo e por mês (apartamento_id vazio),
    sem PDF, com uma cobrança para cada apartamento no valor cadastrado nele.
    """
    __tablename__ = "contas"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tipo: Mapped[str] = mapped_column(String(10), nullable=False)
    referencia: Mapped[str] = mapped_column(String(7), nullable=False)  # mês da conta, "AAAA-MM"
    vencimento: Mapped[date | None] = mapped_column(Date, nullable=True)

    # Valores em centavos (8740 = R$ 87,40), sem erro de conta do computador. Na água, cada
    # parte é arredondada para o centavo: a soma pode diferir do total em poucos centavos.
    valor_total_centavos: Mapped[int] = mapped_column(Integer, nullable=False)

    # Água: parte do total que é taxa de serviço (dividida igualmente entre os apartamentos)
    taxa_servico_centavos: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Nome do PDF guardado no servidor (aleatório) e o nome original do arquivo.
    # Vazio ("") nas cobranças sem PDF (aluguel, condomínio, IPTU, internet).
    arquivo: Mapped[str] = mapped_column(String(64), nullable=False)
    nome_original: Mapped[str | None] = mapped_column(String(200), nullable=True)

    apartamento_id: Mapped[int | None] = mapped_column(ForeignKey("apartamentos.id"), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    # Luz e água: a situação da conta na concessionária (CPFL/RGE ou CORSAN), como os
    # scripts de automação encontraram no site: "paga", "aberto", "atraso" ou "minima"
    # ("Conta Mínima" no site da RGE/CPFL: não aparece como pendência).
    # Vazio enquanto ninguém conferiu.
    situacao: Mapped[str | None] = mapped_column(String(10), nullable=True)
    situacao_vencimento: Mapped[date | None] = mapped_column(Date, nullable=True)
    situacao_paga_em: Mapped[date | None] = mapped_column(Date, nullable=True)
    situacao_conferida_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    apartamento: Mapped["Apartamento"] = relationship()
    cobrancas: Mapped[list["Cobranca"]] = relationship(
        back_populates="conta",
        cascade="all, delete-orphan",
    )

    @property
    def tipo_nome(self) -> str:
        return TIPOS_CONTA.get(self.tipo, self.tipo)

    @property
    def tem_pdf(self) -> bool:
        return bool(self.arquivo)

    @property
    def valor_total(self) -> float:
        return self.valor_total_centavos / 100

    @property
    def taxa_servico(self) -> float:
        return self.taxa_servico_centavos / 100

    @property
    def situacao_atual(self) -> str | None:
        """A situação conferida, com uma correção: conta "em aberto" cujo vencimento
        já passou conta como "atraso" (o site pode ter sido conferido antes do vencimento)."""
        if self.situacao == "aberto":
            vencimento = self.situacao_vencimento or self.vencimento
            if vencimento is not None and vencimento < date.today():
                return "atraso"
        return self.situacao


class Cobranca(Base):
    """A parte de uma conta que um apartamento paga para a administração."""
    __tablename__ = "cobrancas"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    conta_id: Mapped[int] = mapped_column(ForeignKey("contas.id"), nullable=False)
    apartamento_id: Mapped[int] = mapped_column(ForeignKey("apartamentos.id"), nullable=False)
    valor_centavos: Mapped[int] = mapped_column(Integer, nullable=False)

    # Água: quanto do valor é a parte da taxa de serviço (o resto é consumo)
    taxa_centavos: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Água: quantos moradores o apartamento tinha quando a conta foi dividida.
    # Fica guardado porque o número de moradores pode mudar depois.
    qtd_moradores: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Nome de quem morava no apartamento quando a cobrança foi feita. Fica guardado
    # porque o(a) Morador(a) pode sair depois (e o histórico continua mostrando quem pagou).
    morador_nome: Mapped[str | None] = mapped_column(String(200), nullable=True)

    paga: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    paga_em: Mapped[date | None] = mapped_column(Date, nullable=True)

    conta: Mapped["Conta"] = relationship(back_populates="cobrancas")
    apartamento: Mapped["Apartamento"] = relationship()

    @property
    def valor(self) -> float:
        return self.valor_centavos / 100

    @property
    def taxa(self) -> float:
        return self.taxa_centavos / 100

    @property
    def consumo(self) -> float:
        return (self.valor_centavos - self.taxa_centavos) / 100


# Quais apartamentos usam cada rede (um apartamento pode usar mais de uma)
apartamentos_redes_wifi = Table(
    "apartamentos_redes_wifi",
    Base.metadata,
    Column("apartamento_id", ForeignKey("apartamentos.id"), primary_key=True),
    Column("rede_id", ForeignKey("redes_wifi.id"), primary_key=True),
)


class RedeWifi(Base):
    """Rede Wi-Fi do prédio, mostrada no painel de quem mora nos apartamentos marcados.

    A senha fica legível (não dá para embaralhar, porque precisa ser mostrada).
    """
    __tablename__ = "redes_wifi"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    nome: Mapped[str] = mapped_column(String(100), nullable=False)
    senha: Mapped[str | None] = mapped_column(String(100), nullable=True)

    apartamentos: Mapped[list["Apartamento"]] = relationship(
        secondary=apartamentos_redes_wifi,
        back_populates="redes_wifi",
    )


class Comodo(Base):
    """Um cômodo do apartamento (cozinha, sala, quarto...) e a área dele em m²."""
    __tablename__ = "comodos"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    apartamento_id: Mapped[int] = mapped_column(ForeignKey("apartamentos.id"), nullable=False)
    nome: Mapped[str] = mapped_column(String(50), nullable=False)
    area_m2: Mapped[float | None] = mapped_column(Float, nullable=True)
    posicao: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    apartamento: Mapped["Apartamento"] = relationship(back_populates="comodos")


class AcertoSaida(Base):
    """Acerto de contas na saída do(a) morador(a) responsável (um por pessoa).

    Guarda os valores usados no cálculo (para não mudar se o cadastro do apartamento
    mudar depois). O cálculo em si fica em app/regras.py (calcular_acerto).
    """
    __tablename__ = "acertos_saida"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False, unique=True)
    apartamento_id: Mapped[int | None] = mapped_column(ForeignKey("apartamentos.id"), nullable=True)

    # Valores mensais, em centavos
    aluguel_centavos: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    iptu_centavos: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    internet_centavos: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    condominio_centavos: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    agua_centavos: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # parte do apto na última conta

    # Luz: regra de 3 com a última conta da RGE
    leitura_ultima_conta: Mapped[float | None] = mapped_column(Float, nullable=True)
    kwh_ultima_conta: Mapped[float | None] = mapped_column(Float, nullable=True)
    valor_ultima_conta_centavos: Mapped[int | None] = mapped_column(Integer, nullable=True)

    observacao: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    # A administração marca "Mostrar para o(a) morador(a)"; sem marcar, só a administração vê
    visivel_morador: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)

    itens: Mapped[list["AcertoItem"]] = relationship(
        back_populates="acerto", cascade="all, delete-orphan", order_by="AcertoItem.posicao"
    )


class AcertoItem(Base):
    """Item digitado no acerto: pintura, mão de obra, limpeza, dano (cobrar) ou desconto (devolver)."""
    __tablename__ = "acertos_itens"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    acerto_id: Mapped[int] = mapped_column(ForeignKey("acertos_saida.id"), nullable=False)
    descricao: Mapped[str] = mapped_column(String(150), nullable=False)
    valor_centavos: Mapped[int] = mapped_column(Integer, nullable=False)
    devolver: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # True = desconto
    posicao: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    acerto: Mapped["AcertoSaida"] = relationship(back_populates="itens")


class AluguelHistorico(Base):
    """Valor do aluguel de um apartamento a partir de uma data (histórico de reajustes)."""
    __tablename__ = "alugueis_historico"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    apartamento_id: Mapped[int] = mapped_column(ForeignKey("apartamentos.id"), nullable=False)
    valor_centavos: Mapped[int] = mapped_column(Integer, nullable=False)
    desde: Mapped[date | None] = mapped_column(Date, nullable=True)  # None = desde sempre (valor antigo sem data)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    apartamento: Mapped["Apartamento"] = relationship(back_populates="alugueis")


class PagamentoInformado(Base):
    """O(a) morador(a) avisou que pagou (com o comprovante, se quiser anexar).

    Não marca nada como pago: a administração confere e confirma (ou recusa) nas Pendências.
    tipo: "mes" (a cobrança do mês: aluguel, água, condomínio e IPTU) ou "internet".
    situacao: "pendente", "confirmado" ou "recusado".
    """
    __tablename__ = "pagamentos_informados"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    apartamento_id: Mapped[int] = mapped_column(ForeignKey("apartamentos.id"), nullable=False)
    referencia: Mapped[str] = mapped_column(String(7), nullable=False)  # "AAAA-MM"
    tipo: Mapped[str] = mapped_column(String(10), nullable=False)
    situacao: Mapped[str] = mapped_column(String(12), nullable=False, default="pendente")
    criado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)

    # Comprovante (opcional): nome aleatório no servidor e o nome original do arquivo
    arquivo: Mapped[str | None] = mapped_column(String(64), nullable=True)
    nome_original: Mapped[str | None] = mapped_column(String(200), nullable=True)

    usuario: Mapped["Usuario"] = relationship()
    apartamento: Mapped["Apartamento"] = relationship()


class ChavePix(Base):
    """Chave Pix de uma cobrança ("mes" = cobrança do mês, ou "internet"): uma por cobrança.

    Aparece no painel dos(as) Moradores(as), com o tipo e o nome de quem recebe, para copiar.
    tipo: "cpf", "cnpj", "email", "celular" ou "aleatoria". A chave fica guardada sem pontuação.
    """
    __tablename__ = "chaves_pix"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    cobranca: Mapped[str] = mapped_column(String(10), nullable=False, unique=True)
    tipo: Mapped[str] = mapped_column(String(10), nullable=False)
    chave: Mapped[str] = mapped_column(String(100), nullable=False)
    nome: Mapped[str] = mapped_column(String(100), nullable=False)  # quem recebe


class MoradiaAnterior(Base):
    """Um apartamento onde a pessoa já morou no prédio, antes de trocar para o atual.

    Criada pela "Troca de apartamento": guarda o período, as leituras do relógio de luz e quem
    morava junto, para o histórico. O apartamento atual continua no cadastro da pessoa.
    """
    __tablename__ = "moradias_anteriores"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    apartamento_id: Mapped[int] = mapped_column(ForeignKey("apartamentos.id"), nullable=False)
    principal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    data_chegada: Mapped[date | None] = mapped_column(Date, nullable=True)
    data_saida: Mapped[date] = mapped_column(Date, nullable=False)
    leitura_luz_chegada: Mapped[float | None] = mapped_column(Float, nullable=True)
    leitura_luz_saida: Mapped[float | None] = mapped_column(Float, nullable=True)
    pessoas_no_apartamento: Mapped[float | None] = mapped_column(Float, nullable=True)
    moradores_junto: Mapped[str | None] = mapped_column(String(500), nullable=True)  # um por linha

    usuario: Mapped["Usuario"] = relationship()
    apartamento: Mapped["Apartamento"] = relationship()


class CobrancaOculta(Base):
    """Mês de um apartamento que a moradora ainda não vê (a opção "Mostrar cobrança" desmarcada).

    Esconde a cobrança do mês (aluguel, água, condomínio, IPTU) e a internet daquele mês. A luz
    continua aparecendo. Sem linha aqui = mostra (o normal).
    """
    __tablename__ = "cobrancas_ocultas"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    apartamento_id: Mapped[int] = mapped_column(ForeignKey("apartamentos.id"), nullable=False)
    referencia: Mapped[str] = mapped_column(String(7), nullable=False)  # "AAAA-MM"
    criada_em: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class SugestaoIgnorada(Base):
    """Sugestão de apartamento anterior que a administração mandou ignorar (nome parecido...)."""
    __tablename__ = "sugestoes_ignoradas"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    apartamento_id: Mapped[int] = mapped_column(ForeignKey("apartamentos.id"), nullable=False)
    de: Mapped[str] = mapped_column(String(7), nullable=False)  # "AAAA-MM"
    ate: Mapped[str] = mapped_column(String(7), nullable=False)
