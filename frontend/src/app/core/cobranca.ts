/**
 * Regras da cobrança do mês, usadas em todas as telas.
 *
 * - A cobrança do mês (aluguel + água + condomínio + IPTU) é cobrada exata, com os centavos:
 *   R$ 980,74 é R$ 980,74 (nada é arredondado para cima nem para baixo).
 * - A cobrança tem o nome do mês do aluguel (pago adiantado) e vence no dia 5 desse mês:
 *   a cobrança de dezembro vence em 05/12. Ela leva a água, a internet e o condomínio
 *   do mês anterior (novembro) e o aluguel e o IPTU de dezembro.
 * - A conta de luz continua com o mês da conta da RGE (o consumo).
 */
import { Conta } from './modelos';
import { compararValores } from './ordenacao';

/** O valor exato, em centavos: 980.74 → 980.74. Só tira o "erro de conta" do computador
 *  (0.1 + 0.2 = 0.30000000000000004 vira 0.3); não arredonda o dinheiro. */
export function valorExato(valor: number): number {
  return Math.round(valor * 100) / 100;
}

/**
 * Quanto falta pagar da cobrança do mês: o total menos o que já foi pago.
 * Ex.: total R$ 980,74, aluguel de R$ 900,00 pago → falta R$ 80,74.
 */
export function faltaPagar(total: number, pago: number): number {
  return Math.max(0, valorExato(total - pago));
}

/** "2026-12" → "2026-12-05": a cobrança vence no dia 5 do próprio mês. */
export function vencimentoDoMes(referencia: string): string {
  return `${referencia}-05`;
}

/** O mês de hoje ("AAAA-MM"): em dezembro, a cobrança a fazer é a de dezembro (vence 05/12). */
export function mesDeHoje(): string {
  const hoje = new Date();
  return `${hoje.getFullYear()}-${String(hoje.getMonth() + 1).padStart(2, '0')}`;
}

/** O mês anterior ao de hoje ("AAAA-MM"): em dezembro, a conta de luz a enviar é a de novembro. */
export function mesAnterior(): string {
  const hoje = new Date();
  const data = new Date(hoje.getFullYear(), hoje.getMonth() - 1, 1);
  return `${data.getFullYear()}-${String(data.getMonth() + 1).padStart(2, '0')}`;
}

/**
 * Apartamento vazio no mês: 0 moradores e sem aluguel. A parte dele na água (só a taxa)
 * fica com a administração, então ele não entra nas somas nem nas pendências.
 * (Se tiver aluguel, conta normalmente, mesmo que a pessoa ainda não esteja cadastrada.)
 */
export function apartamentoVazio(pessoas: number | null | undefined, temAluguel: boolean): boolean {
  return !temAluguel && !(pessoas && pessoas > 0);
}

/**
 * Por que uma linha fica fora das somas (ou null se ela conta):
 * - 'vazio': 0 moradores e sem aluguel;
 * - 'sem-morador': sem aluguel e sem nome de Morador(a) (o apartamento da família, o condomínio).
 * Com o nome de um(a) Morador(a), é cobrança de alguém e sempre conta.
 */
export function motivoForaDaSoma(
  pessoas: number | null | undefined,
  temAluguel: boolean,
  temMorador: boolean,
): 'vazio' | 'sem-morador' | null {
  if (temAluguel || temMorador) return null;
  return apartamentoVazio(pessoas, false) ? 'vazio' : 'sem-morador';
}

/** Hoje como "AAAA-MM-DD" (data local). */
export function dataDeHoje(): string {
  const hoje = new Date();
  return `${hoje.getFullYear()}-${String(hoje.getMonth() + 1).padStart(2, '0')}-${String(hoje.getDate()).padStart(2, '0')}`;
}

/** O acesso acaba no dia seguinte à data de saída (a pessoa entra até o próprio dia). */
export function acessoEncerrado(dataSaida: string | null | undefined): boolean {
  return !!dataSaida && dataSaida < dataDeHoje();
}

/**
 * Contas de luz em aberto ou em atraso no site da RGE, para o bloco das Pendências.
 * Por apartamento, em ordem crescente (o condomínio no fim); no mesmo apartamento, do mês
 * mais antigo para o mais novo. "Paga", "Conta mínima" e não conferida ficam de fora.
 */
export function luzNaoPaga<T extends Pick<Conta, 'tipo' | 'referencia' | 'situacao' | 'apartamento_numero'>>(
  contas: readonly T[],
): T[] {
  return contas
    .filter((c) => c.tipo === 'energia' && (c.situacao === 'aberto' || c.situacao === 'atraso'))
    .sort(
      (a, b) =>
        compararValores(a.apartamento_numero ?? '', b.apartamento_numero ?? '') || a.referencia.localeCompare(b.referencia),
    );
}
