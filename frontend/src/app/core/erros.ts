import { HttpErrorResponse } from '@angular/common/http';

/** Transforma o erro da API numa frase para mostrar na tela. */
export function mensagemDeErro(erro: unknown): string {
  if (erro instanceof HttpErrorResponse) {
    const detalhe = erro.error?.detail;
    if (typeof detalhe === 'string') {
      return detalhe; // mensagens das regras de negócio (ex.: "O apartamento 101 já existe.")
    }
    if (Array.isArray(detalhe)) {
      return 'Confira os dados preenchidos.'; // validação automática do FastAPI/Pydantic
    }
    if (erro.status === 0) {
      return 'Não foi possível falar com o servidor. Confira a sua internet e tente de novo em alguns minutos.';
    }
  }
  return 'Algo deu errado. Tente de novo.';
}
