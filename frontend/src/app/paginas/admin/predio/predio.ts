import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule } from '@angular/forms';

import { ApiService } from '../../../core/api.service';
import { mensagemDeErro } from '../../../core/erros';
import { Predio } from '../../../core/modelos';

@Component({
  selector: 'app-predio',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ReactiveFormsModule],
  templateUrl: './predio.html',
})
export class PredioPagina implements OnInit {
  private readonly api = inject(ApiService);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly erro = signal<string | null>(null);
  protected readonly salvo = signal(false);
  protected readonly salvando = signal(false);

  protected readonly form = inject(NonNullableFormBuilder).group({
    nome: [''],
    logradouro: [''],
    numero: [''],
    bairro: [''],
    cidade: [''],
    uf: [''],
    cep: [''],
  });

  ngOnInit(): void {
    this.api.predio().subscribe({
      next: (predio) => this.preencher(predio),
      error: (erro) => this.erro.set(mensagemDeErro(erro)),
    });

    // Se a pessoa mexer no formulário depois de salvar, some o "Dados salvos."
    this.form.valueChanges
      .pipe(takeUntilDestroyed(this.destroyRef)) // para de escutar quando sai da página
      .subscribe(() => this.salvo.set(false));
  }

  salvar(): void {
    this.erro.set(null);
    this.salvando.set(true);
    this.api.salvarPredio(this.form.getRawValue()).subscribe({
      next: (predio) => {
        this.preencher(predio);
        this.salvo.set(true);
        this.salvando.set(false);
      },
      error: (erro) => {
        this.erro.set(mensagemDeErro(erro));
        this.salvando.set(false);
      },
    });
  }

  private preencher(predio: Predio): void {
    this.form.setValue(
      {
        nome: predio.nome ?? '',
        logradouro: predio.logradouro ?? '',
        numero: predio.numero ?? '',
        bairro: predio.bairro ?? '',
        cidade: predio.cidade ?? '',
        uf: predio.uf ?? '',
        cep: predio.cep_formatado,
      },
      { emitEvent: false }, // não dispara o valueChanges (senão apagaria o "Dados salvos.")
    );
  }
}
