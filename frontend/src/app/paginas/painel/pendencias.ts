import { ChangeDetectionStrategy, Component, OnInit, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { PagarComData } from '../../compartilhado/pagar-com-data';
import { ApiService } from '../../core/api.service';
import { Dialogo } from '../../core/dialogo.service';
import { faltaPagar, mesAnterior, mesDeHoje, motivoForaDaSoma, valorExato, vencimentoDoMes } from '../../core/cobranca';
import { mensagemDeErro } from '../../core/erros';
import { DataBrPipe, MesBrPipe, ReaisPipe } from '../../core/formatos';
import { Apartamento, AvisoReajuste, Cobranca, Conta, PagamentoInformado, TIPOS_COBRANCA_DO_MES } from '../../core/modelos';
import { compararValores as ordem } from '../../core/ordenacao';
import { PedidosSenhaService } from '../../core/pedidos-senha.service';

/** Cobrança do mês (aluguel + água + condomínio + IPTU) que ainda não foi paga inteira. */
interface MesEmAberto {
  referencia: string;
  apartamentoId: number;
  apartamento: string;
  total: number; // exato, com os centavos
  falta: number;
  vencimento: string;
  vencida: boolean;
}

interface InternetEmAberto {
  cobranca: Cobranca;
  referencia: string;
  vencimento: string | null;
  vencida: boolean;
}

function hojeIso(): string {
  const hoje = new Date();
  return `${hoje.getFullYear()}-${String(hoje.getMonth() + 1).padStart(2, '0')}-${String(hoje.getDate()).padStart(2, '0')}`;
}

function somar(a: number, b: number): number {
  return Math.round(a * 100 + b * 100) / 100;
}

/**
 * Pendências do painel do administrador: o que falta receber e o que falta fazer.
 * Das mais antigas para as mais novas.
 */
@Component({
  selector: 'app-pendencias',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, DataBrPipe, MesBrPipe, ReaisPipe, PagarComData],
  templateUrl: './pendencias.html',
})
export class Pendencias implements OnInit {
  protected readonly api = inject(ApiService);
  protected readonly dialogo = inject(Dialogo);
  protected readonly pedidos = inject(PedidosSenhaService);

  protected readonly contas = signal<Conta[]>([]);
  protected readonly reajustes = signal<AvisoReajuste[]>([]);
  protected readonly informados = signal<PagamentoInformado[]>([]); // avisados pelos(as) moradores(as)
  protected readonly apartamentos = signal<Apartamento[]>([]);
  protected readonly carregando = signal(true);
  protected readonly erro = signal<string | null>(null);

  /** A cobrança da vez: em dezembro, a de dezembro (vence 05/12). */
  protected readonly mesDaVez = mesDeHoje();
  /** A conta de luz da vez (mês da conta da RGE): em dezembro, a de novembro. */
  protected readonly mesDaLuz = mesAnterior();
  private readonly hoje = hojeIso();

  ngOnInit(): void {
    this.pedidos.carregar();
    this.api.listarApartamentos().subscribe((lista) => this.apartamentos.set(lista));
    this.api.listarReajustes().subscribe((lista) => this.reajustes.set(lista));
    this.api.pagamentosInformados().subscribe((lista) => this.informados.set(lista));
    this.api.listarContas().subscribe({
      next: (lista) => {
        this.contas.set(lista);
        this.carregando.set(false);
      },
      error: (erro) => {
        this.erro.set(mensagemDeErro(erro));
        this.carregando.set(false);
      },
    });
  }

