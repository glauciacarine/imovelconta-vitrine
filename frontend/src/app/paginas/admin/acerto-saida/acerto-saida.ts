import { ChangeDetectionStrategy, Component, OnInit, computed, inject, input, signal } from '@angular/core';
import { FormArray, FormGroup, NonNullableFormBuilder, ReactiveFormsModule } from '@angular/forms';
import { toSignal } from '@angular/core/rxjs-interop';
import { RouterLink } from '@angular/router';

import { AcertoResumo } from '../../../compartilhado/acerto-resumo';
import { Icone } from '../../../compartilhado/icone';
import { ApiService } from '../../../core/api.service';
import { acessoEncerrado } from '../../../core/cobranca';
import { Dialogo } from '../../../core/dialogo.service';
import { mensagemDeErro } from '../../../core/erros';
import { DataBrPipe, NumeroBrPipe, ReaisPipe, numeroBr } from '../../../core/formatos';
import { Acerto, AcertoEntrada } from '../../../core/modelos';

/**
 * Número digitado: "19.494" → 19494 (ponto de milhar); "242,18" → 242.18.
 * Em dinheiro, o último separador com 2 casas é o dos centavos ("242.18" também vale).
 */
function numeroDoCampo(texto: string, dinheiro = false): number | null {
  let limpo = texto.replace(/R\$|kwh|\s/gi, '');
  if (!limpo) return null;
  if (limpo.includes(',')) limpo = limpo.replace(/\./g, '').replace(',', '.');
  else if (!(dinheiro && /\.\d{2}$/.test(limpo))) limpo = limpo.replace(/\./g, '');
  const numero = Number(limpo);
  return Number.isFinite(numero) ? numero : null;
}

/** Itens que quase sempre entram no acerto: um clique adiciona a linha. */
const ITENS_COMUNS = ['Material de pintura', 'Mão de obra', 'Taxa de limpeza'];

/** /admin/moradores/:id/acerto — acerto de saída do(a) morador(a). Só administradores. */
@Component({
  selector: 'app-acerto-saida',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ReactiveFormsModule, RouterLink, AcertoResumo, Icone, DataBrPipe, NumeroBrPipe, ReaisPipe],
  templateUrl: './acerto-saida.html',
})
export class AcertoSaida implements OnInit {
  private readonly api = inject(ApiService);
  private readonly dialogo = inject(Dialogo);
  private readonly fb = inject(NonNullableFormBuilder);

  /** Vem do endereço /admin/moradores/:id/acerto */
  readonly id = input.required<string>();

  protected readonly acerto = signal<Acerto | null>(null);
  protected readonly erro = signal<string | null>(null);
  protected readonly ocupado = signal(false);
  protected readonly itensComuns = ITENS_COMUNS;
  /** O acesso da pessoa já acabou (dia seguinte à saída): ela não vê o acerto no painel. */
  protected readonly encerrado = computed(() => acessoEncerrado(this.acerto()?.data_saida));

  imprimir(): void {
    window.print();
  }

  protected readonly form = this.fb.group({
    aluguel: [''],
    iptu: [''],
    internet: [''],
    condominio: [''],
    agua: [''],
    leitura_saida: [''],
    leitura_ultima_conta: [''],
    kwh_ultima_conta: [''],
    valor_ultima_conta: [''],
    observacao: [''],
    visivel_morador: [false],
    itens: this.fb.array<FormGroup>([]),
  });

  /** Valores dos campos da luz, para a regra de 3 aparecer na hora enquanto digita. */
  private readonly luz = toSignal(this.form.valueChanges, { initialValue: this.form.getRawValue() });

  /** Quantidade gasta (kWh) = leitura na saída − leitura do mês anterior. */
  protected readonly kwhGastos = computed(() => {
    const v = this.luz();
    const atual = numeroDoCampo(v.leitura_saida ?? '');
    const anterior = numeroDoCampo(v.leitura_ultima_conta ?? '');
    return atual !== null && anterior !== null && atual >= anterior ? Math.round((atual - anterior) * 1000) / 1000 : null;
  });

  /** R$ gastos de luz = kWh gastos × valor da conta anterior ÷ kWh da conta anterior. */
  protected readonly reaisDeLuz = computed(() => {
    const v = this.luz();
    const gastos = this.kwhGastos();
    const kwhConta = numeroDoCampo(v.kwh_ultima_conta ?? '');
    const valorConta = numeroDoCampo(v.valor_ultima_conta ?? '', true);
    if (gastos === null || !kwhConta || valorConta === null) return null;
    return Math.round((gastos * valorConta * 100) / kwhConta) / 100;
  });

