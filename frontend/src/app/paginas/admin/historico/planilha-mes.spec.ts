import { tabelaDoMes } from './planilha-mes';
import { Linha, Relatorio } from './relatorio';

function linha(parcial: Partial<Linha>): Linha {
  return {
    rotulo: '', morador: null, apto: null, valores: {}, total: 0, pago: 0, emAberto: 0,
    internet: null, internetAberto: 0, pessoas: null, vazio: false, motivoFora: null, luzId: null, ...parcial,
  };
}

describe('tabelaDoMes', () => {
  const relatorio = {
    linhas: [
      linha({ rotulo: '101', pessoas: 0, valores: { agua: 30.37 }, total: 30.37, vazio: true, motivoFora: 'vazio' }),
      linha({ rotulo: '102', morador: 'A', pessoas: 1, valores: { aluguel: 900, agua: 74.36 }, total: 974.36, internet: 35 }),
      linha({ rotulo: '105', morador: 'B', pessoas: 1.5, valores: { aluguel: 900, agua: 96.36 }, total: 996.36 }),
    ],
  } as unknown as Relatorio;

  it('monta as linhas no formato da planilha de controle', () => {
    const t = tabelaDoMes(relatorio, '2026-11');
    expect([t.inicioBr, t.fimBr, t.data, t.referencia]).toEqual(['1/11/2026', '30/11/2026', '01/11/2026', 'Novembro']);
    // vazio: só a água, sem total
    expect(t.linhas[0]).toMatchObject({ apto: '101', pessoas: 0, aluguel: null, agua: 30.37, cond: null, total: null });
    // ocupado: 0,00 no que não cobra e Total = cobrança do mês + internet
    expect(t.linhas[1]).toMatchObject({ nome: 'A', aluguel: 900, cond: 0, iptu: 0, internet: 35, total: 1009.36 });
    expect(t.linhas[2]).toMatchObject({ pessoas: 1.5, internet: 0, total: 996.36 });
  });
});