  /** Cobranças do mês com algo em aberto (a regra dos centavos vale aqui também). */
  protected readonly mesesEmAberto = computed<MesEmAberto[]>(() => {
    const grupos = new Map<
      string,
      {
        item: MesEmAberto; soma: number; pago: number; vencGerado: string | null; pessoas: number | null;
        aluguel: boolean; morador: boolean;
      }
    >();
    for (const conta of this.contas()) {
      if (!TIPOS_COBRANCA_DO_MES.includes(conta.tipo)) continue;
      for (const cobranca of conta.cobrancas) {
        const chave = `${conta.referencia}|${cobranca.apartamento_id}`;
        let grupo = grupos.get(chave);
        if (!grupo) {
          grupo = {
            item: {
              referencia: conta.referencia,
              apartamentoId: cobranca.apartamento_id,
              apartamento: cobranca.apartamento_numero,
              total: 0,
              falta: 0,
              vencimento: '',
              vencida: false,
            },
            soma: 0,
            pago: 0,
            vencGerado: null,
            pessoas: null,
            aluguel: false,
            morador: false,
          };
          grupos.set(chave, grupo);
        }
        grupo.soma = somar(grupo.soma, cobranca.valor);
        if (cobranca.paga) grupo.pago = somar(grupo.pago, cobranca.valor);
        if (conta.tipo !== 'agua' && conta.vencimento) grupo.vencGerado = conta.vencimento;
        if (conta.tipo === 'agua') grupo.pessoas = cobranca.qtd_moradores;
        if (conta.tipo === 'aluguel') grupo.aluguel = true;
        if (cobranca.morador_nome) grupo.morador = true;
      }
    }

    const lista: MesEmAberto[] = [];
    for (const { item, soma, pago, vencGerado, pessoas, aluguel, morador } of grupos.values()) {
      // Fora da soma (vazio, apartamento da família, condomínio): ninguém deve nada
      if (motivoForaDaSoma(pessoas, aluguel, morador)) continue;
      item.total = valorExato(soma);
      item.falta = faltaPagar(item.total, pago);
      if (!item.falta) continue;
      item.vencimento = vencGerado ?? vencimentoDoMes(item.referencia);
      item.vencida = item.vencimento < this.hoje;
      lista.push(item);
    }
    return lista.sort((a, b) => a.referencia.localeCompare(b.referencia) || ordem(a.apartamento, b.apartamento));
  });

  protected readonly internetEmAberto = computed<InternetEmAberto[]>(() => {
    const lista: InternetEmAberto[] = [];
    for (const conta of this.contas()) {
      if (conta.tipo !== 'internet') continue;
      for (const cobranca of conta.cobrancas) {
        if (cobranca.paga) continue;
        lista.push({
          cobranca,
          referencia: conta.referencia,
          vencimento: conta.vencimento,
          vencida: !!conta.vencimento && conta.vencimento < this.hoje,
        });
      }
    }
    return lista.sort(
      (a, b) => a.referencia.localeCompare(b.referencia) || ordem(a.cobranca.apartamento_numero, b.cobranca.apartamento_numero),
    );
  });

  /** Contas de luz e água que o site da concessionária mostra em aberto ou em atraso. */
  protected readonly concessionariaEmAtraso = computed<Conta[]>(() =>
    this.contas()
      .filter((c) => (c.tipo === 'energia' || c.tipo === 'agua') && (c.situacao === 'aberto' || c.situacao === 'atraso'))
      .sort((a, b) => a.referencia.localeCompare(b.referencia) || ordem(a.apartamento_numero ?? '', b.apartamento_numero ?? '')),
  );

  // Somas sempre exatas
  protected readonly faltaMes = computed(() => valorExato(this.mesesEmAberto().reduce((s, m) => somar(s, m.falta), 0)));
  protected readonly faltaInternet = computed(() =>
    valorExato(this.internetEmAberto().reduce((s, i) => somar(s, i.cobranca.valor), 0)),
  );

