import { ChangeDetectionStrategy, Component, OnInit, computed, inject, input, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { Icone } from '../../../compartilhado/icone';
import { SenhaGerada } from '../../../compartilhado/senha-gerada';
import { ApiService } from '../../../core/api.service';
import { Dialogo } from '../../../core/dialogo.service';
import { mensagemDeErro } from '../../../core/erros';
import { DataBrPipe, MesBrPipe, NomesPipe, NumeroBrPipe, nomesDaLista, numeroBr } from '../../../core/formatos';
import { dataDeHoje } from '../../../core/cobranca';
import { Apartamento, MoradiaAnterior, MoradorDetalhe, SugestaoMoradia } from '../../../core/modelos';
import { ordenarLista } from '../../../core/ordenacao';
import { PedidosSenhaService } from '../../../core/pedidos-senha.service';

@Component({
  selector: 'app-morador-editar',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ReactiveFormsModule, RouterLink, SenhaGerada, DataBrPipe, NomesPipe, NumeroBrPipe, MesBrPipe, Icone],
  templateUrl: './morador-editar.html',
})
export class MoradorEditar implements OnInit {
  private readonly api = inject(ApiService);
  protected readonly dialogo = inject(Dialogo);
  private readonly router = inject(Router);
  private readonly pedidos = inject(PedidosSenhaService);

  /** Vem do endereço /admin/moradores/:id */
  readonly id = input.required<string>();

  protected readonly morador = signal<MoradorDetalhe | null>(null);
  protected readonly apartamentos = signal<Apartamento[]>([]);
  protected readonly erro = signal<string | null>(null);
  protected readonly salvando = signal(false);
  protected readonly senhaGerada = signal<string | null>(null);

  protected readonly apartamentosEmOrdem = computed(() =>
    ordenarLista(this.apartamentos(), (a) => a.numero, 'asc'),
  );

  protected readonly form = inject(NonNullableFormBuilder).group({
    nome: ['', Validators.required],
    email: ['', Validators.email],
    login: ['', Validators.pattern(/^[a-z0-9._-]{3,30}$/)],
    senha: ['', Validators.minLength(8)], // vazia = mantém a senha atual
    apartamento_id: [null as number | null],
    principal: [false],
    qtd_moradores: [''],
    ativo: [true],
    // Mudança (só a administração vê)
    data_chegada: [''],
    leitura_luz_chegada: [''],
    data_saida: [''],
    leitura_luz_saida: [''],
  });

  ngOnInit(): void {
    this.api.listarApartamentos().subscribe((lista) => this.apartamentos.set(lista));

    this.api.buscarMorador(Number(this.id())).subscribe({
      next: (morador) => this.preencher(morador),
      error: (erro) => this.erro.set(mensagemDeErro(erro)),
    });
  }

  private preencher(morador: MoradorDetalhe): void {
    this.morador.set(morador);
    this.nomesJunto.set(nomesDaLista(morador.moradores_junto));
    this.form.setValue({
      nome: morador.nome,
      email: morador.email ?? '',
      login: morador.login ?? '',
      senha: '',
      apartamento_id: morador.apartamento_id,
      principal: morador.principal,
      qtd_moradores: numeroBr(morador.qtd_moradores),
      ativo: morador.ativo,
      data_chegada: morador.data_chegada ?? '',
      leitura_luz_chegada: numeroBr(morador.leitura_luz_chegada ?? null),
      data_saida: morador.data_saida ?? '',
      leitura_luz_saida: numeroBr(morador.leitura_luz_saida ?? null),
    });
  }

  // ---- Apartamentos anteriores: sugeridos pelas cobranças ou registrados à mão ----
  protected readonly registrando = signal(false);
  protected readonly salvandoRegistro = signal(false);
  protected readonly erroRegistro = signal<string | null>(null);
  protected readonly nomesAnterior = signal<string[]>([]);
  protected readonly formAnterior = inject(NonNullableFormBuilder).group({
    apartamento_id: [null as number | null, Validators.required],
    data_chegada: [''],
    data_saida: ['', Validators.required],
    principal: [true],
    qtd_moradores: [''],
    leitura_luz_chegada: [''],
    leitura_luz_saida: [''],
  });

