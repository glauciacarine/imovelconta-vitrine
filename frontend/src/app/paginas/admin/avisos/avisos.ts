import { CdkDrag, CdkDragDrop, CdkDragHandle, CdkDropList, moveItemInArray } from '@angular/cdk/drag-drop';
import { ChangeDetectionStrategy, Component, OnInit, computed, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';

import { Icone } from '../../../compartilhado/icone';
import { ApiService } from '../../../core/api.service';
import { Dialogo } from '../../../core/dialogo.service';
import { mensagemDeErro } from '../../../core/erros';
import { DataBrPipe } from '../../../core/formatos';
import { Apartamento, Aviso } from '../../../core/modelos';
import { ordenarLista } from '../../../core/ordenacao';

@Component({
  selector: 'app-avisos',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ReactiveFormsModule, CdkDropList, CdkDrag, CdkDragHandle, Icone, DataBrPipe],
  templateUrl: './avisos.html',
})
export class Avisos implements OnInit {
  private readonly api = inject(ApiService);
  protected readonly dialogo = inject(Dialogo);

  protected readonly avisos = signal<Aviso[]>([]);
  protected readonly apartamentos = signal<Apartamento[]>([]);
  protected readonly editando = signal<Aviso | null>(null);
  protected readonly erroLista = signal<string | null>(null);
  protected readonly erroFormulario = signal<string | null>(null);
  protected readonly ordemSalva = signal(false);
  protected readonly salvando = signal(false);

  protected readonly apartamentosEmOrdem = computed(() =>
    ordenarLista(this.apartamentos(), (a) => a.numero, 'asc'),
  );

  protected readonly form = inject(NonNullableFormBuilder).group({
    titulo: ['', [Validators.required, Validators.maxLength(150)]],
    texto: ['', Validators.required],
    apartamento_id: [null as number | null], // null = todos os apartamentos
  });

  ngOnInit(): void {
    this.api.listarApartamentos().subscribe((lista) => this.apartamentos.set(lista));
    this.api.listarAvisos().subscribe({
      next: (lista) => this.avisos.set(lista),
      error: (erro) => this.erroLista.set(mensagemDeErro(erro)),
    });
  }

  // ---------- Ordem (arrastar e setas) ----------

  /** Chamado pelo Angular CDK quando a pessoa solta um aviso arrastado. */
  soltar(evento: CdkDragDrop<Aviso[]>): void {
    if (evento.previousIndex === evento.currentIndex) return;

    const anterior = this.avisos();
    const nova = [...anterior];
    moveItemInArray(nova, evento.previousIndex, evento.currentIndex);
    this.avisos.set(nova); // muda na tela na hora...

    this.api.salvarOrdemDosAvisos(nova.map((a) => a.id)).subscribe({
      next: (lista) => {
        this.avisos.set(lista);
        this.mostrarOrdemSalva();
      },
      error: (erro) => {
        this.avisos.set(anterior); // ...e desfaz se o servidor não conseguir salvar
        this.erroLista.set(mensagemDeErro(erro));
      },
    });
  }

  mover(aviso: Aviso, direcao: 'cima' | 'baixo'): void {
    this.api.moverAviso(aviso.id, direcao).subscribe({
      next: (lista) => {
        this.avisos.set(lista);
        this.mostrarOrdemSalva();
      },
      error: (erro) => this.erroLista.set(mensagemDeErro(erro)),
    });
  }

  private mostrarOrdemSalva(): void {
    this.ordemSalva.set(true);
    setTimeout(() => this.ordemSalva.set(false), 2000);
  }

  // ---------- Criar e editar ----------

  editar(aviso: Aviso): void {
    this.editando.set(aviso);
    this.erroFormulario.set(null);
    this.form.setValue({ titulo: aviso.titulo, texto: aviso.texto, apartamento_id: aviso.apartamento_id });
  }

  cancelarEdicao(): void {
    this.editando.set(null);
    this.erroFormulario.set(null);
    this.form.reset();
  }

  salvar(): void {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    this.erroFormulario.set(null);
    this.salvando.set(true);

    const dados = this.form.getRawValue();
    const emEdicao = this.editando();
    const pedido = emEdicao ? this.api.atualizarAviso(emEdicao.id, dados) : this.api.criarAviso(dados);

    pedido.subscribe({
      next: (aviso) => {
        if (emEdicao) {
          this.avisos.update((lista) => lista.map((a) => (a.id === aviso.id ? aviso : a)));
        } else {
          this.avisos.update((lista) => [aviso, ...lista]); // aviso novo entra no topo
        }
        this.cancelarEdicao();
        this.salvando.set(false);
      },
      error: (erro) => {
        this.erroFormulario.set(mensagemDeErro(erro));
        this.salvando.set(false);
      },
    });
  }

  // ---------- Mostrar/ocultar e excluir ----------

  alternar(aviso: Aviso): void {
    this.api.alternarAviso(aviso.id).subscribe({
      next: (atualizado) =>
        this.avisos.update((lista) => lista.map((a) => (a.id === atualizado.id ? atualizado : a))),
      error: (erro) => this.erroLista.set(mensagemDeErro(erro)),
    });
  }

  async excluir(aviso: Aviso): Promise<void> {
    if (!(await this.dialogo.confirmar('Excluir este aviso?'))) return;
    this.api.excluirAviso(aviso.id).subscribe({
      next: () => {
        this.avisos.update((lista) => lista.filter((a) => a.id !== aviso.id));
        if (this.editando()?.id === aviso.id) this.cancelarEdicao();
        this.dialogo.sucesso('Aviso excluído');
      },
      error: (erro) => this.erroLista.set(mensagemDeErro(erro)),
    });
  }
}
