import { Conta } from '../../../core/modelos';
import { gerarCsv, montarRelatorio } from './relatorio';

function cobranca(apto: string, valor: number, paga = false, pessoas: number | null = null, morador: string | null = null) {
  return {
    id: 0, apartamento_id: 1, apartamento_numero: apto, valor, taxa: 0, consumo: 0, qtd_moradores: pessoas,
    morador_nome: morador, paga, paga_em: null,
  };
}

function conta(id: number, tipo: string, nome: string, cobrancas: ReturnType<typeof cobranca>[]): Conta {
  return {
    id, tipo, tipo_nome: nome, referencia: '2026-12', vencimento: '2026-12-05', valor_total: 0, taxa_servico: 0,
    tem_pdf: false, apartamento_numero: null, nome_original: null, criado_em: '', cobrancas,
  } as Conta;
}

// Apto 103 em dezembro (vence 05/12): aluguel, IPTU e condomínio pagos; água e internet em aberto
const contas = [
  conta(1, 'aluguel', 'Aluguel', [cobranca('103', 900, true)]),
  conta(2, 'agua', 'Água', [cobranca('103', 80.74, false, 1)]),
  conta(3, 'iptu', 'IPTU', [cobranca('103', 30, true)]),
  conta(4, 'condominio', 'Condomínio', [cobranca('103', 50, true)]),
  conta(5, 'internet', 'Internet', [cobranca('103', 60)]),
];

