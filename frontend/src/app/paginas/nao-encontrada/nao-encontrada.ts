import { ChangeDetectionStrategy, Component } from '@angular/core';
import { RouterLink } from '@angular/router';

@Component({
  selector: 'app-nao-encontrada',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink],
  template: `
    <section class="cartao cartao--estreito">
      <h1>Página não encontrada</h1>
      <p>O endereço digitado não existe.</p>
      <a routerLink="/" class="botao">Voltar ao início</a>
    </section>
  `,
})
export class NaoEncontrada {}
