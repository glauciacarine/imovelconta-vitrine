import { NgTemplateOutlet } from '@angular/common';
import { ChangeDetectionStrategy, Component, OnInit, computed, effect, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';

import { PagarComData } from '../../../compartilhado/pagar-com-data';
import { ApiService } from '../../../core/api.service';
import { Dialogo } from '../../../core/dialogo.service';
import { faltaPagar, mesAnterior, mesDeHoje, motivoForaDaSoma, valorExato, vencimentoDoMes } from '../../../core/cobranca';
import { mensagemDeErro } from '../../../core/erros';
import { DataBrPipe, MesBrPipe, NumeroBrPipe, ReaisPipe } from '../../../core/formatos';
import { AguaPendente, Apartamento, Cobranca, Conta, LeituraAgua, TIPOS_COBRANCA_DO_MES } from '../../../core/modelos';
import { ordenarLista } from '../../../core/ordenacao';

/** Colunas da cobrança única do mês, na ordem da planilha de controle. */
const COLUNAS_MES = ['aluguel', 'agua', 'condominio', 'iptu'] as const;
type ColunaMes = (typeof COLUNAS_MES)[number];

interface ResultadoLote {
  arquivo: string;
  ok: boolean;
  mensagem: string;
}

/** Uma linha do resumo: um apartamento no mês escolhido. */
interface LinhaResumo {
  apartamentoId: number;
  numero: string;
  descricao: string | null;
  ativo: boolean;
  pessoas: number | null;
  valores: Partial<Record<ColunaMes, number>>;
  cobrancas: Partial<Record<ColunaMes, Cobranca[]>>; // para ajustar o valor à mão
  somaMes: number; // aluguel + água + condomínio + IPTU, com centavos
  totalMes: number; // a cobrança única: a soma exata, com os centavos
  pagoMes: number;
  abertoMes: number; // quanto da cobrança do mês falta pagar
  pagoEm: string | null; // quando a cobrança do mês foi paga
  internet: Cobranca | null; // cobrada separada
  vazio: boolean; // fora das somas (veja motivoFora)
  motivoFora: 'vazio' | 'sem-morador' | null; // 0 moradores e sem aluguel / sem aluguel e sem Morador(a)
  temMorador: boolean; // alguma cobrança tem o nome de um(a) Morador(a)
}

/** Uma linha de "Contas lançadas": as contas de um mês juntas (aluguel + taxas, internet ou luz). */
interface GrupoLancado {
  chave: string;
  referencia: string;
  tipo: 'mes' | 'internet' | 'luz';
  titulo: string;
  total: number; // exato, com os centavos
  vencimento: string | null;
  contas: Conta[];
}

/**
 * A cobrança tem o nome do mês do aluguel e vence no dia 5 desse mês: em dezembro,
 * faz-se a cobrança de dezembro (vence 05/12, com a água da conta da CORSAN de novembro).
 * A conta de luz continua com o mês da conta da RGE: em dezembro, envia-se a de novembro.
 */
const mesAtual = mesDeHoje;

function ordenarContas(lista: Conta[]): Conta[] {
  return lista.sort((a, b) => b.referencia.localeCompare(a.referencia) || b.id - a.id);
}

const NOMES_DOS_MESES = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho',
  'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'];

/** "2026-12" → "dezembro/2026" */
function mesPorExtenso(referencia: string): string {
  const [ano, mes] = referencia.split('-');
  return `${NOMES_DOS_MESES[Number(mes) - 1]}/${ano}`;
}

function somar(a: number, b: number): number {
  return Math.round(a * 100 + b * 100) / 100;
}

/** O mês depois de "AAAA-MM". */
function mesDepois(referencia: string): string {
  const [ano, mes] = referencia.split('-').map(Number);
  return mes === 12 ? `${ano + 1}-01` : `${ano}-${String(mes + 1).padStart(2, '0')}`;
}

@Component({
  selector: 'app-contas',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ReactiveFormsModule, NgTemplateOutlet, DataBrPipe, MesBrPipe, NumeroBrPipe, ReaisPipe, PagarComData],
  templateUrl: './contas.html',
})
export class Contas implements OnInit {
  protected readonly api = inject(ApiService);
  protected readonly dialogo = inject(Dialogo);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly contas = signal<Conta[]>([]);
  protected readonly apartamentos = signal<Apartamento[]>([]);
  protected readonly erroLista = signal<string | null>(null);

  /** Para a conta de luz: todos, até os inativos (apartamento vazio também recebe conta). */
  protected readonly todosApartamentos = computed(() => ordenarLista(this.apartamentos(), (a) => a.numero, 'asc'));

