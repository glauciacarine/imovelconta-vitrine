import re
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api import esquemas
from app.api.dependencias import administradora_da_api, erro
from app.database import get_db
from app.historico_moradias import sugestoes_por_pessoa
from app.models import (AcertoSaida, Apartamento, MoradiaAnterior, PagamentoInformado, PedidoSenha,
                        SugestaoIgnorada, Usuario, UsuarioApartamento)
from app.regras import (
    apartamento_da_pessoa,
    chave_texto,
    conferir_dados_pessoa,
    gravar_apartamento_da_pessoa,
    ler_leitura_luz,
    ler_qtd_moradores,
    ler_vencimento,
)
from app.security import gerar_hash_senha, gerar_senha_provisoria

router = APIRouter(prefix="/admin/moradores", tags=["Moradores(as)"])


def _em_resposta(db: Session, usuario: Usuario, detalhe: bool = False, sugestoes: dict | None = None) -> dict:
    """Junta os dados da pessoa com o apartamento dela."""
    apartamento_id = apartamento_da_pessoa(db, usuario.id)
    apartamento = db.get(Apartamento, apartamento_id) if apartamento_id else None
    dados = esquemas.Morador.model_validate(usuario).model_dump()
    dados["apartamento_id"] = apartamento_id
    dados["apartamento_numero"] = apartamento.numero if apartamento else None
    dados["anteriores"] = [
        {"apartamento_numero": m.apartamento.numero, "data_saida": m.data_saida}
        for m in db.query(MoradiaAnterior).filter(MoradiaAnterior.usuario_id == usuario.id)
        .order_by(MoradiaAnterior.data_saida.desc())
    ]
    if sugestoes is not None:
        dados["tem_sugestao"] = bool(sugestoes.get(usuario.id))
    if detalhe:
        # O número guardado na pessoa; para quem mora hoje e ainda não tem, o do apartamento
        proprio = usuario.pessoas_no_apartamento
        dados["qtd_moradores"] = proprio if proprio is not None or _ja_saiu(usuario) else (
            apartamento.qtd_moradores if apartamento else None)
        for campo in ("leitura_luz_chegada", "leitura_luz_saida"):
            dados[campo] = getattr(usuario, campo)
        anteriores = (
            db.query(MoradiaAnterior)
            .filter(MoradiaAnterior.usuario_id == usuario.id)
            .order_by(MoradiaAnterior.data_saida.desc())
            .all()
        )
        dados["moradias_anteriores"] = [
            {campo: getattr(m, campo) for campo in (
                "id", "apartamento_id", "principal", "data_chegada", "data_saida", "leitura_luz_chegada",
                "leitura_luz_saida", "pessoas_no_apartamento", "moradores_junto")}
            | {"apartamento_numero": m.apartamento.numero}
            for m in anteriores
        ]
        dados["sugestoes_moradias"] = sugestoes_por_pessoa(db, [usuario]).get(usuario.id, [])
    return dados


def _ja_saiu(usuario: Usuario) -> bool:
    return usuario.data_saida is not None and usuario.data_saida <= date.today()


def nomes_da_lista(texto: str | None) -> list[str]:
    """"Bia Lima\nCarlos Lima" (ou separados por vírgula, como era antes) → ["Bia Lima", "Carlos Lima"]."""
    return [nome.strip() for nome in re.split(r"[\n,;]", texto or "") if nome.strip()]


def _gravar_moradia(usuario: Usuario, quantidade: float | None, dados: esquemas.MoradorEntrada) -> float | None:
    """Quem mora no apartamento: só no cadastro do(a) responsável (nº de pessoas e os nomes,
    um por linha). Devolve o número que vai para o apartamento: só o de quem mora lá hoje
    (quem já saiu fica só com o histórico)."""
    if not dados.principal:
        return None  # só o(a) responsável guarda e atualiza o número do apartamento
    if quantidade is not None:
        usuario.pessoas_no_apartamento = quantidade
    if dados.moradores_junto is not None:
        usuario.moradores_junto = "\n".join(nomes_da_lista(dados.moradores_junto))[:500] or None
    return None if _ja_saiu(usuario) else quantidade


