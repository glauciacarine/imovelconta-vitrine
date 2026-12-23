import { apartamentoVazio, faltaPagar, valorExato, vencimentoDoMes } from './cobranca';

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
