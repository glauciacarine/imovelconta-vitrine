import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { App } from './app';

describe('App', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [App],
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    }).compileComponents();
  });

  it('mostra o rodapé com o nome de quem fez o sistema', async () => {
    const fixture = TestBed.createComponent(App);
    await fixture.whenStable();
    const rodape = (fixture.nativeElement as HTMLElement).querySelector('.rodape');
    expect(rodape?.textContent).toContain('Sistema feito por Glaucia Carine');
  });
});