def _gravar_mudanca(usuario: Usuario, dados: esquemas.MoradorEntrada) -> None:
    """Datas e leituras do relógio de luz da mudança. Só grava o que veio."""
    for campo, nome in (("data_chegada", "chegada"), ("data_saida", "saída")):
        texto = getattr(dados, campo)
        if texto is None:
            continue
        if not texto.strip():
            setattr(usuario, campo, None)
            continue
        data, mensagem = ler_vencimento(texto)  # mesma leitura de data
        if mensagem:
            erro(f"Data de {nome} inválida.")
        setattr(usuario, campo, data)
    for campo, nome in (("leitura_luz_chegada", "chegada"), ("leitura_luz_saida", "saída")):
        texto = getattr(dados, campo)
        if texto is None:
            continue
        leitura, mensagem = ler_leitura_luz(texto)
        if mensagem:
            erro(f"Relógio de luz na {nome}: {mensagem}")
        setattr(usuario, campo, leitura)
    if usuario.data_chegada and usuario.data_saida and usuario.data_saida < usuario.data_chegada:
        erro("A data de saída não pode ser antes da data de chegada.")


def _buscar(db: Session, usuario_id: int, admin: Usuario | None = None) -> Usuario:
    """A pessoa pelo id. O master só aparece para ele mesmo (os outros Administradores não mexem nele)."""
    usuario = db.get(Usuario, usuario_id)
    if usuario is None or (usuario.master and not (admin is not None and admin.master)):
        erro("Morador(a) não encontrado(a).", 404)
    return usuario


def _limpar(dados: esquemas.MoradorEntrada):
    nome = dados.nome.strip()
    email = (dados.email or "").strip().lower() or None
    login = (dados.login or "").strip().lower() or None
    return nome, email, login


@router.get("", response_model=list[esquemas.Morador])
def listar(
    admin: Usuario = Depends(administradora_da_api),
    db: Session = Depends(get_db),
):
    usuarios = sorted(db.query(Usuario).all(), key=lambda u: chave_texto(u.nome))
    usuarios = [u for u in usuarios if not u.master or admin.master]  # o master não aparece para os outros
    sugestoes = sugestoes_por_pessoa(db, usuarios)
    return [_em_resposta(db, u, sugestoes=sugestoes) for u in usuarios]


@router.post("", response_model=esquemas.Morador, status_code=201)
def criar(
    dados: esquemas.MoradorEntrada,
    admin: Usuario = Depends(administradora_da_api),
    db: Session = Depends(get_db),
):
    nome, email, login = _limpar(dados)

    mensagem = conferir_dados_pessoa(db, nome, email, login)
    if mensagem:
        erro(mensagem)

    if not dados.senha or len(dados.senha) < 8:
        erro("A senha precisa ter pelo menos 8 caracteres.")

    if dados.apartamento_id is None or db.get(Apartamento, dados.apartamento_id) is None:
        erro("Apartamento inválido.")

    quantidade, mensagem = ler_qtd_moradores(dados.qtd_moradores)
    if mensagem:
        erro(mensagem)

    usuario = Usuario(
        nome=nome,
        email=email,
        login=login,
        senha_hash=gerar_hash_senha(dados.senha),
        ativo=True,
        administrador=False,
        principal=False,
        trocar_senha=True,  # a senha inicial foi a administração que criou
    )
    db.add(usuario)
    db.flush()  # gera o id antes de criar o vínculo com o apartamento

    para_o_apartamento = _gravar_moradia(usuario, quantidade, dados)
    gravar_apartamento_da_pessoa(db, usuario, dados.apartamento_id, dados.principal, para_o_apartamento)
    db.commit()
    return _em_resposta(db, usuario)


@router.get("/{usuario_id}", response_model=esquemas.MoradorDetalhe)
def detalhar(
    usuario_id: int,
    admin: Usuario = Depends(administradora_da_api),
    db: Session = Depends(get_db),
):
    return _em_resposta(db, _buscar(db, usuario_id, admin), detalhe=True)