  ngOnInit(): void {
    this.api.listarApartamentos().subscribe((lista) => this.apartamentos.set(lista));
    this.carregarAguaPendente();
    this.api.listarContas().subscribe({
      next: (lista) => {
        this.contas.set(lista);
        // o Resumo abre no último mês com cobrança gerada (não no mês de hoje)
        const ultimo = lista.filter((c) => c.tipo !== 'energia').map((c) => c.referencia).sort().at(-1);
        if (ultimo) this.mesResumo.set(ultimo);
        // "Gerar cobranças do mês": o último mês gerado; se ele já está todo pago, o mês seguinte
        if (ultimo && this.formMes.pristine) {
          const doUltimo = lista.filter((c) => c.referencia === ultimo && c.tipo !== 'energia').flatMap((c) => c.cobrancas);
          const tudoPago = doUltimo.length > 0 && doUltimo.every((c) => c.paga);
          this.formMes.controls.referencia.setValue(tudoPago ? mesDepois(ultimo) : ultimo);
        }
      },
      error: (erro) => this.erroLista.set(mensagemDeErro(erro)),
    });
  }

  // ---------- "Mostrar cobrança" (por apartamento, no mês do resumo) ----------

  /** Apartamentos do mês do resumo cuja moradora não vê a cobrança (desmarcados). */
  protected readonly ocultas = signal<number[]>([]);
  protected readonly salvandoMostrar = signal<number | null>(null);
  private readonly carregarOcultas = effect(() => {
    const mes = this.mesResumo();
    this.api.listarOcultas(mes).subscribe({ next: (lista) => this.ocultas.set(lista), error: () => this.ocultas.set([]) });
  });

  mostrarCobranca(linha: LinhaResumo, mostrar: boolean): void {
    this.salvandoMostrar.set(linha.apartamentoId);
    this.api.mostrarCobranca(linha.apartamentoId, this.mesResumo(), mostrar).subscribe({
      next: (lista) => {
        this.ocultas.set(lista);
        this.salvandoMostrar.set(null);
        this.dialogo.sucesso(mostrar ? `Apto ${linha.numero}: a cobrança aparece para quem mora lá`
                                     : `Apto ${linha.numero}: a cobrança ficou escondida de quem mora lá`);
      },
      error: (erro) => {
        this.salvandoMostrar.set(null);
        this.erroLista.set(mensagemDeErro(erro));
      },
    });
  }

  // ---------- Água aguardando aprovação (enviada pela automação) ----------

  protected readonly aguaPendente = signal<AguaPendente[]>([]);
  protected readonly decidindoAgua = signal<number | null>(null); // id em aprovação/descarte

  private carregarAguaPendente(): void {
    this.api.listarAguaPendente().subscribe({
      next: (lista) => this.aguaPendente.set(lista),
      error: (erro) => this.erroLista.set(mensagemDeErro(erro)),
    });
  }

  async aprovarAgua(pendente: AguaPendente): Promise<void> {
    const pergunta =
      `Aprovar a conta de água de ${pendente.leitura.referencia_fatura ? 'fatura ' + mesPorExtenso(pendente.leitura.referencia_fatura) + ', ' : ''}` +
      `na cobrança de ${mesPorExtenso(pendente.referencia)}? Ela entra nas cobranças dos apartamentos com a divisão mostrada.`;
    if (!(await this.dialogo.confirmar(pergunta, { botao: 'Aprovar' }))) return;
    this.decidindoAgua.set(pendente.id);
    this.api.aprovarAgua(pendente.id).subscribe({
      next: (conta) => {
        this.incluirContas([conta]);
        this.aguaPendente.update((lista) => lista.filter((p) => p.id !== pendente.id));
        this.mesResumo.set(conta.referencia); // a coluna Água aparece preenchida no resumo
        this.decidindoAgua.set(null);
        this.dialogo.sucesso(`Água aprovada na cobrança de ${mesPorExtenso(conta.referencia)}`);
      },
      error: (erro) => {
        this.decidindoAgua.set(null);
        this.dialogo.erro(mensagemDeErro(erro));
      },
    });
  }

  async descartarAgua(pendente: AguaPendente): Promise<void> {
    const pergunta = `Descartar a conta de água da cobrança de ${mesPorExtenso(pendente.referencia)}? ` +
      'O PDF é apagado e nada entra nas cobranças.';
    if (!(await this.dialogo.confirmar(pergunta, { botao: 'Descartar' }))) return;
    this.decidindoAgua.set(pendente.id);
    this.api.descartarAgua(pendente.id).subscribe({
      next: () => {
        this.aguaPendente.update((lista) => lista.filter((p) => p.id !== pendente.id));
        this.decidindoAgua.set(null);
        this.dialogo.sucesso('Conta de água descartada');
      },
      error: (erro) => {
        this.decidindoAgua.set(null);
        this.dialogo.erro(mensagemDeErro(erro));
      },
    });
  }

  private incluirContas(novas: Conta[]): void {
    const ids = new Set(novas.map((c) => c.id));
    this.contas.update((lista) => ordenarContas([...novas, ...lista.filter((c) => !ids.has(c.id))]));
  }

  // ---------- Resumo do mês: a cobrança única de cada apartamento ----------

  protected readonly colunasMes = COLUNAS_MES;
  protected readonly rotuloColuna: Record<ColunaMes, string> = { aluguel: 'Aluguel', agua: 'Água', condominio: 'Cond.', iptu: 'IPTU' };
  protected readonly vencimentoPadrao = vencimentoDoMes;
  protected readonly mesResumo = signal(mesAtual());

