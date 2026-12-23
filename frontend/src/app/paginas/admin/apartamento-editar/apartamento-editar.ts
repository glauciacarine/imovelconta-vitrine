import { ChangeDetectionStrategy, Component, OnInit, computed, inject, input, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { Icone } from '../../../compartilhado/icone';
import { ApiService } from '../../../core/api.service';
import { Dialogo } from '../../../core/dialogo.service';
import { mensagemDeErro } from '../../../core/erros';
import { DataBrPipe, NumeroBrPipe, ReaisPipe, numeroBr } from '../../../core/formatos';
import { AluguelLinha, ApartamentoDetalhe, Item, TipoItem } from '../../../core/modelos';


/** Os cômodos que um apartamento pode ter (na ordem da planilha de controle). */
const COMODOS_PADRAO = ['Cozinha', 'Sala', 'Quarto 1', 'Quarto 2', 'Banheiro', 'Área de Serviço', 'Sacada'];

/** Uma linha da lista de cômodos na tela. */
interface LinhaComodo {
  nome: string;
  tem: boolean;
  area: string; // texto, para aceitar "12,5"
  padrao: boolean; // um dos 7 de sempre (o nome não muda)
}

/** "12,5" → 12.5; vazio ou inválido → 0. */
function areaNumero(texto: string): number {
  const limpo = texto.replace(/m²|m2|\s/gi, '');
  const numero = Number(limpo.includes(',') ? limpo.replace(/\./g, '').replace(',', '.') : limpo);
  return Number.isFinite(numero) && numero > 0 ? numero : 0;
}

/** 1200 → "1.200,00" (para mostrar no campo); vazio → "". */
function valorBr(valor: number | null): string {
  return valor === null ? '' : valor.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

type Secao = 'dados' | 'valores' | 'medidas' | 'itens';

const NOME_DA_SECAO: Record<Secao, string> = {
  dados: 'Dados',
  valores: 'Valores',
  medidas: 'Medidas',
  itens: 'Itens emprestados',
};

/** A página com a lista de todos os apartamentos de cada parte. */
export const LISTA_DA_SECAO: Record<Secao, string> = {
  dados: '/admin/apartamentos',
  valores: '/admin/apartamentos-valores',
  medidas: '/admin/apartamentos-medidas',
  itens: '/admin/apartamentos-itens',
};

@Component({
  selector: 'app-apartamento-editar',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ReactiveFormsModule, RouterLink, Icone, DataBrPipe, NumeroBrPipe, ReaisPipe],
  templateUrl: './apartamento-editar.html',
})
export class ApartamentoEditar implements OnInit {
  private readonly api = inject(ApiService);
  protected readonly dialogo = inject(Dialogo);
  private readonly router = inject(Router);
  private readonly fb = inject(NonNullableFormBuilder);

  /** Vem do endereço /admin/apartamentos/:id (graças ao withComponentInputBinding). */
  readonly id = input.required<string>();

  /** ?secao=dados|valores|medidas|itens: mostra só essa parte (sem ela, mostra tudo). */
  readonly secao = input<Secao | null, string | undefined>(null, {
    transform: (v) => (v && v in NOME_DA_SECAO ? (v as Secao) : null),
  });
  protected readonly secaoAtual = computed(() => this.secao());
  protected readonly nomeDaSecao = NOME_DA_SECAO;
  protected mostra(parte: Secao): boolean {
    return !this.secao() || this.secao() === parte;
  }
  /** A lista de onde se veio: Dados, Valores, Medidas ou Itens emprestados. */
  protected readonly voltarPara = computed(() => LISTA_DA_SECAO[this.secao() ?? 'dados']);

  protected readonly apartamento = signal<ApartamentoDetalhe | null>(null);
  protected readonly tipos = signal<TipoItem[]>([]);
  protected readonly erro = signal<string | null>(null);
  protected readonly erroItem = signal<string | null>(null);
  protected readonly salvando = signal(false);

  protected readonly form = this.fb.group({
    numero: ['', Validators.required],
    descricao: [''],
    qtd_moradores: [''],
    outros_moradores: [''],
    instalacao_rge: [''],
    instalacao_rge_anterior: [''],
    ativo: [true],
    divide_taxa_agua: [true],
    proximo_reajuste: [''],
    valor_condominio: [''],
    valor_iptu: [''],
    valor_internet: [''],
    area_total_m2: [''],
  });

  // ---- Medidas (m²) ----
  protected readonly comodos = signal<LinhaComodo[]>(COMODOS_PADRAO.map((nome) => ({ nome, tem: false, area: '', padrao: true })));
  protected readonly somaComodos = computed(() =>
    Math.round(this.comodos().filter((c) => c.tem).reduce((s, c) => s + areaNumero(c.area), 0) * 1000) / 1000,
  );

  protected alterarComodo(indice: number, mudanca: Partial<LinhaComodo>): void {
    this.comodos.update((lista) => lista.map((c, i) => (i === indice ? { ...c, ...mudanca } : c)));
  }

  protected valorDoCampo(evento: Event): string {
    return (evento.target as HTMLInputElement).value;
  }

  protected marcadoNoCampo(evento: Event): boolean {
    return (evento.target as HTMLInputElement).checked;
  }

  protected adicionarComodo(): void {
    this.comodos.update((lista) => [...lista, { nome: '', tem: true, area: '', padrao: false }]);
  }

  protected removerComodo(indice: number): void {
    this.comodos.update((lista) => lista.filter((_, i) => i !== indice));
  }

  protected readonly formItem = this.fb.group({
    quantidade: [1, [Validators.required, Validators.min(1), Validators.max(999)]],
    nome: ['', Validators.required],
    tipo: ['movel'],
    descricao: [''],
    numero_serie: [''],
    data_entrega: [''],
  });

  // ---- Itens separados por categoria (tipo); categorias e itens em ordem alfabética ----
  protected readonly itensPorCategoria = computed(() => {
    const comparar = (a: string, b: string) => a.localeCompare(b, 'pt-BR', { sensitivity: 'base' });
    const grupos = new Map<string, Item[]>();
    for (const item of this.apartamento()?.itens ?? []) {
      const categoria = item.tipo_nome || 'Outro';
      grupos.set(categoria, [...(grupos.get(categoria) ?? []), item]);
    }
    return [...grupos.entries()]
      .sort(([a], [b]) => comparar(a, b))
      .map(([categoria, itens]) => ({ categoria, itens: [...itens].sort((a, b) => comparar(a.nome, b.nome)) }));
  });

  ngOnInit(): void {
    this.api.tiposDeItem().subscribe((tipos) => this.tipos.set(tipos));

    this.api.buscarApartamento(Number(this.id())).subscribe({
      next: (apartamento) => {
        this.apartamento.set(apartamento);
        this.form.setValue({
          numero: apartamento.numero,
          descricao: apartamento.descricao ?? '',
          qtd_moradores: numeroBr(apartamento.qtd_moradores),
          outros_moradores: apartamento.outros_moradores ?? '',
          instalacao_rge: apartamento.instalacao_rge ?? '',
          instalacao_rge_anterior: apartamento.instalacao_rge_anterior ?? '',
          ativo: apartamento.ativo,
          divide_taxa_agua: apartamento.divide_taxa_agua,
          proximo_reajuste: apartamento.proximo_reajuste ?? '',
          valor_condominio: valorBr(apartamento.valor_condominio),
          valor_iptu: valorBr(apartamento.valor_iptu),
          valor_internet: valorBr(apartamento.valor_internet),
          area_total_m2: numeroBr(apartamento.area_total_m2 ?? null, 3),
        });
        // Os 7 cômodos de sempre, marcados se o apartamento tem; depois os outros que tiver
        const salvos = apartamento.comodos ?? [];
        const padrao = COMODOS_PADRAO.map((nome) => {
          const salvo = salvos.find((c) => c.nome === nome);
          return { nome, tem: !!salvo, area: numeroBr(salvo?.area_m2 ?? null, 3), padrao: true };
        });
        const outros = salvos
          .filter((c) => !COMODOS_PADRAO.includes(c.nome))
          .map((c) => ({ nome: c.nome, tem: true, area: numeroBr(c.area_m2, 3), padrao: false }));
        this.comodos.set([...padrao, ...outros]);
      },
      error: (erro) => this.erro.set(mensagemDeErro(erro)),
    });
  }

  salvar(): void {
    const apartamento = this.apartamento();
    if (!apartamento) return;
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    this.erro.set(null);
    this.salvando.set(true);

    const comodos = this.comodos()
      .filter((c) => c.tem && c.nome.trim())
      .map((c) => ({ nome: c.nome.trim(), area_m2: c.area }));
    this.api.atualizarApartamento(apartamento.id, { ...this.form.getRawValue(), comodos }).subscribe({
      next: () => this.router.navigateByUrl(this.voltarPara()),
      error: (erro) => {
        this.erro.set(mensagemDeErro(erro));
        this.salvando.set(false);
      },
    });
  }

  // ---------- Histórico do aluguel ----------
  /** Sempre à vista: os futuros, o atual e o anterior mais recente. */
  protected readonly alugueisVisiveis = computed(() => {
    const linhas = this.apartamento()?.alugueis ?? [];
    const anteriores = linhas.filter((l) => l.situacao === 'anterior');
    return linhas.filter((l) => l.situacao !== 'anterior' || l === anteriores[0]);
  });
  /** Os demais anteriores, na lista encolhida "Valores mais antigos". */
  protected readonly alugueisEncolhidos = computed(() => {
    const visiveis = new Set(this.alugueisVisiveis());
    return (this.apartamento()?.alugueis ?? []).filter((l) => !visiveis.has(l));
  });
  protected readonly novoAluguel = signal('');
  protected readonly novoAluguelDesde = signal('');
  protected readonly erroAluguel = signal<string | null>(null);

  registrarAluguel(): void {
    const apartamento = this.apartamento();
    if (!apartamento) return;
    if (!this.novoAluguel().trim() || !this.novoAluguelDesde()) {
      this.erroAluguel.set('Informe o novo valor e a partir de qual mês ele vale.');
      return;
    }
    this.erroAluguel.set(null);
    this.api.registrarAluguel(apartamento.id, this.novoAluguel(), this.novoAluguelDesde()).subscribe({
      next: (detalhe) => {
        this.apartamento.update((a) => (a ? { ...a, alugueis: detalhe.alugueis, valor_aluguel: detalhe.valor_aluguel } : a));
        this.novoAluguel.set('');
        this.novoAluguelDesde.set('');
        this.dialogo.sucesso('Valor do aluguel registrado');
      },
      error: (erro) => this.erroAluguel.set(mensagemDeErro(erro)),
    });
  }

  async excluirAluguel(linha: AluguelLinha): Promise<void> {
    const apartamento = this.apartamento();
    if (!apartamento) return;
    if (!(await this.dialogo.confirmar(`Excluir o valor ${new ReaisPipe().transform(linha.valor)} do histórico?`, { botao: 'Excluir' }))) return;
    this.api.excluirAluguel(apartamento.id, linha.id).subscribe({
      next: (detalhe) =>
        this.apartamento.update((a) => (a ? { ...a, alugueis: detalhe.alugueis, valor_aluguel: detalhe.valor_aluguel } : a)),
      error: (erro) => this.erroAluguel.set(mensagemDeErro(erro)),
    });
  }

  /** Item que está sendo editado no formulário (null = o formulário adiciona um item novo). */
  protected readonly itemEmEdicao = signal<Item | null>(null);

  /** Lápis: leva o item para o formulário de baixo, para alterar. */
  editarItem(item: Item): void {
    this.erroItem.set(null);
    this.itemEmEdicao.set(item);
    this.formItem.setValue({
      quantidade: item.quantidade,
      nome: item.nome,
      tipo: item.tipo,
      descricao: item.descricao ?? '',
      numero_serie: item.numero_serie ?? '',
      data_entrega: item.data_entrega ?? '',
    });
    document.getElementById('form-item')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }

  cancelarEdicaoItem(): void {
    this.itemEmEdicao.set(null);
    this.formItem.reset();
    this.erroItem.set(null);
  }

  salvarItem(): void {
    const apartamento = this.apartamento();
    if (!apartamento) return;
    if (this.formItem.invalid) {
      this.formItem.markAllAsTouched();
      return;
    }
    this.erroItem.set(null);
    const dados = this.formItem.getRawValue();
    const emEdicao = this.itemEmEdicao();

    if (emEdicao) {
      this.api.editarItem(apartamento.id, emEdicao.id, dados).subscribe({
        next: (item) => {
          this.apartamento.update((a) =>
            a ? { ...a, itens: a.itens.map((i) => (i.id === item.id ? item : i)) } : a,
          );
          this.itemEmEdicao.set(null);
          this.formItem.reset();
          this.dialogo.sucesso('Item alterado');
        },
        error: (erro) => this.erroItem.set(mensagemDeErro(erro)),
      });
      return;
    }

    this.api.adicionarItem(apartamento.id, dados).subscribe({
      next: (item) => {
        // Atualiza a lista na tela sem recarregar a página
        this.apartamento.update((a) => (a ? { ...a, itens: [...a.itens, item] } : a));
        this.formItem.reset();
      },
      error: (erro) => this.erroItem.set(mensagemDeErro(erro)),
    });
  }

  async excluirItem(item: Item): Promise<void> {
    const apartamento = this.apartamento();
    if (!apartamento || !(await this.dialogo.confirmar(`Excluir o item ${item.nome}?`))) return;

    this.api.excluirItem(apartamento.id, item.id).subscribe({
      next: () => {
        this.apartamento.update((a) => (a ? { ...a, itens: a.itens.filter((i) => i.id !== item.id) } : a));
        if (this.itemEmEdicao()?.id === item.id) this.cancelarEdicaoItem();
        this.dialogo.sucesso('Item excluído');
      },
      error: (erro) => this.erroItem.set(mensagemDeErro(erro)),
    });
  }
}
