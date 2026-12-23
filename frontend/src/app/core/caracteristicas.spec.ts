import { areaBr, contarComodos, frasesDasCaracteristicas, plural } from './caracteristicas';

describe('características do apartamento', () => {
  it('faz a frase do jeito pedido, com 2 casas depois da vírgula', () => {
    expect(frasesDasCaracteristicas('102', [{ nome: 'Quarto' }, { nome: 'Banheiro' }, { nome: 'Cozinha' }], 38))
      .toBe('O apartamento 102 possui 1 quarto, 1 banheiro, 1 cozinha e mede aproximadamente 38,00 m².');
  });

  it('conta "Quarto 1", "Quarto 2" e nomes juntos', () => {
    expect(contarComodos(['Quarto 1', 'Quarto 2', 'Sala e cozinha', 'Área de serviço', 'Banheiro']))
      .toEqual([
        { nome: 'quarto', quantidade: 2 }, { nome: 'sala', quantidade: 1 }, { nome: 'cozinha', quantidade: 1 },
        { nome: 'área de serviço', quantidade: 1 }, { nome: 'banheiro', quantidade: 1 },
      ]);
    expect(contarComodos(['Sala/Cozinha', 'quarto', 'Quarto'])).toEqual([
      { nome: 'sala', quantidade: 1 }, { nome: 'cozinha', quantidade: 1 }, { nome: 'quarto', quantidade: 2 },
    ]);
  });

  it('plural', () => {
    expect(plural('quarto')).toBe('quartos');
    expect(plural('área de serviço')).toBe('áreas de serviço');
    expect(plural('garagem')).toBe('garagens');
    expect(plural('sacada')).toBe('sacadas');
  });

  it('sem área, sem cômodos ou sem nada', () => {
    expect(frasesDasCaracteristicas('201', [{ nome: 'Quarto' }, { nome: 'Banheiro' }], null))
      .toBe('O apartamento 201 possui 1 quarto e 1 banheiro.');
    expect(frasesDasCaracteristicas('201', [], 41.5)).toBe('O apartamento 201 mede aproximadamente 41,50 m².');
    expect(frasesDasCaracteristicas('201', [], null)).toBeNull();
    expect(areaBr(38.456)).toBe('38,46');
  });
});
