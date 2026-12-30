import { ChangeDetectionStrategy, Component, OnInit, computed, inject, input, signal } from '@angular/core';

import { Icone } from '../../../compartilhado/icone';
import { SeloSituacao } from '../../../compartilhado/selo-situacao';
import { ApiService } from '../../../core/api.service';
import { Dialogo } from '../../../core/dialogo.service';
import { mensagemDeErro } from '../../../core/erros';
import { DataBrPipe, MesBrPipe, ReaisPipe } from '../../../core/formatos';
import { HistoricoDeContas, LinhaHistoricoContas } from '../../../core/modelos';

type Aba = 'cobrancas' | 'luz' | 'agua';

const NOMES = { mes: 'Cobrança do mês', internet: 'Internet', luz: 'Conta de luz RGE', agua: 'Conta de água Corsan' } as const;

/** "2026-12" → "2026-11": a conta da Corsan na cobrança de dezembro é o consumo de novembro. */
function mesAnteriorA(referencia: string): string {
  const [ano, mes] = referencia.split('-').map(Number);
  const data = new Date(ano, mes - 2, 1);
  return `${data.getFullYear()}-${String(data.getMonth() + 1).padStart(2, '0')}`;
}

/**
 * Histórico de contas na visão da administração: as cobranças do mês, a internet e as
 * contas de luz de todos os apartamentos, como a moradora vê as dela. Filtra por mês,
 * apartamento e morador(a); os filtros se combinam. Abre com todos os meses.
 */
@Component({
  selector: 'app-historico-contas',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icone, SeloSituacao, DataBrPipe, MesBrPipe, ReaisPipe],
  templateUrl: './historico-contas.html',
})
export class HistoricoContas implements OnInit {
  protected readonly api = inject(ApiService);
  private readonly dialogo = inject(Dialogo);

  /** Vêm do endereço: /admin/historico-contas?apto=3&morador=5&mes=2026-11 */
  readonly apto = input<string>();
  readonly morador = input<string>();
  readonly mes = input<string>();
  /** ?aba=luz ou ?aba=agua abre direto nessa aba. */
  readonly aba = input<string>();

  protected readonly dados = signal<HistoricoDeContas | null>(null);
  protected readonly erro = signal<string | null>(null);
  protected readonly carregando = signal(false);

  protected readonly filtroMes = signal<string>('');
  protected readonly filtroApto = signal<number | null>(null);
  protected readonly filtroMorador = signal<number | null>(null);
  protected readonly abaAtual = signal<Aba>('cobrancas');
  protected readonly mesAnteriorA = mesAnteriorA;

  protected readonly nomes = NOMES;

  /** A conta de luz/água cuja situação está sendo marcada à mão. */
  protected readonly conferindo = signal<number | null>(null);
  protected readonly salvandoSituacao = signal(false);
  protected readonly erroSituacao = signal('');

  protected salvarSituacao(contaId: number, situacao: string): void {
    this.salvandoSituacao.set(true);
    this.api.marcarSituacao(contaId, situacao).subscribe({
      next: () => {
        this.salvandoSituacao.set(false);
        this.conferindo.set(null);
        this.carregar();
      },
      error: (erro) => {
        this.salvandoSituacao.set(false);
        this.erroSituacao.set(mensagemDeErro(erro));
      },
    });
  }

  /** A conta de luz que está sendo excluída agora. */
  protected readonly excluindo = signal<number | null>(null);

  /** Exclui só esta conta de luz e o PDF dela. As outras contas do mês não mudam. */
  protected async excluirLuz(linha: LinhaHistoricoContas): Promise<void> {
    const id = linha.conta_id;
    if (linha.tipo !== 'luz' || !id || this.excluindo() !== null) return;
    const [ano, mes] = linha.referencia.split('-');
    const qual = `a conta de luz de ${mes}/${ano} do apartamento ${linha.apartamento_numero}`;
    const confirmou = await this.dialogo.confirmar(
      `Excluir ${qual}? Só esta conta e o PDF dela serão apagados, e ela deixa de aparecer no painel ` +
        'de quem a vê hoje. Não dá para desfazer.',
      { botao: 'Excluir' },
    );
    if (!confirmou) return;

    this.excluindo.set(id);
    this.api.excluirConta(id).subscribe({
      next: () => {
        this.excluindo.set(null);
        this.dialogo.sucesso(`Conta de luz de ${mes}/${ano} do apartamento ${linha.apartamento_numero} excluída`);
        this.carregar();
      },
      error: (erro) => {
        this.excluindo.set(null);
        this.dialogo.erro(mensagemDeErro(erro));
      },
    });
  }

  private readonly todas = computed<LinhaHistoricoContas[]>(() => this.dados()?.linhas ?? []);
  /** As linhas de cada aba: cobranças (do mês e internet), luz e água. */
  protected readonly porAba = computed<Record<Aba, LinhaHistoricoContas[]>>(() => ({
    cobrancas: this.todas().filter((l) => l.tipo === 'mes' || l.tipo === 'internet'),
    luz: this.todas().filter((l) => l.tipo === 'luz'),
    agua: this.todas().filter((l) => l.tipo === 'agua'),
  }));
  protected readonly linhas = computed(() => this.porAba()[this.abaAtual()]);
  protected readonly algumFiltro = computed(() => !!(this.filtroMes() || this.filtroApto() || this.filtroMorador()));

  /** O que falta pagar das cobranças (do mês e internet). A luz e a água são pagas às concessionárias. */
  protected readonly emAberto = computed(() =>
    Math.round(this.porAba().cobrancas.reduce((soma, l) => soma + l.aberto * 100, 0)) / 100,
  );

  ngOnInit(): void {
    const apto = Number(this.apto());
    const morador = Number(this.morador());
    this.filtroApto.set(apto > 0 ? apto : null);
    this.filtroMorador.set(morador > 0 ? morador : null);
    const aba = this.aba();
    if (aba === 'luz' || aba === 'agua') this.abaAtual.set(aba);
    this.filtroMes.set(this.mes() ?? ''); // abre com todos os meses
    this.carregar();
  }

  protected carregar(): void {
    this.carregando.set(true);
    this.erro.set(null);
    this.api
      .historicoDeContas({
        mes: this.filtroMes(), apartamentoId: this.filtroApto(), usuarioId: this.filtroMorador(),
      })
      .subscribe({
        next: (dados) => {
          this.dados.set(dados);
          this.carregando.set(false);
        },
        error: (erro) => {
          this.erro.set(mensagemDeErro(erro));
          this.carregando.set(false);
        },
      });
  }

  protected mudarMes(evento: Event): void {
    this.filtroMes.set((evento.target as HTMLInputElement).value);
    this.carregar();
  }

  protected mudarApto(evento: Event): void {
    const valor = Number((evento.target as HTMLSelectElement).value);
    this.filtroApto.set(valor > 0 ? valor : null);
    this.carregar();
  }

  protected mudarMorador(evento: Event): void {
    const valor = Number((evento.target as HTMLSelectElement).value);
    this.filtroMorador.set(valor > 0 ? valor : null);
    this.carregar();
  }

  protected todosOsMeses(): void {
    this.filtroMes.set('');
    this.carregar();
  }

  protected limpar(): void {
    this.filtroMes.set('');
    this.filtroApto.set(null);
    this.filtroMorador.set(null);
    this.carregar();
  }
}
