import { Pipe, PipeTransform } from '@angular/core';

/** 1.5 → "1,5"; 2 → "2"; vazio → "". */
export function numeroBr(valor: number | null | undefined, casas = 2): string {
  return valor === null || valor === undefined ? '' : valor.toLocaleString('pt-BR', { maximumFractionDigits: casas });
}

@Pipe({ name: 'numeroBr' })
export class NumeroBrPipe implements PipeTransform {
  transform(valor: number | null | undefined, casas = 2): string {
    return numeroBr(valor, casas);
  }
}

/** "2026-01-10" → "10/01/2026" (sem converter fuso horário). */
@Pipe({ name: 'dataBr' })
export class DataBrPipe implements PipeTransform {
  transform(valor: string | null | undefined): string {
    if (!valor) return '';
    const [ano, mes, dia] = valor.slice(0, 10).split('-');
    return `${dia}/${mes}/${ano}`;
  }
}

/** "2026-12-07T22:40:11" → "07/12/2026 às 22:40". */
@Pipe({ name: 'dataHora' })
export class DataHoraPipe implements PipeTransform {
  transform(valor: string | null | undefined): string {
    if (!valor) return '';
    const [data, hora = ''] = valor.split('T');
    const [ano, mes, dia] = data.split('-');
    return `${dia}/${mes}/${ano} às ${hora.slice(0, 5)}`;
  }
}

/** 87.4 → "R$ 87,40". */
@Pipe({ name: 'reais' })
export class ReaisPipe implements PipeTransform {
  transform(valor: number | null | undefined): string {
    if (valor === null || valor === undefined) return '';
    return valor.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
  }
}

const MESES = [
  'janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho',
  'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro',
];

/** "2026-11" → "novembro/2026". */
@Pipe({ name: 'mesBr' })
export class MesBrPipe implements PipeTransform {
  transform(valor: string | null | undefined): string {
    if (!valor) return '';
    const [ano, mes] = valor.split('-');
    return `${MESES[Number(mes) - 1] ?? mes}/${ano}`;
  }
}