  /** Abre o formulário: com a sugestão, já preenchido (dia 1º do primeiro mês ao último dia do último). */
  protected abrirRegistro(sugestao: SugestaoMoradia | null): void {
    const ultimoDia = (ref: string) => {
      const [ano, mes] = ref.split('-').map(Number);
      return `${ref}-${String(new Date(ano, mes, 0).getDate()).padStart(2, '0')}`;
    };
    this.formAnterior.reset({
      apartamento_id: sugestao?.apartamento_id ?? null,
      data_chegada: sugestao ? `${sugestao.de}-01` : '',
      data_saida: sugestao ? ultimoDia(sugestao.ate) : '',
      principal: true,
      qtd_moradores: sugestao?.pessoas !== null && sugestao?.pessoas !== undefined ? numeroBr(sugestao.pessoas) : '',
      leitura_luz_chegada: '',
      leitura_luz_saida: '',
    });
    this.nomesAnterior.set([]);
    this.erroRegistro.set(null);
    this.trocando.set(false);
    this.registrando.set(true);
  }

  protected adicionarNomeAnterior(): void {
    this.nomesAnterior.update((lista) => [...lista, '']);
  }

  protected tirarNomeAnterior(indice: number): void {
    this.nomesAnterior.update((lista) => lista.filter((_, i) => i !== indice));
  }

  protected mudarNomeAnterior(indice: number, evento: Event): void {
    const valor = (evento.target as HTMLInputElement).value;
    this.nomesAnterior.update((lista) => lista.map((nome, i) => (i === indice ? valor : nome)));
  }

  registrar(): void {
    const pessoa = this.morador();
    if (!pessoa) return;
    if (this.formAnterior.invalid) {
      this.formAnterior.markAllAsTouched();
      this.erroRegistro.set('Escolha o apartamento e a data de saída.');
      return;
    }
    const dados = this.formAnterior.getRawValue();
    this.erroRegistro.set(null);
    this.salvandoRegistro.set(true);
    this.api.registrarMoradiaAnterior(pessoa.id, {
      ...dados,
      apartamento_id: dados.apartamento_id!,
      moradores_junto: this.nomesAnterior().map((n) => n.trim()).filter(Boolean).join('\n'),
    }).subscribe({
      next: (atualizado) => {
        this.morador.set(atualizado);
        this.registrando.set(false);
        this.salvandoRegistro.set(false);
        this.dialogo.sucesso('Apartamento anterior registrado no histórico');
      },
      error: (erro) => {
        this.erroRegistro.set(mensagemDeErro(erro));
        this.salvandoRegistro.set(false);
      },
    });
  }

  async ignorar(sugestao: SugestaoMoradia): Promise<void> {
    const pessoa = this.morador();
    if (!pessoa) return;
    const ok = await this.dialogo.confirmar(
      `Ignorar a sugestão do apartamento ${sugestao.apartamento_numero}? Ela não aparece mais para ${pessoa.nome}.`,
      { botao: 'Ignorar' },
    );
    if (!ok) return;
    this.api.ignorarSugestaoMoradia(pessoa.id, sugestao).subscribe({
      next: (atualizado) => this.morador.set(atualizado),
      error: (erro) => this.erro.set(mensagemDeErro(erro)),
    });
  }

  async excluirAnterior(antiga: MoradiaAnterior): Promise<void> {
    const pessoa = this.morador();
    if (!pessoa) return;
    const ok = await this.dialogo.confirmar(
      `Excluir o apartamento ${antiga.apartamento_numero} do histórico de ${pessoa.nome}? O apartamento atual e as cobranças não mudam.`,
    );
    if (!ok) return;
    this.api.excluirMoradiaAnterior(pessoa.id, antiga.id).subscribe({
      next: (atualizado) => this.morador.set(atualizado),
      error: (erro) => this.erro.set(mensagemDeErro(erro)),
    });
  }

  // ---- Trocar de apartamento (continua no prédio; o antigo vira histórico) ----
  protected readonly trocando = signal(false);
  protected readonly salvandoTroca = signal(false);
  protected readonly erroTroca = signal<string | null>(null);
  protected readonly nomesTroca = signal<string[]>([]);
  protected readonly formTroca = inject(NonNullableFormBuilder).group({
    apartamento_id: [null as number | null, Validators.required],
    data_troca: ['', Validators.required],
    leitura_luz_saida: [''],
    leitura_luz_chegada: [''],
    principal: [true],
    qtd_moradores: [''],
  });

  /** Só quem mora aqui hoje (com apartamento e sem saída) pode trocar. */
  protected podeTrocar(): boolean {
    const pessoa = this.morador();
    return !!pessoa && !pessoa.administrador && !!pessoa.apartamento_id && !pessoa.data_saida;
  }

  protected readonly apartamentosParaTroca = computed(() =>
    this.apartamentosEmOrdem().filter((a) => a.ativo && a.id !== this.morador()?.apartamento_id),
  );

