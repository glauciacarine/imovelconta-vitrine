"""Fecha janelas e avisos que os sites da RGE e da CORSAN colocam por cima da página.

Não depende do nome de cada aviso: procura qualquer janela aberta por cima (diálogo,
"modal", camada fixa que cobre a tela) e tenta fechar pelo botão de fechar, por um botão
de "não, obrigado" ou com Esc. Nunca clica em botões que fazem alguma coisa (pagar,
cadastrar, sair, aceitar termos...).

Também sabe dizer o que está na tela quando algo dá errado: o título do aviso e os nomes
dos botões, sem nenhum número (para não mostrar UC, CPF, valores ou endereço).
"""

import re

# Botões que só fecham ou recusam o aviso, na ordem em que vale a pena tentar
FECHAR = [
    r"rejeitar todos", r"rejeitar cookies", r"n[ãa]o desejo", r"agora n[ãa]o", r"n[ãa]o, obrigad[oa]",
    r"lembrar depois", r"mais tarde", r"depois", r"pular", r"fechar", r"entendi", r"ok", r"continuar",
    r"voltar", r"×", r"x", r"✕",
]
# O que o programa usa e nunca deve ser fechado (a lista de UCs, a escolha do titular, o login...)
NAO_FECHAR = re.compile(
    r"n[úu]mero da uc|selecione o cliente|minhas contas|faturas em aberto|hist[óo]rico|2[ªa] via|"
    r"\bcpf\b|senha|entrar|login|c[óo]digo",
    re.I,
)
# Botões que nunca clicamos dentro de um aviso
PERIGOSOS = re.compile(
    r"pagar|cadastr|sair|excluir|apagar|aceit|concord|confirm|assin|contrat|comprar|sim\b|enviar|salvar|baixar",
    re.I,
)

_JANELAS_JS = r"""
() => {
  const visivel = (e) => {
    const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
    return r.width > 40 && r.height > 30 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0.05;
  };
  const sel = '[role=dialog],[role=alertdialog],[aria-modal=true],.modal.show,.modal.in,.cdk-overlay-pane,' +
              'mat-dialog-container,.p-dialog,.swal2-popup,.ui-dialog,.mfp-content,[class*="popup"],[class*="Popup"],' +
              '[class*="modal-content"],[id*="popup"],[id*="modal"]';
  const achadas = new Set([...document.querySelectorAll(sel)].filter(visivel));
  // camadas fixas grandes por cima (avisos sem classe conhecida)
  const area = innerWidth * innerHeight;
  for (const e of document.querySelectorAll('body *')) {
    const s = getComputedStyle(e);
    if ((s.position === 'fixed' || s.position === 'sticky') && +(s.zIndex || 0) >= 100 && visivel(e)) {
      const r = e.getBoundingClientRect();
      if (r.width * r.height > area * 0.15 && e.querySelector('button,a,[role=button]')) achadas.add(e);
    }
  }
  // fica só com as de fora (não repete uma janela dentro da outra)
  const lista = [...achadas].filter((e) => ![...achadas].some((o) => o !== e && o.contains(e)));
  return lista.map((e, i) => {
    e.setAttribute('data-ic-janela', String(i));
    const titulo = (e.querySelector('h1,h2,h3,h4,.modal-title,[class*="title"],strong') || e).innerText || '';
    const aparece = (b) => { const r = b.getBoundingClientRect(); const s = getComputedStyle(b);
                             return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
    const botoes = [...e.querySelectorAll('button,a,[role=button],[aria-label]')].filter(aparece).map((b, j) => {
      b.setAttribute('data-ic-botao', i + '-' + j);
      return { id: i + '-' + j, texto: (b.innerText || '').trim(), rotulo: b.getAttribute('aria-label') || b.getAttribute('title') || '',
               classe: String(b.className || '') };
    });
    const temCampos = !!e.querySelector('input[type=radio],input[type=text],input[type=password],input[type=email],input[type=search],select,textarea,mat-select,p-dropdown');
    return { id: String(i), titulo: titulo.trim().split('\n')[0].slice(0, 80), botoes, temCampos,
             texto: (e.innerText || '').slice(0, 3000) };
  });
}
"""


