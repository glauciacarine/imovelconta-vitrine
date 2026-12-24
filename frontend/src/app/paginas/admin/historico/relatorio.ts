import { apartamentoVazio, faltaPagar, valorExato, vencimentoDoMes } from '../../../core/cobranca';
import { Conta, TIPOS_COBRANCA_DO_MES } from '../../../core/modelos';

/**
 * Monta o histórico (por apartamento ou por mês) a partir das contas lançadas.
 * Fica separado da tela para poder ser testado e usado também na planilha.
 */

/**
 * Colunas da cobrança do mês, na ordem da planilha de controle.
 * A internet tem coluna e total separados; a luz não entra (é só o PDF).
 */
export const COLUNAS = ['aluguel', 'agua', 'condominio', 'iptu'] as const;
export type Coluna = (typeof COLUNAS)[number];
type Tipo = Coluna | 'internet';

export const NOME_COLUNA: Record<Coluna, string> = {
  aluguel: 'Aluguel',
  agua: 'Água',
  condominio: 'Condomínio',
  iptu: 'IPTU',
};
const ORDEM_TIPOS: Tipo[] = [...COLUNAS, 'internet'];

export interface Linha {
  rotulo: string; // o mês ("2026-12") ou o apartamento ("101")
  morador: string | null; // quem morava (guardado em cada cobrança); "Ana / Bia" se mudou no mês
  apto: string | null; // o apartamento (útil no histórico de um(a) Morador(a))
  valores: Partial<Record<Coluna, number>>;
  total: number; // cobrança do mês, exata (a internet fica fora)
  pago: number;
  emAberto: number;
  internet: number | null; // cobrada separada
  internetAberto: number;
  pessoas: number | null; // moradores no mês (da cobrança da água)
  vazio: boolean; // fora das somas: aparece, mas não é cobrança de ninguém (veja motivoFora)
  motivoFora: 'vazio' | 'sem-morador' | null; // 0 moradores e sem aluguel / sem aluguel e sem nome (205, Cond)
  luzId: number | null; // conta de luz do mês/apartamento, para abrir o PDF
}

export type Situacao = 'paga' | 'aberta' | 'vencida';

export interface Detalhe {
  rotulo: string; // mês ou apartamento, como na linha
  tipo: 'mes' | 'internet'; // a cobrança do mês (aluguel + taxas) ou a internet
  conta: string; // "Aluguel + taxas" ou "Internet"
  vencimento: string | null;
  valor: number;
  situacao: Situacao;
  pagaEm: string | null;
  falta: number; // quanto falta pagar (0 se paga)
}

export interface Relatorio {
  linhas: Linha[];
  colunas: Coluna[]; // só as que têm algum valor, para a tabela não ficar larga à toa
  totais: Partial<Record<Coluna, number>>;
  total: number; // cobranças do mês, exatas
  pago: number;
  emAberto: number;
  internet: number; // total separado da internet
  internetPago: number;
  internetAberto: number;
  temInternet: boolean;
  detalhes: Detalhe[];
}

/** Hoje em "AAAA-MM-DD", no horário do computador (e não em UTC). */
export function hojeIso(): string {
  const hoje = new Date();
  const mes = String(hoje.getMonth() + 1).padStart(2, '0');
  const dia = String(hoje.getDate()).padStart(2, '0');
  return `${hoje.getFullYear()}-${mes}-${dia}`;
}

/** Soma em centavos, para não acumular erro de arredondamento (0,1 + 0,2...). */
function somar(a: number, b: number): number {
  return Math.round(a * 100 + b * 100) / 100;
}

const ordem = new Intl.Collator('pt-BR', { numeric: true, sensitivity: 'base' });

/**
 * @param porApartamento true: uma linha por mês (histórico de um apartamento).
 *                       false: uma linha por apartamento (um mês).
 * @param filtro escolhe as contas e cobranças que entram.
 */
