import { Injectable, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router } from '@angular/router';
import { filter, map } from 'rxjs';

/** O id da pessoa, quando o endereço é de uma página dela aberta pela administração. */
export function pessoaVisualizada(url: string): string | null {
  return /^\/admin\/moradores\/(\d+)\/(?:painel|historico|itens)(?:[?#]|$)/.exec(url)?.[1] ?? null;
}

/**
 * "Ver painel": a administração vendo o site como o(a) morador(a) vê.
 * O login não muda. O menu e as páginas ficam iguais aos da pessoa, e nada é enviado em nome dela.
 */
@Injectable({ providedIn: 'root' })
export class Visualizacao {
  private readonly router = inject(Router);

  private readonly url = toSignal(
    this.router.events.pipe(
      filter((e): e is NavigationEnd => e instanceof NavigationEnd),
      map((e) => e.urlAfterRedirects),
    ),
    { initialValue: this.router.url },
  );

  /** De quem é a página aberta (null = uso normal do site). */
  readonly id = computed(() => pessoaVisualizada(this.url()));

  /** Nome da pessoa, para a faixa do topo. Quem preenche é a página, quando os dados chegam. */
  readonly nome = signal<string | null>(null);
}
