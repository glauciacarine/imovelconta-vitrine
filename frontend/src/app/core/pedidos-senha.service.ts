import { Injectable, computed, inject, signal } from '@angular/core';
import { Observable, tap } from 'rxjs';

import { ApiService } from './api.service';
import { PedidoDeSenha, SenhaProvisoria } from './modelos';

/**
 * Pedidos de nova senha que ainda não foram atendidos.
 * Fica num serviço (e não numa tela) porque o menu mostra a quantidade
 * e a tela de Moradores(as) mostra a lista: os dois leem o mesmo signal.
 */
@Injectable({ providedIn: 'root' })
export class PedidosSenhaService {
  private readonly api = inject(ApiService);

  private readonly lista = signal<PedidoDeSenha[]>([]);
  readonly pendentes = this.lista.asReadonly();
  readonly quantidade = computed(() => this.lista().length);

  carregar(): void {
    this.api.listarPedidosDeSenha().subscribe({
      next: (pedidos) => this.lista.set(pedidos),
      error: () => this.lista.set([]),
    });
  }

  /** Gera a senha provisória da pessoa; os pedidos dela somem da lista. */
  gerarSenhaProvisoria(usuarioId: number): Observable<SenhaProvisoria> {
    return this.api
      .gerarSenhaProvisoria(usuarioId)
      .pipe(tap(() => this.lista.update((l) => l.filter((p) => p.usuario_id !== usuarioId))));
  }

  descartar(pedido: PedidoDeSenha): Observable<unknown> {
    return this.api
      .descartarPedidoDeSenha(pedido.id)
      .pipe(tap(() => this.lista.update((l) => l.filter((p) => p.id !== pedido.id))));
  }

  /** Ao sair do sistema, não deixa a lista de uma sessão para outra. */
  limpar(): void {
    this.lista.set([]);
  }
}
