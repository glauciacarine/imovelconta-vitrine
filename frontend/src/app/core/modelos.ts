/**
 * Formato dos dados que chegam e saem da API.
 * Os nomes são os mesmos dos esquemas Pydantic do back-end (app/api/esquemas.py).
 */

export interface UsuarioSessao {
  id: number;
  nome: string;
  administrador: boolean;
  trocar_senha: boolean; // entrou com senha provisória: precisa criar a própria
  master?: boolean; // vê o menu Acessos e visitas
}

// ---------- Pedidos de nova senha ("Esqueci minha senha") ----------

export interface PedidoDeSenha {
  id: number;
  usuario_id: number;
  nome: string;
  apartamento_numero: string | null;
  criado_em: string;
}

export interface SenhaProvisoria {
  senha: string;
}

// ---------- Itens emprestados ----------

export interface Item {
  id: number;
  nome: string;
  tipo: string;
  tipo_nome: string;
  descricao: string | null;
  numero_serie: string | null;
  data_entrega: string | null; // "AAAA-MM-DD"
  quantidade: number;
}

export interface ItemEntrada {
  nome: string;
  tipo: string;
  descricao: string;
  numero_serie: string;
  data_entrega: string;
  quantidade: number;
}

export interface TipoItem {
  codigo: string;
  nome: string;
}

// ---------- Apartamentos ----------

export interface Apartamento {
  id: number;
  numero: string;
  descricao: string | null;
  qtd_moradores: number | null;
  moradores_junto?: string | null; // quem mora junto hoje (do cadastro da moradora atual)
  instalacao_rge: string | null;
  instalacao_rge_anterior?: string | null; // UC de antes da troca
  ativo: boolean;
  divide_taxa_agua: boolean; // entra na divisão da taxa de serviço da água
  valor_aluguel: number | null;
  aluguel_desde: string | null; // "AAAA-MM-DD"
  valor_condominio: number | null;
  valor_iptu: number | null; // parcela mensal
  valor_internet: number | null;
  area_total_m2?: number | null; // m²
  comodos?: Comodo[];
  proximo_reajuste?: string | null; // "AAAA-MM-DD", informado pela administração
  reajuste_resolvido?: boolean; // "Já resolvi" nas Pendências
}

/** Um valor do histórico do aluguel. */
export interface AluguelLinha {
  id: number;
  valor: number;
  desde: string | null; // "AAAA-MM-DD"; null = valor antigo, sem data
  situacao: 'atual' | 'futuro' | 'anterior';
}

/** Aviso de reajuste do aluguel nas Pendências. */
export interface AvisoReajuste {
  apartamento_id: number;
  numero: string;
  data: string; // "AAAA-MM-DD"
  valor_atual: number | null;
}

/** Um cômodo do apartamento e a área dele em m². */
export interface Comodo {
  nome: string;
  area_m2: number | null;
}

export interface ApartamentoDetalhe extends Apartamento {
  itens: Item[];
  alugueis: AluguelLinha[]; // do mais novo para o mais antigo
}

export interface ApartamentoEntrada {
  numero: string;
  descricao: string;
  instalacao_rge: string;
  instalacao_rge_anterior?: string; // não enviado = mantém; vazio = apaga
  qtd_moradores: string; // texto, para aceitar "1,5"
  ativo: boolean;
  divide_taxa_agua?: boolean; // não enviado = mantém
  // Valores mensais (texto, para aceitar "1.200,00"). Não enviado = mantém; vazio = não cobra.
  valor_aluguel?: string; // só no cadastro novo; depois muda pelo histórico do aluguel
  aluguel_desde?: string; // "AAAA-MM-DD" ou vazio
  proximo_reajuste?: string; // "AAAA-MM-DD" ou vazio (apaga)
  valor_condominio?: string;
  valor_iptu?: string;
  valor_internet?: string;
  // Medidas em m² (texto, para aceitar "12,5"). Não enviado = mantém.
  area_total_m2?: string;
  comodos?: { nome: string; area_m2: string }[];
}

