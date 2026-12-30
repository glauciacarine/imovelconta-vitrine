import { ChangeDetectionStrategy, Component, OnInit, computed, inject, input, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { Icone } from '../../compartilhado/icone';
import { AcertoResumo } from '../../compartilhado/acerto-resumo';
import { SeloSituacao } from '../../compartilhado/selo-situacao';
import { frasesDasCaracteristicas } from '../../core/caracteristicas';
import { Dialogo } from '../../core/dialogo.service';
import { ApiService } from '../../core/api.service';
import { mensagemDeErro } from '../../core/erros';
import { DataBrPipe, MesBrPipe, ReaisPipe } from '../../core/formatos';
import { faltaPagar, valorExato, vencimentoDoMes } from '../../core/cobranca';
import { Visualizacao } from '../../core/visualizacao.service';
import { ChavePix, ContaDeLuz, ContaDoMorador, Painel, TIPOS_COBRANCA_DO_MES } from '../../core/modelos';
import { Pendencias } from './pendencias';

/** Cobrança única do mês de um apartamento: aluguel + água + condomínio + IPTU. */
export interface CobrancaDoMes {
  referencia: string;
  apartamento: string;
  itens: ContaDoMorador[];
  total: number;
  aberto: number;
  vencimento: string | null;
}

/** Uma linha do histórico: a cobrança do mês ou a internet (cobrada separada). */
export interface LinhaHistorico {
  chave: string;
  nome: string;
  referencia: string;
  apartamento: string;
  valor: number;
  vencimento: string | null;
  paga: boolean;
  aberto: number;
  itens: ContaDoMorador[]; // o detalhe da cobrança do mês (vazio na internet)
  luz?: ContaDeLuz; // só nas linhas de conta de luz
}

function somar(a: number, b: number): number {
  return Math.round(a * 100 + b * 100) / 100;
}

/** Cartão do topo do painel: a cobrança do mês ou a internet. */
export interface ProximoPagamento {
  tipo: 'aluguel' | 'internet';
  nome: string;
  itens: ContaDoMorador[];
  apartamento: string;
  referencia: string | null; // null = cobrança do mês ainda não gerada
  valor: number;
  vencimento: string | null;
  paga: boolean;
  aberto: number; // quanto falta pagar
  partes?: { nome: string; valor: number }[]; // valor mensal: o que entra no total (sem a internet)
}

/** Painel do(a) morador(a): apartamento, contas, itens emprestados, endereço e avisos. */
@Component({
  selector: 'app-painel',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, Icone, SeloSituacao, DataBrPipe, MesBrPipe, ReaisPipe, Pendencias, AcertoResumo],
  templateUrl: './painel.html',
})
export class PainelMorador implements OnInit {
  protected readonly api = inject(ApiService);
  private readonly dialogo = inject(Dialogo);
  private readonly visualizacao = inject(Visualizacao);

  /** Vem da rota /admin/moradores/:id/painel: a administração vendo o painel de outra pessoa. */
  readonly id = input<string>();
  protected readonly visualizando = computed(() => this.id() !== undefined);

  /** Vem da rota (data: { pagina: 'historico' }): a página "Histórico de contas".
   *  Nas rotas sem esse dado o roteador manda undefined, que vira 'painel'. */
  readonly pagina = input<'painel' | 'historico', string | undefined>('painel', {
    transform: (v) => (v === 'historico' ? 'historico' : 'painel'),
  });
  protected readonly ehHistorico = computed(() => this.pagina() === 'historico');

  protected readonly dados = signal<Painel | null>(null);
  protected readonly erro = signal<string | null>(null);
  protected readonly copiado = signal<number | null>(null);
  /** Senhas de Wi-Fi à mostra, por "apartamento-rede" (ex.: "3-0"). */
  protected readonly senhasVisiveis = signal<Set<string>>(new Set());
  /** Qual botão de copiar do Wi-Fi acabou de ser usado (ex.: "rede-3"). */
  protected readonly wifiCopiado = signal<string | null>(null);

