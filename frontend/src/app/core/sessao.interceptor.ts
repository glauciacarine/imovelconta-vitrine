import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, throwError } from 'rxjs';

import { AuthService } from './auth.service';

/**
 * Passa por todas as requisições HTTP.
 * Se a API responder 401 (sessão expirou), limpa o usuário e volta para o login.
 */
export const sessaoInterceptor: HttpInterceptorFn = (requisicao, proximo) => {
  const auth = inject(AuthService);
  const router = inject(Router);

  return proximo(requisicao).pipe(
    catchError((erro: unknown) => {
      const ehLogin = requisicao.url.includes('/api/auth/');
      if (erro instanceof HttpErrorResponse && erro.status === 401 && !ehLogin) {
        auth.esquecer();
        router.navigate(['/login']);
      }
      return throwError(() => erro);
    }),
  );
};