// ---------- Moradores(as) ----------

export interface Morador {
  id: number;
  nome: string;
  email: string | null;
  login: string | null;
  ativo: boolean;
  administrador: boolean;
  principal: boolean;
  trocar_senha: boolean;
  apartamento_id: number | null;
  apartamento_numero: string | null;
  // Mudança: com data de saída (já passada) = Morador(a) antigo(a)
  data_chegada?: string | null; // "AAAA-MM-DD"
  data_saida?: string | null;
  // Moradia, guardada na pessoa (fica no histórico de quem saiu)
  pessoas_no_apartamento?: number | null;
  moradores_junto?: string | null;
  anteriores?: { apartamento_numero: string; data_saida: string }[]; // apartamentos onde já morou no prédio
  tem_sugestao?: boolean; // há apartamentos anteriores encontrados nas cobranças
}

export interface SugestaoMoradia {
  apartamento_id: number;
  apartamento_numero: string;
  de: string; // "AAAA-MM"
  ate: string;
  meses: number;
  pessoas: number | null;
}

export interface MoradiaAnteriorEntrada {
  apartamento_id: number;
  data_chegada: string;
  data_saida: string;
  principal: boolean;
  qtd_moradores: string;
  moradores_junto: string; // um por linha
  leitura_luz_chegada: string;
  leitura_luz_saida: string;
}

export interface MoradiaAnterior {
  id: number;
  apartamento_id: number;
  apartamento_numero: string;
  principal: boolean;
  data_chegada: string | null;
  data_saida: string;
  leitura_luz_chegada: number | null;
  leitura_luz_saida: number | null;
  pessoas_no_apartamento: number | null;
  moradores_junto: string | null; // um por linha
}

export interface TrocaDeApartamento {
  apartamento_id: number;
  data_troca: string; // "AAAA-MM-DD": o primeiro dia no apartamento novo
  leitura_luz_saida: string;
  leitura_luz_chegada: string;
  principal: boolean;
  qtd_moradores: string;
  moradores_junto: string; // um por linha
}

export interface MoradorDetalhe extends Morador {
  qtd_moradores: number | null;
  moradias_anteriores?: MoradiaAnterior[]; // apartamentos onde já morou no prédio
  sugestoes_moradias?: SugestaoMoradia[]; // encontradas nas cobranças, para registrar
  // Mudança (só a administração vê)
  leitura_luz_chegada?: number | null; // kWh
  leitura_luz_saida?: number | null;
}

export interface MoradorEntrada {
  nome: string;
  email: string;
  login: string;
  senha: string;
  apartamento_id: number | null;
  principal: boolean;
  qtd_moradores: string;
  moradores_junto?: string; // não enviado = mantém; vazio = apaga
  ativo: boolean;
  // Mudança. Não enviado = mantém; vazio = apaga.
  data_chegada?: string;
  leitura_luz_chegada?: string;
  data_saida?: string;
  leitura_luz_saida?: string;
}

// ---------- Prédio ----------

export interface Predio {
  nome: string | null;
  logradouro: string | null;
  numero: string | null;
  bairro: string | null;
  cidade: string | null;
  uf: string | null;
  cep: string | null;
  cep_formatado: string;
  preenchido: boolean;
}

export type PredioEntrada = Pick<Predio, 'nome' | 'logradouro' | 'numero' | 'bairro' | 'cidade' | 'uf' | 'cep'>;

// ---------- Avisos ----------

export interface Aviso {
  id: number;
  titulo: string;
  texto: string;
  apartamento_ids: number[]; // vazio = para todos
  apartamento_numeros: string[];
  visivel: boolean;
  criado_em: string;
  posicao: number;
}

export interface AvisoEntrada {
  titulo: string;
  texto: string;
  apartamento_ids: number[] | null; // null = para todos
}

// ---------- Administradoras ----------

