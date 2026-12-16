import { ChangeDetectionStrategy, Component, ElementRef, effect, inject, viewChild } from '@angular/core';

import { Dialogo } from '../core/dialogo.service';

/** Desenha a janela de confirmação e os avisos do canto (fica uma vez só, no app). */
@Component({
  selector: 'app-dialogos',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (dialogo.pergunta(); as pergunta) {
      <div class="janela-fundo" (click)="pergunta.responder(false)">
        <div class="janela" role="alertdialog" aria-modal="true" aria-labelledby="janela-texto"
             (click)="$event.stopPropagation()" (keydown.escape)="pergunta.responder(false)">
          <p id="janela-texto" class="janela__texto">{{ pergunta.mensagem }}</p>
          <div class="janela__botoes">
            <button type="button" class="botao botao--contorno" (click)="pergunta.responder(false)">Cancelar</button>
            <button #confirmar type="button" class="botao" [class.botao--perigo-cheio]="pergunta.perigo"
                    (click)="pergunta.responder(true)">{{ pergunta.botao }}</button>
          </div>
        </div>
      </div>
    }

    <div class="avisos-flutuantes" aria-live="polite">
      @for (aviso of dialogo.avisos(); track aviso.id) {
        <div class="aviso-flutuante" [class.aviso-flutuante--erro]="aviso.tipo === 'erro'">
          {{ aviso.tipo === 'sucesso' ? '✓ ' : '' }}{{ aviso.texto }}
        </div>
      }
    </div>
  `,
})
export class Dialogos {
  protected readonly dialogo = inject(Dialogo);
  private readonly botaoConfirmar = viewChild<ElementRef<HTMLButtonElement>>('confirmar');

  constructor() {
    // Abriu a pergunta: o foco vai para o botão de confirmar (Enter confirma, Esc cancela)
    effect(() => this.botaoConfirmar()?.nativeElement.focus());
  }
}
