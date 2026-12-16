from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from starlette.middleware.sessions import SessionMiddleware

from app import models  # noqa: F401 (precisa ser importado para criar as tabelas)
from app.api import router as api_router
from app.config import BASE_DIR, NOME_SISTEMA, PRODUCAO, SECRET_KEY
from app.database import Base, atualizar_banco, engine

app = FastAPI(title=NOME_SISTEMA, version="0.2.0")

Base.metadata.create_all(bind=engine)
atualizar_banco()

app.add_middleware(
    SessionMiddleware,
    secret_key=SECRET_KEY,
    https_only=PRODUCAO,
)

# API JSON usada pelo front-end em Angular (todas as rotas começam com /api)
app.include_router(api_router)


# ---------- Front-end em Angular ----------
# Em desenvolvimento, o Angular roda com "npm start" (http://localhost:4200)
# e só a API é usada daqui.
# Para publicar, rode "npm run build" na pasta frontend: o FastAPI passa a
# entregar o Angular compilado aqui mesmo, em http://127.0.0.1:8000
PASTA_ANGULAR = BASE_DIR / "frontend" / "dist" / "frontend" / "browser"

AVISO_SEM_BUILD = """
<!doctype html><meta charset="utf-8"><title>ImovelConta</title>
<body style="font-family: sans-serif; max-width: 640px; margin: 60px auto; line-height: 1.6">
<h1>ImovelConta – API no ar</h1>
<p>O front-end em Angular ainda não foi compilado.</p>
<ul>
  <li>Para desenvolver: na pasta <code>frontend</code>, rode <code>npm start</code>
      e abra <a href="http://localhost:4200">http://localhost:4200</a>.</li>
  <li>Para publicar: na pasta <code>frontend</code>, rode <code>npm run build</code>
      e recarregue esta página.</li>
</ul>
<p>Documentação da API: <a href="/docs">/docs</a></p>
</body>
"""


@app.get("/{caminho:path}", include_in_schema=False)
def angular(caminho: str = ""):
    # Endereço da API que não existe: responde 404 em JSON, e não a página do Angular
    if caminho == "api" or caminho.startswith("api/"):
        raise HTTPException(status_code=404, detail="Endereço da API não encontrado.")

    indice = PASTA_ANGULAR / "index.html"
    if not indice.exists():
        return HTMLResponse(AVISO_SEM_BUILD)

    # Arquivos do build (js, css, ícones); qualquer outro endereço é uma rota do Angular
    arquivo = (PASTA_ANGULAR / caminho).resolve()
    if caminho and arquivo.is_file() and PASTA_ANGULAR.resolve() in arquivo.parents:
        return FileResponse(arquivo)
    return FileResponse(indice)