  protected readonly contasDoMes = computed(() => this.contas().filter((c) => c.referencia === this.mesResumo()));
  protected readonly mesTemAgua = computed(() => this.contasDoMes().some((c) => c.tipo === 'agua'));
  protected readonly mesTemCobranca = computed(() => this.contasDoMes().some((c) => c.tipo !== 'energia'));

  protected readonly resumo = computed(() => {
    const porApartamento = new Map(this.apartamentos().map((a) => [a.id, a]));
    const linhas = new Map<number, LinhaResumo>();

    for (const conta of this.contasDoMes()) {
      if (conta.tipo === 'energia') continue; // a luz é paga direto à RGE
      for (const cobranca of conta.cobrancas) {
        const apto = porApartamento.get(cobranca.apartamento_id);
        let linha = linhas.get(cobranca.apartamento_id);
        if (!linha) {
          linha = {
            apartamentoId: cobranca.apartamento_id,
            numero: cobranca.apartamento_numero,
            descricao: apto?.descricao ?? null,
            ativo: apto?.ativo ?? true,
            pessoas: apto?.qtd_moradores ?? null,
            valores: {},
            cobrancas: {},
            somaMes: 0,
            totalMes: 0,
            pagoMes: 0,
            abertoMes: 0,
            pagoEm: null,
            internet: null,
            vazio: false,
            motivoFora: null,
            temMorador: false,
          };
          linhas.set(cobranca.apartamento_id, linha);
        }

        if (cobranca.morador_nome) linha.temMorador = true;
        if (conta.tipo === 'internet') {
          linha.internet = cobranca;
        } else if (TIPOS_COBRANCA_DO_MES.includes(conta.tipo)) {
          const coluna = conta.tipo as ColunaMes;
          linha.valores[coluna] = somar(linha.valores[coluna] ?? 0, cobranca.valor);
          (linha.cobrancas[coluna] ??= []).push(cobranca);
          linha.somaMes = somar(linha.somaMes, cobranca.valor);
          if (cobranca.paga) linha.pagoMes = somar(linha.pagoMes, cobranca.valor);
          if (cobranca.paga_em && (!linha.pagoEm || cobranca.paga_em > linha.pagoEm)) linha.pagoEm = cobranca.paga_em;
          if (conta.tipo === 'agua') linha.pessoas = cobranca.qtd_moradores; // o número usado na divisão
        }
      }
    }

    for (const linha of linhas.values()) {
      linha.totalMes = valorExato(linha.somaMes);
      // nenhuma parte aparece com centavos: a água fica com o que sobra (900 + 80 = 980)
      let outras = 0;
      for (const coluna of COLUNAS_MES) {
        const valor = linha.valores[coluna];
        if (coluna === 'agua' || valor === undefined) continue;
        linha.valores[coluna] = valorExato(valor);
        outras = somar(outras, linha.valores[coluna]!);
      }
      if (linha.valores.agua !== undefined) linha.valores.agua = Math.max(0, somar(linha.totalMes, -outras));
      linha.abertoMes = faltaPagar(linha.totalMes, linha.pagoMes);
      linha.motivoFora = motivoForaDaSoma(linha.pessoas, linha.valores.aluguel !== undefined, linha.temMorador);
      linha.vazio = linha.motivoFora !== null;
    }
    const ordenadas = ordenarLista([...linhas.values()], (l) => l.numero, 'asc');
    // As somas ficam exatas e sem as linhas fora da soma (vazio, família, condomínio)
    const cobradas = ordenadas.filter((l) => !l.vazio);
    const totais: Partial<Record<ColunaMes, number>> = {};
    for (const linha of cobradas) {
      for (const coluna of COLUNAS_MES) {
        const valor = linha.valores[coluna];
        if (valor !== undefined) totais[coluna] = somar(totais[coluna] ?? 0, valor);
      }
    }
    for (const coluna of COLUNAS_MES) {
      if (totais[coluna] !== undefined) totais[coluna] = valorExato(totais[coluna]!);
    }
    const soma = (valor: (l: LinhaResumo) => number) => valorExato(cobradas.reduce((s, l) => somar(s, valor(l)), 0));
    return {
      linhas: ordenadas,
      totais,
      totalMes: soma((l) => l.totalMes),
      abertoMes: soma((l) => l.abertoMes),
      internet: soma((l) => l.internet?.valor ?? 0),
      abertoInternet: soma((l) => (l.internet && !l.internet.paga ? l.internet.valor : 0)),
      pessoas: cobradas.reduce((s, l) => s + (l.pessoas ?? 0), 0),
    };
  });

  /** Vencimento da cobrança do mês: o das cobranças geradas, ou o dia 5 do mês seguinte. */
  protected readonly vencimentoDoMes = computed(() => {
    const gerada = this.contasDoMes().find((c) => TIPOS_COBRANCA_DO_MES.includes(c.tipo) && c.tipo !== 'agua' && c.vencimento);
    return gerada?.vencimento ?? vencimentoDoMes(this.mesResumo());
  });

