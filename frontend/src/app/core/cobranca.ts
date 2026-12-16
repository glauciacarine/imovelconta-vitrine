/**
 * Regras da cobrança do mês, usadas em todas as telas.
 *
 * - A cobrança do mês (aluguel + água + condomínio + IPTU) é cobrada sem os centavos,
 *   sempre arredondando para baixo: R$ 980,74 → R$ 980,00.
 * - A cobrança tem o nome do mês do aluguel (pago adiantado) e vence no dia 5 desse mês:
 *   a cobrança de dezembro vence em 05/12. Ela leva a água, a internet e o condomínio
 *   do mês anterior (novembro) e o aluguel e o IPTU de dezembro.
 * - A conta de luz continua com o mês da conta da RGE (o consumo).
 */

/** Tira os centavos, arredondando para baixo: 980.74 → 980. */
export function semCentavos(valor: number): number {
  // arredonda para o centavo antes, para 980.9999999 (erro de conta) não virar 980
  return Math.floor(Math.round(valor * 100) / 100);
}

/**
 * Quanto falta pagar da cobrança do mês: o total sem centavos menos o que já foi pago.
 * Ex.: total R$ 980,74 (cobrado R$ 980,00), aluguel de R$ 900,00 pago → falta R$ 80,00.
 */
export function faltaPagar(totalSemCentavos: number, pago: number): number {
  // o que foi pago também conta sem os centavos: 980 - 80,74 pagos (água) → falta 900
  return Math.max(0, Math.round((totalSemCentavos - semCentavos(pago)) * 100) / 100);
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
 * - 'sem-morador': sem aluguel e sem nome de Morador(a) (o apartamento de uso próprio, o condomínio).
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
