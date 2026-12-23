import { ChangeDetectionStrategy, Component, ElementRef, input, output, viewChild } from '@angular/core';

import { Icone } from './icone';

/**
 * Botão com o desenho de um calendário, ao lado do "Marcar paga".
 * Clicou: abre o calendário; escolheu o dia: marca paga com aquela data.
 */
@Component({
  selector: 'app-pagar-com-data',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icone],
  template: `
    <span class="pagar-com-data">
      <button type="button" class="botao botao--pequeno botao--contorno botao--icone"
              [title]="'Marcar paga escolhendo a data do pagamento'"
              [attr.aria-label]="rotulo() || 'Marcar paga escolhendo a data do pagamento'" (click)="abrir()">
        <app-icone nome="calendario" />
      </button>
      <input #campo type="date" class="pagar-com-data__campo" tabindex="-1" aria-hidden="true"
             (change)="escolheu(campo)" />
    </span>
  `,
})
export class PagarComData {
  readonly rotulo = input<string>('');
  /** A data escolhida, "AAAA-MM-DD". */
  readonly data = output<string>();
  private readonly campo = viewChild.required<ElementRef<HTMLInputElement>>('campo');

  protected abrir(): void {
    const campo = this.campo().nativeElement;
    campo.value = '';
    try {
      campo.showPicker();
    } catch {
      campo.focus();
      campo.click();
    }
  }

  protected escolheu(campo: HTMLInputElement): void {
    if (campo.value) this.data.emit(campo.value);
    campo.value = '';
  }
}