export function montarRelatorio(
  contas: readonly Conta[],
  porApartamento: boolean,
  filtro: { apartamento?: string; mes?: string; de?: string; ate?: string; morador?: string },
  hoje = hojeIso(),
): Relatorio {
  const dentroDoPeriodo = (referencia: string) =>
    (!filtro.mes || referencia === filtro.mes) &&
    (!filtro.de || referencia >= filtro.de) &&
    (!filtro.ate || referencia <= filtro.ate);
  const doApartamento = (numero: string | null) => !filtro.apartamento || numero === filtro.apartamento;
  const doMorador = (nome: string | null | undefined) => !filtro.morador || nome === filtro.morador;
  const nomes = new Map<Linha, Set<string>>();
  const aptos = new Map<Linha, Set<string>>();

  const linhas = new Map<string, Linha>();
  // Cobrança do mês (aluguel + água + condomínio + IPTU): soma e pago, para tirar os centavos no fim
  const somaMes = new Map<Linha, number>();
  const pagoMes = new Map<Linha, number>();
  // Moradores no mês, guardados na cobrança da água (para saber se o apartamento estava vazio)
  const pessoas = new Map<Linha, number | null>();
  // Partes da cobrança do mês ainda não pagas (para o "em aberto")
  const abertas = new Map<Linha, Set<Coluna>>();
  const linha = (rotulo: string): Linha => {
    let atual = linhas.get(rotulo);
    if (!atual) {
      atual = {
        rotulo, morador: null, apto: null, valores: {}, total: 0, pago: 0, emAberto: 0,
        internet: null, internetAberto: 0, pessoas: null, vazio: false, motivoFora: null, luzId: null,
      };
      linhas.set(rotulo, atual);
    }
    return atual;
  };
  // Cada cobrança, para juntar no fim: a do mês (aluguel + taxas) numa linha e a internet em outra
  const partes: { rotulo: string; tipo: Tipo; vencimento: string | null; valor: number; paga: boolean; pagaEm: string | null }[] = [];

  for (const conta of contas) {
    if (!dentroDoPeriodo(conta.referencia)) continue;

    if (conta.tipo === 'energia') {
      // Luz: não tem valor no sistema, só o PDF do apartamento (e não tem nome de morador(a))
      if (filtro.morador) continue;
      if (!conta.apartamento_numero || !doApartamento(conta.apartamento_numero)) continue;
      linha(porApartamento ? conta.referencia : conta.apartamento_numero).luzId = conta.id;
      continue;
    }

    const tipo = conta.tipo as Tipo;
    if (!ORDEM_TIPOS.includes(tipo)) continue;

    for (const cobranca of conta.cobrancas) {
      if (!doApartamento(cobranca.apartamento_numero) || !doMorador(cobranca.morador_nome)) continue;
      const rotulo = porApartamento ? conta.referencia : cobranca.apartamento_numero;
      const atual = linha(rotulo);
      if (cobranca.morador_nome) {
        if (!nomes.has(atual)) nomes.set(atual, new Set());
        nomes.get(atual)!.add(cobranca.morador_nome);
      }
      if (!aptos.has(atual)) aptos.set(atual, new Set());
      aptos.get(atual)!.add(cobranca.apartamento_numero);
      if (tipo === 'internet') {
        // internet: cobrada separada, com centavos, fora da soma da cobrança do mês
        atual.internet = somar(atual.internet ?? 0, cobranca.valor);
        if (!cobranca.paga) atual.internetAberto = somar(atual.internetAberto, cobranca.valor);
      } else {
        atual.valores[tipo] = somar(atual.valores[tipo] ?? 0, cobranca.valor);
        if (tipo === 'agua') {
          pessoas.set(atual, cobranca.qtd_moradores);
          atual.pessoas = cobranca.qtd_moradores;
        }
        somaMes.set(atual, somar(somaMes.get(atual) ?? 0, cobranca.valor));
        if (cobranca.paga) pagoMes.set(atual, somar(pagoMes.get(atual) ?? 0, cobranca.valor));
        else {
          if (!abertas.has(atual)) abertas.set(atual, new Set());
          abertas.get(atual)!.add(tipo);
        }
      }

      // A água vence junto com a cobrança do mês (dia 5), e não na data da Corsan
      const vencimento = tipo === 'agua' ? vencimentoDoMes(conta.referencia) : conta.vencimento;
      partes.push({ rotulo, tipo, vencimento, valor: cobranca.valor, paga: cobranca.paga, pagaEm: cobranca.paga_em });
    }
  }

  // A cobrança do mês entra exata, com os centavos
  for (const [linhaMes, soma] of somaMes) {
    linhaMes.total = valorExato(soma);
    linhaMes.emAberto = faltaPagar(linhaMes.total, pagoMes.get(linhaMes) ?? 0);
    linhaMes.pago = somar(linhaMes.total, -linhaMes.emAberto);
  }
  for (const [l, conjunto] of nomes) l.morador = [...conjunto].join(' / ');
  for (const [l, conjunto] of aptos) l.apto = [...conjunto].sort((a, b) => ordem.compare(a, b)).join(' / ');
  // Cada parte aparece exata; a água fica com o que sobra da cobrança do mês,
  // para as partes sempre fecharem com o total (980,74 → aluguel 900 + água 80,74)
  for (const linhaMes of somaMes.keys()) {
    let outras = 0;
    for (const coluna of COLUNAS) {
      const valor = linhaMes.valores[coluna];
      if (coluna === 'agua' || valor === undefined) continue;
      linhaMes.valores[coluna] = valorExato(valor);
      outras = somar(outras, linhaMes.valores[coluna]!);
    }
    if (linhaMes.valores.agua !== undefined) {
      linhaMes.valores.agua = Math.max(0, somar(linhaMes.total, -outras));
    }
    // Em aberto = as partes ainda não pagas
    let aberto = 0;
    for (const coluna of abertas.get(linhaMes) ?? []) aberto = somar(aberto, linhaMes.valores[coluna] ?? 0);
    linhaMes.emAberto = Math.min(aberto, linhaMes.total);
    linhaMes.pago = somar(linhaMes.total, -linhaMes.emAberto);
  }
  for (const [linhaMes, qtd] of pessoas) {
    // com o nome de um(a) Morador(a), é cobrança de alguém: nunca fica fora
    if (!linhaMes.morador && apartamentoVazio(qtd, linhaMes.valores.aluguel !== undefined)) {
      linhaMes.vazio = true;
      linhaMes.motivoFora = 'vazio';
    }
  }
  // Sem aluguel e sem nome de Morador(a) (o apartamento da família, o condomínio): fora das somas.
  // No histórico de uma pessoa, tudo é dela.
  if (!filtro.morador) {
    for (const l of linhas.values()) {
      if (!l.vazio && l.valores.aluguel === undefined && !l.morador && (somaMes.has(l) || l.internet !== null)) {
        l.vazio = true;
        l.motivoFora = 'sem-morador';
      }
    }
  }

  // Duas linhas por apartamento (ou por mês): a cobrança do mês (aluguel + taxas) e a internet
  const detalhes: Detalhe[] = [];
  const juntar = (rotulo: string, tipo: 'mes' | 'internet', lista: typeof partes, valor: number, falta: number) => {
    if (!lista.length) return;
    const vencimentos = lista.map((p) => p.vencimento).filter((v): v is string => !!v).sort();
    const vencimento = vencimentos[vencimentos.length - 1] ?? null;
    const pagas = lista.map((p) => p.pagaEm).filter((v): v is string => !!v).sort();
    let situacao: Situacao = 'paga';
    if (falta > 0) situacao = vencimento && vencimento < hoje ? 'vencida' : 'aberta';
    detalhes.push({
      rotulo,
      tipo,
      conta: tipo === 'mes' ? 'Aluguel + taxas' : 'Internet',
      vencimento,
      valor,
      situacao,
      pagaEm: situacao === 'paga' ? (pagas[pagas.length - 1] ?? null) : null,
      falta,
    });
  };
  for (const [rotulo, l] of linhas) {
    const doRotulo = partes.filter((p) => p.rotulo === rotulo);
    juntar(rotulo, 'mes', doRotulo.filter((p) => p.tipo !== 'internet'), l.total, l.emAberto);
    juntar(rotulo, 'internet', doRotulo.filter((p) => p.tipo === 'internet'), l.internet ?? 0, l.internetAberto);
  }

  // Meses do mais antigo para o mais novo; apartamentos em ordem (101, 102... Cond)
  const comparar = (a: string, b: string) => ordem.compare(a, b);
  const ordenadas = [...linhas.values()].sort((a, b) => comparar(a.rotulo, b.rotulo));
  detalhes.sort((a, b) => comparar(a.rotulo, b.rotulo) || (a.tipo === 'mes' ? -1 : 1));

  // As somas ficam exatas e sem as linhas fora da soma (vazio, família, condomínio)
  const cobradas = ordenadas.filter((l) => !l.vazio);
  const totais: Partial<Record<Coluna, number>> = {};
  for (const l of cobradas) {
    for (const coluna of COLUNAS) {
      const valor = l.valores[coluna];
      if (valor !== undefined) totais[coluna] = somar(totais[coluna] ?? 0, valor);
    }
  }
  for (const coluna of COLUNAS) {
    if (totais[coluna] !== undefined) totais[coluna] = valorExato(totais[coluna]!);
  }
  const soma = (valor: (l: Linha) => number) => valorExato(cobradas.reduce((s, l) => somar(s, valor(l)), 0));
  const vazias = new Set(ordenadas.filter((l) => l.vazio).map((l) => l.rotulo));

  return {
    linhas: ordenadas,
    colunas: COLUNAS.filter((c) => ordenadas.some((l) => l.valores[c] !== undefined)),
    totais,
    total: soma((l) => l.total),
    pago: soma((l) => l.pago),
    emAberto: soma((l) => l.emAberto),
    internet: soma((l) => l.internet ?? 0),
    internetPago: soma((l) => somar(l.internet ?? 0, -l.internetAberto)),
    internetAberto: soma((l) => l.internetAberto),
    temInternet: ordenadas.some((l) => l.internet !== null),
    detalhes: detalhes.filter((d) => !vazias.has(d.rotulo)), // vazio não é cobrança de ninguém
  };
}

