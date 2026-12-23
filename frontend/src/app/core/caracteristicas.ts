/**
 * Frase com as características do apartamento, a partir do cadastro de medidas:
 * "O apartamento 102 possui 2 quartos, 1 banheiro, 1 cozinha e mede aproximadamente 38,00 m²."
 */

/** Plurais que não seguem a regra simples. */
const PLURAIS: Record<string, string> = {
  'área de serviço': 'áreas de serviço',
  garagem: 'garagens',
  corredor: 'corredores',
  hall: 'halls',
  quintal: 'quintais',
};

/** "quarto" → "quartos"; "área de serviço" → "áreas de serviço" (muda só a primeira palavra). */
export function plural(nome: string): string {
  if (PLURAIS[nome]) return PLURAIS[nome];
  const [primeira, ...resto] = nome.split(' ');
  let p: string;
  if (/[aeiouáéíóúâêôã]$/.test(primeira)) p = primeira + 's';
  else if (primeira.endsWith('m')) p = primeira.slice(0, -1) + 'ns';
  else if (/[rz]$/.test(primeira)) p = primeira + 'es';
  else if (primeira.endsWith('al')) p = primeira.slice(0, -2) + 'ais';
  else if (primeira.endsWith('s')) p = primeira;
  else p = primeira + 's';
  return [p, ...resto].join(' ');
}

/**
 * "Quarto 1" e "Quarto 2" → 2 quartos; "Sala e cozinha" ou "Sala/cozinha" → 1 sala e 1 cozinha.
 * Os nomes ficam na ordem em que aparecem no cadastro.
 */
export function contarComodos(nomes: readonly string[]): { nome: string; quantidade: number }[] {
  const contagem = new Map<string, number>();
  for (const nome of nomes) {
    for (const parte of nome.split(/\s*(?:\/|\+|,|\se\s)\s*/i)) {
      const base = parte
        .trim()
        .replace(/\s*(?:n[ºo°.]?\s*)?\d+$/i, '') // "Quarto 2", "Quarto nº 2"
        .replace(/\s+/g, ' ')
        .toLowerCase();
      if (!base) continue;
      contagem.set(base, (contagem.get(base) ?? 0) + 1);
    }
  }
  return [...contagem].map(([nome, quantidade]) => ({ nome, quantidade }));
}

/** 38 → "38,00"; 41.5 → "41,50": sempre 2 casas depois da vírgula. */
export function areaBr(area: number): string {
  return area.toFixed(2).replace('.', ',');
}

function juntar(itens: string[]): string {
  return itens.length < 2 ? (itens[0] ?? '') : `${itens.slice(0, -1).join(', ')} e ${itens[itens.length - 1]}`;
}

/** null quando não há nada cadastrado (a frase não aparece). */
export function frasesDasCaracteristicas(
  numero: string,
  comodos: readonly { nome: string }[] | undefined,
  area: number | null | undefined,
): string | null {
  const itens = contarComodos((comodos ?? []).map((c) => c.nome)).map(
    ({ nome, quantidade }) => `${quantidade} ${quantidade > 1 ? plural(nome) : nome}`,
  );
  const temArea = area !== null && area !== undefined && area > 0;
  if (!itens.length && !temArea) return null;
  const medida = temArea ? `mede aproximadamente ${areaBr(area!)} m²` : '';
  if (!itens.length) return `O apartamento ${numero} ${medida}.`;
  if (!temArea) return `O apartamento ${numero} possui ${juntar(itens)}.`;
  return `O apartamento ${numero} possui ${itens.join(', ')} e ${medida}.`;
}
