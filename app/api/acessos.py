"""Acessos e visitas: só o usuário master vê (nem os outros Administradores)."""
from fastapi import APIRouter, Depends

from app.api.dependencias import master_da_api
from app.estatisticas import resumo_entradas
from app.visitas_cloudflare import buscar_visitas

router = APIRouter(prefix="/admin/acessos", tags=["Acessos e visitas"], dependencies=[Depends(master_da_api)])


@router.get("")
def acessos_e_visitas():
    return {"entradas": resumo_entradas(), "visitas": buscar_visitas()}