  protected abrirTroca(): void {
    this.formTroca.reset({ apartamento_id: null, data_troca: dataDeHoje(), leitura_luz_saida: '', leitura_luz_chegada: '',
      principal: this.morador()?.principal ?? true, qtd_moradores: '' });
    this.nomesTroca.set([]);
    this.erroTroca.set(null);
    this.registrando.set(false);
    this.trocando.set(true);
  }

  protected adicionarNomeTroca(): void {
    this.nomesTroca.update((lista) => [...lista, '']);
  }

  protected tirarNomeTroca(indice: number): void {
    this.nomesTroca.update((lista) => lista.filter((_, i) => i !== indice));
  }

  protected mudarNomeTroca(indice: number, evento: Event): void {
    const valor = (evento.target as HTMLInputElement).value;
    this.nomesTroca.update((lista) => lista.map((nome, i) => (i === indice ? valor : nome)));
  }

  async trocar(): Promise<void> {
    const pessoa = this.morador();
    if (!pessoa) return;
    if (this.formTroca.invalid) {
      this.formTroca.markAllAsTouched();
      this.erroTroca.set('Escolha o apartamento novo e a data da mudança.');
      return;
    }
    const dados = this.formTroca.getRawValue();
    const novo = this.apartamentos().find((a) => a.id === dados.apartamento_id)?.numero;
    const quando = dados.data_troca.split('-').reverse().join('/');
    const ok = await this.dialogo.confirmar(
      `Trocar ${pessoa.nome} do apartamento ${pessoa.apartamento_numero} para o ${novo}, a partir de ${quando}? ` +
        `O apartamento ${pessoa.apartamento_numero} fica no histórico da pessoa.`,
      { botao: 'Trocar de apartamento' },
    );
    if (!ok) return;
    this.erroTroca.set(null);
    this.salvandoTroca.set(true);
    this.api.trocarApartamento(pessoa.id, {
      ...dados,
      apartamento_id: dados.apartamento_id!,
      moradores_junto: this.nomesTroca().map((n) => n.trim()).filter(Boolean).join('\n'),
    }).subscribe({
      next: (atualizado) => {
        this.preencher(atualizado);
        this.trocando.set(false);
        this.salvandoTroca.set(false);
        this.dialogo.sucesso(`${pessoa.nome} agora mora no apartamento ${novo}`);
      },
      error: (erro) => {
        this.erroTroca.set(mensagemDeErro(erro));
        this.salvandoTroca.set(false);
      },
    });
  }

  async gerarSenha(): Promise<void> {
    const morador = this.morador();
    if (!morador) return;
    if (!(await this.dialogo.confirmar(`Gerar uma senha provisória para ${morador.nome}? A senha atual deixa de funcionar e a pessoa sai de todos os aparelhos.`))) return;

    this.erro.set(null);
    this.pedidos.gerarSenhaProvisoria(morador.id).subscribe({
      next: ({ senha }) => {
        this.senhaGerada.set(senha);
        this.morador.set({ ...morador, trocar_senha: true });
      },
      error: (erro) => this.erro.set(mensagemDeErro(erro)),
    });
  }

  // ---- Quem mora junto: um nome por linha ----
  protected readonly nomesJunto = signal<string[]>([]);

  protected adicionarNome(): void {
    this.nomesJunto.update((lista) => [...lista, '']);
  }

  protected tirarNome(indice: number): void {
    this.nomesJunto.update((lista) => lista.filter((_, i) => i !== indice));
  }

  protected mudarNome(indice: number, evento: Event): void {
    const valor = (evento.target as HTMLInputElement).value;
    this.nomesJunto.update((lista) => lista.map((nome, i) => (i === indice ? valor : nome)));
  }

  /** Com a data de saída já passada (ou hoje), a moradia vira histórico e não mexe no apartamento. */
  protected jaSaiu(): boolean {
    const saida = this.form.controls.data_saida.value;
    return !!saida && saida <= dataDeHoje();
  }

  salvar(): void {
    const morador = this.morador();
    if (!morador) return;
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      this.erro.set('Confira os campos destacados.');
      return;
    }
    this.erro.set(null);
    this.salvando.set(true);

    const moradoresJunto = this.nomesJunto().map((n) => n.trim()).filter(Boolean).join('\n');
    this.api.atualizarMorador(morador.id, { ...this.form.getRawValue(), moradores_junto: moradoresJunto }).subscribe({
      next: () => this.router.navigate(['/admin/moradores']),
      error: (erro) => {
        this.erro.set(mensagemDeErro(erro));
        this.salvando.set(false);
      },
    });
  }
}
