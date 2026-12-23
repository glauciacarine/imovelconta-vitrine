import { Relatorio } from './relatorio';

/**
 * Planilha de um mês com todos os apartamentos, no formato da planilha de controle:
 * Início | Fim | Nome | Apto | Pessoas | Data | Referência | Aluguel | Água | Cond | IPTU | Internet | Total
 * (Total = cobrança do mês + internet). Serve para o Excel (.xlsx) e para a impressão.
 */

export const CABECALHO_MES = [
  'Início', 'Fim', 'Nome', 'Apto', 'Pessoas', 'Data', 'Referência',
  'Aluguel', 'Água', 'Cond', 'IPTU', 'Internet', 'Total',
] as const;

const NOMES_MES = [
  'Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho',
  'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro',
];

export interface LinhaMes {
  nome: string;
  apto: string;
  pessoas: number | null;
  aluguel: number | null;
  agua: number | null;
  cond: number | null;
  iptu: number | null;
  internet: number | null;
  total: number | null; // vazio nas linhas fora da soma (apartamento vazio, 205, Cond)
}

export interface TabelaMes {
  inicio: string; // "AAAA-MM-01"
  fim: string; // último dia do mês
  inicioBr: string; // "1/11/2026", como na planilha
  fimBr: string; // "30/11/2026"
  data: string; // "01/MM/AAAA"
  referencia: string; // "Novembro"
  linhas: LinhaMes[];
}

function somar(a: number, b: number): number {
  return Math.round(a * 100 + b * 100) / 100;
}

/** Monta as linhas da planilha do mês a partir do relatório "Por mês". */
export function tabelaDoMes(relatorio: Relatorio, mes: string): TabelaMes {
  const [ano, numero] = mes.split('-').map(Number);
  const ultimo = new Date(ano, numero, 0).getDate();
  const mm = String(numero).padStart(2, '0');
  const linhas: LinhaMes[] = relatorio.linhas.map((l) => {
    const valor = (v: number | undefined | null) => (l.vazio ? (v ?? null) : (v ?? 0));
    const internet = l.vazio ? l.internet : (l.internet ?? 0);
    return {
      nome: l.morador ?? '',
      apto: l.rotulo,
      pessoas: l.pessoas,
      aluguel: valor(l.valores.aluguel),
      agua: valor(l.valores.agua),
      cond: valor(l.valores.condominio),
      iptu: valor(l.valores.iptu),
      internet,
      total: l.vazio ? null : somar(l.total, internet ?? 0),
    };
  });
  return {
    inicio: `${ano}-${mm}-01`,
    fim: `${ano}-${mm}-${String(ultimo).padStart(2, '0')}`,
    inicioBr: `1/${mm}/${ano}`,
    fimBr: `${ultimo}/${mm}/${ano}`,
    data: `01/${mm}/${ano}`,
    referencia: NOMES_MES[numero - 1],
    linhas,
  };
}

// ---------- Excel (.xlsx) feito à mão: um zip com alguns XML ----------

function xml(texto: string): string {
  return texto.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

/** "AAAA-MM-DD" → número de série de data do Excel. */
function serialExcel(iso: string): number {
  const [a, m, d] = iso.split('-').map(Number);
  return Math.round((Date.UTC(a, m - 1, d) - Date.UTC(1899, 11, 30)) / 86400000);
}

function coluna(indice: number): string {
  return String.fromCharCode(65 + indice); // A..M (13 colunas)
}

// Estilos (cellXfs): 0 padrão · 1 texto · 2 texto cinza · 3 número 0,00 · 4 data dd/mm/aaaa
// · 5 data d/mm/aaaa (Início e Fim) · 6 número geral (Pessoas) · 7 cabeçalho
const ESTILOS = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<numFmts count="2"><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/><numFmt numFmtId="165" formatCode="d/mm/yyyy"/></numFmts>
<fonts count="1"><font><sz val="11"/><name val="Calibri"/><family val="2"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFD9D9D9"/><bgColor indexed="64"/></patternFill></fill></fills>
<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border>
<border><left style="thin"><color auto="1"/></left><right style="thin"><color auto="1"/></right><top style="thin"><color auto="1"/></top><bottom style="thin"><color auto="1"/></bottom><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="8">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
<xf numFmtId="0" fontId="0" fillId="2" borderId="1" xfId="0" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
<xf numFmtId="2" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
<xf numFmtId="164" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
<xf numFmtId="165" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>`;

const LARGURAS = [11, 11, 26, 7, 9, 12, 12, 11, 10, 9, 9, 10, 11];

function planilhaXml(tabela: TabelaMes): string {
  const texto = (ref: string, valor: string, estilo: number) =>
    valor === '' ? `<c r="${ref}" s="${estilo}"/>` : `<c r="${ref}" s="${estilo}" t="inlineStr"><is><t>${xml(valor)}</t></is></c>`;
  const numero = (ref: string, valor: number | null, estilo: number) =>
    valor === null ? `<c r="${ref}" s="${estilo}"/>` : `<c r="${ref}" s="${estilo}"><v>${valor}</v></c>`;

  const linhas: string[] = [];
  linhas.push(`<row r="1">${CABECALHO_MES.map((t, i) => texto(`${coluna(i)}1`, t, 7)).join('')}</row>`);
  tabela.linhas.forEach((l, i) => {
    const r = i + 2;
    const cinza = i % 2 === 0 ? 2 : 1; // Nome e Apto: uma linha cinza, outra não
    linhas.push(
      `<row r="${r}">` +
        (i === 0 ? numero(`A${r}`, serialExcel(tabela.inicio), 5) + numero(`B${r}`, serialExcel(tabela.fim), 5)
          : `<c r="A${r}" s="5"/><c r="B${r}" s="5"/>`) +
        texto(`C${r}`, l.nome, cinza) +
        texto(`D${r}`, l.apto, cinza) +
        numero(`E${r}`, l.pessoas, 6) +
        texto(`F${r}`, tabela.data, 1) +
        texto(`G${r}`, tabela.referencia, 1) +
        numero(`H${r}`, l.aluguel, 3) +
        numero(`I${r}`, l.agua, 3) +
        numero(`J${r}`, l.cond, 3) +
        numero(`K${r}`, l.iptu, 3) +
        numero(`L${r}`, l.internet, 3) +
        numero(`M${r}`, l.total, 3) +
        `</row>`,
    );
  });
  const fim = tabela.linhas.length + 1;
  const mesclas = tabela.linhas.length > 1
    ? `<mergeCells count="2"><mergeCell ref="A2:A${fim}"/><mergeCell ref="B2:B${fim}"/></mergeCells>` : '';
  const cols = LARGURAS.map((w, i) => `<col min="${i + 1}" max="${i + 1}" width="${w}" customWidth="1"/>`).join('');
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>
<cols>${cols}</cols><sheetData>${linhas.join('')}</sheetData>${mesclas}
<pageMargins left="0.4" right="0.4" top="0.6" bottom="0.6" header="0.3" footer="0.3"/>
<pageSetup paperSize="9" orientation="landscape" fitToWidth="1" fitToHeight="0"/>
</worksheet>`;
}

