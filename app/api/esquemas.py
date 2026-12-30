"""Formato dos dados que entram e saem da API (validados pelo Pydantic).

Os nomes dos campos são os mesmos usados nas interfaces TypeScript do Angular
(frontend/src/app/core/modelos.ts).
"""
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class Esquema(BaseModel):
    # Permite montar a resposta direto a partir dos objetos do SQLAlchemy
    model_config = ConfigDict(from_attributes=True)


# ---------- Login ----------

class LoginEntrada(BaseModel):
    identificador: str  # e-mail ou nome de usuário
    senha: str


class TrocaDeSenha(BaseModel):
    senha_atual: str
    nova_senha: str


class UsuarioSessao(Esquema):
    id: int
    nome: str
    administrador: bool
    trocar_senha: bool  # True = entrou com senha provisória e precisa criar a sua
    master: bool = False  # vê o menu Acessos e visitas


class PedidoDeSenhaEntrada(BaseModel):
    identificador: str  # e-mail ou nome de usuário


class PedidoDeSenha(BaseModel):
    id: int
    usuario_id: int
    nome: str
    apartamento_numero: str | None
    criado_em: datetime


class SenhaProvisoria(BaseModel):
    senha: str  # mostrada uma vez só, para a administração passar à pessoa


# ---------- Itens emprestados ----------

class Item(Esquema):
    id: int
    nome: str
    tipo: str
    tipo_nome: str
    descricao: str | None
    numero_serie: str | None
    data_entrega: date | None
    quantidade: int


class ItemEntrada(BaseModel):
    nome: str
    tipo: str = "outro"
    descricao: str | None = None
    numero_serie: str | None = None
    data_entrega: str | None = None  # "AAAA-MM-DD" ou vazio
    quantidade: int | str | None = 1


class TipoItem(BaseModel):
    codigo: str
    nome: str


# ---------- Apartamentos ----------

class Comodo(Esquema):
    nome: str
    area_m2: float | None


class ComodoEntrada(BaseModel):
    nome: str
    area_m2: str | float | None = None  # aceita "12,5"


class Apartamento(Esquema):
    id: int
    numero: str
    descricao: str | None
    qtd_moradores: float | None
    moradores_junto: str | None = None  # quem mora junto hoje (do cadastro da moradora atual)
    instalacao_rge: str | None
    instalacao_rge_anterior: str | None = None
    ativo: bool
    divide_taxa_agua: bool
    valor_aluguel: float | None
    aluguel_desde: date | None
    valor_condominio: float | None
    valor_iptu: float | None  # parcela mensal
    valor_internet: float | None
    area_total_m2: float | None = None
    comodos: list[Comodo] = []
    proximo_reajuste: date | None = None
    reajuste_resolvido: bool = False


class AluguelLinha(BaseModel):
    id: int
    valor: float
    desde: date | None  # None = valor antigo, sem data
    situacao: str  # 'atual', 'futuro' ou 'anterior'


class AluguelEntrada(BaseModel):
    valor: str | float
    desde: str  # "AAAA-MM" (mês em que começa a valer) ou "AAAA-MM-DD"


class AvisoReajuste(BaseModel):
    apartamento_id: int
    numero: str
    data: date
    valor_atual: float | None


class ApartamentoDetalhe(Apartamento):
    itens: list[Item]
    alugueis: list[AluguelLinha] = []


class ApartamentoEntrada(BaseModel):
    numero: str
    descricao: str | None = None
    instalacao_rge: str | None = None
    instalacao_rge_anterior: str | None = None  # não enviado = mantém; vazio = apaga
    qtd_moradores: float | str | None = None  # aceita 1,5
    ativo: bool = True
    divide_taxa_agua: bool | None = None  # não enviado = mantém o atual
    # Valores mensais. Não enviado (None) = mantém o atual; texto vazio = não cobra.
    # Aluguel: só no cadastro de apartamento novo (vira a 1ª linha do histórico).
    # Depois, muda pelo histórico (POST /admin/apartamentos/{id}/alugueis).
    valor_aluguel: str | None = None
    aluguel_desde: str | None = None  # "AAAA-MM-DD"
    proximo_reajuste: str | None = None  # "AAAA-MM-DD"; não enviado = mantém; vazio = sem data
    valor_condominio: str | None = None
    valor_iptu: str | None = None
    valor_internet: str | None = None
    # Medidas em m². Não enviado (None) = mantém; área vazia = sem medida.
    area_total_m2: str | float | None = None
    comodos: list[ComodoEntrada] | None = None


