import { ChangeDetectionStrategy, Component, OnInit, computed, inject, input, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { forkJoin } from 'rxjs';

import { ColunaOrdenavel } from '../../../compartilhado/coluna-ordenavel';
import { Icone } from '../../../compartilhado/icone';
import { ApiService } from '../../../core/api.service';
import { Dialogo } from '../../../core/dialogo.service';
import { mensagemDeErro } from '../../../core/erros';
import { DataBrPipe, NumeroBrPipe, ReaisPipe, NomesPipe } from '../../../core/formatos';
import { Apartamento, ApartamentoDetalhe, Item } from '../../../core/modelos';
import { Ordenacao, Valor } from '../../../core/ordenacao';

/** Qual parte dos apartamentos a página mostra (vem da rota: data { visao }). */
export type Visao = 'dados' | 'valores' | 'medidas' | 'itens';

const TITULOS: Record<Visao, { titulo: string; texto: string }> = {
  dados: { titulo: 'Apartamentos · Dados', texto: 'Cadastre e consulte os dados de cada apartamento.' },
  valores: {
    titulo: 'Apartamentos · Valores',
    texto: 'Aluguel, condomínio, IPTU e internet de cada apartamento, e o próximo reajuste do aluguel.',
  },
  medidas: { titulo: 'Apartamentos · Medidas', texto: 'Área total e cômodos de cada apartamento, em m².' },
  itens: { titulo: 'Apartamentos · Itens emprestados', texto: 'O que cada apartamento tem emprestado, por categoria.' },
};

type Coluna =
  | 'numero'
  | 'descricao'
  | 'moradores'
  | 'instalacao'
  | 'area'
  | 'aluguel'
  | 'aluguelDesde'
  | 'condominio'
  | 'iptu'
  | 'internet'
  | 'total'
  | 'situacao';

/** Soma dos valores mensais do apartamento (aluguel + condomínio + IPTU + internet). */
function totalMensal(a: Apartamento): number | null {
  const valores = [a.valor_aluguel, a.valor_condominio, a.valor_iptu, a.valor_internet].filter(
    (v): v is number => v !== null,
  );
  return valores.length ? valores.reduce((soma, v) => soma + v, 0) : null;
}

@Component({
  selector: 'app-apartamentos',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ReactiveFormsModule, RouterLink, ColunaOrdenavel, Icone, DataBrPipe, NumeroBrPipe, ReaisPipe, NomesPipe],
  templateUrl: './apartamentos.html',
})
export class Apartamentos implements OnInit {
  private readonly api = inject(ApiService);
  protected readonly dialogo = inject(Dialogo);

  /** Vem da rota: dados (padrão), valores, medidas ou itens. */
  readonly visao = input<Visao, string | undefined>('dados', {
    transform: (v) => (v === 'valores' || v === 'medidas' || v === 'itens' ? v : 'dados'),
  });
  protected readonly titulo = computed(() => TITULOS[this.visao()]);

  protected readonly apartamentos = signal<Apartamento[]>([]);
  /** Só na visão de itens: o detalhe (com os itens) de cada apartamento. */
  protected readonly detalhes = signal<ApartamentoDetalhe[]>([]);
  protected readonly carregando = signal(true);
  protected readonly erroLista = signal<string | null>(null);
  protected readonly erroFormulario = signal<string | null>(null);
  protected readonly salvando = signal(false);

  // ---- Ordenação das colunas (fica guardada no navegador) ----
  protected readonly ordem = new Ordenacao<Coluna>(
    'apartamentos',
    ['numero', 'descricao', 'moradores', 'instalacao', 'area', 'aluguel', 'aluguelDesde', 'condominio', 'iptu', 'internet', 'total', 'situacao'],
    'numero',
  );
  private readonly colunas: Record<Coluna, (a: Apartamento) => Valor> = {
    numero: (a) => a.numero,
    descricao: (a) => a.descricao,
    moradores: (a) => a.qtd_moradores,
    instalacao: (a) => a.instalacao_rge,
    area: (a) => this.somaComodos(a) || null,
    aluguel: (a) => a.valor_aluguel,
    aluguelDesde: (a) => a.aluguel_desde, // "AAAA-MM-DD" já ordena certo como texto
    condominio: (a) => a.valor_condominio,
    iptu: (a) => a.valor_iptu,
    internet: (a) => a.valor_internet,
    total: (a) => totalMensal(a),
    situacao: (a) => (a.ativo ? 0 : 1), // ativos primeiro
  };
  protected readonly totalMensal = totalMensal;

