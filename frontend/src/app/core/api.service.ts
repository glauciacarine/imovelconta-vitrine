import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import {
  AcessosEVisitas,
  Administradora,
  AdministradoraCriada,
  AdministradoraEntrada,
  AguaPendente,
  Apartamento,
  ApartamentoDetalhe,
  ApartamentoEntrada,
  Aviso,
  AvisoEntrada,
  Conta,
  ContaEntrada,
  GerarMesResultado,
  LeituraAgua,
  LuzAutomatica,
  Item,
  ItemEntrada,
  Morador,
  MoradiaAnteriorEntrada,
  MoradorDetalhe,
  Acerto,
  AvisoReajuste,
  AcertoEntrada,
  MoradorEntrada,
  Painel,
  RedeWifi,
  RedeWifiEntrada,
  PedidoDeSenha,
  ChavePix,
  ChavePixEntrada,
  PagamentoInformado,
  Predio,
  SugestaoMoradia,
  TrocaDeApartamento,
  PredioEntrada,
  SenhaProvisoria,
  TipoItem,
  HistoricoDeContas,
} from './modelos';

/**
 * Todas as chamadas à API do ImovelConta num lugar só.
 * Cada método devolve um Observable; quem chama faz o subscribe.
 */
@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);

  // ---------- Painel do(a) morador(a) ----------

  painel(): Observable<Painel> {
    return this.http.get<Painel>('/api/painel');
  }

  /** Painel de uma moradora, para a administração ver como ela vê. */
  painelDe(usuarioId: number): Observable<Painel> {
    return this.http.get<Painel>(`/api/admin/moradores/${usuarioId}/painel`);
  }

  // ---------- Histórico de contas (administração) ----------

  /** Histórico do(a) morador(a) em Word: Data | Referência | Aluguel | Água | Cond | IPTU | Internet | Total. */
  enderecoHistoricoWord(usuarioId: number): string {
    return `/api/admin/historico-contas/morador/${usuarioId}/word`;
  }

  /** Todas as contas, com filtros opcionais: mês ("AAAA-MM"), apartamento e morador(a). */
  historicoDeContas(filtros: {
    mes?: string | null; apartamentoId?: number | null; usuarioId?: number | null; tipo?: string | null;
  }):
    Observable<HistoricoDeContas> {
    const params: Record<string, string> = {};
    if (filtros.mes) params['mes'] = filtros.mes;
    if (filtros.apartamentoId) params['apartamento_id'] = String(filtros.apartamentoId);
    if (filtros.usuarioId) params['usuario_id'] = String(filtros.usuarioId);
    if (filtros.tipo) params['tipo'] = filtros.tipo;
    return this.http.get<HistoricoDeContas>('/api/admin/historico-contas', { params });
  }

  // ---------- Apartamentos ----------

  private readonly apartamentos = '/api/admin/apartamentos';

  listarApartamentos(): Observable<Apartamento[]> {
    return this.http.get<Apartamento[]>(this.apartamentos);
  }

  buscarApartamento(id: number): Observable<ApartamentoDetalhe> {
    return this.http.get<ApartamentoDetalhe>(`${this.apartamentos}/${id}`);
  }

  criarApartamento(dados: ApartamentoEntrada): Observable<Apartamento> {
    return this.http.post<Apartamento>(this.apartamentos, dados);
  }

  registrarAluguel(id: number, valor: string, desde: string): Observable<ApartamentoDetalhe> {
    return this.http.post<ApartamentoDetalhe>(`${this.apartamentos}/${id}/alugueis`, { valor, desde });
  }

  excluirAluguel(id: number, linhaId: number): Observable<ApartamentoDetalhe> {
    return this.http.delete<ApartamentoDetalhe>(`${this.apartamentos}/${id}/alugueis/${linhaId}`);
  }

  listarReajustes(): Observable<AvisoReajuste[]> {
    return this.http.get<AvisoReajuste[]>(`${this.apartamentos}/reajustes`);
  }

  reajusteResolvido(id: number): Observable<unknown> {
    return this.http.post(`${this.apartamentos}/${id}/reajuste/resolvido`, {});
  }

  atualizarApartamento(id: number, dados: ApartamentoEntrada): Observable<Apartamento> {
    return this.http.put<Apartamento>(`${this.apartamentos}/${id}`, dados);
  }

  excluirApartamento(id: number): Observable<unknown> {
    return this.http.delete(`${this.apartamentos}/${id}`);
  }

  tiposDeItem(): Observable<TipoItem[]> {
    return this.http.get<TipoItem[]>(`${this.apartamentos}/tipos-item`);
  }

  adicionarItem(apartamentoId: number, dados: ItemEntrada): Observable<Item> {
    return this.http.post<Item>(`${this.apartamentos}/${apartamentoId}/itens`, dados);
  }

  editarItem(apartamentoId: number, itemId: number, dados: ItemEntrada): Observable<Item> {
    return this.http.put<Item>(`${this.apartamentos}/${apartamentoId}/itens/${itemId}`, dados);
  }

  excluirItem(apartamentoId: number, itemId: number): Observable<unknown> {
    return this.http.delete(`${this.apartamentos}/${apartamentoId}/itens/${itemId}`);
  }

  // ---------- Moradores(as) ----------

  private readonly moradores = '/api/admin/moradores';

  listarMoradores(): Observable<Morador[]> {
    return this.http.get<Morador[]>(this.moradores);
  }

  buscarMorador(id: number): Observable<MoradorDetalhe> {
    return this.http.get<MoradorDetalhe>(`${this.moradores}/${id}`);
  }

  buscarAcerto(id: number): Observable<Acerto> {
    return this.http.get<Acerto>(`${this.moradores}/${id}/acerto`);
  }

  simularAcerto(id: number, dados: AcertoEntrada): Observable<Acerto> {
    return this.http.post<Acerto>(`${this.moradores}/${id}/acerto/simular`, dados);
  }

  salvarAcerto(id: number, dados: AcertoEntrada): Observable<Acerto> {
    return this.http.put<Acerto>(`${this.moradores}/${id}/acerto`, dados);
  }

  excluirAcerto(id: number): Observable<unknown> {
    return this.http.delete(`${this.moradores}/${id}/acerto`);
  }

  criarMorador(dados: MoradorEntrada): Observable<Morador> {
    return this.http.post<Morador>(this.moradores, dados);
  }

  /** Acessos e visitas (só o usuário master). */
  acessosEVisitas(): Observable<AcessosEVisitas> {
    return this.http.get<AcessosEVisitas>('/api/admin/acessos');
  }

  /** Guarda no histórico um apartamento onde a pessoa já morou (não muda o atual). */
  registrarMoradiaAnterior(id: number, dados: MoradiaAnteriorEntrada): Observable<MoradorDetalhe> {
    return this.http.post<MoradorDetalhe>(`/api/admin/moradores/${id}/moradias-anteriores`, dados);
  }

  excluirMoradiaAnterior(id: number, moradiaId: number): Observable<MoradorDetalhe> {
    return this.http.delete<MoradorDetalhe>(`/api/admin/moradores/${id}/moradias-anteriores/${moradiaId}`);
  }

  ignorarSugestaoMoradia(id: number, sugestao: SugestaoMoradia): Observable<MoradorDetalhe> {
    return this.http.post<MoradorDetalhe>(`/api/admin/moradores/${id}/sugestoes-moradias/ignorar`, {
      apartamento_id: sugestao.apartamento_id, de: sugestao.de, ate: sugestao.ate,
    });
  }

  /** Troca de apartamento sem sair do prédio: o antigo fica no histórico da pessoa. */
  trocarApartamento(id: number, dados: TrocaDeApartamento): Observable<MoradorDetalhe> {
    return this.http.post<MoradorDetalhe>(`/api/admin/moradores/${id}/trocar-apartamento`, dados);
  }

  atualizarMorador(id: number, dados: MoradorEntrada): Observable<Morador> {
    return this.http.put<Morador>(`${this.moradores}/${id}`, dados);
  }

  alternarMorador(id: number): Observable<Morador> {
    return this.http.post<Morador>(`${this.moradores}/${id}/alternar`, {});
  }

  excluirMorador(id: number): Observable<unknown> {
    return this.http.delete(`${this.moradores}/${id}`);
  }

  gerarSenhaProvisoria(id: number): Observable<SenhaProvisoria> {
    return this.http.post<SenhaProvisoria>(`${this.moradores}/${id}/senha-provisoria`, {});
  }

  // ---------- Pedidos de nova senha ----------

  listarPedidosDeSenha(): Observable<PedidoDeSenha[]> {
    return this.http.get<PedidoDeSenha[]>('/api/admin/pedidos-senha');
  }

  descartarPedidoDeSenha(id: number): Observable<unknown> {
    return this.http.post(`/api/admin/pedidos-senha/${id}/descartar`, {});
  }

  // ---------- Prédio ----------

  predio(): Observable<Predio> {
    return this.http.get<Predio>('/api/admin/predio');
  }

  salvarPredio(dados: PredioEntrada): Observable<Predio> {
    return this.http.put<Predio>('/api/admin/predio', dados);
  }

  // ---------- Avisos ----------

  private readonly avisos = '/api/admin/avisos';

  listarAvisos(): Observable<Aviso[]> {
    return this.http.get<Aviso[]>(this.avisos);
  }

  criarAviso(dados: AvisoEntrada): Observable<Aviso> {
    return this.http.post<Aviso>(this.avisos, dados);
  }

  atualizarAviso(id: number, dados: AvisoEntrada): Observable<Aviso> {
    return this.http.put<Aviso>(`${this.avisos}/${id}`, dados);
  }

  alternarAviso(id: number): Observable<Aviso> {
    return this.http.post<Aviso>(`${this.avisos}/${id}/alternar`, {});
  }

  moverAviso(id: number, direcao: 'cima' | 'baixo'): Observable<Aviso[]> {
    return this.http.post<Aviso[]>(`${this.avisos}/${id}/mover`, { direcao });
  }

  salvarOrdemDosAvisos(ids: number[]): Observable<Aviso[]> {
    return this.http.put<Aviso[]>(`${this.avisos}/ordem`, { ids });
  }

  excluirAviso(id: number): Observable<unknown> {
    return this.http.delete(`${this.avisos}/${id}`);
  }

  // ---------- Contas ----------

  private readonly contas = '/api/admin/contas';

  listarContas(): Observable<Conta[]> {
    return this.http.get<Conta[]>(this.contas);
  }

  /** Envia a conta com o PDF. Arquivo vai como formulário (multipart), e não como JSON. */
  lancarConta(dados: ContaEntrada): Observable<Conta> {
    const form = new FormData();
    form.append('tipo', dados.tipo);
    form.append('referencia', dados.referencia);
    form.append('valor', dados.valor);
    form.append('vencimento', dados.vencimento);
    form.append('taxa_servico', dados.taxa_servico);
    if (dados.apartamento_id !== null) {
      form.append('apartamento_id', String(dados.apartamento_id));
    }
    form.append('arquivo', dados.arquivo);
    return this.http.post<Conta>(this.contas, form);
  }

  /** Lê o PDF da água e devolve os valores e a divisão. Não grava nada. */
  lerAgua(arquivo: File): Observable<LeituraAgua> {
    const form = new FormData();
    form.append('arquivo', arquivo);
    return this.http.post<LeituraAgua>(`${this.contas}/agua/ler`, form);
  }

  /** Contas de água que a automação baixou e estão esperando a aprovação. */
  listarAguaPendente(): Observable<AguaPendente[]> {
    return this.http.get<AguaPendente[]>(`${this.contas}/agua/pendentes`);
  }

  /** Aprova: a água vira conta e entra nas cobranças do mês. */
  aprovarAgua(id: number): Observable<Conta> {
    return this.http.post<Conta>(`${this.contas}/agua/pendentes/${id}/aprovar`, {});
  }

  /** Descarta: apaga a conta pendente e o PDF dela. */
  descartarAgua(id: number): Observable<unknown> {
    return this.http.delete(`${this.contas}/agua/pendentes/${id}`);
  }

  enderecoDoPdfPendente(id: number): string {
    return `${this.contas}/agua/pendentes/${id}/pdf`;
  }

  /** Envia uma conta de luz; o sistema descobre o apartamento pelo número da instalação. */
  luzAutomatica(referencia: string, vencimento: string, arquivo: File): Observable<LuzAutomatica> {
    const form = new FormData();
    form.append('referencia', referencia);
    form.append('vencimento', vencimento);
    form.append('arquivo', arquivo);
    return this.http.post<LuzAutomatica>(`${this.contas}/luz-automatica`, form);
  }

  /** Cria as cobranças de aluguel, condomínio, IPTU e internet do mês. */
  gerarCobrancasDoMes(referencia: string, vencimento: string): Observable<GerarMesResultado> {
    return this.http.post<GerarMesResultado>(`${this.contas}/gerar-mes`, { referencia, vencimento });
  }

  // ---------- Chaves Pix ----------
  listarPix(): Observable<ChavePix[]> {
    return this.http.get<ChavePix[]>('/api/admin/pix');
  }

  criarPix(dados: ChavePixEntrada): Observable<ChavePix> {
    return this.http.post<ChavePix>('/api/admin/pix', dados);
  }

  atualizarPix(id: number, dados: ChavePixEntrada): Observable<ChavePix> {
    return this.http.put<ChavePix>(`/api/admin/pix/${id}`, dados);
  }

  excluirPix(id: number): Observable<unknown> {
    return this.http.delete(`/api/admin/pix/${id}`);
  }

  /** Morador(a): avisa que pagou; o comprovante (PDF ou foto) é opcional. */
  informarPagamento(apartamentoId: number, referencia: string, tipo: 'mes' | 'internet', comprovante: File | null): Observable<PagamentoInformado> {
    const dados = new FormData();
    dados.append('apartamento_id', String(apartamentoId));
    dados.append('referencia', referencia);
    dados.append('tipo', tipo);
    if (comprovante) dados.append('comprovante', comprovante);
    return this.http.post<PagamentoInformado>('/api/painel/pagamento-informado', dados);
  }

  /** Administração: pagamentos avisados esperando confirmação. */
  pagamentosInformados(): Observable<PagamentoInformado[]> {
    return this.http.get<PagamentoInformado[]>('/api/admin/pagamentos-informados');
  }

  confirmarPagamentoInformado(id: number, pagaEm: string | null = null): Observable<PagamentoInformado> {
    return this.http.post<PagamentoInformado>(`/api/admin/pagamentos-informados/${id}/confirmar`, { paga_em: pagaEm });
  }

  recusarPagamentoInformado(id: number): Observable<PagamentoInformado> {
    return this.http.post<PagamentoInformado>(`/api/admin/pagamentos-informados/${id}/recusar`, {});
  }

  enderecoComprovante(id: number): string {
    return `/api/admin/pagamentos-informados/${id}/comprovante`;
  }

  /** Gera de novo as cobranças de um mês que já existem, atualizando valores e nomes. */
  /** Gera de novo só um apartamento no mês (confirmar: pode mexer em cobrança já paga). */
  refazerApartamento(referencia: string, apartamentoId: number, confirmar = false): Observable<GerarMesResultado> {
    return this.http.post<GerarMesResultado>(`${this.contas}/gerar-mes/refazer-apto`,
      { referencia, apartamento_id: apartamentoId, confirmar });
  }

  /** Apaga aluguel, condomínio, IPTU e internet de um apartamento no mês (a água fica). */
  apagarApartamento(referencia: string, apartamentoId: number, confirmar = false): Observable<GerarMesResultado> {
    return this.http.post<GerarMesResultado>(`${this.contas}/gerar-mes/apagar-apto`,
      { referencia, apartamento_id: apartamentoId, confirmar });
  }

  refazerCobrancasDoMes(referencia: string, vencimento: string): Observable<GerarMesResultado> {
    return this.http.post<GerarMesResultado>(`${this.contas}/gerar-mes/refazer`, { referencia, vencimento });
  }

  /** Cobrança única do mês (aluguel, água, condomínio e IPTU): marca tudo de uma vez. */
  /** pagaEm: o dia em que foi pago ("AAAA-MM-DD"), opcional. */
  marcarMesPago(referencia: string, apartamentoId: number, paga: boolean, pagaEm: string | null = null): Observable<Conta[]> {
    return this.http.post<Conta[]>(`${this.contas}/mes/paga`, {
      referencia, apartamento_id: apartamentoId, paga, paga_em: paga ? pagaEm : null,
    });
  }

  marcarCobranca(cobrancaId: number, paga: boolean, pagaEm: string | null = null): Observable<Conta> {
    return this.http.post<Conta>(`${this.contas}/cobrancas/${cobrancaId}/paga`, { paga, paga_em: paga ? pagaEm : null });
  }

  /** Apartamentos com "Mostrar cobrança" desmarcada no mês (a moradora não vê aquele mês). */
  listarOcultas(referencia: string): Observable<number[]> {
    return this.http.get<number[]>(`${this.contas}/ocultas`, { params: { referencia } });
  }

  mostrarCobranca(apartamentoId: number, referencia: string, mostrar: boolean): Observable<number[]> {
    return this.http.post<number[]>(`${this.contas}/ocultas`, { apartamento_id: apartamentoId, referencia, mostrar });
  }

  /** Situação de uma conta de luz ou de água marcada à mão ("" volta a "Não conferida"). */
  marcarSituacao(contaId: number, situacao: string): Observable<unknown> {
    return this.http.post(`${this.contas}/${contaId}/situacao`, { situacao });
  }

  /** Ajuste à mão do valor de um apartamento numa conta ("77,59"). */
  alterarValorCobranca(cobrancaId: number, valor: string): Observable<Conta> {
    return this.http.post<Conta>(`${this.contas}/cobrancas/${cobrancaId}/valor`, { valor });
  }

  excluirConta(id: number): Observable<unknown> {
    return this.http.delete(`${this.contas}/${id}`);
  }

  /** Endereço do PDF (serve para a administração e para a moradora). */
  /** Endereço do PDF. Com baixar=true, o navegador salva o arquivo em vez de abrir. */
  enderecoDoPdf(contaId: number, baixar = false): string {
    return `/api/contas/${contaId}/pdf${baixar ? '?baixar=true' : ''}`;
  }

  // ---------- Administradoras ----------

  private readonly administradoras = '/api/admin/administradoras';

  listarAdministradoras(): Observable<Administradora[]> {
    return this.http.get<Administradora[]>(this.administradoras);
  }

  criarAdministradora(dados: AdministradoraEntrada): Observable<AdministradoraCriada> {
    return this.http.post<AdministradoraCriada>(this.administradoras, dados);
  }

  atualizarAdministradora(id: number, dados: AdministradoraEntrada): Observable<Administradora> {
    return this.http.put<Administradora>(`${this.administradoras}/${id}`, dados);
  }

  alternarAdministradora(id: number): Observable<Administradora> {
    return this.http.post<Administradora>(`${this.administradoras}/${id}/alternar`, {});
  }

  senhaProvisoriaDeAdministradora(id: number): Observable<SenhaProvisoria> {
    return this.http.post<SenhaProvisoria>(`${this.administradoras}/${id}/senha-provisoria`, {});
  }

  // ---------- Wi-Fi ----------

  private readonly wifi = '/api/admin/wifi';

  listarRedes(): Observable<RedeWifi[]> {
    return this.http.get<RedeWifi[]>(this.wifi);
  }

  criarRede(dados: RedeWifiEntrada): Observable<RedeWifi> {
    return this.http.post<RedeWifi>(this.wifi, dados);
  }

  atualizarRede(id: number, dados: RedeWifiEntrada): Observable<RedeWifi> {
    return this.http.put<RedeWifi>(`${this.wifi}/${id}`, dados);
  }

  excluirRede(id: number): Observable<unknown> {
    return this.http.delete(`${this.wifi}/${id}`);
  }
}