export interface Administradora {
  id: number;
  nome: string;
  email: string | null;
  login: string | null;
  ativo: boolean;
  trocar_senha: boolean;
  e_voce: boolean; // é quem está logada
}

export interface AdministradoraEntrada {
  nome: string;
  email: string;
  login: string;
}

export interface AdministradoraCriada {
  administradora: Administradora;
  senha: string; // provisória, aparece uma vez só
}

// ---------- Wi-Fi ----------

export interface RedeWifi {
  id: number;
  nome: string;
  senha: string | null;
  apartamentos: { id: number; numero: string }[];
}

export interface RedeWifiEntrada {
  nome: string;
  senha: string;
  apartamento_ids: number[];
}

// ---------- Contas ----------

export type TipoConta = 'energia' | 'agua' | 'aluguel' | 'condominio' | 'iptu' | 'internet';

export interface Cobranca {
  id: number;
  apartamento_id: number;
  apartamento_numero: string;
  valor: number;
  taxa: number; // água: parte da taxa de serviço
  consumo: number; // água: parte do consumo
  qtd_moradores: number | null; // só na água
  morador_nome?: string | null; // quem morava no apartamento naquele mês
  paga: boolean;
  paga_em: string | null;
}

export interface Conta {
  id: number;
  tipo: TipoConta;
  tipo_nome: string;
  referencia: string; // "AAAA-MM"
  vencimento: string | null;
  valor_total: number;
  taxa_servico: number; // água: quanto do total é taxa de serviço
  tem_pdf: boolean; // aluguel, condomínio, IPTU e internet não têm PDF
  apartamento_numero: string | null; // luz: o apartamento da conta
  nome_original: string | null;
  criado_em: string;
  cobrancas: Cobranca[];
  // Luz e água: situação na concessionária, conferida pelos scripts de automação
  situacao: SituacaoConcessionaria | null;
  situacao_vencimento: string | null;
  situacao_paga_em: string | null;
  situacao_conferida_em: string | null;
}

/** Situação da conta de luz ou de água no site da concessionária. */
/** minima = "Conta Mínima" no site da RGE/CPFL: não é pendência (nem para a administração, nem para o morador). */
export type SituacaoConcessionaria = 'paga' | 'aberto' | 'atraso' | 'minima';

/** Resposta de uma conta de luz enviada no lote. */
/** Itens que formam a cobrança única do mês. A internet é separada; a luz é paga à RGE. */
export const TIPOS_COBRANCA_DO_MES: readonly string[] = ['aluguel', 'agua', 'condominio', 'iptu'];

/** Uma linha da divisão da água, para conferir antes de lançar. */
export interface ParteAgua {
  apartamento_numero: string;
  qtd_moradores: number | null;
  taxa: number;
  consumo: number;
  valor: number;
}

/** O que o sistema leu do PDF da água (nada é gravado ao ler). */
export interface LeituraAgua {
  agua: number | null;
  esgoto: number | null;
  taxa: number | null; // serviço básico
  total: number | null;
  referencia_fatura: string | null; // mês impresso na fatura
  referencia_sugerida: string | null; // mês do vencimento
  vencimento: string | null;
  apartamentos_taxa: number;
  total_moradores: number;
  divisao: ParteAgua[];
  soma: number;
  avisos: string[];
}

/** Conta de água que a automação baixou, esperando a aprovação da administração. */
export interface AguaPendente {
  id: number;
  referencia: string; // mês da cobrança em que a água vai entrar
  referencia_fatura: string | null; // mês impresso na fatura
  total: number;
  taxa: number;
  vencimento: string | null;
  nome_original: string | null;
  criado_em: string;
  leitura: LeituraAgua; // divisão calculada com os moradores de hoje
}

export interface LuzAutomatica {
  conta: Conta;
  apartamento_numero: string;
  vencimento_lido: boolean; // o vencimento veio do PDF
}

export interface GerarMesResultado {
  contas: Conta[];
  mensagem: string;
}