# ---------- Moradores(as) ----------

class Morador(Esquema):
    id: int
    nome: str
    email: str | None
    login: str | None
    ativo: bool
    administrador: bool
    principal: bool
    trocar_senha: bool
    apartamento_id: int | None = None
    apartamento_numero: str | None = None
    # Mudança (estas rotas são só da administração): com saída = Morador(a) antigo(a)
    data_chegada: date | None = None
    data_saida: date | None = None
    # Moradia, guardada na pessoa (fica no histórico de quem saiu)
    pessoas_no_apartamento: float | None = None
    moradores_junto: str | None = None
    # Lista de Moradores(as): apartamentos anteriores e se há sugestões nas cobranças
    anteriores: list["AnteriorResumo"] = []
    tem_sugestao: bool = False


class MoradiaAnteriorSaida(BaseModel):
    id: int
    apartamento_id: int
    apartamento_numero: str
    principal: bool
    data_chegada: date | None
    data_saida: date
    leitura_luz_chegada: float | None
    leitura_luz_saida: float | None
    pessoas_no_apartamento: float | None
    moradores_junto: str | None


class SugestaoMoradia(BaseModel):
    """Apartamento anterior encontrado nas cobranças (o nome da pessoa aparece lá)."""
    apartamento_id: int
    apartamento_numero: str
    de: str  # "AAAA-MM"
    ate: str
    meses: int
    pessoas: float | None  # o número da divisão da água naqueles meses


class IgnorarSugestao(BaseModel):
    apartamento_id: int
    de: str  # "AAAA-MM"
    ate: str


class MoradiaAnteriorEntrada(BaseModel):
    """Registrar um apartamento onde a pessoa já morou, sem mudar o atual."""
    apartamento_id: int
    data_chegada: str | None = None  # "AAAA-MM-DD"
    data_saida: str
    principal: bool = True
    qtd_moradores: str | None = None
    moradores_junto: str | None = None  # um por linha
    leitura_luz_chegada: str | None = None
    leitura_luz_saida: str | None = None


class AnteriorResumo(BaseModel):
    apartamento_numero: str
    data_saida: date


class TrocaDeApartamento(BaseModel):
    """Troca de apartamento sem sair do prédio. Leituras e quantidade aceitam "12.345" e "1,5"."""
    apartamento_id: int
    data_troca: str  # "AAAA-MM-DD": o primeiro dia no apartamento novo
    leitura_luz_saida: str | None = None  # relógio do apartamento antigo
    leitura_luz_chegada: str | None = None  # relógio do apartamento novo
    principal: bool = True  # responsável pelo apartamento novo
    qtd_moradores: str | None = None
    moradores_junto: str | None = None  # um nome por linha


class MoradorDetalhe(Morador):
    qtd_moradores: float | None = None  # da pessoa; sem ele, o do apartamento
    moradias_anteriores: list[MoradiaAnteriorSaida] = []  # apartamentos onde já morou no prédio
    sugestoes_moradias: list[SugestaoMoradia] = []  # encontradas nas cobranças, para registrar
    # Mudança (só a administração vê)
    leitura_luz_chegada: float | None = None
    leitura_luz_saida: float | None = None


class MoradorEntrada(BaseModel):
    nome: str
    email: str | None = None
    login: str | None = None
    senha: str | None = None  # obrigatória no cadastro; na edição, vazia = mantém a atual
    apartamento_id: int | None = None
    principal: bool = False
    qtd_moradores: float | str | None = None
    moradores_junto: str | None = None  # nomes, um por linha. Não enviado = mantém; vazio = apaga
    ativo: bool = True
    # Mudança. Não enviado (None) = mantém; texto vazio = apaga.
    data_chegada: str | None = None  # "AAAA-MM-DD"
    leitura_luz_chegada: str | float | None = None  # kWh, aceita "12.345" ou "12345,5"
    data_saida: str | None = None
    leitura_luz_saida: str | float | None = None


# ---------- Prédio ----------

