"""Explain the errors of the operating system, with the same words in every system and in the C backend."""
import errno
import re

IN_USE = "Em uso por outro programa"
FULL = "Não há espaço no disco"
NULL_TEXT = re.compile(r"(\w+: )?embedded null (byte|character)")  # As the versions of Python tell it.
NULL_PATH = "O caminho não pode ter um caractere nulo"
LATE = "Tempo limite da requisição excedido"
MESSAGES = {
    errno.ENOENT: "Arquivo ou pasta não existe",
    errno.EISDIR: "É uma pasta, e não um arquivo",
    errno.ENOTDIR: "Uma parte do caminho não é uma pasta",
    errno.EEXIST: "Já existe um arquivo ou uma pasta com esse nome",
    errno.EACCES: "O sistema negou o acesso",
    errno.EPERM: "O sistema negou o acesso",
    errno.EROFS: "O disco só permite leitura",
    errno.ENOSPC: FULL,
    errno.ENAMETOOLONG: "O nome é longo demais",
    errno.ENOTEMPTY: "A pasta não está vazia",
    errno.ELOOP: "Os links do caminho formam um ciclo",
    errno.EMFILE: "Há arquivos abertos demais",
    errno.EBUSY: IN_USE,
    errno.EIO: "O disco falhou ao ler ou gravar",
    errno.ENOEXEC: "O sistema não consegue executar esse arquivo",
    errno.ECONNREFUSED: "O servidor recusou a conexão",
    errno.ECONNRESET: "O servidor encerrou a conexão",
    errno.ENETUNREACH: "Sem acesso à rede",
    errno.EHOSTUNREACH: "Sem acesso ao servidor",
    errno.ETIMEDOUT: LATE,
}
# Codes of Windows that Python turns into an errno that says less.
WINDOWS = {32: IN_USE, 33: IN_USE, 39: FULL, 123: "O nome não é válido no Windows"}


def explain(error, path=None):
    """Return the text of an error. The path replaces the one that the system tells."""
    if not isinstance(error, OSError):
        text = str(error)
        return NULL_PATH if NULL_TEXT.match(text) else text
    code = getattr(error, "winerror", None)
    text = WINDOWS.get(code) or MESSAGES.get(error.errno)
    if text is None:
        if error.errno is None:
            return str(error)
        text = f"Erro {code or error.errno} do sistema: {error.strerror}"
    if path is None:
        path = error.filename if error.filename2 is None else f"{error.filename} -> {error.filename2}"
    return text if path is None else f"{text}: {path}"


def explain_program(error, command):
    """Return the text of an error in a program that did not start."""
    if isinstance(error, FileNotFoundError) and error.filename in (None, command):
        return f"Programa não encontrado: {command}"
    return explain(error, command if error.filename is None and getattr(error, "winerror", None) else None)


def explain_request(error):
    """Return the text of an error in a request."""
    from socket import gaierror
    from ssl import SSLCertVerificationError
    from urllib.error import HTTPError, URLError
    if isinstance(error, HTTPError):
        return f"O servidor respondeu com o código {error.code}"
    if isinstance(error, URLError) and isinstance(error.reason, Exception):
        error = error.reason
    if isinstance(error, TimeoutError):
        return LATE
    if isinstance(error, gaierror):
        return "Servidor não encontrado"
    if isinstance(error, SSLCertVerificationError):
        return f"O certificado do servidor não é válido: {error.verify_message}"
    return explain(error)