  /** Soma de cada coluna de valor, para a linha de totais. */
  protected readonly totais = computed(() => {
    const ativos = this.apartamentos().filter((a) => a.ativo);
    const somar = (valor: (a: Apartamento) => number | null) =>
      ativos.reduce((soma, a) => soma + (valor(a) ?? 0), 0);
    return {
      aluguel: somar((a) => a.valor_aluguel),
      condominio: somar((a) => a.valor_condominio),
      iptu: somar((a) => a.valor_iptu),
      internet: somar((a) => a.valor_internet),
      total: somar(totalMensal),
    };
  });

  protected readonly apartamentosOrdenados = computed(() =>
    this.ordem.ordenar(this.apartamentos(), this.colunas),
  );

  /** Dados: a soma dos cômodos com duas casas ("41,35 m²"); vazio se nenhum cômodo tem área. */
  protected areaDosComodos(a: Apartamento): string {
    const soma = this.somaComodos(a);
    return soma ? `${soma.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} m²` : '';
  }

  /** Medidas: soma das áreas dos cômodos (m²). */
  protected somaComodos(a: Apartamento): number {
    return Math.round((a.comodos ?? []).reduce((soma, c) => soma + (c.area_m2 ?? 0), 0) * 1000) / 1000;
  }

  /** Itens: cada apartamento (na ordem do número) com os itens por categoria, em ordem alfabética. */
  protected readonly itensPorApartamento = computed(() => {
    const comparar = (a: string, b: string) => a.localeCompare(b, 'pt-BR', { sensitivity: 'base' });
    const ordem = new Map(this.apartamentosOrdenados().map((a, i) => [a.id, i]));
    return [...this.detalhes()]
      .sort((a, b) => (ordem.get(a.id) ?? 0) - (ordem.get(b.id) ?? 0))
      .map((apto) => {
        const grupos = new Map<string, Item[]>();
        for (const item of apto.itens) {
          const categoria = item.tipo_nome || 'Outro';
          grupos.set(categoria, [...(grupos.get(categoria) ?? []), item]);
        }
        const categorias = [...grupos.entries()]
          .sort(([a], [b]) => comparar(a, b))
          .map(([categoria, itens]) => ({ categoria, itens: [...itens].sort((a, b) => comparar(a.nome, b.nome)) }));
        return { apto, categorias, total: apto.itens.reduce((soma, i) => soma + (i.quantidade ?? 1), 0) };
      });
  });

  // ---- Formulário de novo apartamento ----
  protected readonly form = inject(NonNullableFormBuilder).group({
    numero: ['', Validators.required],
    descricao: [''],
    qtd_moradores: [''],
    instalacao_rge: [''],
  });

  ngOnInit(): void {
    this.carregar();
  }

  carregar(): void {
    this.api.listarApartamentos().subscribe({
      next: (lista) => {
        this.apartamentos.set(lista);
        if (this.visao() !== 'itens' || !lista.length) {
          this.carregando.set(false);
          return;
        }
        forkJoin(lista.map((a) => this.api.buscarApartamento(a.id))).subscribe({
          next: (detalhes) => {
            this.detalhes.set(detalhes);
            this.carregando.set(false);
          },
          error: (erro) => {
            this.erroLista.set(mensagemDeErro(erro));
            this.carregando.set(false);
          },
        });
      },
      error: (erro) => {
        this.erroLista.set(mensagemDeErro(erro));
        this.carregando.set(false);
      },
    });
  }

  cadastrar(): void {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    this.erroFormulario.set(null);
    this.salvando.set(true);

    this.api.criarApartamento({ ...this.form.getRawValue(), ativo: true }).subscribe({
      next: (novo) => {
        this.apartamentos.update((lista) => [...lista, novo]);
        this.form.reset();
        this.salvando.set(false);
      },
      error: (erro) => {
        this.erroFormulario.set(mensagemDeErro(erro));
        this.salvando.set(false);
      },
    });
  }

  async excluir(apartamento: Apartamento): Promise<void> {
    if (!(await this.dialogo.confirmar(`Excluir o apartamento ${apartamento.numero}? Esta ação não pode ser desfeita.`))) {
      return;
    }
    this.erroLista.set(null);
    this.api.excluirApartamento(apartamento.id).subscribe({
      next: () => {
        this.apartamentos.update((lista) => lista.filter((a) => a.id !== apartamento.id));
        this.dialogo.sucesso(`Apartamento ${apartamento.numero} excluído`);
      },
      error: (erro) => this.erroLista.set(mensagemDeErro(erro)),
    });
  }
}
