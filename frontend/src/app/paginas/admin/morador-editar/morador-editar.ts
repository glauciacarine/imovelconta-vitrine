import { ChangeDetectionStrategy, Component, OnInit, computed, inject, input, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { SenhaGerada } from '../../../compartilhado/senha-gerada';
import { ApiService } from '../../../core/api.service';
import { Dialogo } from '../../../core/dialogo.service';
import { mensagemDeErro } from '../../../core/erros';
import { numeroBr } from '../../../core/formatos';
import { Apartamento, MoradorDetalhe } from '../../../core/modelos';
import { ordenarLista } from '../../../core/ordenacao';
import { PedidosSenhaService } from '../../../core/pedidos-senha.service';

@Component({
  selector: 'app-morador-editar',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ReactiveFormsModule, RouterLink, SenhaGerada],
  templateUrl: './morador-editar.html',
})
export class MoradorEditar implements OnInit {
  private readonly api = inject(ApiService);
  protected readonly dialogo = inject(Dialogo);
  private readonly router = inject(Router);
  private readonly pedidos = inject(PedidosSenhaService);

  /** Vem do endereço /admin/moradores/:id */
  readonly id = input.required<string>();

  protected readonly morador = signal<MoradorDetalhe | null>(null);
  protected readonly apartamentos = signal<Apartamento[]>([]);
  protected readonly erro = signal<string | null>(null);
  protected readonly salvando = signal(false);
  protected readonly senhaGerada = signal<string | null>(null);

  protected readonly apartamentosEmOrdem = computed(() =>
    ordenarLista(this.apartamentos(), (a) => a.numero, 'asc'),
  );

  protected readonly form = inject(NonNullableFormBuilder).group({
    nome: ['', Validators.required],
    email: ['', Validators.email],
    login: ['', Validators.pattern(/^[a-z0-9._-]{3,30}$/)],
    senha: ['', Validators.minLength(8)], // vazia = mantém a senha atual
    apartamento_id: [null as number | null],
    principal: [false],
    qtd_moradores: [''],
    ativo: [true],
    // Mudança (só a administração vê)
    data_chegada: [''],
    leitura_luz_chegada: [''],
    data_saida: [''],
    leitura_luz_saida: [''],
  });

  ngOnInit(): void {
    this.api.listarApartamentos().subscribe((lista) => this.apartamentos.set(lista));

    this.api.buscarMorador(Number(this.id())).subscribe({
      next: (morador) => {
        this.morador.set(morador);
        this.form.setValue({
          nome: morador.nome,
          email: morador.email ?? '',
          login: morador.login ?? '',
          senha: '',
          apartamento_id: morador.apartamento_id,
          principal: morador.principal,
          qtd_moradores: numeroBr(morador.qtd_moradores),
          ativo: morador.ativo,
          data_chegada: morador.data_chegada ?? '',
          leitura_luz_chegada: numeroBr(morador.leitura_luz_chegada ?? null),
          data_saida: morador.data_saida ?? '',
          leitura_luz_saida: numeroBr(morador.leitura_luz_saida ?? null),
        });
      },
      error: (erro) => this.erro.set(mensagemDeErro(erro)),
    });
  }

  async gerarSenha(): Promise<void> {
    const morador = this.morador();
    if (!morador) return;
    if (!(await this.dialogo.confirmar(`Gerar uma senha provisória para ${morador.nome}? A senha atual dela deixa de funcionar.`))) return;

    this.erro.set(null);
    this.pedidos.gerarSenhaProvisoria(morador.id).subscribe({
      next: ({ senha }) => {
        this.senhaGerada.set(senha);
        this.morador.set({ ...morador, trocar_senha: true });
      },
      error: (erro) => this.erro.set(mensagemDeErro(erro)),
    });
  }

  salvar(): void {
    const morador = this.morador();
    if (!morador) return;
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      this.erro.set('Confira os campos destacados.');
      return;
    }
    this.erro.set(null);
    this.salvando.set(true);

    this.api.atualizarMorador(morador.id, this.form.getRawValue()).subscribe({
      next: () => this.router.navigate(['/admin/moradores']),
      error: (erro) => {
        this.erro.set(mensagemDeErro(erro));
        this.salvando.set(false);
      },
    });
  }
}
