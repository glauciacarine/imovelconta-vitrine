import { ChangeDetectionStrategy, Component, input, signal } from '@angular/core';

/** Caixa que mostra a senha provisória recém-criada, com botão para copiar. */
@Component({
  selector: 'app-senha-gerada',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="aviso aviso--sucesso senha-gerada">
      <div>
        Senha provisória de <strong>{{ nome() }}</strong>:
        <code class="senha-gerada__senha">{{ senha() }}</code>
      </div>
      <button type="button" class="botao botao--pequeno botao--contorno" (click)="copiar()">
        {{ copiada() ? 'Copiada!' : 'Copiar' }}
      </button>
      <div class="dica senha-gerada__dica">
        Passe esta senha para a pessoa agora: ela não vai aparecer de novo.
        No primeiro acesso, o sistema vai pedir que ela crie uma senha própria.
      </div>
    </div>
  `,
})
export class SenhaGerada {
  readonly nome = input.required<string>();
  readonly senha = input.required<string>();

  protected readonly copiada = signal(false);

  copiar(): void {
    navigator.clipboard.writeText(this.senha()).then(() => {
      this.copiada.set(true);
      setTimeout(() => this.copiada.set(false), 2000);
    });
  }
}
