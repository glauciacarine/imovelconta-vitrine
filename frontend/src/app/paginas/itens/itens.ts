import { ChangeDetectionStrategy, Component, OnInit, computed, inject, input, signal } from '@angular/core';

import { ApiService } from '../../core/api.service';
import { mensagemDeErro } from '../../core/erros';
import { Painel } from '../../core/modelos';
import { Visualizacao } from '../../core/visualizacao.service';

type ItemDoPainel = Painel['apartamentos'][number]['itens'][number];

/**
 * Aba "Itens emprestados" da moradora: o que é do prédio e está no apartamento dela.
 * Só leitura. A administração também abre esta página para ver como a moradora vê
 * (/admin/moradores/:id/itens).
 */
@Component({
  selector: 'app-itens',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './itens.html',
})
export class ItensEmprestados implements OnInit {
  private readonly api = inject(ApiService);
  private readonly visualizacao = inject(Visualizacao);

  /** Vem do endereço quando a administração está vendo a página de outra pessoa. */
  readonly id = input<string>();

  protected readonly dados = signal<Painel | null>(null);
  protected readonly erro = signal<string | null>(null);

  protected readonly apartamentosComItens = computed(
    () => this.dados()?.apartamentos.filter((a) => a.itens.length > 0) ?? [],
  );
  /** Itens separados por categoria (tipo), categorias e itens em ordem alfabética. */
  protected porCategoria(itens: ItemDoPainel[]): { categoria: string; itens: ItemDoPainel[] }[] {
    const comparar = (a: string, b: string) => a.localeCompare(b, 'pt-BR', { sensitivity: 'base' });
    const grupos = new Map<string, ItemDoPainel[]>();
    for (const item of itens) {
      const categoria = item.tipo_nome || 'Outro';
      grupos.set(categoria, [...(grupos.get(categoria) ?? []), item]);
    }
    return [...grupos.entries()]
      .sort(([a], [b]) => comparar(a, b))
      .map(([categoria, lista]) => ({ categoria, itens: [...lista].sort((a, b) => comparar(a.nome, b.nome)) }));
  }

  protected readonly variosApartamentos = computed(() => (this.dados()?.apartamentos.length ?? 0) > 1);

  ngOnInit(): void {
    const id = this.id();
    this.visualizacao.nome.set(null);
    const pedido = id ? this.api.painelDe(Number(id)) : this.api.painel();
    pedido.subscribe({
      next: (dados) => {
        this.dados.set(dados);
        if (id) this.visualizacao.nome.set(dados.usuario.nome);
      },
      error: (erro) => this.erro.set(mensagemDeErro(erro)),
    });
  }
}
