import { ChangeDetectionStrategy, Component, OnInit, computed, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';

import { Icone } from '../../../compartilhado/icone';
import { ApiService } from '../../../core/api.service';
import { Dialogo } from '../../../core/dialogo.service';
import { mensagemDeErro } from '../../../core/erros';
import { Apartamento, RedeWifi } from '../../../core/modelos';
import { ordenarLista } from '../../../core/ordenacao';

/** Redes Wi-Fi do prédio e quais apartamentos usam cada uma. */
@Component({
  selector: 'app-wifi',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ReactiveFormsModule, Icone],
  templateUrl: './wifi.html',
})
export class Wifi implements OnInit {
  private readonly api = inject(ApiService);
  protected readonly dialogo = inject(Dialogo);

  protected readonly redes = signal<RedeWifi[]>([]);
  protected readonly apartamentos = signal<Apartamento[]>([]);
  protected readonly selecionados = signal<Set<number>>(new Set());
  protected readonly editando = signal<RedeWifi | null>(null);
  protected readonly erroLista = signal<string | null>(null);
  protected readonly erroFormulario = signal<string | null>(null);
  protected readonly salvando = signal(false);
  protected readonly salvo = signal(false);

  /** Apartamentos ativos e, se estiver editando, também os inativos que já estão na rede. */
  protected readonly opcoes = computed(() => {
    const naRede = new Set(this.editando()?.apartamentos.map((a) => a.id) ?? []);
    return ordenarLista(
      this.apartamentos().filter((a) => a.ativo || naRede.has(a.id)),
      (a) => a.numero,
      'asc',
    );
  });

  protected readonly form = inject(NonNullableFormBuilder).group({
    nome: ['', [Validators.required, Validators.maxLength(100)]],
    senha: ['', Validators.maxLength(100)],
  });

  ngOnInit(): void {
    this.api.listarApartamentos().subscribe((lista) => this.apartamentos.set(lista));
    this.api.listarRedes().subscribe({
      next: (lista) => this.redes.set(lista),
      error: (erro) => this.erroLista.set(mensagemDeErro(erro)),
    });
  }

  marcado(apartamentoId: number): boolean {
    return this.selecionados().has(apartamentoId);
  }

  alternarApartamento(apartamentoId: number): void {
    this.selecionados.update((atual) => {
      const novo = new Set(atual);
      if (novo.has(apartamentoId)) novo.delete(apartamentoId);
      else novo.add(apartamentoId);
      return novo;
    });
  }

  marcarTodos(): void {
    this.selecionados.set(new Set(this.opcoes().map((a) => a.id)));
  }

  desmarcarTodos(): void {
    this.selecionados.set(new Set());
  }

  editar(rede: RedeWifi): void {
    this.editando.set(rede);
    this.erroFormulario.set(null);
    this.form.setValue({ nome: rede.nome, senha: rede.senha ?? '' });
    this.selecionados.set(new Set(rede.apartamentos.map((a) => a.id)));
  }

  cancelar(): void {
    this.editando.set(null);
    this.erroFormulario.set(null);
    this.form.reset();
    this.selecionados.set(new Set());
  }

  salvar(): void {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      this.erroFormulario.set('Informe o nome da rede.');
      return;
    }

    const dados = { ...this.form.getRawValue(), apartamento_ids: [...this.selecionados()] };
    const emEdicao = this.editando();
    this.erroFormulario.set(null);
    this.salvando.set(true);

    const pedido = emEdicao ? this.api.atualizarRede(emEdicao.id, dados) : this.api.criarRede(dados);
    pedido.subscribe({
      next: (rede) => {
        this.redes.update((lista) => {
          const outras = lista.filter((r) => r.id !== rede.id);
          return [...outras, rede].sort((a, b) => a.nome.localeCompare(b.nome, 'pt-BR'));
        });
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

  async excluir(rede: RedeWifi): Promise<void> {
    if (!(await this.dialogo.confirmar(`Excluir a rede "${rede.nome}"? Ela deixa de aparecer para quem mora no apartamento.`))) return;

    this.api.excluirRede(rede.id).subscribe({
      next: () => {
        this.redes.update((lista) => lista.filter((r) => r.id !== rede.id));
        if (this.editando()?.id === rede.id) this.cancelar();
        this.dialogo.sucesso('Rede excluída');
      },
      error: (erro) => this.erroLista.set(mensagemDeErro(erro)),
    });
  }
}