  escolherMesResumo(evento: Event): void {
    const valor = (evento.target as HTMLInputElement).value;
    if (valor) this.mesResumo.set(valor);
  }

  protected readonly atualizando = signal(false);

  /** Botão "Atualizar": usa o mês do campo e busca as contas de novo no servidor. */
  atualizarResumo(campo: HTMLInputElement): void {
    if (campo.value) this.mesResumo.set(campo.value);
    this.atualizando.set(true);
    this.erroLista.set(null);
    this.api.listarContas().subscribe({
      next: (lista) => {
        this.contas.set(lista);
        this.atualizando.set(false);
      },
      error: (erro) => {
        this.erroLista.set(mensagemDeErro(erro));
        this.atualizando.set(false);
      },
    });
  }

  /** Um clique marca (ou desmarca) aluguel, água, condomínio e IPTU juntos. */
  async marcarMes(linha: LinhaResumo, data: string | null = null): Promise<void> {
    const pagar = linha.abertoMes > 0;
    if (!pagar && !(await this.dialogo.confirmar(`Desfazer o pagamento da cobrança do mês do apartamento ${linha.numero}?`))) return;
    this.api.marcarMesPago(this.mesResumo(), linha.apartamentoId, pagar, data).subscribe({
      next: (atualizadas) => {
        this.incluirContas(atualizadas);
        this.dialogo.sucesso(pagar ? `Apto ${linha.numero}: cobrança do mês paga` : `Apto ${linha.numero}: pagamento desfeito`);
      },
      error: (erro) => this.erroLista.set(mensagemDeErro(erro)),
    });
  }

  // ---------- Ajustar um valor à mão ----------

  /** A célula sendo alterada: "12:agua", "12:internet"... */
  protected readonly editando = signal<string | null>(null);
  protected readonly salvandoValor = signal(false);
  protected readonly erroValor = signal('');

  /** A cobrança de uma célula: só dá para alterar quando é uma só (o normal). */
  cobrancaDaCelula(linha: LinhaResumo, coluna: ColunaMes | 'internet'): Cobranca | null {
    if (coluna === 'internet') return linha.internet;
    const lista = linha.cobrancas[coluna] ?? [];
    return lista.length === 1 ? lista[0] : null;
  }

  editarValor(linha: LinhaResumo, coluna: ColunaMes | 'internet'): void {
    if (!this.cobrancaDaCelula(linha, coluna)) return;
    this.erroValor.set('');
    this.editando.set(`${linha.apartamentoId}:${coluna}`);
    setTimeout(() => (document.getElementById('valor-editando') as HTMLInputElement | null)?.select());
  }

  valorParaEditar(valor: number | undefined): string {
    return (valor ?? 0).toFixed(2).replace('.', ',');
  }

  salvarValor(linha: LinhaResumo, coluna: ColunaMes | 'internet', campo: HTMLInputElement): void {
    const cobranca = this.cobrancaDaCelula(linha, coluna);
    if (!cobranca || this.salvandoValor()) return;
    const nome = coluna === 'internet' ? 'Internet' : this.rotuloColuna[coluna];
    this.salvandoValor.set(true);
    this.api.alterarValorCobranca(cobranca.id, campo.value).subscribe({
      next: (atualizada) => {
        this.incluirContas([atualizada]);
        this.editando.set(null);
        this.salvandoValor.set(false);
        this.dialogo.sucesso(`Apto ${linha.numero}: ${nome} alterado`);
      },
      error: (erro) => {
        this.salvandoValor.set(false);
        this.erroValor.set(mensagemDeErro(erro));
      },
    });
  }

  /** A internet tem o próprio pagamento. */
  marcarInternet(cobranca: Cobranca, data: string | null = null): void {
    this.api.marcarCobranca(cobranca.id, !cobranca.paga, data).subscribe({
      next: (atualizada) => {
        this.incluirContas([atualizada]);
        this.dialogo.sucesso(`Apto ${cobranca.apartamento_numero}: internet ${cobranca.paga ? 'em aberto de novo' : 'paga'}`);
      },
      error: (erro) => this.erroLista.set(mensagemDeErro(erro)),
    });
  }

  // ---------- Gerar cobranças do mês ----------

  protected readonly formMes = this.fb.group({
    referencia: [mesAtual(), Validators.required],
    vencimento: [vencimentoDoMes(mesAtual())], // dia 5 do próprio mês
  });

  constructor() {
    // Mudou o mês: o vencimento acompanha (dia 5 do mês seguinte)
    this.formMes.controls.referencia.valueChanges.subscribe((referencia) => {
      if (referencia) this.formMes.controls.vencimento.setValue(vencimentoDoMes(referencia));
    });
  }
  protected readonly gerando = signal(false);
  protected readonly resultadoGerar = signal<string | null>(null);
  protected readonly erroGerar = signal<string | null>(null);