  /** Mostra o número do apartamento nas contas só quando a pessoa tem mais de um. */
  protected readonly variosApartamentos = computed(() => (this.dados()?.apartamentos.length ?? 0) > 1);
  /** No histórico, o apartamento aparece também para quem trocou de apartamento no prédio. */
  protected readonly aptoNoHistorico = computed(
    () => this.variosApartamentos() || new Set((this.dados()?.contas ?? []).map((c) => c.apartamento_numero)).size > 1,
  );

  /** Cobranças do mês (aluguel + água + condomínio + IPTU), das mais recentes para as mais antigas. */
  protected readonly cobrancasDoMes = computed<CobrancaDoMes[]>(() => {
    const grupos = new Map<string, CobrancaDoMes>();
    const pagos = new Map<CobrancaDoMes, number>(); // quanto de cada cobrança já foi pago
    for (const conta of this.dados()?.contas ?? []) {
      if (!TIPOS_COBRANCA_DO_MES.includes(conta.tipo)) continue;
      const chave = `${conta.referencia}|${conta.apartamento_numero}`;
      let grupo = grupos.get(chave);
      if (!grupo) {
        grupo = { referencia: conta.referencia, apartamento: conta.apartamento_numero, itens: [], total: 0, aberto: 0, vencimento: null };
        grupos.set(chave, grupo);
      }
      grupo.itens.push(conta);
      grupo.total = somar(grupo.total, conta.valor); // a soma com centavos; os centavos saem abaixo
      if (conta.paga) pagos.set(grupo, somar(pagos.get(grupo) ?? 0, conta.valor));
    }
    // Ordem em que a moradora vê o detalhe: aluguel + água + IPTU + condomínio
    const ordem = ['aluguel', 'agua', 'iptu', 'condominio'];
    for (const grupo of grupos.values()) {
      grupo.itens.sort((a, b) => ordem.indexOf(a.tipo) - ordem.indexOf(b.tipo));
      // A cobrança do mês é exata, com os centavos
      grupo.total = valorExato(grupo.total);
      grupo.aberto = faltaPagar(grupo.total, pagos.get(grupo) ?? 0);
      // Um vencimento para o mês todo: o das cobranças geradas, ou o dia 5 do mês seguinte
      grupo.vencimento =
        grupo.itens.find((c) => c.tipo !== 'agua' && c.vencimento)?.vencimento ?? vencimentoDoMes(grupo.referencia);
    }
    return [...grupos.values()].sort((a, b) => b.referencia.localeCompare(a.referencia));
  });

  /** Histórico: a cobrança do mês e a internet, das mais recentes para as mais antigas. */
  protected readonly historico = computed<LinhaHistorico[]>(() => {
    const linhas: LinhaHistorico[] = this.cobrancasDoMes().map((g) => ({
      chave: `mes-${g.referencia}-${g.apartamento}`,
      nome: 'Cobrança do mês',
      referencia: g.referencia,
      apartamento: g.apartamento,
      valor: g.total,
      vencimento: g.vencimento,
      paga: g.aberto === 0,
      aberto: g.aberto,
      itens: g.itens,
    }));
    for (const conta of this.dados()?.contas ?? []) {
      if (conta.tipo !== 'internet') continue;
      linhas.push({
        chave: `internet-${conta.id}`,
        nome: 'Internet',
        referencia: conta.referencia,
        apartamento: conta.apartamento_numero,
        valor: conta.valor,
        vencimento: conta.vencimento,
        paga: conta.paga,
        aberto: conta.paga ? 0 : conta.valor,
        itens: [],
      });
    }
    for (const luz of this.dados()?.contas_de_luz ?? []) {
      linhas.push({
        chave: `luz-${luz.conta_id}`,
        nome: 'Conta de luz RGE',
        referencia: luz.referencia,
        apartamento: luz.apartamento_numero,
        valor: 0,
        vencimento: luz.vencimento,
        paga: luz.situacao === 'paga',
        aberto: 0, // a luz é paga direto à RGE: não entra no "em aberto" daqui
        itens: [],
        luz,
      });
    }
    const ordem = (l: LinhaHistorico) => (l.luz ? 2 : l.nome === 'Internet' ? 1 : 0);
    return linhas.sort((a, b) => b.referencia.localeCompare(a.referencia) || ordem(a) - ordem(b));
  });

