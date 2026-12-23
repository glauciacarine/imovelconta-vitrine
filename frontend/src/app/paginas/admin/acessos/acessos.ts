import { ChangeDetectionStrategy, Component, OnInit, computed, inject, signal } from '@angular/core';

import { ApiService } from '../../../core/api.service';
import { mensagemDeErro } from '../../../core/erros';
import { DataBrPipe, DataHoraPipe, MesBrPipe } from '../../../core/formatos';
import { AcessosEVisitas, DiaContado } from '../../../core/modelos';

/** Acessos e visitas: só o usuário master vê. Entradas (logins) e visitas do Cloudflare. */
@Component({
  selector: 'app-acessos',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DataBrPipe, DataHoraPipe, MesBrPipe],
  templateUrl: './acessos.html',
})
export class Acessos implements OnInit {
  private readonly api = inject(ApiService);
  protected readonly dados = signal<AcessosEVisitas | null>(null);
  protected readonly erro = signal<string | null>(null);
  protected readonly carregando = signal(true);

  protected readonly maiorEntrada = computed(() => Math.max(1, ...(this.dados()?.entradas.por_dia ?? []).map((d) => d.entradas ?? 0)));

  ngOnInit(): void {
    this.api.acessosEVisitas().subscribe({
      next: (dados) => {
        this.dados.set(dados);
        this.carregando.set(false);
      },
      error: (erro) => {
        this.erro.set(mensagemDeErro(erro));
        this.carregando.set(false);
      },
    });
  }

  /** Altura da barra (em %), com um mínimo visível para os dias com algum valor. */
  protected altura(valor: number, maior: number): number {
    return valor ? Math.max(4, Math.round((valor / maior) * 100)) : 0;
  }

  protected maiorVisita(dias: DiaContado[]): number {
    return Math.max(1, ...dias.map((d) => d.visitas ?? 0));
  }

  /** "2026-12-23" → "23/12". */
  protected diaMes(data: string): string {
    const [, mes, dia] = data.split('-');
    return `${dia}/${mes}`;
  }
}