class Predio(Esquema):
    nome: str | None
    logradouro: str | None
    numero: str | None
    bairro: str | None
    cidade: str | None
    uf: str | None
    cep: str | None
    cep_formatado: str
    preenchido: bool


class PredioEntrada(BaseModel):
    nome: str | None = None
    logradouro: str | None = None
    numero: str | None = None
    bairro: str | None = None
    cidade: str | None = None
    uf: str | None = None
    cep: str | None = None


# ---------- Avisos ----------

class Aviso(Esquema):
    id: int
    titulo: str
    texto: str
    apartamento_ids: list[int]  # vazio = para todos
    apartamento_numeros: list[str]
    visivel: bool
    criado_em: date
    posicao: int


class AvisoEntrada(BaseModel):
    titulo: str
    texto: str
    # null = para todos. Sem valor padrão de propósito: se o campo não vier (tela antiga
    # ainda aberta), o aviso é recusado em vez de ir para todo mundo.
    apartamento_ids: list[int] | None


class OrdemAvisos(BaseModel):
    ids: list[int]


class MoverAviso(BaseModel):
    direcao: str  # "cima" ou "baixo"


# ---------- Administradoras ----------

class Administradora(BaseModel):
    id: int
    nome: str
    email: str | None
    login: str | None
    ativo: bool
    trocar_senha: bool
    e_voce: bool  # é a pessoa que está logada (não pode desativar a si mesma)


class AdministradoraEntrada(BaseModel):
    nome: str
    email: str | None = None
    login: str | None = None


class AdministradoraCriada(BaseModel):
    administradora: Administradora
    senha: str  # provisória, mostrada uma vez só


# ---------- Wi-Fi ----------

class ApartamentoDaRede(Esquema):
    id: int
    numero: str


class RedeWifi(Esquema):
    id: int
    nome: str
    senha: str | None
    apartamentos: list[ApartamentoDaRede]


class RedeWifiEntrada(BaseModel):
    nome: str
    senha: str | None = None
    apartamento_ids: list[int] = []


# ---------- Contas ----------

class Cobranca(BaseModel):
    id: int
    apartamento_id: int
    apartamento_numero: str
    valor: float
    taxa: float  # água: parte da taxa de serviço
    consumo: float  # água: parte do consumo
    qtd_moradores: float | None  # só na água
    morador_nome: str | None = None  # quem morava no apartamento naquele mês
    paga: bool
    paga_em: date | None


class Conta(BaseModel):
    id: int
    tipo: str
    tipo_nome: str
    referencia: str  # "AAAA-MM"
    vencimento: date | None
    valor_total: float
    taxa_servico: float  # água: quanto do total é taxa de serviço
    tem_pdf: bool
    apartamento_numero: str | None  # luz: o apartamento da conta
    nome_original: str | None
    criado_em: datetime
    cobrancas: list[Cobranca]
    # Luz e água: situação na concessionária ("paga", "aberto", "atraso" ou vazio)
    situacao: str | None = None
    situacao_vencimento: date | None = None
    situacao_paga_em: date | None = None
    situacao_conferida_em: datetime | None = None


class MarcarPaga(BaseModel):
    paga: bool
    paga_em: date | None = None  # opcional: o dia em que foi pago (vazio = paga, sem data)


class MostrarCobranca(BaseModel):
    """Liga/desliga a cobrança de um mês para a moradora de um apartamento."""
    apartamento_id: int
    referencia: str
    mostrar: bool


class AlterarValor(BaseModel):
    """Valor novo de uma cobrança, digitado à mão: "77,59" (0 pode)."""
    valor: str


class MarcarMesPago(BaseModel):
    """Marca (ou desmarca) a cobrança do mês inteira de um apartamento."""
    referencia: str  # "AAAA-MM"
    apartamento_id: int
    paga: bool
    paga_em: date | None = None  # opcional: o dia em que foi pago (vazio = paga, sem data)


class ParteAgua(BaseModel):
    apartamento_numero: str
    qtd_moradores: float | None
    taxa: float
    consumo: float
    valor: float


class LeituraAgua(BaseModel):
    """O que foi lido do PDF da água, com a divisão para conferir antes de lançar."""
    agua: float | None
    esgoto: float | None
    taxa: float | None  # serviço básico
    total: float | None
    referencia_fatura: str | None  # mês impresso na fatura ("AAAA-MM")
    referencia_sugerida: str | None  # mês em que a água entra na cobrança (o da fatura)
    vencimento: date | None
    apartamentos_taxa: int  # entre quantos apartamentos a taxa é dividida
    total_moradores: float
    divisao: list[ParteAgua]
    soma: float
    avisos: list[str]


