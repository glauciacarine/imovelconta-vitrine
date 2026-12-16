import { ChangeDetectionStrategy, Component } from '@angular/core';
import { RouterLink, RouterOutlet } from '@angular/router';

import { Dialogos } from './compartilhado/dialogos';

import { Topo } from './layout/topo';

/** Componente raiz: topo, a página da rota atual e o rodapé. */
@Component({
  selector: 'app-root',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterOutlet, RouterLink, Topo, Dialogos],
  templateUrl: './app.html',
})
export class App {}
