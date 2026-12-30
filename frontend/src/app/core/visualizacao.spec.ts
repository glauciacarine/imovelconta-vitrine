import { describe, expect, it } from 'vitest';

import { pessoaVisualizada } from './visualizacao.service';

describe('Ver painel: quando o menu vira o do(a) morador(a)', () => {
  it('nas três páginas da pessoa', () => {
    expect(pessoaVisualizada('/admin/moradores/7/painel')).toBe('7');
    expect(pessoaVisualizada('/admin/moradores/7/historico')).toBe('7');
    expect(pessoaVisualizada('/admin/moradores/7/itens?x=1')).toBe('7');
  });

  it('nas páginas da administração continua o menu da administração', () => {
    for (const url of ['/painel', '/admin/moradores', '/admin/moradores/7', '/admin/moradores/7/acerto', '/admin/historico']) {
      expect(pessoaVisualizada(url)).toBeNull();
    }
  });
});
