import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { OrdenacaoDeColunas } from '../core/ordenacao';

/**
 * Título de coluna clicável que ordena a tabela.
 * Uso: <th><app-coluna-ordenavel rotulo="Número" campo="numero" [ordenacao]="ordem" /></th>
 */
@Component({
  selector: 'app-coluna-ordenavel',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <button
      type="button"
      class="ordenar"
      [class.ordenar--ativa]="ativa()"
      [title]="'Ordenar por ' + rotulo().toLowerCase()"
      (click)="ordenacao().alternar(campo())"
    >
      {{ rotulo() }}
      <span class="ordenar__seta" aria-hidden="true">{{ seta() }}</span>
    </button>
  `,
})
export class ColunaOrdenavel {
  readonly rotulo = input.required<string>();
  readonly campo = input.required<string>();
  readonly ordenacao = input.required<OrdenacaoDeColunas>();

  protected readonly ativa = computed(() => this.ordenacao().campo() === this.campo());
  protected readonly seta = computed(() => {
    if (!this.ativa()) return '↕';
    return this.ordenacao().direcao() === 'asc' ? '▲' : '▼';
  });
}
