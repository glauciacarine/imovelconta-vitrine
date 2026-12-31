"""Visitas aos sites, pelo Cloudflare Web Analytics (API GraphQL), para o usuário master.

Precisa, no .env do servidor:
    CLOUDFLARE_API_TOKEN   token SÓ DE LEITURA (permissão "Account Analytics: Read")
    CLOUDFLARE_ACCOUNT_ID  o ID da conta no Cloudflare
    CLOUDFLARE_SITE_TAG    o identificador do site no Web Analytics
    CLOUDFLARE_HOSTS       opcional: só estes endereços, separados por vírgula
O resultado fica guardado 10 minutos, para não chamar o Cloudflare a cada clique.
"""
import json
import os
import time
import urllib.error
import urllib.request
from datetime import date, timedelta

from app.registro import anotar_erro

ENDERECO = "https://api.cloudflare.com/client/v4/graphql"
CONSULTA = """
query Visitas($conta: string, $site: string, $inicio: Date, $fim: Date) {
  viewer {
    accounts(filter: { accountTag: $conta }) {
      rumPageloadEventsAdaptiveGroups(
        limit: 5000
        filter: { siteTag: $site, date_geq: $inicio, date_leq: $fim }
      ) {
        count
        sum { visits }
        dimensions { date requestHost }
      }
    }
  }
}
"""
_cache: dict = {"quando": 0.0, "dados": None}
MINUTOS_CACHE = 10


def configurado() -> bool:
    return all(os.getenv(n) for n in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_SITE_TAG"))


def _pedir(variaveis: dict) -> dict:
    corpo = json.dumps({"query": CONSULTA, "variables": variaveis}).encode()
    pedido = urllib.request.Request(ENDERECO, data=corpo, method="POST", headers={
        "Authorization": f"Bearer {os.getenv('CLOUDFLARE_API_TOKEN')}", "Content-Type": "application/json"})
    with urllib.request.urlopen(pedido, timeout=15) as resposta:
        return json.loads(resposta.read())


def montar(grupos: list[dict], hoje: date, hosts: list[str]) -> list[dict]:
    """Junta os grupos do Cloudflare por endereço (www, demo...) e por dia."""
    inicio = hoje - timedelta(days=29)
    por_host: dict[str, dict[str, list[int]]] = {}
    for g in grupos:
        host = (g.get("dimensions") or {}).get("requestHost") or "?"
        dia = (g.get("dimensions") or {}).get("date")
        if hosts and host not in hosts:
            continue
        valores = por_host.setdefault(host, {}).setdefault(dia, [0, 0])
        valores[0] += int(((g.get("sum") or {}).get("visits")) or 0)
        valores[1] += int(g.get("count") or 0)
    resultado = []
    for host, dias in sorted(por_host.items()):
        linhas = []
        for i in range(30):
            d = (inicio + timedelta(days=i)).isoformat()
            visitas, paginas = dias.get(d, [0, 0])
            linhas.append({"data": d, "visitas": visitas, "paginas": paginas})
        ultimos7 = (hoje - timedelta(days=6)).isoformat()
        resultado.append({
            "host": host,
            "visitas_hoje": dias.get(hoje.isoformat(), [0, 0])[0],
            "visitas_7": sum(l["visitas"] for l in linhas if l["data"] >= ultimos7),
            "visitas_30": sum(l["visitas"] for l in linhas),
            "paginas_30": sum(l["paginas"] for l in linhas),
            "por_dia": linhas,
        })
    return resultado


def buscar_visitas(hoje: date | None = None, pedir=None) -> dict:
    """{"configurado", "erro", "hosts": [...]}. Nunca levanta erro: devolve a mensagem."""
    if not configurado():
        return {"configurado": False, "erro": None, "hosts": []}
    agora = time.time()
    if pedir is None and _cache["dados"] is not None and agora - _cache["quando"] < MINUTOS_CACHE * 60:
        return _cache["dados"]
    hoje = hoje or date.today()
    hosts = [h.strip() for h in os.getenv("CLOUDFLARE_HOSTS", "").split(",") if h.strip()]
    try:
        resposta = (pedir or _pedir)({
            "conta": os.getenv("CLOUDFLARE_ACCOUNT_ID"), "site": os.getenv("CLOUDFLARE_SITE_TAG"),
            "inicio": (hoje - timedelta(days=29)).isoformat(), "fim": hoje.isoformat()})
        if resposta.get("errors"):
            mensagem = "; ".join(e.get("message", "") for e in resposta["errors"])[:300]
            dados = {"configurado": True, "erro": f"O Cloudflare recusou a consulta: {mensagem}", "hosts": []}
        else:
            contas = ((resposta.get("data") or {}).get("viewer") or {}).get("accounts") or []
            grupos = contas[0].get("rumPageloadEventsAdaptiveGroups", []) if contas else []
            dados = {"configurado": True, "erro": None, "hosts": montar(grupos, hoje, hosts)}
    except urllib.error.HTTPError as falha:
        anotar_erro("visitas do Cloudflare", falha)
        dados = {"configurado": True, "hosts": [], "erro": (
            "O Cloudflare não aceitou o token (confira a permissão Account Analytics: Read)."
            if falha.code in (401, 403) else f"O Cloudflare respondeu com erro {falha.code}.")}
    except Exception as falha:  # noqa: BLE001
        anotar_erro("visitas do Cloudflare", falha)
        dados = {"configurado": True, "erro": "Não consegui falar com o Cloudflare agora. Tente de novo mais tarde.",
                 "hosts": []}
    if pedir is None and not dados["erro"]:
        _cache.update(quando=agora, dados=dados)
    return dados