  protected get itens(): FormArray<FormGroup> {
    return this.form.controls.itens;
  }

  ngOnInit(): void {
    this.api.buscarAcerto(Number(this.id())).subscribe({
      next: (acerto) => this.preencher(acerto),
      error: (erro) => this.erro.set(mensagemDeErro(erro)),
    });
  }

  private preencher(a: Acerto): void {
    const reais = (v: number | null) =>
      v ? v.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '';
    this.acerto.set(a);
    this.form.patchValue({
      aluguel: reais(a.aluguel),
      iptu: reais(a.iptu),
      internet: '',  // a internet não entra no acerto
      condominio: reais(a.condominio),
      agua: reais(a.agua),
      leitura_saida: a.leitura_saida === null ? '' : numeroBr(a.leitura_saida, 3),
      leitura_ultima_conta: a.leitura_ultima_conta === null ? '' : numeroBr(a.leitura_ultima_conta, 3),
      kwh_ultima_conta: a.kwh_ultima_conta === null ? '' : numeroBr(a.kwh_ultima_conta, 3),
      valor_ultima_conta: reais(a.valor_ultima_conta),
      observacao: a.observacao ?? '',
      visivel_morador: a.visivel_morador,
    });
    this.itens.clear();
    for (const item of a.itens) {
      this.adicionarItem(item.descricao, reais(Number(item.valor)), item.devolver);
    }
  }

  adicionarItem(descricao = '', valor = '', devolver = false): void {
    this.itens.push(this.fb.group({ descricao: [descricao], valor: [valor], devolver: [devolver] }));
  }

  removerItem(posicao: number): void {
    this.itens.removeAt(posicao);
  }

  /** O valor no campo de água é diferente da sugestão (última conta ÷ 30 × dias morados)? */
  protected aguaDiferenteDaSugestao(): boolean {
    const a = this.acerto();
    const campo = numeroDoCampo(this.luz().agua ?? '', true) ?? 0;
    return !!a && Math.abs(campo - a.agua_sugerida) > 0.004;
  }

  protected usarAguaSugerida(): void {
    const a = this.acerto();
    if (!a) return;
    this.form.controls.agua.setValue(
      a.agua_sugerida.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }),
    );
  }

  private dados(): AcertoEntrada {
    return this.form.getRawValue() as AcertoEntrada;
  }

  /** Calcula sem salvar: a pessoa ainda não vê. */
  calcular(): void {
    this.enviar(this.api.simularAcerto(Number(this.id()), this.dados()), false);
  }

  /** Salva: a partir daqui, a pessoa vê o acerto no painel dela. */
  async salvar(): Promise<void> {
    // Só confirma quando o acerto vai passar a aparecer para a pessoa agora
    const mostrar = this.form.controls.visivel_morador.value;
    if (mostrar && !this.acerto()?.visivel_morador && !this.encerrado()) {
      const ok = await this.dialogo.confirmar(
        `Com "Mostrar este acerto" marcado, ${this.acerto()?.morador_nome ?? 'a pessoa'} passa a ver o acerto no painel. Salvar?`,
        { botao: 'Salvar' },
      );
      if (!ok) return;
    }
    this.enviar(this.api.salvarAcerto(Number(this.id()), this.dados()), true);
  }

  private enviar(pedido: ReturnType<ApiService['simularAcerto']>, salvando: boolean): void {
    this.erro.set(null);
    this.ocupado.set(true);
    pedido.subscribe({
      next: (acerto) => {
        this.ocupado.set(false);
        this.acerto.set(acerto);
        if (salvando) {
          this.dialogo.sucesso(acerto.visivel_morador ? 'Acerto salvo e visível para o(a) morador(a)' : 'Acerto salvo: só a administração vê');
        }
        document.getElementById('resultado-acerto')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      },
      error: (erro) => {
        this.ocupado.set(false);
        this.erro.set(mensagemDeErro(erro));
      },
    });
  }

  async excluir(): Promise<void> {
    if (!(await this.dialogo.confirmar('Excluir o acerto? A pessoa deixa de ver no painel.', { botao: 'Excluir' }))) return;
    this.api.excluirAcerto(Number(this.id())).subscribe({
      next: () => {
        this.dialogo.sucesso('Acerto excluído');
        this.ngOnInit();
      },
      error: (erro) => this.erro.set(mensagemDeErro(erro)),
    });
  }
}
