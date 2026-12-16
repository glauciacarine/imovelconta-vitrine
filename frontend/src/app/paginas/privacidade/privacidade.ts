import { ChangeDetectionStrategy, Component } from '@angular/core';

/** Política de privacidade (LGPD): o que o ImovelConta guarda, para quê e quem vê. Página pública. */
@Component({
  selector: 'app-privacidade',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './privacidade.html',
})
export class Privacidade {}
