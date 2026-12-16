import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { DataBrPipe, ReaisPipe } from '../core/formatos';
import { Acerto } from '../core/modelos';

/**
 * Resultado do acerto de saída: o que cobrar, o que devolver e o saldo.
 * Usado na tela da administração e no painel do(a) morador(a).
 */
@Component({
  selector: 'app-acerto-resumo',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DataBrPipe, ReaisPipe],
  template: `
    @let a = acerto();
    @if (a.data_saida) {
      <p class="dica">
        Saída em {{ a.data_saida | dataBr }}: {{ a.dias_morados }} dias morados e {{ a.dias_nao_morados }} não morados
        (o mês conta como {{ a.dias_mes }} dias).
        @if (a.leitura_saida !== null) {
          Relógio de luz na saída: {{ leitura(a.leitura_saida) }}.
        }
      </p>
    }

    @for (aviso of a.avisos; track aviso) {
      <p class="aviso aviso--alerta">{{ aviso }}</p>
    }

    @if (a.informativo?.length) {
      <ul class="acerto-lista">
        @for (l of a.informativo; track $index) {
          <li class="acerto-linha">
            <span>{{ l.descricao }}@if (l.conta) {<span class="dica acerto-conta">{{ l.conta }}</span>}</span>
            <strong>{{ l.valor | reais }}</strong>
          </li>
        }
      </ul>
    }

    <div class="acerto-grupo">
      <h3 class="subtitulo-secao">A cobrar</h3>
      @if (a.cobrar.length) {
        <ul class="acerto-lista">
          @for (l of a.cobrar; track $index) {
            <li class="acerto-linha">
              <span>{{ l.descricao }}@if (l.conta) {<span class="dica acerto-conta">{{ l.conta }}</span>}</span>
              <strong>{{ l.valor | reais }}</strong>
            </li>
          }
          <li class="acerto-linha acerto-linha--total"><span>Total a cobrar</span><strong>{{ a.total_cobrar | reais }}</strong></li>
        </ul>
      } @else {
        <p class="dica">Nada a cobrar.</p>
      }
    </div>

    <div class="acerto-grupo">
      <h3 class="subtitulo-secao">A devolver</h3>
      @if (a.devolver.length) {
        <ul class="acerto-lista">
          @for (l of a.devolver; track $index) {
            <li class="acerto-linha">
              <span>{{ l.descricao }}@if (l.conta) {<span class="dica acerto-conta">{{ l.conta }}</span>}</span>
              <strong>{{ l.valor | reais }}</strong>
            </li>
          }
          <li class="acerto-linha acerto-linha--total"><span>Total a devolver</span><strong>{{ a.total_devolver | reais }}</strong></li>
        </ul>
      } @else {
        <p class="dica">Nada a devolver.</p>
      }
    </div>

    <div class="acerto-saldo" [class.acerto-saldo--receber]="a.saldo < 0">
      @if (a.saldo > 0) {
        <span>{{ textoPagar() }}</span><strong>{{ a.saldo | reais }}</strong>
      } @else if (a.saldo < 0) {
        <span>{{ textoReceber() }}</span><strong>{{ -a.saldo | reais }}</strong>
      } @else {
        <span>Sem saldo: nada a pagar nem a receber.</span>
      }
    </div>
    <p class="dica">Saldo arredondado para o real mais próximo (diferença exata: {{ a.diferenca | reais }}).</p>

    @if (a.observacao) {
      <p class="acerto-observacao">{{ a.observacao }}</p>
    }
  `,
})
export class AcertoResumo {
  readonly acerto = input.required<Acerto>();
  /** true no painel do(a) morador(a): o texto fala com a própria pessoa. */
  readonly paraMorador = input(false);

  protected readonly textoPagar = computed(() =>
    this.paraMorador() ? 'Valor a pagar' : `${this.acerto().morador_nome} paga`,
  );
  protected readonly textoReceber = computed(() =>
    this.paraMorador() ? 'Valor a receber' : `${this.acerto().morador_nome} recebe`,
  );

  protected leitura(valor: number): string {
    return valor.toLocaleString('pt-BR', { maximumFractionDigits: 3 });
  }
}
