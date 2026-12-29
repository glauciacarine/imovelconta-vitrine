import { apartamentoVazio, faltaPagar, luzNaoPaga, valorExato, vencimentoDoMes } from './cobranca';
import { SituacaoConcessionaria, TipoConta } from './modelos';

describe('cobrança do mês', () => {
  it('cobra o valor exato, com os centavos, sem arredondar', () => {
    expect(valorExato(980.74)).toBe(980.74);
    expect(valorExato(1170.37)).toBe(1170.37);
    expect(valorExato(1060)).toBe(1060);
  });

  it('tira só o erro de conta do computador (0,1 + 0,2 = 0,3)', () => {
    expect(valorExato(0.1 + 0.2)).toBe(0.3);
    expect(valorExato(0.1 + 0.2 + 979.7)).toBe(980);
  });

  it('calcula quanto falta pagar sobre o total exato', () => {
    // total 980,74; aluguel de 900 pago → falta 80,74
    expect(faltaPagar(980.74, 900)).toBe(80.74);
    expect(faltaPagar(980.74, 980.74)).toBe(0);
  });

  it('vence no dia 5 do próprio mês (a cobrança de dezembro vence em 05/12)', () => {
    expect(vencimentoDoMes('2026-12')).toBe('2026-12-05');
    expect(vencimentoDoMes('2027-01')).toBe('2027-01-05');
  });

  it('apartamento vazio é o que tem 0 moradores e nenhum aluguel', () => {
    expect(apartamentoVazio(0, false)).toBe(true);
    expect(apartamentoVazio(null, false)).toBe(true);
    expect(apartamentoVazio(0, true)).toBe(false); // tem aluguel: conta normalmente
    expect(apartamentoVazio(1, false)).toBe(false);
  });
});

describe('contas de luz não pagas (Pendências)', () => {
  const conta = (
    apartamento_numero: string | null,
    referencia: string,
    situacao: SituacaoConcessionaria | null = 'aberto',
    tipo: TipoConta = 'energia',
  ) => ({ apartamento_numero, referencia, situacao, tipo });
  const resumo = (lista: { apartamento_numero: string | null; referencia: string }[]) =>
    lista.map((c) => `${c.apartamento_numero} ${c.referencia}`);

  it('ordena por apartamento e, no mesmo apartamento, por mês, com o condomínio no fim', () => {
    const contas = [
      conta('105', '2026-11'),
      conta('Cond', '2026-11'),
      conta('201', '2026-12', 'atraso'),
      conta('105', '2026-12'),
      conta('101', '2026-12'),
    ];
    expect(resumo(luzNaoPaga(contas))).toEqual([
      '101 2026-12', '105 2026-11', '105 2026-12', '201 2026-12', 'Cond 2026-11',
    ]);
  });

  it('não mostra água, conta paga, conta mínima nem conta não conferida', () => {
    const contas = [
      conta(null, '2026-12', 'aberto', 'agua'),
      conta('101', '2026-12', 'paga'),
      conta('102', '2026-12', 'minima'),
      conta('103', '2026-12', null),
      conta('104', '2026-12', 'atraso'),
    ];
    expect(resumo(luzNaoPaga(contas))).toEqual(['104 2026-12']);
  });
});
