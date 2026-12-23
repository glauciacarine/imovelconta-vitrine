"""API JSON do ImovelConta, usada pelo front-end em Angular (pasta frontend/).

Todas as rotas ficam em /api. O login usa o mesmo cookie de sessão das telas em Python.
"""
from fastapi import APIRouter

from app.api import (acessos, acerto, administradoras, apartamentos, auth, avisos, contas, historico_contas, moradores,
                     painel, pagamentos, pedidos, pix, predio, wifi)

router = APIRouter(prefix="/api")
router.include_router(auth.router)
router.include_router(painel.router)
router.include_router(apartamentos.router)
router.include_router(moradores.router)
router.include_router(acerto.router)
router.include_router(predio.router)
router.include_router(avisos.router)
router.include_router(pedidos.router)
router.include_router(contas.router)
router.include_router(historico_contas.router)
router.include_router(administradoras.router)
router.include_router(wifi.router)
router.include_router(contas.router_pdf)
router.include_router(pagamentos.router)
router.include_router(pagamentos.admin)
router.include_router(pix.router)
router.include_router(acessos.router)
