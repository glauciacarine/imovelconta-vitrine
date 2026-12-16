import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { RouterLink } from '@angular/router';

import { AuthService } from '../../core/auth.service';

@Component({
  selector: 'app-inicio',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink],
  template: `
    <section class="destaque">
      <h1>Suas contas do apartamento, num só lugar</h1>
      <p>
        Consulte as contas de energia, acompanhe os vencimentos
        e baixe as faturas sempre que precisar.
      </p>
      @if (auth.logado()) {
        <a routerLink="/painel" class="botao">Ir para o painel</a>
      } @else {
        <a routerLink="/login" class="botao">Entrar no sistema</a>
      }
    </section>
  `,
})
export class Inicio {
  protected readonly auth = inject(AuthService);
}