function arquivosXlsx(tabela: TabelaMes, nomeAba: string): [string, string][] {
  return [
    ['[Content_Types].xml', `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
</Types>`],
    ['_rels/.rels', `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>`],
    ['xl/workbook.xml', `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
<sheets><sheet name="${xml(nomeAba)}" sheetId="1" r:id="rId1"/></sheets>
</workbook>`],
    ['xl/_rels/workbook.xml.rels', `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>`],
    ['xl/styles.xml', ESTILOS],
    ['xl/worksheets/sheet1.xml', planilhaXml(tabela)],
  ];
}

// ---------- Zip sem compressão (o Excel aceita) ----------

const TABELA_CRC = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

function crc32(dados: Uint8Array): number {
  let c = 0xffffffff;
  for (const b of dados) c = TABELA_CRC[(c ^ b) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function zipar(arquivos: [string, string][]): Uint8Array {
  const codificar = new TextEncoder();
  const partes: Uint8Array[] = [];
  const central: Uint8Array[] = [];
  let posicao = 0;
  for (const [nome, conteudo] of arquivos) {
    const nomeB = codificar.encode(nome);
    const dados = codificar.encode(conteudo);
    const crc = crc32(dados);
    const local = new DataView(new ArrayBuffer(30));
    local.setUint32(0, 0x04034b50, true);
    local.setUint16(4, 20, true);
    local.setUint16(6, 0x0800, true); // nomes em UTF-8
    local.setUint16(8, 0, true); // sem compressão
    local.setUint16(12, 0x21, true); // data 1980-01-01
    local.setUint32(14, crc, true);
    local.setUint32(18, dados.length, true);
    local.setUint32(22, dados.length, true);
    local.setUint16(26, nomeB.length, true);
    partes.push(new Uint8Array(local.buffer), nomeB, dados);

    const c = new DataView(new ArrayBuffer(46));
    c.setUint32(0, 0x02014b50, true);
    c.setUint16(4, 20, true);
    c.setUint16(6, 20, true);
    c.setUint16(8, 0x0800, true);
    c.setUint16(14, 0x21, true);
    c.setUint32(16, crc, true);
    c.setUint32(20, dados.length, true);
    c.setUint32(24, dados.length, true);
    c.setUint16(28, nomeB.length, true);
    c.setUint32(42, posicao, true);
    central.push(new Uint8Array(c.buffer), nomeB);
    posicao += 30 + nomeB.length + dados.length;
  }
  const tamanhoCentral = central.reduce((s, p) => s + p.length, 0);
  const fim = new DataView(new ArrayBuffer(22));
  fim.setUint32(0, 0x06054b50, true);
  fim.setUint16(8, arquivos.length, true);
  fim.setUint16(10, arquivos.length, true);
  fim.setUint32(12, tamanhoCentral, true);
  fim.setUint32(16, posicao, true);
  const tudo = [...partes, ...central, new Uint8Array(fim.buffer)];
  const saida = new Uint8Array(tudo.reduce((s, p) => s + p.length, 0));
  let i = 0;
  for (const p of tudo) {
    saida.set(p, i);
    i += p.length;
  }
  return saida;
}

/** O arquivo .xlsx do mês, pronto para baixar. */
export function gerarXlsxDoMes(tabela: TabelaMes, nomeAba: string): Uint8Array {
  return zipar(arquivosXlsx(tabela, nomeAba.slice(0, 31)));
}