  gerarMes(): void {
    if (this.formMes.invalid) {
      this.formMes.markAllAsTouched();
      return;
    }
    const { referencia, vencimento } = this.formMes.getRawValue();
    this.erroGerar.set(null);
    this.resultadoGerar.set(null);
    this.gerando.set(true);

    this.api.gerarCobrancasDoMes(referencia, vencimento).subscribe({
      next: ({ contas, mensagem }) => {
        this.incluirContas(contas);
        this.mesResumo.set(referencia); // mostra no resumo o mês que acabou de gerar
        this.resultadoGerar.set(mensagem);
        this.gerando.set(false);
      },
      error: (erro) => {
        this.erroGerar.set(mensagemDeErro(erro));
        this.gerando.set(false);
      },
    });
  }

  /** Gera de novo as cobranças do mês escolhido, atualizando as que já existem. */
  async refazerMes(): Promise<void> {
    if (this.formMes.invalid) {
      this.formMes.markAllAsTouched();
      return;
    }
    const { referencia, vencimento } = this.formMes.getRawValue();
    const pergunta = `Gerar de novo as cobranças de ${referencia.split('-').reverse().join('/')}? ` +
      'Os valores e os nomes são conferidos com o cadastro de hoje e atualizados. O que já foi pago continua pago.';
    if (!(await this.dialogo.confirmar(pergunta, { botao: 'Gerar de novo' }))) return;
    this.erroGerar.set(null);
    this.resultadoGerar.set(null);
    this.gerando.set(true);
    this.api.refazerCobrancasDoMes(referencia, vencimento).subscribe({
      next: ({ mensagem }) => {
        // recarrega tudo: algumas cobranças podem ter saído
        this.api.listarContas().subscribe((lista) => this.contas.set(lista));
        this.mesResumo.set(referencia);
        this.resultadoGerar.set(mensagem);
        this.gerando.set(false);
      },
      error: (erro) => {
        this.erroGerar.set(mensagemDeErro(erro));
        this.gerando.set(false);
      },
    });
  }

  /** Gera de novo só um apartamento no mês do resumo, com o cadastro de hoje. */
  protected readonly refazendoApto = signal<number | null>(null);

  async refazerApto(linha: LinhaResumo, confirmar = false): Promise<void> {
    const mes = this.mesResumo();
    if (!confirmar) {
      const pergunta = `Gerar de novo o apto ${linha.numero} em ${mes.split('-').reverse().join('/')}? ` +
        'Aluguel, condomínio, IPTU e internet dele voltam a ser os do cadastro de hoje, com o nome de quem mora lá ' +
        '(um valor alterado à mão nesse apartamento é desfeito). Se ninguém morar lá nesse mês, sai tudo e fica só ' +
        'a taxa da água. Os outros apartamentos não mudam.';
      if (!(await this.dialogo.confirmar(pergunta, { botao: 'Gerar de novo' }))) return;
    }
    this.refazendoApto.set(linha.apartamentoId);
    this.api.refazerApartamento(mes, linha.apartamentoId, confirmar).subscribe({
      next: ({ mensagem }) => {
        this.api.listarContas().subscribe((lista) => this.contas.set(lista));
        this.refazendoApto.set(null);
        this.dialogo.sucesso(mensagem);
      },
      error: async (erro) => {
        this.refazendoApto.set(null);
        if (erro?.status === 409 && (await this.dialogo.confirmar(mensagemDeErro(erro), { botao: 'Gerar de novo assim mesmo' }))) {
          void this.refazerApto(linha, true);
          return;
        }
        if (erro?.status !== 409) this.dialogo.erro(mensagemDeErro(erro));
      },
    });
  }

  /** O apartamento tem aluguel, condomínio, IPTU ou internet no mês (dá para apagar). */
  temCobrancaParaApagar(linha: LinhaResumo): boolean {
    return !!(linha.cobrancas.aluguel?.length || linha.cobrancas.condominio?.length ||
              linha.cobrancas.iptu?.length || linha.internet);
  }

  async apagarApto(linha: LinhaResumo, confirmar = false): Promise<void> {
    const mes = this.mesResumo();
    if (!confirmar) {
      const pergunta = `Apagar as cobranças do apto ${linha.numero} em ${mes.split('-').reverse().join('/')}? ` +
        'Saem o aluguel, o condomínio, o IPTU e a internet dele nesse mês. A água fica. Os outros apartamentos não mudam.';
      if (!(await this.dialogo.confirmar(pergunta, { botao: 'Apagar' }))) return;
    }
    this.refazendoApto.set(linha.apartamentoId);
    this.api.apagarApartamento(mes, linha.apartamentoId, confirmar).subscribe({
      next: ({ mensagem }) => {
        this.api.listarContas().subscribe((lista) => this.contas.set(lista));
        this.refazendoApto.set(null);
        this.dialogo.sucesso(mensagem);
      },
      error: async (erro) => {
        this.refazendoApto.set(null);
        if (erro?.status === 409 && (await this.dialogo.confirmar(mensagemDeErro(erro), { botao: 'Apagar assim mesmo' }))) {
          void this.apagarApto(linha, true);
          return;
        }
        if (erro?.status !== 409) this.dialogo.erro(mensagemDeErro(erro));
      },
    });
  }

