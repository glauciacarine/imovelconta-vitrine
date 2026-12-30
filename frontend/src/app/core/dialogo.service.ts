import { Injectable, signal } from '@angular/core';

export interface Pergunta {
  mensagem: string;
  botao: string; // texto do botão de confirmar ("Excluir", "Marcar paga"...)
  perigo: boolean; // botão vermelho, para o que apaga ou desfaz
  responder: (sim: boolean) => void;
}

export interface Aviso {
  id: number;
  texto: string;
  tipo: 'sucesso' | 'erro' | 'informacao';
}

/** Palavras que viram o texto do botão, e as que deixam o botão vermelho. */
const BOTOES: Record<string, string> = {
  excluir: 'Excluir',
  desfazer: 'Desfazer',
  descartar: 'Descartar',
  gerar: 'Gerar senha',
  marcar: 'Marcar paga',
  desativar: 'Desativar',
  ativar: 'Ativar',
  reativar: 'Reativar',
};
const PERIGO = new Set(['excluir', 'desfazer', 'descartar', 'desativar']);

/**
 * Janelas no estilo do site, no lugar das caixas cinzas do navegador:
 * - confirmar(): pergunta antes de uma ação ("Excluir esta conta?");
 * - sucesso() / erro(): aviso que aparece no canto e some sozinho ("Salvo ✓").
 */
@Injectable({ providedIn: 'root' })
export class Dialogo {
  readonly pergunta = signal<Pergunta | null>(null);
  readonly avisos = signal<Aviso[]>([]);
  private proximoId = 1;

  /**
   * Devolve true se a pessoa confirmou. O texto do botão vem da primeira palavra
   * da pergunta ("Excluir..." → botão "Excluir", vermelho), ou de opcoes.botao.
   */
  confirmar(mensagem: string, opcoes: { botao?: string } = {}): Promise<boolean> {
    const primeira = (opcoes.botao ?? mensagem.trim().split(/\s+/)[0]).toLowerCase();
    return new Promise((resolver) => {
      this.pergunta.set({
        mensagem,
        botao: opcoes.botao ?? BOTOES[primeira] ?? 'Confirmar',
        perigo: PERIGO.has(primeira),
        responder: (sim) => {
          this.pergunta.set(null);
          resolver(sim);
        },
      });
    });
  }

  sucesso(texto: string): void {
    this.mostrar(texto, 'sucesso');
  }

  erro(texto: string): void {
    this.mostrar(texto, 'erro');
  }

  /** Uma explicação, sem dizer que deu certo ou errado. */
  informar(texto: string): void {
    this.mostrar(texto, 'informacao');
  }

  private mostrar(texto: string, tipo: Aviso['tipo']): void {
    const id = this.proximoId++;
    this.avisos.update((lista) => [...lista, { id, texto, tipo }]);
    setTimeout(() => this.avisos.update((lista) => lista.filter((a) => a.id !== id)), tipo === 'sucesso' ? 3000 : 6000);
  }
}
