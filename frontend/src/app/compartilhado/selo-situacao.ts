import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { DataBrPipe, DataHoraPipe } from '../core/formatos';

/**
 * Selo com a situação da conta de luz ou de água na concessionária, como os
 * scripts de automação encontraram no site: Paga, Em aberto, Em atraso ou Conta mínima.
 */
@Component({
  selector: 'app-selo-situacao',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DataBrPipe],
  template: `
    @switch (situacao()) {
      @case ('paga') {
        <span class="etiqueta etiqueta--sucesso" [title]="dica()">
          Paga{{ pagaEm() ? ' em ' + (pagaEm() | dataBr) : '' }}
        </span>
      }
      @case ('aberto') {
        <span class="etiqueta etiqueta--alerta" [title]="dica()">Em aberto</span>
      }
      @case ('atraso') {
        <span class="etiqueta etiqueta--erro" [title]="dica()">Em atraso</span>
      }
      @case ('minima') {
        <span class="etiqueta etiqueta--neutra" [title]="dica()">Conta mínima</span>
      }
      @default {
        @if (mostrarVazio()) {
          <span class="etiqueta etiqueta--neutra" title="Ainda não conferida no site da concessionária">Não conferida</span>
        }
      }
    }
  `,
  styles: `:host { display: inline; }`,
})
export class SeloSituacao {
  readonly situacao = input<string | null | undefined>(null);
  readonly pagaEm = input<string | null | undefined>(null);
  readonly conferidaEm = input<string | null | undefined>(null);
  /** Mostra "Não conferida" quando ainda não há situação (só para a administração). */
  readonly mostrarVazio = input(false);

  private readonly dataHora = new DataHoraPipe();
  protected readonly dica = computed(() => {
    const quando = this.conferidaEm();
    return quando ? `Conferido no site da concessionária em ${this.dataHora.transform(quando)}` : '';
  });
}