def _sem_numeros(texto: str) -> str:
    """Troca qualquer número (UC, CPF, valor, data) por "…"."""
    texto = " ".join((texto or "").split())
    return re.sub(r"[\d][\d.,/:\-]*", "…", texto).strip()


def _escolher_botao(botoes: list[dict]) -> str | None:
    """O id do botão que fecha a janela, ou None."""
    # 1º: o "X" de fechar (pelo aria-label, title ou classe)
    for b in botoes:
        nome = f"{b['rotulo']} {b['classe']}".lower()
        if re.search(r"\b(close|fechar|dismiss|btn-close)\b", nome) and not PERIGOSOS.search(b["texto"]):
            return b["id"]
    # 2º: os botões de recusar/fechar, na ordem da lista FECHAR
    for padrao in FECHAR:
        for b in botoes:
            texto = " ".join(b["texto"].split()).lower()
            if texto and re.fullmatch(rf"{padrao}[.!]?", texto) and not PERIGOSOS.search(texto):
                return b["id"]
            if texto and len(texto) <= 40 and re.search(rf"\b{padrao}\b", texto) and not PERIGOSOS.search(texto) \
                    and padrao not in ("x", "ok", "voltar"):
                return b["id"]
    return None


def fechar_janelas(pagina, tentativas: int = 3) -> list[str]:
    """Fecha o que estiver aberto por cima da página. Devolve os títulos das janelas fechadas."""
    fechadas: list[str] = []
    for _ in range(tentativas):
        try:
            janelas = pagina.evaluate(_JANELAS_JS)
        except Exception:
            return fechadas
        if not janelas:
            break
        tentadas = []
        for janela in janelas:
            if janela.get("temCampos") or NAO_FECHAR.search(janela.get("texto") or ""):
                continue  # é parte da página que o programa usa (lista, login, formulário)
            alvo = _escolher_botao(janela["botoes"])
            try:
                if alvo:
                    pagina.locator(f'[data-ic-botao="{alvo}"]').first.click(timeout=2000)
                else:
                    pagina.keyboard.press("Escape")
                tentadas.append(janela)
            except Exception:
                continue
        if not tentadas:
            break
        pagina.wait_for_timeout(800)
        fechou_alguma = False
        for janela in tentadas:  # só conta a que sumiu de verdade
            try:
                ainda = pagina.locator(f'[data-ic-janela="{janela["id"]}"]').locator("visible=true").count()
            except Exception:
                ainda = 0
            if not ainda:
                fechou_alguma = True
                fechadas.append(_sem_numeros(janela["titulo"]) or "(aviso sem título)")
        if not fechou_alguma:
            break
    return fechadas


def o_que_tem_na_tela(pagina) -> str:
    """Uma linha com os avisos abertos e os botões da tela, sem números, para mostrar no terminal."""
    partes = []
    try:
        janelas = pagina.evaluate(_JANELAS_JS)
    except Exception:
        janelas = []
    for janela in janelas:
        titulo = _sem_numeros(janela["titulo"]) or "(sem título)"
        botoes = [t for t in dict.fromkeys(_sem_numeros(b["texto"] or b["rotulo"]) for b in janela["botoes"])
                  if t and len(t) <= 40]
        partes.append(f"aviso aberto: \"{titulo}\" com os botões {' | '.join(botoes) or '(nenhum)'}")
    try:
        textos = pagina.locator("button, a, [role=tab], [role=button], h1, h2").evaluate_all(
            "els => els.filter(e => e.offsetParent !== null).map(e => (e.innerText || '').trim())")
    except Exception:
        textos = []
    vistos = [t for t in dict.fromkeys(_sem_numeros(t) for t in textos) if t and t != "…" and len(t) <= 40]
    partes.append("na página: " + (" | ".join(vistos[:40]) or "(nada)"))
    return "; ".join(partes)