export interface ContaEntrada {
  tipo: 'energia' | 'agua';
  referencia: string;
  valor: string; // só na água; texto, para aceitar "87,40"
  vencimento: string;
  taxa_servico: string; // só na água; texto, para aceitar "45,00"
  apartamento_id: number | null; // só na energia
  arquivo: File;
}

/** Conta vista pela moradora: o valor é a parte do apartamento dela. */
export interface ContaDoMorador {
  id: number;
  conta_id: number;
  tipo: TipoConta;
  tipo_nome: string;
  referencia: string;
  vencimento: string | null;
  apartamento_numero: string;
  valor: number;
  taxa: number;
  consumo: number;
  valor_total: number;
  tem_pdf: boolean;
  paga: boolean;
}

/** Conta de luz enviada para a moradora: o PDF e a situação na RGE (se já conferida). */
export interface ContaDeLuz {
  conta_id: number;
  referencia: string;
  vencimento: string | null;
  valor: number | null; // lido no site da RGE pela conferência; null = ainda não lido
  apartamento_numero: string;
  situacao: SituacaoConcessionaria | null;
  situacao_paga_em: string | null;
  situacao_conferida_em: string | null;
}

// ---------- Painel do(a) morador(a) ----------

export interface Painel {
  usuario: UsuarioSessao;
  apartamentos: {
    id: number;
    numero: string;
    itens: Pick<Item, 'nome' | 'tipo_nome' | 'descricao' | 'numero_serie' | 'quantidade'>[];
    valor_aluguel: number | null;
    valor_condominio: number | null;
    valor_iptu: number | null; // parcela mensal
    valor_internet: number | null;
    redes_wifi: { nome: string; senha: string | null }[];
    area_total_m2?: number | null;
    comodos?: { nome: string }[];
  }[];
  endereco: Omit<Predio, 'cep' | 'preenchido'> | null;
  avisos: Pick<Aviso, 'id' | 'titulo' | 'texto' | 'criado_em'>[];
  contas: ContaDoMorador[];
  contas_de_luz: ContaDeLuz[];
  acerto?: Acerto | null; // acerto de saída, depois que a administração salva
  pix?: { mes?: ChavePix | null; internet?: ChavePix | null } | null; // chaves Pix para copiar
  pagamentos_informados?: { apartamento_id: number; referencia: string; tipo: 'mes' | 'internet' }[];
}

// ---------- Acerto de saída ----------

export interface AcertoItem {
  descricao: string;
  valor: number | string;
  devolver: boolean; // true = desconto (a devolver)
}

export interface AcertoLinha {
  descricao: string;
  conta: string; // como o valor foi calculado, ex.: "80,00 ÷ 31 × 20 dias"
  valor: number;
}

export interface Acerto {
  salvo: boolean; // false = sugestão com os valores do cadastro
  usuario_id: number;
  morador_nome: string;
  apartamento_numero: string | null;
  data_saida: string | null;
  leitura_saida: number | null;
  aluguel: number;
  iptu: number;
  internet: number;
  condominio: number;
  agua: number;
  agua_ultima_conta: number; // parte do apto na última conta de água
  agua_sugerida: number; // última conta ÷ 30 × dias morados
  visivel_morador: boolean; // o(a) morador(a) vê o acerto no painel
  leitura_ultima_conta: number | null;
  kwh_ultima_conta: number | null;
  valor_ultima_conta: number | null;
  observacao: string | null;
  itens: AcertoItem[];
  atualizado_em: string | null;
  dias_mes: number | null; // sempre 30
  informativo?: AcertoLinha[]; // ex.: o aluguel dos dias morados (não entra no saldo)
  dias_morados: number | null;
  dias_nao_morados: number | null;
  cobrar: AcertoLinha[];
  devolver: AcertoLinha[];
  total_cobrar: number;
  total_devolver: number;
  diferenca: number;
  saldo: number; // exato, com os centavos; positivo = a pessoa paga, negativo = recebe
  avisos: string[];
}

