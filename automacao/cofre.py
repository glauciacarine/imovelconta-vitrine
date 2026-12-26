"""Guarda e lê a senha do ImovelConta no cofre do Windows (Gerenciador de Credenciais).

A senha fica protegida pelo seu login do Windows: só o seu usuário, neste computador,
consegue ler. Não fica em nenhum arquivo da pasta e não vai para o GitHub.

Para ver ou apagar: Painel de Controle > Contas de Usuário > Gerenciador de Credenciais >
Credenciais do Windows > "ImovelConta - automação".
"""

import ctypes
import sys

ALVO = "ImovelConta - automação"

if sys.platform == "win32":
    from ctypes import wintypes

    class _FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    class _CREDENTIAL(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR), ("LastWritten", _FILETIME), ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
        ]

    _advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    _advapi.CredWriteW.argtypes = [ctypes.POINTER(_CREDENTIAL), wintypes.DWORD]
    _advapi.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                  ctypes.POINTER(ctypes.POINTER(_CREDENTIAL))]
    _advapi.CredFree.argtypes = [ctypes.c_void_p]
    _advapi.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    _GENERICA, _NESTE_COMPUTADOR = 1, 2


def guardar(usuario: str, senha: str) -> None:
    if sys.platform != "win32":
        raise RuntimeError("O cofre de senhas só existe no Windows.")
    dados = senha.encode("utf-16-le")
    blob = (ctypes.c_ubyte * len(dados)).from_buffer_copy(dados)
    cred = _CREDENTIAL(Type=_GENERICA, TargetName=ALVO, CredentialBlobSize=len(dados),
                       CredentialBlob=ctypes.cast(blob, ctypes.POINTER(ctypes.c_ubyte)),
                       Persist=_NESTE_COMPUTADOR, UserName=usuario)
    if not _advapi.CredWriteW(ctypes.byref(cred), 0):
        raise RuntimeError(f"Não consegui guardar a senha no cofre do Windows (erro {ctypes.get_last_error()}).")


def ler() -> tuple[str, str] | None:
    """(usuário, senha) guardados, ou None se não há nada no cofre."""
    if sys.platform != "win32":
        return None
    ponteiro = ctypes.POINTER(_CREDENTIAL)()
    if not _advapi.CredReadW(ALVO, _GENERICA, 0, ctypes.byref(ponteiro)):
        return None
    try:
        cred = ponteiro.contents
        senha = ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize).decode("utf-16-le")
        return cred.UserName or "", senha
    finally:
        _advapi.CredFree(ponteiro)


def apagar() -> bool:
    if sys.platform != "win32":
        return False
    return bool(_advapi.CredDeleteW(ALVO, _GENERICA, 0))
