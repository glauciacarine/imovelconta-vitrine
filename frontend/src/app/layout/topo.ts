import { ChangeDetectionStrategy, Component, ElementRef, computed, effect, inject, signal, untracked } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterLink, RouterLinkActive } from '@angular/router';
import { filter, map } from 'rxjs';

import { Logotipo } from '../compartilhado/logotipo';
import { AuthService } from '../core/auth.service';
import { Dialogo } from '../core/dialogo.service';
import { PedidosSenhaService } from '../core/pedidos-senha.service';
import { Visualizacao } from '../core/visualizacao.service';

type Grupo = 'cobrancas' | 'apartamentos' | 'cadastros';

/** Páginas de cada grupo do menu do administrador. */
const PAGINAS: Record<Grupo, string[]> = {
  cobrancas: ['/admin/contas', '/admin/historico', '/admin/pix'],
  apartamentos: ['/admin/apartamentos', '/admin/apartamentos-valores', '/admin/apartamentos-medidas',
    '/admin/apartamentos-itens'],
  cadastros: ['/admin/moradores', '/admin/moradores-antigos', '/admin/wifi', '/admin/predio', '/admin/administradores'],
};

/**
 * Barra do topo: logotipo e menu, que muda conforme quem está logado.
 * O menu do administrador fica agrupado: Painel · Cobranças ▾ · Cadastros ▾ · Avisos.
 * No "Ver painel" de um(a) morador(a), o menu é o dessa pessoa.
 */
@Component({
  selector: 'app-topo',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, RouterLinkActive, Logotipo],
  templateUrl: './topo.html',
  host: { '(document:click)': 'cliqueFora($event)', '(document:keydown.escape)': 'aberto.set(null)' },
})
export class Topo {
  protected readonly auth = inject(AuthService);
  protected readonly pedidos = inject(PedidosSenhaService);
  protected readonly visualizacao = inject(Visualizacao);
  private readonly dialogo = inject(Dialogo);
  private readonly router = inject(Router);
  private readonly elemento = inject(ElementRef<HTMLElement>);

  /** Qual submenu está aberto. */
  protected readonly aberto = signal<Grupo | null>(null);

  private readonly url = toSignal(
    this.router.events.pipe(
      filter((e): e is NavigationEnd => e instanceof NavigationEnd),
      map((e) => e.urlAfterRedirects),
    ),
    { initialValue: this.router.url },
  );

  /** O grupo da página atual fica marcado no menu. */
  protected readonly grupoAtivo = computed<Grupo | null>(() => {
    const url = this.url();
    return (Object.keys(PAGINAS) as Grupo[]).find((g) => PAGINAS[g].some((p) => url === p || url.startsWith(p + '/') || url.startsWith(p + '?'))) ?? null;
  });

  constructor() {
    // Quando o administrador entra, busca os pedidos de senha para mostrar no menu
    effect(() => {
      if (this.auth.administradora() && !this.auth.precisaTrocarSenha()) {
        untracked(() => this.pedidos.carregar());
      }
    });
    // Mudou de página: fecha o submenu
    effect(() => {
      this.url();
      untracked(() => this.aberto.set(null));
    });
  }

  alternar(grupo: Grupo): void {
    this.aberto.update((atual) => (atual === grupo ? null : grupo));
  }

  cliqueFora(evento: Event): void {
    if (this.aberto() && !this.elemento.nativeElement.contains(evento.target as Node)) {
      this.aberto.set(null);
    }
  }

  /** "Trocar senha" e "Sair" no "Ver painel": aparecem como para a pessoa, mas não mexem no login de ninguém. */
  soVisualizacao(explicacao: string): void {
    this.dialogo.informar(`Só visualização: ${explicacao}.`);
  }

  sair(): void {
    this.pedidos.limpar();
    this.auth.sair().subscribe({
      complete: () => this.router.navigate(['/login']),
      error: () => this.router.navigate(['/login']),
    });
  }
}