export interface AcertoEntrada {
  aluguel: string;
  iptu: string;
  internet: string;
  condominio: string;
  agua: string;
  leitura_saida: string; // leitura do relógio na saída (fica no cadastro da pessoa)
  leitura_ultima_conta: string;
  kwh_ultima_conta: string;
  valor_ultima_conta: string;
  observacao: string;
  visivel_morador: boolean; // mostrar o acerto no painel do(a) morador(a)
  itens: { descricao: string; valor: string; devolver: boolean }[];
}

// ---------- Histórico de contas (visão da administração) ----------

/** Uma linha: a cobrança do mês, a internet ou a conta de luz da RGE. */
export interface LinhaHistoricoContas {
  chave: string;
  tipo: 'mes' | 'internet' | 'luz' | 'agua'; // agua = conta da Corsan do prédio
  referencia: string; // "AAAA-MM"
  apartamento_id: number | null; // null na conta de água (é do prédio)
  apartamento_numero: string;
  morador_nome: string | null;
  valor: number | null; // luz: null quando a conferência ainda não leu o valor
  vencimento: string | null;
  paga: boolean;
  aberto: number; // quanto falta pagar (a luz é paga direto à RGE: sempre 0)
  itens: { nome: string; valor: number }[]; // o detalhe da cobrança do mês
  fora_da_soma: 'vazio' | 'sem-morador' | null; // não é cobrança de ninguém (não é pendência)
  conta_id: number | null; // luz e água: o PDF
  situacao: SituacaoConcessionaria | null;
  situacao_paga_em: string | null;
  situacao_conferida_em: string | null;
  comprovante_id?: number | null; // comprovante do pagamento informado pelo(a) morador(a)
}

export interface HistoricoDeContas {
  linhas: LinhaHistoricoContas[];
  apartamentos: { id: number; numero: string }[];
  moradores: { id: number; nome: string; saiu: boolean }[];
}

// ---------- Pagamento informado pelo(a) morador(a) ----------

export interface PagamentoInformado {
  id: number;
  apartamento_id: number;
  apartamento_numero: string;
  morador_nome: string;
  referencia: string; // "AAAA-MM"
  tipo: 'mes' | 'internet';
  situacao: 'pendente' | 'confirmado' | 'recusado';
  criado_em: string;
  tem_comprovante: boolean;
  em_aberto: number;
}

// ---------- Chaves Pix (Cobranças → Pix) ----------

export type CobrancaPix = 'mes' | 'internet';
export type TipoPix = 'cpf' | 'cnpj' | 'email' | 'celular' | 'aleatoria' | '';

export interface ChavePix {
  id: number;
  cobranca: CobrancaPix;
  tipo: TipoPix;
  tipo_nome: string; // "E-mail", "CPF"...
  chave: string; // sem pontuação: é o que se copia
  chave_formatada: string; // para ler
  nome: string; // quem recebe
}

export interface ChavePixEntrada {
  cobranca: CobrancaPix;
  tipo: TipoPix;
  chave: string;
  nome: string;
}

// ---------- Acessos e visitas (só o usuário master) ----------

export interface DiaContado {
  data: string; // "AAAA-MM-DD"
  entradas?: number;
  visitas?: number;
  paginas?: number;
}

export interface AcessosEVisitas {
  entradas: {
    hoje: number;
    ultimos_7: number;
    ultimos_30: number;
    total: number;
    desde: string | null;
    por_dia: DiaContado[];
    por_mes: { mes: string; entradas: number }[];
    por_pessoa: { nome: string; login: string | null; apartamento: string | null; administrador: boolean; entradas: number; ultima: string }[];
  };
  visitas: {
    configurado: boolean;
    erro: string | null;
    hosts: { host: string; visitas_hoje: number; visitas_7: number; visitas_30: number; paginas_30: number; por_dia: DiaContado[] }[];
  };
}
