import { ChangeDetectionStrategy, Component, OnInit, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule } from '@angular/forms';

import { Icone } from '../../../compartilhado/icone';
import { ApiService } from '../../../core/api.service';
import { Dialogo } from '../../../core/dialogo.service';
import { mensagemDeErro } from '../../../core/erros';
import { ChavePix, CobrancaPix, TipoPix } from '../../../core/modelos';

const COBRANCAS: CobrancaPix[] = ['mes', 'internet'];

/** Cobranças → Pix: a chave Pix de cada cobrança (tipo, chave e nome de quem recebe). */
@Component({
  selector: 'app-pix',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ReactiveFormsModule, Icone],
  templateUrl: './pix.html',
})
export class Pix implements OnInit {
  private readonly api = inject(ApiService);
  private readonly dialogo = inject(Dialogo);

  protected readonly nomesCobranca: Record<CobrancaPix, string> = { mes: 'Cobrança do mês', internet: 'Internet' };
  protected readonly tipos: { valor: TipoPix; nome: string; exemplo: string }[] = [
    { valor: 'email', nome: 'E-mail', exemplo: 'nome@exemplo.com' },
    { valor: 'celular', nome: 'Celular', exemplo: '(54) 99999-9999' },
    { valor: 'aleatoria', nome: 'Chave aleatória', exemplo: '32 letras e números, com ou sem tracinhos' },
    { valor: 'cpf', nome: 'CPF', exemplo: '000.000.000-00' },
    { valor: 'cnpj', nome: 'CNPJ', exemplo: '00.000.000/0000-00' },
  ];

  protected readonly chaves = signal<ChavePix[]>([]);
  protected readonly editando = signal<ChavePix | null>(null);
  protected readonly erroLista = signal<string | null>(null);
  protected readonly erroFormulario = signal<string | null>(null);
  protected readonly salvando = signal(false);
  protected readonly salvo = signal(false);

  protected readonly form = inject(NonNullableFormBuilder).group({
    cobranca: ['mes' as CobrancaPix],
    tipo: ['' as TipoPix],
    chave: [''],
    nome: [''],
  });
  private readonly tipoEscolhido = toSignal(this.form.controls.tipo.valueChanges, { initialValue: '' as TipoPix });

  /** Cobranças que ainda não têm chave (só elas aparecem numa chave nova). */
  protected readonly cobrancasLivres = computed(() =>
    COBRANCAS.filter((c) => !this.chaves().some((chave) => chave.cobranca === c)),
  );
  protected readonly opcoesCobranca = computed(() => {
    const atual = this.editando()?.cobranca;
    return COBRANCAS.filter((c) => c === atual || this.cobrancasLivres().includes(c));
  });
  protected readonly exemplo = computed(() => this.tipos.find((t) => t.valor === this.tipoEscolhido())?.exemplo ?? '');

  ngOnInit(): void {
    this.api.listarPix().subscribe({
      next: (lista) => {
        this.chaves.set(lista);
        this.cancelar();
      },
      error: (erro) => this.erroLista.set(mensagemDeErro(erro)),
    });
  }

  editar(chave: ChavePix): void {
    this.editando.set(chave);
    this.erroFormulario.set(null);
    this.form.setValue({ cobranca: chave.cobranca, tipo: chave.tipo, chave: chave.chave_formatada, nome: chave.nome });
  }

  cancelar(): void {
    this.editando.set(null);
    this.erroFormulario.set(null);
    this.form.reset({ cobranca: this.cobrancasLivres()[0] ?? 'mes', tipo: '', chave: '', nome: '' });
  }

  salvar(): void {
    const dados = this.form.getRawValue();
    const emEdicao = this.editando();
    this.erroFormulario.set(null);
    this.salvando.set(true);
    const pedido = emEdicao ? this.api.atualizarPix(emEdicao.id, dados) : this.api.criarPix(dados);
    pedido.subscribe({
      next: (chave) => {
        this.chaves.update((lista) =>
          [...lista.filter((c) => c.id !== chave.id), chave].sort(
            (a, b) => COBRANCAS.indexOf(a.cobranca) - COBRANCAS.indexOf(b.cobranca),
          ),
        );
        this.cancelar();
        this.salvando.set(false);
        this.salvo.set(true);
        setTimeout(() => this.salvo.set(false), 3000);
      },
      error: (erro) => {
        this.erroFormulario.set(mensagemDeErro(erro));
        this.salvando.set(false);
      },
    });
  }

  async excluir(chave: ChavePix): Promise<void> {
    const ok = await this.dialogo.confirmar(
      `Excluir a chave Pix da ${this.nomesCobranca[chave.cobranca]}? Ela some do painel dos(as) Moradores(as).`,
    );
    if (!ok) return;
    this.api.excluirPix(chave.id).subscribe({
      next: () => {
        this.chaves.update((lista) => lista.filter((c) => c.id !== chave.id));
        if (this.editando()?.id === chave.id) this.cancelar();
        else if (!this.editando()) this.form.controls.cobranca.setValue(this.cobrancasLivres()[0] ?? 'mes');
      },
      error: (erro) => this.erroLista.set(mensagemDeErro(erro)),
    });
  }
}