  /** O que falta fazer no mês da vez: gerar cobranças, lançar a água, enviar contas de luz. */
  protected readonly tarefas = computed(() => {
    const doMes = this.contas().filter((c) => c.referencia === this.mesDaVez);
    const tarefas: string[] = [];
    if (!doMes.some((c) => TIPOS_COBRANCA_DO_MES.includes(c.tipo) && c.tipo !== 'agua')) {
      tarefas.push('As cobranças do mês ainda não foram geradas.');
    }
    if (!doMes.some((c) => c.tipo === 'agua')) {
      tarefas.push('A conta de água ainda não foi lançada.');
    }
    const comLuz = new Set(
      this.contas().filter((c) => c.tipo === 'energia' && c.referencia === this.mesDaLuz).map((c) => c.apartamento_numero),
    );
    const semLuz = this.apartamentos()
      .filter((a) => a.ativo && a.instalacao_rge && !comLuz.has(a.numero))
      .map((a) => a.numero)
      .sort(ordem);
    if (semLuz.length) {
      tarefas.push(`Falta enviar a conta de luz: ${semLuz.join(', ')}.`);
    }
    return tarefas;
  });

  protected readonly nada = computed(
    () =>
      !this.carregando() &&
      !this.mesesEmAberto().length &&
      !this.internetEmAberto().length &&
      !this.concessionariaEmAtraso().length &&
      !this.tarefas().length &&
      !this.pedidos.quantidade() &&
      !this.informados().length &&
      !this.reajustes().length,
  );

  /** "Já resolvi": o aviso de reajuste some (até mudar a data no apartamento). */
  async reajusteResolvido(aviso: AvisoReajuste): Promise<void> {
    const ok = await this.dialogo.confirmar(
      `Marcar o reajuste do apto ${aviso.numero} como resolvido? O aviso sai das Pendências.`,
      { botao: 'Já resolvi' },
    );
    if (!ok) return;
    this.api.reajusteResolvido(aviso.apartamento_id).subscribe({
      next: () => this.reajustes.update((lista) => lista.filter((a) => a !== aviso)),
      error: (erro) => this.dialogo.erro(mensagemDeErro(erro)),
    });
  }

  marcarMes(item: MesEmAberto, data: string | null = null): void {
    this.api.marcarMesPago(item.referencia, item.apartamentoId, true, data).subscribe({
      next: (atualizadas) => {
        this.atualizar(atualizadas);
        this.dialogo.sucesso(`Apto ${item.apartamento}: cobrança paga`);
      },
      error: (erro) => this.erro.set(mensagemDeErro(erro)),
    });
  }

  marcarInternet(item: InternetEmAberto, data: string | null = null): void {
    this.api.marcarCobranca(item.cobranca.id, true, data).subscribe({
      next: (atualizada) => {
        this.atualizar([atualizada]);
        this.dialogo.sucesso(`Apto ${item.cobranca.apartamento_numero}: internet paga`);
      },
      error: (erro) => this.erro.set(mensagemDeErro(erro)),
    });
  }

  /** Confirma o pagamento avisado: marca como paga (com a data, se escolheu no calendário). */
  confirmarInformado(item: PagamentoInformado, data: string | null = null): void {
    this.api.confirmarPagamentoInformado(item.id, data).subscribe({
      next: () => {
        this.informados.update((lista) => lista.filter((i) => i.id !== item.id));
        this.api.listarContas().subscribe((lista) => this.contas.set(lista)); // atualiza o que está em aberto
        this.dialogo.sucesso(`Apto ${item.apartamento_numero}: pagamento confirmado`);
      },
      error: (erro) => this.erro.set(mensagemDeErro(erro)),
    });
  }

  async recusarInformado(item: PagamentoInformado): Promise<void> {
    const ok = await this.dialogo.confirmar(
      `Recusar o pagamento informado pelo apto ${item.apartamento_numero}? A cobrança continua em aberto.`,
      { botao: 'Recusar' },
    );
    if (!ok) return;
    this.api.recusarPagamentoInformado(item.id).subscribe({
      next: () => this.informados.update((lista) => lista.filter((i) => i.id !== item.id)),
      error: (erro) => this.erro.set(mensagemDeErro(erro)),
    });
  }

  private atualizar(novas: Conta[]): void {
    const porId = new Map(novas.map((c) => [c.id, c]));
    this.contas.update((lista) => lista.map((c) => porId.get(c.id) ?? c));
  }
}