// ---------- Planilha (CSV que abre direto no Excel) ----------

const MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];

/** "2026-12" → "dez/2026". */
export function mesCurto(referencia: string): string {
  const [ano, mes] = referencia.split('-');
  return `${MESES[Number(mes) - 1] ?? mes}/${ano}`;
}

/** "2026-12-10" → "10/12/2026". */
export function dataBr(valor: string | null): string {
  if (!valor) return '';
  const [ano, mes, dia] = valor.slice(0, 10).split('-');
  return `${dia}/${mes}/${ano}`;
}

/** 1234.5 → "1234,50": número que o Excel em português entende e soma. */
function numeroExcel(valor: number | undefined): string {
  return valor === undefined ? '' : valor.toFixed(2).replace('.', ',');
}

/** Põe aspas quando o texto tem ; ou aspas, e impede fórmulas (texto começando com = + - @). */
function celula(texto: string): string {
  let limpo = texto;
  if (/^[=+\-@]/.test(limpo)) limpo = "'" + limpo;
  return /[;"\n]/.test(limpo) ? `"${limpo.replace(/"/g, '""')}"` : limpo;
}

const NOME_SITUACAO: Record<Situacao, string> = { paga: 'Paga', aberta: 'Em aberto', vencida: 'Vencida' };

/**
 * CSV separado por ";" com vírgula nos centavos: o padrão do Excel no Brasil.
 * Começa com o BOM (﻿) para os acentos aparecerem certos.
 */
export function gerarCsv(
  relatorio: Relatorio,
  porApartamento: boolean,
  cabecalho: string[],
  porMorador = false,
): string {
  const rotulo = porApartamento ? 'Mês' : 'Apto';
  const extra = porMorador ? 'Apto' : 'Morador(a)';
  const valorExtra = (l: Linha) => (porMorador ? l.apto : l.morador) ?? '';
  const formatarRotulo = (r: string) => (porApartamento ? mesCurto(r) : r);
  const linhas: string[][] = cabecalho.map((texto) => [texto]);
  linhas.push([]);

  const internet = relatorio.temInternet ? ['Internet', 'Internet em aberto'] : [];
  linhas.push([
    rotulo, extra, ...relatorio.colunas.map((c) => NOME_COLUNA[c]),
    'Cobrança do mês', 'Pago', 'Em aberto', ...internet, 'Conta de luz',
  ]);
  for (const l of relatorio.linhas) {
    linhas.push([
      formatarRotulo(l.rotulo),
      valorExtra(l),
      ...relatorio.colunas.map((c) => numeroExcel(l.valores[c])),
      numeroExcel(l.total),
      numeroExcel(l.pago),
      numeroExcel(l.emAberto),
      ...(relatorio.temInternet ? [numeroExcel(l.internet ?? undefined), numeroExcel(l.internetAberto)] : []),
      l.luzId ? 'Enviada' : '',
    ]);
  }
  linhas.push([
    'Total',
    '',
    ...relatorio.colunas.map((c) => numeroExcel(relatorio.totais[c])),
    numeroExcel(relatorio.total),
    numeroExcel(relatorio.pago),
    numeroExcel(relatorio.emAberto),
    ...(relatorio.temInternet ? [numeroExcel(relatorio.internet), numeroExcel(relatorio.internetAberto)] : []),
    '',
  ]);

  linhas.push([]);
  linhas.push(['Cobranças']);
  linhas.push([rotulo, 'Conta', 'Vencimento', 'Valor', 'Situação', 'Paga em', 'Falta pagar']);
  for (const d of relatorio.detalhes) {
    linhas.push([
      formatarRotulo(d.rotulo),
      d.conta,
      d.vencimento ? 'até ' + dataBr(d.vencimento) : '',
      numeroExcel(d.valor),
      NOME_SITUACAO[d.situacao],
      dataBr(d.pagaEm),
      d.falta ? numeroExcel(d.falta) : '',
    ]);
  }

  return '﻿' + linhas.map((l) => l.map(celula).join(';')).join('\r\n') + '\r\n';
}
