import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { map } from 'rxjs';

import { AuthService } from './auth.service';

/**
 * Só deixa entrar quem está logado.
 * Quem entrou com senha provisória vai primeiro para a tela de trocar senha.
 */
export const logadoGuard: CanActivateFn = () => {
  const auth = inject(AuthService);
  const router = inject(Router);
  return auth.verificarSessao().pipe(
    map((usuario) => {
      if (!usuario) return router.createUrlTree(['/login']);
      if (usuario.trocar_senha) return router.createUrlTree(['/trocar-senha']);
      return true;
    }),
  );
};

/** Só deixa entrar a administradora. Morador(a) logado(a) volta para o painel. */
export const administradoraGuard: CanActivateFn = () => {
  const auth = inject(AuthService);
  const router = inject(Router);
  return auth.verificarSessao().pipe(
    map((usuario) => {
      if (!usuario) return router.createUrlTree(['/login']);
      if (usuario.trocar_senha) return router.createUrlTree(['/trocar-senha']);
      return usuario.administrador ? true : router.createUrlTree(['/painel']);
    }),
  );
};

/** Tela de trocar senha: basta estar logado (inclusive com senha provisória). */
export const trocaDeSenhaGuard: CanActivateFn = () => {
  const auth = inject(AuthService);
  const router = inject(Router);
  return auth
    .verificarSessao()
    .pipe(map((usuario) => (usuario ? true : router.createUrlTree(['/login']))));
};

/** A tela de login não faz sentido para quem já entrou. */
export const visitanteGuard: CanActivateFn = () => {
  const auth = inject(AuthService);
  const router = inject(Router);
  return auth.verificarSessao().pipe(
    map((usuario) => {
      if (!usuario) return true;
      return router.createUrlTree([usuario.trocar_senha ? '/trocar-senha' : '/painel']);
    }),
  );
};
