import { ChangeDetectionStrategy, Component, OnInit, computed, inject, input, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { ColunaOrdenavel } from '../../../compartilhado/coluna-ordenavel';
import { Icone } from '../../../compartilhado/icone';
import { SenhaGerada } from '../../../compartilhado/senha-gerada';
import { acessoEncerrado, dataDeHoje } from '../../../core/cobranca';
import { ApiService } from '../../../core/api.service';
import { Dialogo } from '../../../core/dialogo.service';
import { mensagemDeErro } from '../../../core/erros';
import { DataBrPipe, DataHoraPipe, NumeroBrPipe } from '../../../core/formatos';
import { Apartamento, Morador, PedidoDeSenha } from '../../../core/modelos';
import { PedidosSenhaService } from '../../../core/pedidos-senha.service';
import { Ordenacao, Valor, ordenarLista } from '../../../core/ordenacao';

type Coluna = 'nome' | 'apartamento' | 'situacao';

/** Formato aceito no nome de usuário (o mesmo conferido no back-end). */
const PADRAO_LOGIN = /^[a-z0-9._-]{3,30}$/;

@Component({
  selector: 'app-moradores',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ReactiveFormsModule, RouterLink, ColunaOrdenavel, Icone, SenhaGerada, DataBrPipe, DataHoraPipe, NumeroBrPipe],
  templateUrl: './moradores.html',
})
export class Moradores implements OnInit {
  private readonly api = inject(ApiService);
  protected readonly dialogo = inject(Dialogo);
  protected readonly pedidos = inject(PedidosSenhaService);

  /** Na página "Moradores antigos" (rota com data { antigos: true }): só quem já saiu.
   *  Na rota "moradores" o roteador manda undefined (não há antigos na rota): vira false. */
  readonly antigos = input(false, { transform: (v: boolean | undefined) => !!v });

  protected readonly moradores = signal<Morador[]>([]);

  /** Já saiu: tem data de saída e ela já chegou (uma saída marcada para o futuro ainda mora). */
  protected saiu(m: Morador): boolean {
    return !!m.data_saida && m.data_saida <= dataDeHoje();
  }
  protected readonly acessoEncerrado = (m: Morador) => !m.administrador && acessoEncerrado(m.data_saida);
  protected readonly apartamentos = signal<Apartamento[]>([]);
  protected readonly carregando = signal(true);
  protected readonly erroLista = signal<string | null>(null);
  protected readonly erroFormulario = signal<string | null>(null);
  protected readonly salvando = signal(false);
  protected readonly senhaGerada = signal<{ nome: string; senha: string } | null>(null);
  protected readonly erroPedidos = signal<string | null>(null);

  /** Para o campo "Apartamento" do cadastro: só os ativos, em ordem de número. */
  protected readonly apartamentosAtivos = computed(() =>
    ordenarLista(
      this.apartamentos().filter((a) => a.ativo),
      (a) => a.numero,
      'asc',
    ),
  );

  protected readonly ordem = new Ordenacao<Coluna>('moradores', ['nome', 'apartamento', 'situacao'], 'nome');
  private readonly colunas: Record<Coluna, (m: Morador) => Valor> = {
    nome: (m) => m.nome,
    apartamento: (m) => m.apartamento_numero,
    situacao: (m) => (m.ativo ? 0 : 1), // ativos primeiro
  };
  protected readonly soQuemTrocou = signal(false); // filtro: só quem já morou em outro apartamento do prédio
  protected readonly moradoresOrdenados = computed(() =>
    this.ordem.ordenar(
      this.moradores().filter(
        (m) => this.saiu(m) === this.antigos() && (!this.soQuemTrocou() || !!m.anteriores?.length),
      ),
      this.colunas,
    ),
  );
  /** Quem tem apartamentos anteriores encontrados nas cobranças e ainda fora do histórico. */
  protected readonly comSugestao = computed(() =>
    this.moradores().filter((m) => m.tem_sugestao && this.saiu(m) === this.antigos()),
  );

