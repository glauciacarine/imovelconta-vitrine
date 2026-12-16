import { ChangeDetectionStrategy, Component } from '@angular/core';

/** Logotipo "ic" do ImovelConta (o mesmo das telas em Python). */
@Component({
  selector: 'app-logotipo',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <svg viewBox="0 0 64 64" aria-hidden="true">
      <path d="M37 13V7h7v6" fill="none" stroke="currentColor" stroke-width="3.5" stroke-linejoin="round" />
      <path d="M5 25 16 14h32l11 11" fill="none" stroke="currentColor" stroke-width="4" stroke-linejoin="round" stroke-linecap="round" />
      <path transform="translate(18.4 55)" d="M1.7 0H6.6V-17.5H1.7ZM4.2 -19.7C5.8 -19.7 7 -20.9 7 -22.3C7 -23.8 5.8 -25 4.2 -25C2.6 -25 1.4 -23.8 1.4 -22.3C1.4 -20.9 2.6 -19.7 4.2 -19.7ZM18.1 0.4C22.8 0.4 26.1 -2.5 26.3 -6.6H21.6C21.3 -4.7 20.2 -3.6 18.2 -3.6C15.7 -3.6 14.2 -5.6 14.2 -8.7C14.2 -12 15.7 -14 18.2 -14C20.1 -14 21.4 -12.8 21.6 -11H26.3C26 -15.1 22.7 -17.9 18.1 -17.9C12.8 -17.9 9.3 -14.2 9.3 -8.7C9.3 -3.3 12.8 0.4 18.1 0.4Z" fill="currentColor" />
      <rect x="13" y="58.5" width="38" height="2.5" rx="1.2" fill="#c9a35b" />
    </svg>
  `,
  styles: `:host { display: contents; }`,
})
export class Logotipo {}
