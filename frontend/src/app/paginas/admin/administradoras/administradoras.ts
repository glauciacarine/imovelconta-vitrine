import { ChangeDetectionStrategy, Component, OnInit, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';

import { Icone } from '../../../compartilhado/icone';
import { SenhaGerada } from '../../../compartilhado/senha-gerada';
import { ApiService } from '../../../core/api.service';
import { Dialogo } from '../../../core/dialogo.service';
import { mensagemDeErro } from '../../../core/erros';
import { Administradora } from '../../../core/modelos';

/** Cadastro de administradores. Todos têm os mesmos poderes. */
@Component({
  selector: 'app-administradoras',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ReactiveFormsModule, Icone, SenhaGerada],
  templateUrl: './administradoras.html',
})
export class Administradoras implements OnInit {
  private readonly api = inject(ApiService);
  protected readonly dialogo = inject(Dialogo);

  protected readonly administradoras = signal<Administradora[]>([]);
  protected readonly senhaGerada = signal<{ nome: string; senha: string } | null>(null);
  protected readonly erroLista = signal<string | null>(null);
  protected readonly erroFormulario = signal<string | null>(null);
  protected readonly salvando = signal(false);
  protected readonly editando = signal<Administradora | null>(null);

  protected readonly form = inject(NonNullableFormBuilder).group({
    nome: ['', [Validators.required, Validators.maxLength(100)]],
    email: ['', [Validators.email, Validators.maxLength(150)]],
    login: ['', Validators.maxLength(30)],
  });

  ngOnInit(): void {
    this.api.listarAdministradoras().subscribe({
      next: (lista) => this.administradoras.set(lista),
      error: (erro) => this.erroLista.set(mensagemDeErro(erro)),
    });
  }

  editar(administradora: Administradora): void {
    this.editando.set(administradora);
    this.erroFormulario.set(null);
    this.form.setValue({
      nome: administradora.nome,
      email: administradora.email ?? '',
      login: administradora.login ?? '',
    });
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

    if (emEdicao) {
      this.api.atualizarAdministradora(emEdicao.id, dados).subscribe({
        next: (atualizada) => {
          this.substituir(atualizada);
          this.cancelarEdicao();
          this.salvando.set(false);
        },
        error: (erro) => {
          this.erroFormulario.set(mensagemDeErro(erro));
          this.salvando.set(false);
        },
      });
      return;
    }

    this.api.criarAdministradora(dados).subscribe({
      next: ({ administradora, senha }) => {
        this.administradoras.update((lista) =>
          [...lista, administradora].sort((a, b) => a.nome.localeCompare(b.nome, 'pt-BR')),
        );
        this.senhaGerada.set({ nome: administradora.nome, senha });
        this.form.reset();
        this.salvando.set(false);
      },
      error: (erro) => {
        this.erroFormulario.set(mensagemDeErro(erro));
        this.salvando.set(false);
      },
    });
  }

  async alternar(administradora: Administradora): Promise<void> {
    const pergunta = administradora.ativo
      ? `Desativar ${administradora.nome}? O acesso é cortado na hora.`
      : `Reativar ${administradora.nome}?`;
    if (!(await this.dialogo.confirmar(pergunta))) return;

    this.api.alternarAdministradora(administradora.id).subscribe({
      next: (atualizada) => this.substituir(atualizada),
      error: (erro) => this.erroLista.set(mensagemDeErro(erro)),
    });
  }

  async novaSenha(administradora: Administradora): Promise<void> {
    if (!(await this.dialogo.confirmar(`Gerar uma senha provisória para ${administradora.nome}? A senha atual deixa de funcionar.`))) {
      return;
    }
    this.api.senhaProvisoriaDeAdministradora(administradora.id).subscribe({
      next: ({ senha }) => {
        this.senhaGerada.set({ nome: administradora.nome, senha });
        this.substituir({ ...administradora, trocar_senha: true });
      },
      error: (erro) => this.erroLista.set(mensagemDeErro(erro)),
    });
  }

  private substituir(atualizada: Administradora): void {
    this.administradoras.update((lista) => lista.map((a) => (a.id === atualizada.id ? atualizada : a)));
  }
}
