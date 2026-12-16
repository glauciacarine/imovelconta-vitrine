import { Signal, WritableSignal, signal } from '@angular/core';

export type Direcao = 'asc' | 'desc';
export type Valor = string | number | null | undefined;

// Compara textos sem diferenciar acentos/maiúsculas ("Ângela" junto de "Ana")
// e com números como números ("101" < "205" < "Cond").
const comparador = new Intl.Collator('pt-BR', { sensitivity: 'base', numeric: true });

function vazio(valor: Valor): boolean {
  return valor === null || valor === undefined || valor === '';
}

export function compararValores(a: string | number, b: string | number): number {
  if (typeof a === 'number' && typeof b === 'number') {
    return a - b;
  }
  return comparador.compare(String(a), String(b));
}

/**
 * Ordena uma lista pela coluna escolhida.
 * Campos vazios ficam sempre no fim. Entre valores iguais, mantém a ordem original.
 */
export function ordenarLista<T>(lista: readonly T[], chave: (item: T) => Valor, direcao: Direcao): T[] {
  const comValor = lista.filter((item) => !vazio(chave(item)));
  const vazios = lista.filter((item) => vazio(chave(item)));
  const sinal = direcao === 'asc' ? 1 : -1;
  comValor.sort((a, b) => sinal * compararValores(chave(a) as string | number, chave(b) as string | number));
  return [...comValor, ...vazios];
}

/** O que o título de coluna (ColunaOrdenavel) precisa saber da ordenação. */
export interface OrdenacaoDeColunas {
  readonly campo: Signal<string>;
  readonly direcao: Signal<Direcao>;
  alternar(campo: string): void;
}

/**
 * Ordenação de uma tabela, guardada no navegador (localStorage).
 * Assim a tabela continua na mesma ordem quando a pessoa volta à página.
 */
export class Ordenacao<C extends string> implements OrdenacaoDeColunas {
  private readonly campoAtual: WritableSignal<C>;
  private readonly direcaoAtual: WritableSignal<Direcao>;

  readonly campo: Signal<C>;
  readonly direcao: Signal<Direcao>;

  constructor(
    private readonly nome: string,
    private readonly campos: readonly C[],
    padrao: C,
  ) {
    const salva = this.ler();
    this.campoAtual = signal<C>(salva && campos.includes(salva.campo as C) ? (salva.campo as C) : padrao);
    this.direcaoAtual = signal<Direcao>(salva?.direcao === 'desc' ? 'desc' : 'asc');
    this.campo = this.campoAtual.asReadonly();
    this.direcao = this.direcaoAtual.asReadonly();
  }

  /** Clicar na coluna que já ordena inverte a direção; outra coluna começa crescente. */
  alternar(campo: C): void {
    if (this.campoAtual() === campo) {
      this.direcaoAtual.update((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      this.campoAtual.set(campo);
      this.direcaoAtual.set('asc');
    }
    this.salvar();
  }

  /** Lê os signals: usada dentro de um computed(), reordena sozinha quando algo muda. */
  ordenar<T>(lista: readonly T[], chaves: Record<C, (item: T) => Valor>): T[] {
    return ordenarLista(lista, chaves[this.campoAtual()], this.direcaoAtual());
  }

  private ler(): { campo: string; direcao: string } | null {
    try {
      return JSON.parse(localStorage.getItem(`ordem_${this.nome}`) ?? 'null');
    } catch {
      return null;
    }
  }

  private salvar(): void {
    try {
      localStorage.setItem(
        `ordem_${this.nome}`,
        JSON.stringify({ campo: this.campoAtual(), direcao: this.direcaoAtual() }),
      );
    } catch {
      // Navegador sem localStorage (ex.: modo privativo): só não guarda a preferência
    }
  }
}