@router.put("/{usuario_id}", response_model=esquemas.Morador)
def atualizar(
    usuario_id: int,
    dados: esquemas.MoradorEntrada,
    admin: Usuario = Depends(administradora_da_api),
    db: Session = Depends(get_db),
):
    usuario = _buscar(db, usuario_id, admin)
    nome, email, login = _limpar(dados)

    # ---- Conferências (nada é alterado antes de passar por todas) ----
    # Quem já saiu (com a saída que está sendo salva agora) não precisa de e-mail nem usuário
    saida = usuario.data_saida
    if dados.data_saida is not None:
        try:
            saida = date.fromisoformat(dados.data_saida) if dados.data_saida.strip() else None
        except ValueError:
            saida = usuario.data_saida  # data inválida: o _gravar_mudanca avisa
    ja_saiu = saida is not None and saida <= date.today()
    mensagem = conferir_dados_pessoa(db, nome, email, login, ignorar_id=usuario.id, precisa_entrar=not ja_saiu)
    if mensagem:
        erro(mensagem)

    if dados.senha and len(dados.senha) < 8:
        erro("A nova senha precisa ter pelo menos 8 caracteres.")

    if dados.apartamento_id is not None and db.get(Apartamento, dados.apartamento_id) is None:
        erro("Apartamento inválido.")

    quantidade, mensagem = ler_qtd_moradores(dados.qtd_moradores)
    if mensagem:
        erro(mensagem)

    # ---- Tudo certo: grava ----
    usuario.nome = nome
    usuario.email = email
    usuario.login = login
    _gravar_mudanca(usuario, dados)
    if dados.senha:
        usuario.senha_hash = gerar_hash_senha(dados.senha)
        # Senha definida pela administração para outra pessoa: ela troca no próximo login
        if usuario.id != admin.id:
            usuario.trocar_senha = True

    # A administradora não pode desativar a si mesma
    if usuario.id != admin.id:
        usuario.ativo = dados.ativo

    para_o_apartamento = _gravar_moradia(usuario, quantidade, dados)
    gravar_apartamento_da_pessoa(db, usuario, dados.apartamento_id, dados.principal, para_o_apartamento)
    db.commit()
    return _em_resposta(db, usuario)


@router.post("/{usuario_id}/alternar", response_model=esquemas.Morador)
def ativar_ou_desativar(
    usuario_id: int,
    admin: Usuario = Depends(administradora_da_api),
    db: Session = Depends(get_db),
):
    usuario = _buscar(db, usuario_id, admin)
    if usuario.id == admin.id:
        erro("Você não pode desativar a sua própria conta.")

    usuario.ativo = not usuario.ativo
    db.commit()
    return _em_resposta(db, usuario)


@router.post("/{usuario_id}/senha-provisoria", response_model=esquemas.SenhaProvisoria)
def gerar_senha_provisoria_para(
    usuario_id: int,
    admin: Usuario = Depends(administradora_da_api),
    db: Session = Depends(get_db),
):
    """Cria uma senha aleatória. A pessoa entra com ela e é obrigada a criar a própria."""
    usuario = _buscar(db, usuario_id, admin)
    if usuario.id == admin.id:
        erro("Para a sua própria conta, use Trocar senha no menu.")

    senha = gerar_senha_provisoria()
    usuario.senha_hash = gerar_hash_senha(senha)
    usuario.trocar_senha = True

    # Os pedidos de nova senha dessa pessoa ficam atendidos
    db.query(PedidoSenha).filter(
        PedidoSenha.usuario_id == usuario.id, PedidoSenha.atendido == False  # noqa: E712
    ).update({PedidoSenha.atendido: True}, synchronize_session=False)

    db.commit()
    # A senha só aparece nesta resposta: no banco fica guardado apenas o hash
    return {"senha": senha}


