"""Entradas no sistema (logins), para a página Acessos e visitas do usuário master.

Ficam num banco próprio (ESTATISTICAS_URL). No site real, por padrão, é o mesmo arquivo do
sistema. Na vitrine, aponta para outro arquivo, que a limpeza diária da demonstração não apaga.
Registrar uma entrada nunca impede o login: se der erro, a entrada só não é contada.
"""
import os
from collections import Counter
from datetime import date, datetime, timedelta

from sqlalchemy import Boolean, DateTime, Integer, String, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from app.config import DATABASE_URL
from app.registro import anotar_erro


class BaseEstatisticas(DeclarativeBase):
    pass


class Entrada(BaseEstatisticas):
    """Um login com sucesso. Guarda o nome e o apartamento daquele dia (não muda depois)."""
    __tablename__ = "entradas"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    momento: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now, index=True)
    usuario_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    nome: Mapped[str] = mapped_column(String(200), nullable=False)
    login: Mapped[str | None] = mapped_column(String(100), nullable=True)
    apartamento: Mapped[str | None] = mapped_column(String(20), nullable=True)
    administrador: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


_motor = None
_Sessao = None


def usar_banco(url: str | None = None) -> None:
    """Liga (ou troca, nos testes) o banco das estatísticas e cria a tabela se faltar."""
    global _motor, _Sessao
    url = url or os.getenv("ESTATISTICAS_URL") or DATABASE_URL
    argumentos = {"check_same_thread": False} if url.startswith("sqlite") else {}
    if url == "sqlite://":
        from sqlalchemy.pool import StaticPool
        _motor = create_engine(url, connect_args=argumentos, poolclass=StaticPool)
    else:
        _motor = create_engine(url, connect_args=argumentos)
    BaseEstatisticas.metadata.create_all(_motor)
    _Sessao = sessionmaker(bind=_motor)


def _sessao():
    if _Sessao is None:
        usar_banco()
    return _Sessao()


def registrar_entrada(usuario, apartamento: str | None) -> None:
    if getattr(usuario, "master", False):
        return  # as entradas do próprio master não contam
    try:
        with _sessao() as s:
            s.add(Entrada(usuario_id=usuario.id, nome=(usuario.nome or "")[:200], login=usuario.login,
                          apartamento=apartamento, administrador=bool(usuario.administrador)))
            s.commit()
    except Exception as falha:  # noqa: BLE001 - contar entradas nunca pode impedir o login
        anotar_erro("contar a entrada", falha)


def resumo_entradas(hoje: date | None = None) -> dict:
    hoje = hoje or date.today()
    inicio_30 = hoje - timedelta(days=29)
    with _sessao() as s:
        entradas = s.query(Entrada).order_by(Entrada.momento).all()
    dias = [e.momento.date() for e in entradas]
    por_dia = Counter(d for d in dias if d >= inicio_30)
    por_mes = Counter(d.strftime("%Y-%m") for d in dias)
    pessoas: dict = {}
    for e in entradas:
        chave = e.usuario_id or e.nome
        p = pessoas.setdefault(chave, {"nome": e.nome, "login": e.login, "apartamento": e.apartamento,
                                       "administrador": e.administrador, "entradas": 0, "ultima": None})
        p.update(nome=e.nome, apartamento=e.apartamento or p["apartamento"])
        p["entradas"] += 1
        p["ultima"] = e.momento
    meses = []
    ano, mes = hoje.year, hoje.month
    for _ in range(12):
        ref = f"{ano:04d}-{mes:02d}"
        meses.append({"mes": ref, "entradas": por_mes.get(ref, 0)})
        ano, mes = (ano - 1, 12) if mes == 1 else (ano, mes - 1)
    return {
        "hoje": sum(1 for d in dias if d == hoje),
        "ultimos_7": sum(1 for d in dias if d >= hoje - timedelta(days=6)),
        "ultimos_30": sum(1 for d in dias if d >= inicio_30),
        "total": len(dias),
        "desde": dias[0] if dias else None,
        "por_dia": [{"data": inicio_30 + timedelta(days=i), "entradas": por_dia.get(inicio_30 + timedelta(days=i), 0)}
                    for i in range(30)],
        "por_mes": list(reversed(meses)),
        "por_pessoa": sorted(pessoas.values(), key=lambda p: p["ultima"], reverse=True),
    }