describe('relatório do histórico', () => {
  const relatorio = montarRelatorio(contas, true, { apartamento: '103' }, '2026-12-11');

  it('soma a cobrança do mês exata, com os centavos', () => {
    expect(relatorio.total).toBe(1060.74);
    expect(relatorio.pago).toBe(980);
    expect(relatorio.emAberto).toBe(80.74);
  });

  it('deixa a internet fora da soma, com total separado', () => {
    expect(relatorio.internet).toBe(60);
    expect(relatorio.internetAberto).toBe(60);
    expect(relatorio.colunas).not.toContain('internet' as never);
  });

  it('junta a cobrança em 2 linhas: aluguel + taxas e internet', () => {
    expect(relatorio.detalhes.length).toBe(2);
    const mes = relatorio.detalhes.find((d) => d.tipo === 'mes');
    expect(mes?.conta).toBe('Aluguel + taxas');
    expect(mes?.valor).toBe(1060.74);
    expect(mes?.vencimento).toBe('2026-12-05');
    expect(mes?.situacao).toBe('vencida'); // a água não foi paga e já passou do dia 5
    expect(mes?.falta).toBe(80.74);
    const internet = relatorio.detalhes.find((d) => d.tipo === 'internet');
    expect(internet?.valor).toBe(60);
  });

  it('gera a planilha com números que o Excel soma (vírgula nos centavos)', () => {
    const csv = gerarCsv(relatorio, true, ['Histórico do apartamento 103']);
    expect(csv.startsWith('﻿')).toBe(true);
    expect(csv).toContain('dez/2026;;900,00;80,74;50,00;30,00;1060,74;980,00;80,74;60,00;60,00;');
  });

  it('impede fórmulas na planilha', () => {
    const csv = gerarCsv(relatorio, true, ['=HYPERLINK("x")']);
    expect(csv).toContain(`"'=HYPERLINK(""x"")"`);
  });

  it('no resumo do mês, apartamento vazio aparece mas fica fora das somas', () => {
    const comVazio = [
      ...contas,
      conta(6, 'agua', 'Água', [cobranca('101', 30.37, false, 0), cobranca('104', 80.74, false, 1, 'Fulana')]),
    ];
    const mes = montarRelatorio(comVazio, false, { mes: '2026-12' }, '2026-12-11');
    const vazio = mes.linhas.find((l) => l.rotulo === '101');
    expect(vazio?.vazio).toBe(true);
    // água exata em cada linha: 80,74 (103) + 80,74 (104) = 161,48; os 30,37 do 101 ficam fora
    expect(mes.totais.agua).toBe(161.48);
    expect(mes.detalhes.some((d) => d.rotulo === '101')).toBe(false);
  });

  it('as somas são exatas, sem arredondar e sem erro de conta', () => {
    for (const valor of [relatorio.total, relatorio.pago, relatorio.emAberto, relatorio.internet, ...Object.values(relatorio.totais)]) {
      expect(Math.round(valor * 100) / 100).toBe(valor);
    }
  });

  it('histórico de um(a) Morador(a): só as cobranças com o nome, com o apartamento de cada mês', () => {
    const comNomes = [
      conta(7, 'aluguel', 'Aluguel', [cobranca('201', 1000, true, null, 'Fulana'), cobranca('202', 1050, true, null, 'Beltrana')]),
      conta(8, 'internet', 'Internet', [cobranca('201', 35, true, null, 'Fulana')]),
    ];
    const rel = montarRelatorio(comNomes, true, { morador: 'Fulana' }, '2026-12-11');
    expect(rel.linhas.length).toBe(1);
    expect(rel.linhas[0].apto).toBe('201');
    expect(rel.linhas[0].morador).toBe('Fulana');
    expect(rel.total).toBe(1000);
    expect(rel.internet).toBe(35);
    const csv = gerarCsv(rel, true, ['Histórico de Fulana'], true);
    expect(csv).toContain('Mês;Apto;Aluguel');
    expect(csv).toContain('dez/2026;201;1000,00');
  });

  it('cada parte aparece exata e a linha fecha com a cobrança do mês', () => {
    const linha = relatorio.linhas[0];
    expect(linha.valores.agua).toBe(80.74);
    const soma = Object.values(linha.valores).reduce((a, b) => a + (b ?? 0), 0);
    expect(Math.round(soma * 100) / 100).toBe(linha.total);
    expect(relatorio.detalhes.find((d) => d.tipo === 'mes')?.valor).toBe(1060.74);
  });

  it('sem aluguel e sem nome (apartamento da família, condomínio) fica fora da soma', () => {
    const lista = [
      conta(9, 'aluguel', 'Aluguel', [cobranca('201', 1000, true, null, 'Fulana')]),
      conta(10, 'agua', 'Água', [
        cobranca('201', 80.5, true, 2, 'Fulana'),
        cobranca('205', 282.1, true, 6),
        cobranca('Cond', 50.2, true, 1),
        cobranca('203', 120.9, true, 2, 'Saiu no mês'), // só a água, mas tem nome: conta
      ]),
    ];
    const mes = montarRelatorio(lista, false, { mes: '2026-12' }, '2026-12-11');
    expect(mes.linhas.find((l) => l.rotulo === '205')?.motivoFora).toBe('sem-morador');
    expect(mes.linhas.find((l) => l.rotulo === 'Cond')?.vazio).toBe(true);
    expect(mes.linhas.find((l) => l.rotulo === '203')?.vazio).toBe(false);
    expect(mes.total).toBe(1201.4); // 1.080,50 (201) + 120,90 (203), exatos
    expect(mes.detalhes.some((d) => d.rotulo === '205' || d.rotulo === 'Cond')).toBe(false);
  });

  it('o "em aberto" é exato quando só parte foi paga', () => {
    const lista = [
      conta(11, 'aluguel', 'Aluguel', [cobranca('102', 900, false, null, 'Fulana')]),
      conta(12, 'agua', 'Água', [cobranca('102', 80.74, true, 1, 'Fulana')]),
    ];
    const mes = montarRelatorio(lista, false, { mes: '2026-12' }, '2026-12-11');
    expect(mes.linhas[0].emAberto).toBe(900);
    expect(mes.linhas[0].pago).toBe(80.74);
    expect(mes.detalhes[0].falta).toBe(900);
  });
});
