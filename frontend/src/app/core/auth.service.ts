import { HttpClient } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { Observable, catchError, finalize, of, tap } from 'rxjs';

import { UsuarioSessao } from './modelos';

/**
 * Guarda quem está logado.
 *
 * O login fica num cookie de sessão criado pelo FastAPI (o navegador envia sozinho
 * em toda requisição). Aqui no Angular guardamos só os dados da pessoa num signal,
 * para o menu e as telas saberem quem ela é.
 */
@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly http = inject(HttpClient);

  private readonly usuarioAtual = signal<UsuarioSessao | null>(null);
  private sessaoVerificada = false;

  /** Acabou de trocar a senha: a tela de login avisa para entrar com a nova. */
  readonly senhaTrocada = signal(false);

  readonly usuario = this.usuarioAtual.asReadonly();
  readonly logado = computed(() => this.usuarioAtual() !== null);
  readonly administradora = computed(() => this.usuarioAtual()?.administrador ?? false);
  /** Entrou com senha provisória: só pode usar a tela de trocar senha. */
  readonly precisaTrocarSenha = computed(() => this.usuarioAtual()?.trocar_senha ?? false);

  /** Pergunta ao back-end se já existe alguém logado (só na primeira vez). */
  verificarSessao(): Observable<UsuarioSessao | null> {
    if (this.sessaoVerificada) {
      return of(this.usuarioAtual());
    }
    return this.http.get<UsuarioSessao>('/api/auth/eu').pipe(
      catchError(() => of(null)), // 401 = ninguém logado
      tap((usuario) => this.definir(usuario)),
    );
  }

  entrar(identificador: string, senha: string): Observable<UsuarioSessao> {
    return this.http
      .post<UsuarioSessao>('/api/auth/login', { identificador, senha })
      .pipe(
        tap((usuario) => {
          this.senhaTrocada.set(false);
          this.definir(usuario);
        }),
      );
  }

  sair(): Observable<unknown> {
    return this.http.post('/api/auth/logout', {}).pipe(finalize(() => this.definir(null)));
  }

  /** Troca a senha (precisa da atual). O servidor encerra o acesso em todos os aparelhos, inclusive neste. */
  trocarSenha(senhaAtual: string, novaSenha: string): Observable<unknown> {
    return this.http
      .post('/api/auth/senha', { senha_atual: senhaAtual, nova_senha: novaSenha })
      .pipe(
        tap(() => {
          this.senhaTrocada.set(true);
          this.definir(null);
        }),
      );
  }

  /** "Esqueci minha senha": avisa a administração (não precisa estar logado). */
  pedirNovaSenha(identificador: string): Observable<unknown> {
    return this.http.post('/api/auth/pedir-senha', { identificador });
  }

  /** Usado quando a API responde 401 (sessão expirou). */
  esquecer(): void {
    this.definir(null);
  }

  private definir(usuario: UsuarioSessao | null): void {
    this.usuarioAtual.set(usuario);
    this.sessaoVerificada = true;
  }
}
