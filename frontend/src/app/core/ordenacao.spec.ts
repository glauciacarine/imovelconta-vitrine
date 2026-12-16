import { ordenarLista } from './ordenacao';

describe('ordenarLista', () => {
  const apartamentos = [
    { numero: 'Cond', moradores: null },
    { numero: '205', moradores: 2 },
    { numero: '101', moradores: 1.5 },
    { numero: '102', moradores: 2 },
  ];

  it('ordena números de apartamento como números, com "Cond" no fim', () => {
    const resultado = ordenarLista(apartamentos, (a) => a.numero, 'asc');
    expect(resultado.map((a) => a.numero)).toEqual(['101', '102', '205', 'Cond']);
  });

  it('deixa os campos vazios no fim, mesmo em ordem decrescente', () => {
    const resultado = ordenarLista(apartamentos, (a) => a.moradores, 'desc');
    expect(resultado.map((a) => a.numero)).toEqual(['205', '102', '101', 'Cond']);
  });

  it('ignora acentos e maiúsculas', () => {
    const nomes = [{ nome: 'bruna' }, { nome: 'Ângela' }, { nome: 'ana' }];
    const resultado = ordenarLista(nomes, (n) => n.nome, 'asc');
    expect(resultado.map((n) => n.nome)).toEqual(['ana', 'Ângela', 'bruna']);
  });
});
