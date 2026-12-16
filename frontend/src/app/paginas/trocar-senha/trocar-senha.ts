import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import {
  AbstractControl,
  NonNullableFormBuilder,
  ReactiveFormsModule,
  ValidationErrors,
  ValidatorFn,
  Validators,
} from '@angular/forms';

import { Router } from '@angular/router';

import { AuthService } from '../../core/auth.service';
import { mensagemDeErro } from '../../core/erros';

/** Validação do formulário inteiro: a nova senha e a confirmação precisam ser iguais. */
const senhasIguais: ValidatorFn = (form: AbstractControl): ValidationErrors | null => {
  const nova = form.get('nova_senha')?.value;
  const confirmacao = form.get('confirmacao')?.value;
  return nova && confirmacao && nova !== confirmacao ? { senhasDiferentes: true } : null;
};

@Component({
  selector: 'app-trocar-senha',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ReactiveFormsModule],
  templateUrl: './trocar-senha.html',
})
export class TrocarSenha {
  protected readonly auth = inject(AuthService);
  private readonly router = inject(Router);

  protected readonly form = inject(NonNullableFormBuilder).group(
    {
      senha_atual: ['', Validators.required],
      nova_senha: ['', [Validators.required, Validators.minLength(8)]],
      confirmacao: ['', Validators.required],
    },
    { validators: senhasIguais },
  );

  protected readonly erro = signal<string | null>(null);
  protected readonly sucesso = signal(false);
  protected readonly enviando = signal(false);

  salvar(): void {
    this.sucesso.set(false);
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      this.erro.set(this.motivoDoFormularioInvalido());
      return;
    }

    const { senha_atual, nova_senha } = this.form.getRawValue();
    const eraProvisoria = this.auth.precisaTrocarSenha();
    this.erro.set(null);
    this.enviando.set(true);

    this.auth.trocarSenha(senha_atual, nova_senha).subscribe({
      next: () => {
        if (eraProvisoria) {
          // Senha própria criada: libera o sistema
          this.router.navigate(['/painel']);
          return;
        }
        this.sucesso.set(true);
        this.form.reset();
        this.enviando.set(false);
      },
      error: (erro) => {
        this.erro.set(mensagemDeErro(erro));
        this.enviando.set(false);
      },
    });
  }

  /** Explica o que falta antes de enviar ao servidor. */
  private motivoDoFormularioInvalido(): string {
    const { senha_atual, nova_senha, confirmacao } = this.form.controls;
    if (senha_atual.hasError('required')) return 'Informe a sua senha atual.';
    if (nova_senha.hasError('required')) return 'Informe a nova senha.';
    if (nova_senha.hasError('minlength')) return 'A nova senha precisa ter pelo menos 8 caracteres.';
    if (confirmacao.hasError('required')) return 'Repita a nova senha.';
    if (this.form.hasError('senhasDiferentes')) return 'A nova senha e a confirmação não são iguais.';
    return 'Confira os campos.';
  }
}
