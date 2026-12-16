import { apartamentoVazio, faltaPagar, semCentavos, vencimentoDoMes } from './cobranca';

describe('cobrança do mês', () => {
  it('tira os centavos arredondando para baixo', () => {
    expect(semCentavos(980.74)).toBe(980);
    expect(semCentavos(1170.37)).toBe(1170);
    expect(semCentavos(1060)).toBe(1060);
  });

  it('não perde um real por erro de conta (980,9999999 continua 980)', () => {
    expect(semCentavos(0.1 + 0.2 + 979.7)).toBe(980);
  });

  it('calcula quanto falta pagar sobre o total sem centavos', () => {
    // total 980,74 → cobrado 980; aluguel de 900 pago → falta 80
    expect(faltaPagar(980, 900)).toBe(80);
    expect(faltaPagar(980, 980.74)).toBe(0);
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