  protected readonly form = inject(NonNullableFormBuilder).group({
    nome: ['', Validators.required],
    email: ['', Validators.email],
    login: ['', Validators.pattern(PADRAO_LOGIN)],
    senha: ['', [Validators.required, Validators.minLength(8)]],
    apartamento_id: [null as number | null, Validators.required],
    principal: [false],
    qtd_moradores: [''],
  });

  ngOnInit(): void {
    this.pedidos.carregar();

    this.api.listarApartamentos().subscribe((lista) => {
      this.apartamentos.set(lista);
      // Já deixa o primeiro apartamento escolhido, como no cadastro antigo
      if (this.form.controls.apartamento_id.value === null) {
        this.form.controls.apartamento_id.setValue(this.apartamentosAtivos()[0]?.id ?? null);
      }
    });

    this.api.listarMoradores().subscribe({
      next: (lista) => {
        this.moradores.set(lista);
        this.carregando.set(false);
      },
      error: (erro) => {
        this.erroLista.set(mensagemDeErro(erro));
        this.carregando.set(false);
      },
    });
  }

  // ---------- Pedidos de nova senha ----------

  async gerarSenha(pedido: PedidoDeSenha): Promise<void> {
    if (!(await this.dialogo.confirmar(`Gerar uma senha provisória para ${pedido.nome}? A senha atual deixa de funcionar e a pessoa sai de todos os aparelhos.`))) return;
    this.erroPedidos.set(null);
    this.pedidos.gerarSenhaProvisoria(pedido.usuario_id).subscribe({
      next: ({ senha }) => {
        this.senhaGerada.set({ nome: pedido.nome, senha });
        this.marcarSenhaProvisoria(pedido.usuario_id);
      },
      error: (erro) => this.erroPedidos.set(mensagemDeErro(erro)),
    });
  }

  async descartar(pedido: PedidoDeSenha): Promise<void> {
    if (!(await this.dialogo.confirmar(`Descartar o pedido de ${pedido.nome}? A senha continua a mesma.`))) return;
    this.pedidos.descartar(pedido).subscribe({
      error: (erro) => this.erroPedidos.set(mensagemDeErro(erro)),
    });
  }

  /** Atualiza a etiqueta "Senha provisória" na tabela sem recarregar tudo. */
  private marcarSenhaProvisoria(usuarioId: number): void {
    this.moradores.update((lista) =>
      lista.map((m) => (m.id === usuarioId ? { ...m, trocar_senha: true } : m)),
    );
  }

  cadastrar(): void {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      this.erroFormulario.set('Confira os campos destacados.');
      return;
    }
    this.erroFormulario.set(null);
    this.salvando.set(true);

    this.api.criarMorador({ ...this.form.getRawValue(), ativo: true }).subscribe({
      next: () => {
        // Recarrega a lista: marcar alguém como responsável pode desmarcar outra pessoa
        this.api.listarMoradores().subscribe((lista) => this.moradores.set(lista));
        this.form.reset({ apartamento_id: this.form.controls.apartamento_id.value });
        this.salvando.set(false);
      },
      error: (erro) => {
        this.erroFormulario.set(mensagemDeErro(erro));
        this.salvando.set(false);
      },
    });
  }

  alternar(morador: Morador): void {
    this.erroLista.set(null);
    this.api.alternarMorador(morador.id).subscribe({
      next: (atualizado) =>
        this.moradores.update((lista) => lista.map((m) => (m.id === atualizado.id ? atualizado : m))),
      error: (erro) => this.erroLista.set(mensagemDeErro(erro)),
    });
  }

  async excluir(morador: Morador): Promise<void> {
    const pergunta =
      `Excluir ${morador.nome} de vez? A pessoa não vai mais conseguir entrar, e isso não pode ser desfeito. ` +
      'Se for só por um tempo, prefira Desativar.';
    if (!(await this.dialogo.confirmar(pergunta))) return;

    this.erroLista.set(null);
    this.api.excluirMorador(morador.id).subscribe({
      next: () => this.moradores.update((lista) => lista.filter((m) => m.id !== morador.id)),
      error: (erro) => this.erroLista.set(mensagemDeErro(erro)),
    });
  }
}