  /**
   * Contas de luz que ficam em "Suas contas do mês": as que ainda não foram pagas.
   * As pagas ficam só no Histórico de contas. Uma conta ainda não conferida
   * (sem situação) fica aqui só se for a mais recente do apartamento.
   */
  protected readonly luzDoMes = computed<ContaDeLuz[]>(() => {
    const todas = this.dados()?.contas_de_luz ?? [];
    const maisRecente = new Map<string, string>();
    for (const luz of todas) {
      const atual = maisRecente.get(luz.apartamento_numero);
      if (!atual || luz.referencia > atual) maisRecente.set(luz.apartamento_numero, luz.referencia);
    }
    return todas.filter((luz) =>
      luz.situacao === 'aberto' || luz.situacao === 'atraso' ||
      (!luz.situacao && luz.referencia === maisRecente.get(luz.apartamento_numero)),
    );
  });

  /**
   * Topo do painel: a cobrança do mês mais recente e a internet de cada apartamento.
   * Se ainda não foi gerada nenhuma, mostra o valor mensal cadastrado no apartamento.
   */
  protected readonly proximos = computed<ProximoPagamento[]>(() => {
    const painel = this.dados();
    if (!painel) return [];

    const cartoes: ProximoPagamento[] = [];
    for (const apartamento of painel.apartamentos) {
      const mes = this.cobrancasDoMes().find((g) => g.apartamento === apartamento.numero);
      if (mes) {
        cartoes.push({
          tipo: 'aluguel', nome: 'Cobrança', itens: mes.itens, apartamento: apartamento.numero,
          referencia: mes.referencia, valor: mes.total, vencimento: mes.vencimento, paga: mes.aberto === 0, aberto: mes.aberto,
        });
      } else {
        // Cobrança ainda não gerada: o total mensal cadastrado (aluguel + condomínio + IPTU),
        // sem a internet, que tem o cartão dela. A água entra quando a conta chegar.
        const partes = [
          { nome: 'Aluguel', valor: apartamento.valor_aluguel ?? 0 },
          { nome: 'Condomínio', valor: apartamento.valor_condominio ?? 0 },
          { nome: 'IPTU', valor: apartamento.valor_iptu ?? 0 },
        ].filter((p) => p.valor > 0);
        if (partes.length) {
          cartoes.push({
            tipo: 'aluguel', nome: 'Cobrança do mês', itens: [], apartamento: apartamento.numero,
            referencia: null, valor: valorExato(partes.reduce((s, p) => s + p.valor, 0)),
            vencimento: null, paga: false, aberto: 0, partes,
          });
        }
      }

      const internet = painel.contas.find((c) => c.tipo === 'internet' && c.apartamento_numero === apartamento.numero);
      if (internet) {
        cartoes.push({
          tipo: 'internet', nome: 'Internet', itens: [], apartamento: apartamento.numero,
          referencia: internet.referencia, valor: internet.valor, vencimento: internet.vencimento, paga: internet.paga,
          aberto: internet.paga ? 0 : internet.valor,
        });
      } else if (apartamento.valor_internet) {
        cartoes.push({
          tipo: 'internet', nome: 'Internet', itens: [], apartamento: apartamento.numero,
          referencia: null, valor: apartamento.valor_internet, vencimento: null, paga: false, aberto: 0,
        });
      }
    }
    return cartoes;
  });

  /** O que falta pagar das cobranças do mês (exato). A internet tem total separado. */
  protected readonly emAbertoMes = computed(() =>
    valorExato(this.historico().filter((l) => l.nome !== 'Internet' && !l.luz).reduce((soma, l) => somar(soma, l.aberto), 0)),
  );
  protected readonly emAbertoInternet = computed(() =>
    valorExato(this.historico().filter((l) => l.nome === 'Internet').reduce((soma, l) => somar(soma, l.aberto), 0)),
  );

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

  /** Linhas do endereço, já com o número do apartamento. */
  /** "O apartamento 102 possui 1 quarto, 1 banheiro... e mede aproximadamente 38,00 m²." */
  protected caracteristicas(apartamento: Painel['apartamentos'][number]): string | null {
    return frasesDasCaracteristicas(apartamento.numero, apartamento.comodos, apartamento.area_total_m2);
  }