  /** Última coluna do resumo: a cobrança do mês + a internet. */
  protected totalComInternet(linha: LinhaResumo): number {
    return valorExato(linha.totalMes + (linha.internet?.valor ?? 0));
  }

  protected readonly totalGeral = computed(() => valorExato(this.resumo().totalMes + this.resumo().internet));

  // ---------- Conta de água: uma só, do prédio, dividida entre os apartamentos ----------

  protected readonly formAgua = this.fb.group({
    referencia: [mesAtual(), Validators.required],
    vencimento: [''],
    valor: ['', Validators.required],
    taxa_servico: ['', Validators.required], // a água sempre tem taxa (o "serviço básico")
  });
  protected readonly arquivoAgua = signal<File | null>(null);
  protected readonly leituraAgua = signal<LeituraAgua | null>(null);
  protected readonly lendoAgua = signal(false);
  protected readonly erroLeitura = signal<string | null>(null);
  protected readonly erroAgua = signal<string | null>(null);
  protected readonly salvandoAgua = signal(false);
  protected readonly aguaLancada = signal<string | null>(null);

  /** Lê o PDF assim que é escolhido e preenche os campos. Nada é gravado aqui. */
  escolherArquivoAgua(evento: Event): void {
    const arquivo = (evento.target as HTMLInputElement).files?.[0] ?? null;
    this.arquivoAgua.set(arquivo);
    this.leituraAgua.set(null);
    this.erroLeitura.set(null);
    this.aguaLancada.set(null);
    if (!arquivo) return;

    this.lendoAgua.set(true);
    this.api.lerAgua(arquivo).subscribe({
      next: (leitura) => {
        const reais = (valor: number | null) =>
          valor === null ? '' : valor.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
        const atual = this.formAgua.getRawValue();
        this.formAgua.patchValue({
          valor: reais(leitura.total) || atual.valor,
          taxa_servico: reais(leitura.taxa) || atual.taxa_servico,
          vencimento: leitura.vencimento ?? atual.vencimento,
          referencia: leitura.referencia_sugerida ?? atual.referencia,
        });
        this.leituraAgua.set(leitura);
        this.lendoAgua.set(false);
      },
      error: (erro) => {
        this.erroLeitura.set(mensagemDeErro(erro));
        this.lendoAgua.set(false);
      },
    });
  }

  lancarAgua(campoArquivo: HTMLInputElement): void {
    const arquivo = this.arquivoAgua();
    if (this.formAgua.invalid || !arquivo) {
      this.formAgua.markAllAsTouched();
      this.erroAgua.set('Escolha o PDF da conta de água e confira o total e a taxa de serviço.');
      return;
    }
    const dados = this.formAgua.getRawValue();
    this.erroAgua.set(null);
    this.salvandoAgua.set(true);

    this.api.lancarConta({ tipo: 'agua', apartamento_id: null, arquivo, ...dados }).subscribe({
      next: (conta) => {
        this.incluirContas([conta]);
        this.mesResumo.set(conta.referencia); // a coluna Água aparece preenchida no resumo
        this.aguaLancada.set(conta.referencia);
        this.formAgua.patchValue({ valor: '', taxa_servico: '', vencimento: '' });
        this.formAgua.markAsUntouched();
        this.arquivoAgua.set(null);
        this.leituraAgua.set(null);
        campoArquivo.value = '';
        this.salvandoAgua.set(false);
      },
      error: (erro) => {
        this.erroAgua.set(mensagemDeErro(erro));
        this.salvandoAgua.set(false);
      },
    });
  }

  // ---------- Contas de luz: várias de uma vez ----------

  protected readonly formLote = this.fb.group({
    referencia: [mesAnterior(), Validators.required], // luz: o mês da conta da RGE
    vencimento: [''],
  });
  protected readonly arquivosLote = signal<File[]>([]);
  protected readonly resultadosLote = signal<ResultadoLote[]>([]);
  protected readonly enviandoLote = signal(false);
  protected readonly progressoLote = signal(0);
  protected readonly falhasLote = computed(() => this.resultadosLote().filter((r) => !r.ok).length);

  escolherArquivosLote(evento: Event): void {
    const campo = evento.target as HTMLInputElement;
    this.arquivosLote.set(Array.from(campo.files ?? []));
    this.resultadosLote.set([]);
  }