class AguaPendente(BaseModel):
    """Conta de água esperando a aprovação, com a divisão calculada com os moradores de hoje."""
    id: int
    referencia: str  # mês da cobrança em que a água vai entrar
    referencia_fatura: str | None
    total: float
    taxa: float
    vencimento: date | None
    nome_original: str | None
    criado_em: datetime
    leitura: LeituraAgua


class SituacaoConta(BaseModel):
    """O que um script de automação encontrou no site da concessionária."""
    tipo: str  # "energia" ou "agua"
    referencia: str  # "AAAA-MM", mês da fatura na concessionária (o consumo)
    instalacao: str | None = None  # luz: o número da UC (com ou sem pontos)
    situacao: str  # "paga", "aberto", "atraso" ou "minima"
    vencimento: date | None = None
    paga_em: date | None = None
    valor: str | float | None = None  # luz: o valor que o site mostra ("R$68,80"); vazio = não muda


class SituacaoManual(BaseModel):
    """Situação marcada à mão: "paga", "aberto", "atraso" ou "" (volta a "Não conferida")."""
    situacao: str = ""


class SituacaoResultado(BaseModel):
    ok: bool = True
    apartamento_numero: str | None = None
    situacao: str


class LuzAutomatica(BaseModel):
    """Resultado de uma conta de luz enviada no lote."""
    conta: Conta
    apartamento_numero: str
    vencimento_lido: bool  # o vencimento veio do PDF (e não do campo padrão)


class GerarMes(BaseModel):
    referencia: str  # "AAAA-MM"
    vencimento: str | None = None


class RefazerApto(BaseModel):
    """Gerar de novo só um apartamento num mês. confirmar=True: pode mexer em cobrança já paga."""
    referencia: str
    apartamento_id: int
    confirmar: bool = False


class GerarMesResultado(BaseModel):
    contas: list[Conta]
    mensagem: str


# ---------- Painel do(a) morador(a) ----------
# Repare: aqui não aparece o número de moradores (qtd_moradores),
# que é uma informação só da administração.

class ItemDoMorador(Esquema):
    nome: str
    tipo_nome: str
    descricao: str | None
    numero_serie: str | None
    quantidade: int


class RedeDoMorador(Esquema):
    nome: str
    senha: str | None


class ComodoDoMorador(Esquema):
    nome: str  # só o nome: os m² de cada cômodo não aparecem para os(as) Moradores(as)


class ApartamentoDoMorador(Esquema):
    id: int
    numero: str
    itens: list[ItemDoMorador]
    # Valores mensais, para a moradora saber quanto vem antes de a cobrança ser gerada
    valor_aluguel: float | None
    valor_condominio: float | None
    valor_iptu: float | None
    valor_internet: float | None
    # Wi-Fi: só os apartamentos da própria pessoa chegam aqui
    redes_wifi: list["RedeDoMorador"]
    # Características: os cômodos e a área total, do cadastro de medidas
    area_total_m2: float | None = None
    comodos: list[ComodoDoMorador] = []


class AvisoDoMorador(Esquema):
    id: int
    titulo: str
    texto: str
    criado_em: date


class Endereco(Esquema):
    nome: str | None
    logradouro: str | None
    numero: str | None
    bairro: str | None
    cidade: str | None
    uf: str | None
    cep_formatado: str


class ContaDoMorador(BaseModel):
    """Uma conta vista pela moradora: o valor é só a parte do apartamento dela."""
    id: int  # id da cobrança
    conta_id: int  # usado para baixar o PDF
    tipo: str
    tipo_nome: str
    referencia: str
    vencimento: date | None
    apartamento_numero: str
    valor: float  # a parte do apartamento
    taxa: float  # água: quanto dessa parte é taxa de serviço
    consumo: float  # água: quanto dessa parte é consumo
    valor_total: float  # o total da conta (na água, do prédio todo)
    tem_pdf: bool
    paga: bool