  linhasDoEndereco(numeroApartamento: string): string[] {
    const e = this.dados()?.endereco;
    if (!e) return [];
    const rua = [e.logradouro, e.numero].filter(Boolean).join(', ');
    const cidade = [e.cidade, e.uf].filter(Boolean).join('/');
    return [
      e.nome ?? '',
      `${rua} – Apto ${numeroApartamento}`,
      [e.bairro, cidade].filter(Boolean).join(' – '),
      e.cep_formatado ? `CEP ${e.cep_formatado}` : '',
    ].filter(Boolean);
  }

  senhaVisivel(apartamentoId: number, indice: number): boolean {
    return this.senhasVisiveis().has(`${apartamentoId}-${indice}`);
  }

  alternarSenha(apartamentoId: number, indice: number): void {
    const chave = `${apartamentoId}-${indice}`;
    this.senhasVisiveis.update((visiveis) => {
      const novo = new Set(visiveis);
      if (novo.has(chave)) novo.delete(chave);
      else novo.add(chave);
      return novo;
    });
  }

  // ---------- Avisar que paguei (comprovante opcional) ----------

  protected readonly avisando = signal<string | null>(null); // qual item está com o formulário aberto
  protected readonly enviandoAviso = signal(false);
  private comprovante: File | null = null;

  protected chaveDo(proximo: ProximoPagamento): string {
    return `${proximo.tipo}-${proximo.apartamento}-${proximo.referencia}`;
  }

  private apartamentoId(numero: string): number | undefined {
    return this.dados()?.apartamentos.find((a) => a.numero === numero)?.id;
  }

  protected jaInformado(proximo: ProximoPagamento): boolean {
    const tipo = proximo.tipo === 'internet' ? 'internet' : 'mes';
    const id = this.apartamentoId(proximo.apartamento);
    return (this.dados()?.pagamentos_informados ?? []).some(
      (p) => p.apartamento_id === id && p.referencia === proximo.referencia && p.tipo === tipo,
    );
  }

  protected abrirAviso(proximo: ProximoPagamento): void {
    this.comprovante = null;
    this.avisando.set(this.chaveDo(proximo));
  }

  protected escolherComprovante(evento: Event): void {
    this.comprovante = (evento.target as HTMLInputElement).files?.[0] ?? null;
  }

  protected enviarAviso(proximo: ProximoPagamento): void {
    const id = this.apartamentoId(proximo.apartamento);
    if (!id || !proximo.referencia) return;
    if (this.visualizando()) {
      // A administração vê o mesmo botão, mas nunca envia um aviso em nome da pessoa
      this.avisando.set(null);
      this.dialogo.informar('Só visualização: nenhum aviso de pagamento foi enviado.');
      return;
    }
    const tipo = proximo.tipo === 'internet' ? 'internet' : 'mes';
    this.enviandoAviso.set(true);
    this.api.informarPagamento(id, proximo.referencia, tipo, this.comprovante).subscribe({
      next: () => {
        this.dados.update((d) => d && {
          ...d,
          pagamentos_informados: [...(d.pagamentos_informados ?? []), { apartamento_id: id, referencia: proximo.referencia!, tipo }],
        });
        this.avisando.set(null);
        this.enviandoAviso.set(false);
        this.dialogo.sucesso('Pagamento informado. A administração vai conferir.');
      },
      error: (erro) => {
        this.enviandoAviso.set(false);
        this.dialogo.erro(mensagemDeErro(erro));
      },
    });
  }

  /** Chave Pix da cobrança do mês ou da internet (cadastradas em Cobranças → Pix). */
  protected chavePix(tipo: string): ChavePix | null {
    const pix = this.dados()?.pix;
    return (tipo === 'internet' ? pix?.internet : pix?.mes) ?? null;
  }

  copiarWifi(texto: string, chave: string): void {
    navigator.clipboard.writeText(texto).then(() => {
      this.wifiCopiado.set(chave);
      setTimeout(() => this.wifiCopiado.set(null), 2000);
    });
  }

  copiarEndereco(apartamentoId: number, numeroApartamento: string): void {
    // Endereço numa linha só, pronto para colar em compras e cadastros
    const texto = this.linhasDoEndereco(numeroApartamento).join(', ');
    navigator.clipboard.writeText(texto).then(() => {
      this.copiado.set(apartamentoId);
      setTimeout(() => this.copiado.set(null), 2000);
    });
  }
}