  /** Manda um arquivo por vez, para mostrar o resultado de cada um. */
  async enviarLote(campoArquivos: HTMLInputElement): Promise<void> {
    const arquivos = this.arquivosLote();
    if (!arquivos.length || this.formLote.invalid) return;

    const { referencia, vencimento } = this.formLote.getRawValue();
    this.enviandoLote.set(true);
    this.resultadosLote.set([]);
    this.progressoLote.set(0);

    for (const arquivo of arquivos) {
      try {
        const resposta = await firstValueFrom(this.api.luzAutomatica(referencia, vencimento, arquivo));
        this.incluirContas([resposta.conta]);
        const venc = resposta.conta.vencimento
          ? ` · vence ${resposta.conta.vencimento.split('-').reverse().join('/')}${resposta.vencimento_lido ? '' : ' (do campo padrão)'}`
          : ' · sem vencimento';
        this.resultadosLote.update((lista) => [
          ...lista,
          { arquivo: arquivo.name, ok: true, mensagem: `Apto ${resposta.apartamento_numero}${venc}` },
        ]);
      } catch (erro) {
        this.resultadosLote.update((lista) => [...lista, { arquivo: arquivo.name, ok: false, mensagem: mensagemDeErro(erro) }]);
      }
      this.progressoLote.update((n) => n + 1);
    }

    this.enviandoLote.set(false);
    this.arquivosLote.set([]);
    campoArquivos.value = '';
  }

  // ---------- Conta de luz: uma, escolhendo o apartamento ----------

  protected readonly formLuz = this.fb.group({
    apartamento_id: [null as number | null, Validators.required],
    referencia: [mesAnterior(), Validators.required], // luz: o mês da conta da RGE
    vencimento: [''],
  });
  protected readonly arquivoLuz = signal<File | null>(null);
  protected readonly erroLuz = signal<string | null>(null);
  protected readonly salvandoLuz = signal(false);
  protected readonly luzEnviada = signal(false);

  escolherArquivoLuz(evento: Event): void {
    this.arquivoLuz.set((evento.target as HTMLInputElement).files?.[0] ?? null);
  }

  lancarLuz(campoArquivo: HTMLInputElement): void {
    const arquivo = this.arquivoLuz();
    if (this.formLuz.invalid || !arquivo) {
      this.formLuz.markAllAsTouched();
      this.erroLuz.set('Escolha o apartamento e o PDF da conta de luz.');
      return;
    }
    const dados = this.formLuz.getRawValue();
    this.erroLuz.set(null);
    this.salvandoLuz.set(true);

    this.api.lancarConta({ tipo: 'energia', valor: '', taxa_servico: '', arquivo, ...dados }).subscribe({
      next: (conta) => {
        this.incluirContas([conta]);
        this.formLuz.patchValue({ apartamento_id: null, vencimento: '' });
        this.formLuz.markAsUntouched();
        this.arquivoLuz.set(null);
        campoArquivo.value = '';
        this.salvandoLuz.set(false);
        this.luzEnviada.set(true);
        setTimeout(() => this.luzEnviada.set(false), 3000);
      },
      error: (erro) => {
        this.erroLuz.set(mensagemDeErro(erro));
        this.salvandoLuz.set(false);
      },
    });
  }

  // ---------- Contas lançadas ----------

  /** Normalmente, os dois últimos meses que têm contas lançadas (do mais novo para o mais antigo). */
  protected readonly mesesPadrao = computed(() =>
    [...new Set(this.contas().map((conta) => conta.referencia))].sort().reverse().slice(0, 2),
  );
  /** "Ver outros meses": de um mês até outro (um só preenchido = só aquele mês). */
  protected readonly filtroDe = signal('');
  protected readonly filtroAte = signal('');
  protected readonly filtrando = computed(() => !!(this.filtroDe() || this.filtroAte()));

  /** O período escolhido, em ordem: ["2026-01", "2026-07"]. */
  protected readonly periodo = computed<[string, string]>(() => {
    const de = this.filtroDe() || this.filtroAte();
    const ate = this.filtroAte() || this.filtroDe();
    return de <= ate ? [de, ate] : [ate, de];
  });

  private noPeriodo(referencia: string): boolean {
    if (!this.filtrando()) return this.mesesPadrao().includes(referencia);
    const [de, ate] = this.periodo();
    return referencia >= de && referencia <= ate;
  }

  escolherDe(evento: Event): void {
    this.filtroDe.set((evento.target as HTMLInputElement).value);
    this.selecionadas.set(new Set());
  }

  escolherAte(evento: Event): void {
    this.filtroAte.set((evento.target as HTMLInputElement).value);
    this.selecionadas.set(new Set());
  }

  voltarAoPadrao(): void {
    this.filtroDe.set('');
    this.filtroAte.set('');
    this.selecionadas.set(new Set());
  }

