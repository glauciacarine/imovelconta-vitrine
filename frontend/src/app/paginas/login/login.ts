import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { Logotipo } from '../../compartilhado/logotipo';
import { AuthService } from '../../core/auth.service';
import { mensagemDeErro } from '../../core/erros';

@Component({
  selector: 'app-login',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ReactiveFormsModule, RouterLink, Logotipo],
  templateUrl: './login.html',
})
export class Login {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly form = this.fb.group({
    identificador: ['', Validators.required],
    senha: ['', Validators.required],
  });

  protected readonly erro = signal<string | null>(null);
  protected readonly enviando = signal(false);

  // ---- "Esqueci minha senha" ----
  protected readonly mostrarPedido = signal(false);
  protected readonly pedidoEnviado = signal(false);
  protected readonly erroPedido = signal<string | null>(null);
  protected readonly formPedido = this.fb.group({
    identificador: ['', Validators.required],
  });

  entrar(): void {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }

    const { identificador, senha } = this.form.getRawValue();
    this.erro.set(null);
    this.enviando.set(true);

    this.auth.entrar(identificador, senha).subscribe({
      // Com senha provisória, vai direto criar a senha própria
      next: (usuario) => this.router.navigate([usuario.trocar_senha ? '/trocar-senha' : '/painel']),
      error: (erro) => {
        this.erro.set(mensagemDeErro(erro));
        this.enviando.set(false);
      },
    });
  }

  abrirPedido(): void {
    this.mostrarPedido.update((aberto) => !aberto);
    this.pedidoEnviado.set(false);
    this.erroPedido.set(null);
    // Aproveita o que a pessoa já digitou no login
    this.formPedido.setValue({ identificador: this.form.controls.identificador.value });
  }

  pedirNovaSenha(): void {
    if (this.formPedido.invalid) {
      this.formPedido.markAllAsTouched();
      return;
    }
    this.erroPedido.set(null);
    this.auth.pedirNovaSenha(this.formPedido.getRawValue().identificador).subscribe({
      next: () => this.pedidoEnviado.set(true),
      error: (erro) => this.erroPedido.set(mensagemDeErro(erro)),
    });
  }
}