class ContaDeLuz(BaseModel):
    """Conta de luz enviada para a moradora: só para ver e baixar o PDF."""
    conta_id: int
    referencia: str
    vencimento: date | None
    valor: float | None = None  # o valor da fatura, quando o script de conferência leu no site
    apartamento_numero: str
    # Situação na concessionária, como a administração conferiu ("paga", "aberto", "atraso", "minima")
    situacao: str | None = None
    situacao_paga_em: date | None = None
    situacao_conferida_em: datetime | None = None


class PagamentoAvisado(BaseModel):
    apartamento_id: int
    referencia: str
    tipo: str  # "mes" ou "internet"


class ChavePixSaida(BaseModel):
    id: int
    cobranca: str  # "mes" ou "internet"
    tipo: str  # "cpf", "cnpj", "email", "celular", "aleatoria" ("" = falta informar)
    tipo_nome: str  # "E-mail", "CPF"...
    chave: str  # sem pontuação: é o que se copia
    chave_formatada: str  # para ler: 000.000.000-00, (54) 99999-9999...
    nome: str  # quem recebe


class ChavePixEntrada(BaseModel):
    cobranca: str
    tipo: str
    chave: str
    nome: str


class PixDoMorador(BaseModel):
    mes: ChavePixSaida | None = None  # cobrança do mês
    internet: ChavePixSaida | None = None


class Painel(BaseModel):
    usuario: UsuarioSessao
    apartamentos: list[ApartamentoDoMorador]
    endereco: Endereco | None
    avisos: list[AvisoDoMorador]
    contas: list[ContaDoMorador]
    contas_de_luz: list[ContaDeLuz]
    acerto: "Acerto | None" = None
    pix: "PixDoMorador | None" = None  # chaves Pix para copiar
    pagamentos_informados: list["PagamentoAvisado"] = []  # aguardando a confirmação  # acerto de saída salvo pela administração


class Ok(BaseModel):
    ok: bool = True


# ---------- Acerto de saída ----------

class AcertoItemEntrada(BaseModel):
    descricao: str
    valor: str | float  # "250,00"
    devolver: bool = False  # True = desconto (a devolver)


class AcertoEntrada(BaseModel):
    # Valores mensais em reais ("900,00"); vazio = 0
    aluguel: str | float | None = None
    iptu: str | float | None = None
    internet: str | float | None = None
    condominio: str | float | None = None
    agua: str | float | None = None
    # Luz: leitura do relógio na saída (fica no cadastro da pessoa) e a última conta
    leitura_saida: str | float | None = None  # não enviada = mantém a do cadastro
    leitura_ultima_conta: str | float | None = None
    kwh_ultima_conta: str | float | None = None
    valor_ultima_conta: str | float | None = None
    observacao: str | None = None
    visivel_morador: bool = False  # mostrar o acerto no painel do(a) morador(a)
    itens: list[AcertoItemEntrada] = []


class AcertoLinha(BaseModel):
    descricao: str
    conta: str
    valor: float


class Acerto(BaseModel):
    salvo: bool  # False = sugestão com os valores do cadastro, ainda não salva
    usuario_id: int
    morador_nome: str
    apartamento_numero: str | None
    data_saida: date | None
    leitura_saida: float | None
    # Dados de entrada (em reais)
    aluguel: float
    iptu: float
    internet: float
    condominio: float
    agua: float
    agua_ultima_conta: float = 0  # parte do apto na última conta de água (base da sugestão)
    agua_sugerida: float = 0  # última conta ÷ 30 × dias morados
    visivel_morador: bool = False  # o(a) morador(a) vê o acerto no painel
    leitura_ultima_conta: float | None
    kwh_ultima_conta: float | None
    valor_ultima_conta: float | None
    observacao: str | None
    itens: list[AcertoItemEntrada]
    atualizado_em: datetime | None
    # Resultado (vazio se faltar a data de saída)
    dias_mes: int | None = None
    dias_morados: int | None = None
    dias_nao_morados: int | None = None
    informativo: list[AcertoLinha] = []  # ex.: o aluguel dos dias morados (não entra no saldo)
    cobrar: list[AcertoLinha] = []
    devolver: list[AcertoLinha] = []
    total_cobrar: float = 0
    total_devolver: float = 0
    diferenca: float = 0
    saldo: float = 0
    avisos: list[str] = []


Painel.model_rebuild()