  /** Por mês: "Aluguel + taxas" (aluguel, água, condomínio e IPTU), "Internet" e "Contas de luz". */
  protected readonly gruposLancados = computed<GrupoLancado[]>(() => {
    const grupos = new Map<string, GrupoLancado>();
    for (const conta of this.contas()) {
      if (!this.noPeriodo(conta.referencia)) continue;
      const tipo = conta.tipo === 'energia' ? 'luz' : conta.tipo === 'internet' ? 'internet' : 'mes';
      const chave = `${conta.referencia}|${tipo}`;
      let grupo = grupos.get(chave);
      if (!grupo) {
        const titulo = tipo === 'mes' ? 'Aluguel + taxas' : tipo === 'internet' ? 'Internet' : 'Contas de luz';
        grupo = { chave, referencia: conta.referencia, tipo, titulo, total: 0, vencimento: null, contas: [] };
        grupos.set(chave, grupo);
      }
      grupo.contas.push(conta);
      if (tipo === 'internet') grupo.total = somar(grupo.total, conta.valor_total);
      if (tipo !== 'luz' && conta.tipo !== 'agua' && conta.vencimento) grupo.vencimento = conta.vencimento;
    }
    // Aluguel + taxas: a soma das cobranças de cada apartamento que paga (exata),
    // sem o apartamento da família, o condomínio e os vazios
    for (const grupo of grupos.values()) {
      if (grupo.tipo !== 'mes') continue;
      const porApto = new Map<number, { soma: number; aluguel: boolean; morador: boolean; pessoas: number | null }>();
      for (const conta of grupo.contas) {
        for (const cobranca of conta.cobrancas) {
          const apto = porApto.get(cobranca.apartamento_id) ?? { soma: 0, aluguel: false, morador: false, pessoas: null };
          apto.soma = somar(apto.soma, cobranca.valor);
          if (conta.tipo === 'aluguel') apto.aluguel = true;
          if (cobranca.morador_nome) apto.morador = true;
          if (conta.tipo === 'agua') apto.pessoas = cobranca.qtd_moradores;
          porApto.set(cobranca.apartamento_id, apto);
        }
      }
      grupo.total = [...porApto.values()]
        .filter((a) => !motivoForaDaSoma(a.pessoas, a.aluguel, a.morador))
        .reduce((s, a) => s + valorExato(a.soma), 0);
    }
    const ordemTipo = { mes: 0, internet: 1, luz: 2 };
    return [...grupos.values()]
      .map((g) => ({
        ...g,
        total: valorExato(g.total),
        contas: ordenarLista(g.contas, (c) => `${c.apartamento_numero ?? ''}|${c.tipo}`, 'asc'),
      }))
      .sort((a, b) => b.referencia.localeCompare(a.referencia) || ordemTipo[a.tipo] - ordemTipo[b.tipo]);
  });

  /** As contas marcadas para excluir (pelo id). */
  protected readonly selecionadas = signal<Set<number>>(new Set());

  protected readonly todasMarcadas = computed(
    () => this.gruposLancados().length > 0 && this.gruposLancados().every((g) => this.grupoMarcado(g)),
  );

  protected marcarTodas(evento: Event): void {
    const marcar = (evento.target as HTMLInputElement).checked;
    this.selecionadas.set(new Set(marcar ? this.gruposLancados().flatMap((g) => g.contas.map((c) => c.id)) : []));
  }

  /** Quantas linhas estão marcadas (cada linha pode ter várias contas). */
  protected readonly linhasMarcadas = computed(() => this.gruposLancados().filter((g) => this.grupoMarcado(g)).length);

  protected grupoMarcado(grupo: GrupoLancado): boolean {
    return grupo.contas.every((c) => this.selecionadas().has(c.id));
  }

  protected marcarGrupo(grupo: GrupoLancado, evento: Event): void {
    const marcar = (evento.target as HTMLInputElement).checked;
    this.selecionadas.update((atual) => {
      const nova = new Set(atual);
      for (const conta of grupo.contas) {
        if (marcar) nova.add(conta.id);
        else nova.delete(conta.id);
      }
      return nova;
    });
  }

  /** A conta de água do grupo "Aluguel + taxas", para abrir o PDF da CORSAN. */
  protected pdfDaAgua(grupo: GrupoLancado): Conta | null {
    return grupo.tipo === 'mes' ? (grupo.contas.find((c) => c.tipo === 'agua' && c.tem_pdf) ?? null) : null;
  }

  protected readonly excluindo = signal(false);

  async excluirSelecionadas(): Promise<void> {
    const ids = [...this.selecionadas()];
    if (!ids.length) return;
    const contas = this.contas().filter((c) => ids.includes(c.id));
    const pagas = contas.some((c) => c.cobrancas.some((cob) => cob.paga));
    const linhas = this.linhasMarcadas();
    const aviso =
      `Excluir ${linhas} linha(s) (${ids.length} conta(s) lançadas)?` +
      (pagas ? ' Algumas têm pagamentos marcados.' : '') +
      (contas.some((c) => c.tem_pdf) ? ' Os PDFs também serão apagados.' : '');
    if (!(await this.dialogo.confirmar(aviso, { botao: 'Excluir' }))) return;

    this.excluindo.set(true);
    const excluidas: number[] = [];
    for (const id of ids) {
      try {
        await firstValueFrom(this.api.excluirConta(id));
        excluidas.push(id);
      } catch (erro) {
        this.erroLista.set(mensagemDeErro(erro));
      }
    }
    this.contas.update((lista) => lista.filter((c) => !excluidas.includes(c.id)));
    this.selecionadas.set(new Set());
    this.excluindo.set(false);
    if (excluidas.length) this.dialogo.sucesso(`${linhas} linha(s) excluída(s)`);
  }
}