@router.delete("/{usuario_id}", response_model=esquemas.Ok)
def excluir(
    usuario_id: int,
    admin: Usuario = Depends(administradora_da_api),
    db: Session = Depends(get_db),
):
    usuario = _buscar(db, usuario_id, admin)

    # Administradoras não podem ser excluídas por aqui (evita apagar o próprio acesso)
    if usuario.administrador or usuario.id == admin.id:
        erro("Não é possível excluir um administrador.", 409)

    db.query(UsuarioApartamento).filter(UsuarioApartamento.usuario_id == usuario.id).delete()
    db.query(PedidoSenha).filter(PedidoSenha.usuario_id == usuario.id).delete()
    db.query(MoradiaAnterior).filter(MoradiaAnterior.usuario_id == usuario.id).delete()
    db.query(SugestaoIgnorada).filter(SugestaoIgnorada.usuario_id == usuario.id).delete()
    db.query(PagamentoInformado).filter(PagamentoInformado.usuario_id == usuario.id).delete()
    for acerto in db.query(AcertoSaida).filter(AcertoSaida.usuario_id == usuario.id).all():
        db.delete(acerto)  # apaga junto os itens do acerto
    db.delete(usuario)
    db.commit()
    return esquemas.Ok()


@router.post("/{usuario_id}/trocar-apartamento", response_model=esquemas.MoradorDetalhe)
def trocar_de_apartamento(
    usuario_id: int,
    dados: esquemas.TrocaDeApartamento,
    admin: Usuario = Depends(administradora_da_api),
    db: Session = Depends(get_db),
):
    """A pessoa muda de apartamento e continua no prédio.

    O período no apartamento antigo vira histórico (MoradiaAnterior). No novo, a chegada é a data
    da troca. Ela deixa de contar no antigo (as cobranças novas de lá não levam mais o nome dela);
    se ninguém mais mora lá, o nº de moradores do antigo vai a 0.
    """
    usuario = _buscar(db, usuario_id, admin)
    if usuario.administrador:
        erro("Administrador não mora em apartamento.")
    antigo_id = apartamento_da_pessoa(db, usuario.id)
    if antigo_id is None:
        erro("Esta pessoa ainda não tem apartamento. Escolha o apartamento no cadastro.")
    if usuario.data_saida is not None:
        erro("Esta pessoa tem data de saída. Para trocar de apartamento, apague a data de saída antes.")
    novo = db.get(Apartamento, dados.apartamento_id)
    if novo is None:
        erro("Apartamento inválido.")
    if novo.id == antigo_id:
        erro("Escolha um apartamento diferente do atual.")
    try:
        data_troca = date.fromisoformat(dados.data_troca)
    except (TypeError, ValueError):
        erro("Informe a data da troca.")
    if usuario.data_chegada and data_troca <= usuario.data_chegada:
        erro("A data da troca precisa ser depois da chegada no apartamento atual.")
    leitura_saida, mensagem = ler_leitura_luz(dados.leitura_luz_saida)
    if mensagem:
        erro(mensagem)
    leitura_chegada, mensagem = ler_leitura_luz(dados.leitura_luz_chegada)
    if mensagem:
        erro(mensagem)
    quantidade, mensagem = ler_qtd_moradores(dados.qtd_moradores)
    if mensagem:
        erro(mensagem)

    # O apartamento antigo vira histórico
    db.add(MoradiaAnterior(
        usuario_id=usuario.id, apartamento_id=antigo_id, principal=usuario.principal,
        data_chegada=usuario.data_chegada, data_saida=data_troca - timedelta(days=1),
        leitura_luz_chegada=usuario.leitura_luz_chegada, leitura_luz_saida=leitura_saida,
        pessoas_no_apartamento=usuario.pessoas_no_apartamento if usuario.principal else None,
        moradores_junto=usuario.moradores_junto if usuario.principal else None,
    ))

    # O apartamento novo: chegada na data da troca
    usuario.data_chegada = data_troca
    usuario.leitura_luz_chegada = leitura_chegada
    usuario.leitura_luz_saida = None
    usuario.pessoas_no_apartamento = quantidade if dados.principal else None
    usuario.moradores_junto = ("\n".join(nomes_da_lista(dados.moradores_junto))[:500] or None) if dados.principal else None
    gravar_apartamento_da_pessoa(db, usuario, novo.id, dados.principal, quantidade if dados.principal else None)
    db.flush()

    # Ninguém mais mora no antigo: o nº de moradores dele vai a 0 (a água não conta mais ninguém lá)
    hoje = date.today()
    ainda_la = [
        u for u in db.query(Usuario).join(UsuarioApartamento, UsuarioApartamento.usuario_id == Usuario.id)
        .filter(UsuarioApartamento.apartamento_id == antigo_id, Usuario.administrador.is_(False)).all()
        if u.data_saida is None or u.data_saida > hoje
    ]
    if not ainda_la:
        db.get(Apartamento, antigo_id).qtd_moradores = 0
    db.commit()
    return _em_resposta(db, usuario, detalhe=True)


@router.post("/{usuario_id}/moradias-anteriores", response_model=esquemas.MoradorDetalhe)
def registrar_moradia_anterior(
    usuario_id: int,
    dados: esquemas.MoradiaAnteriorEntrada,
    admin: Usuario = Depends(administradora_da_api),
    db: Session = Depends(get_db),
):
    """Guarda no histórico um apartamento onde a pessoa já morou. Não muda o apartamento atual,
    as cobranças nem o nº de moradores de nenhum apartamento: é só histórico."""
    usuario = _buscar(db, usuario_id, admin)
    if usuario.administrador:
        erro("Administrador não mora em apartamento.")
    if db.get(Apartamento, dados.apartamento_id) is None:
        erro("Apartamento inválido.")
    try:
        saida = date.fromisoformat(dados.data_saida)
        chegada = date.fromisoformat(dados.data_chegada) if dados.data_chegada else None
    except (TypeError, ValueError):
        erro("Confira as datas.")
    if chegada and saida < chegada:
        erro("A data de saída precisa ser depois da chegada.")
    if saida > date.today():
        erro("A data de saída de um apartamento anterior não pode ser no futuro.")
    quantidade, mensagem = ler_qtd_moradores(dados.qtd_moradores)
    if mensagem:
        erro(mensagem)
    leituras = []
    for texto in (dados.leitura_luz_chegada, dados.leitura_luz_saida):
        leitura, mensagem = ler_leitura_luz(texto)
        if mensagem:
            erro(mensagem)
        leituras.append(leitura)
    db.add(MoradiaAnterior(
        usuario_id=usuario.id, apartamento_id=dados.apartamento_id, principal=dados.principal,
        data_chegada=chegada, data_saida=saida, leitura_luz_chegada=leituras[0], leitura_luz_saida=leituras[1],
        pessoas_no_apartamento=quantidade,
        moradores_junto="\n".join(nomes_da_lista(dados.moradores_junto))[:500] or None,
    ))
    db.commit()
    return _em_resposta(db, usuario, detalhe=True)


@router.delete("/{usuario_id}/moradias-anteriores/{moradia_id}", response_model=esquemas.MoradorDetalhe)
def excluir_moradia_anterior(
    usuario_id: int,
    moradia_id: int,
    admin: Usuario = Depends(administradora_da_api),
    db: Session = Depends(get_db),
):
    """Tira um apartamento do histórico (registrado errado). Não muda o apartamento atual."""
    usuario = _buscar(db, usuario_id, admin)
    moradia = db.get(MoradiaAnterior, moradia_id)
    if moradia is None or moradia.usuario_id != usuario.id:
        erro("Apartamento do histórico não encontrado.", 404)
    db.delete(moradia)
    db.commit()
    return _em_resposta(db, usuario, detalhe=True)


@router.post("/{usuario_id}/sugestoes-moradias/ignorar", response_model=esquemas.MoradorDetalhe)
def ignorar_sugestao(
    usuario_id: int,
    dados: esquemas.IgnorarSugestao,
    admin: Usuario = Depends(administradora_da_api),
    db: Session = Depends(get_db),
):
    """A sugestão não é desta pessoa (nome parecido, por exemplo): não aparece mais."""
    usuario = _buscar(db, usuario_id, admin)
    db.add(SugestaoIgnorada(usuario_id=usuario.id, apartamento_id=dados.apartamento_id,
                            de=dados.de[:7], ate=dados.ate[:7]))
    db.commit()
    return _em_resposta(db, usuario, detalhe=True)
