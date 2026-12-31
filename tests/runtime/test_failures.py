"""What the functions of the library say when something goes wrong."""
import errno
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from ssl import SSLCertVerificationError
from unittest import mock
from urllib.error import HTTPError, URLError

from mini_runtime.native.runtime_files import SOURCE
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.policy.capabilities import Policy
from mini_runtime.runtime.system_errors import MESSAGES, explain, explain_request
from tests.support import compile_typed, output

REQUEST = "mini_runtime.runtime.policy.http.urlopen"


class FailureTests(unittest.TestCase):
    def result(self, source, policy=None):
        """Return what an expression gives, or the error that stops the program."""
        try:
            return output(compile_typed(f"print({source})"), Limits(policy=policy))[0]
        except ValueError as error:
            return "PARA " + str(error).removeprefix("Linha 1, coluna 7: ")

    def test_system_errors(self):
        for error, text in (
            (OSError(errno.ENOENT, "No such file", "a"), "Arquivo ou pasta não existe: a"),
            (OSError(errno.ENOSPC, "No space", "a", None, "b"), "Não há espaço no disco: a -> b"),
            (OSError(errno.EPIPE, "Broken pipe"), f"Erro {errno.EPIPE} do sistema: Broken pipe"),
            (OSError("Falha ao aguardar processo"), "Falha ao aguardar processo"),
            (ValueError("lstat: embedded null character in path"), "O caminho não pode ter um caractere nulo"),
            (ValueError("open: embedded null byte"), "O caminho não pode ter um caractere nulo")):
            self.assertEqual(explain(error), text)
        self.assertEqual(explain(OSError(errno.EACCES, "Denied", "x"), "pasta/x"), "O sistema negou o acesso: pasta/x")
        busy = OSError(errno.EACCES, "Sharing violation", "a")
        busy.winerror = 32
        if os.name != "nt":
            self.assertEqual(explain(busy), "Em uso por outro programa: a")

    def test_c_has_the_same_words(self):
        table = {}
        for names, text in re.findall(r'((?:case E\w+: ?)+)return "([^"]+)";', SOURCE):
            for name in re.findall(r"E\w+", names):
                table[getattr(errno, name)] = text
        self.assertGreater(len(table), 10)
        for number, text in table.items():
            self.assertEqual(MESSAGES[number], text)

    def test_requests(self):
        for error, text in (
            (URLError(ConnectionRefusedError(errno.ECONNREFUSED, "refused")), "O servidor recusou a conexão"),
            (URLError(TimeoutError("timed out")), "Tempo limite da requisição excedido"),
            (HTTPError("http://a", 404, "Not Found", {}, None), "O servidor respondeu com o código 404")):
            with self.subTest(text=text), mock.patch(REQUEST, side_effect=error):
                self.assertEqual(self.result('http_get("http://a")'), f"Err({text})")
        invalid = SSLCertVerificationError(1, "x")
        invalid.verify_message = "expired"
        self.assertEqual(explain_request(URLError(invalid)), "O certificado do servidor não é válido: expired")
        self.assertEqual(self.result('http_get("http://[x")'), "Err(URL inválida)")

    def test_denials_stop_every_function(self):
        for source, denial in (
            ('try_read_text("a")', "leitura negada: a"), ('write_text_atomic("a", "")', "escrita negada: a"), ('list_dir("a")', "leitura negada: a"),
            ('run_process(["a"])', "processo negada: a"), ('env("A")', "ambiente negada: A"), ('http_get("http://a/b")', "rede negada: a")):
            with self.subTest(source=source):
                self.assertEqual(self.result(source, Policy()), f"PARA Permissão de {denial}; libere com --policy ou --unsafe")
        with mock.patch("mini_runtime.runtime.policy.http.build_opener") as opener:  # The server sends the request to another one.
            opener.return_value.open.side_effect = lambda url, timeout: policy.url("http://b/")
            policy = Policy(hosts=("a",))
            self.assertIn("PARA Permissão de rede negada: b", self.result('http_get("http://a/")', policy))
        with tempfile.TemporaryDirectory() as directory:
            other = Path(directory, "outro.exe")
            other.write_bytes(b"")
            other.chmod(0o755)
            allowed = Policy(commands=(sys.executable,))
            self.assertIn("PARA Permissão de processo negada", self.result(f"run_process([{json.dumps(str(other))}])", allowed))
        self.assertEqual(self.result('run_process(["mini-nada"])', allowed), "Err(Programa não encontrado: mini-nada)")
        self.assertEqual(self.result('run_process(["mini-nada"])'), "Err(Programa não encontrado: mini-nada)")

    def test_a_policy_does_not_change_the_words(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve().as_posix()
            policy = Policy(read=(root,), write=(root,))
            for source, start in ((f'try_read_text("{root}/nada")', "Err("), (f'read_text("{root}/nada")', "PARA "),
                                  (f'list_dir("{root}/nada")', "Err("), (f'delete_file("{root}/nada")', "Err(")):
                for chosen in (None, policy):
                    with self.subTest(source=source, policy=bool(chosen)):
                        text = self.result(source, chosen).replace("\\", "/")
                        self.assertEqual(text, f"{start}Arquivo ou pasta não existe: {root}/nada" + (")" if start == "Err(" else ""))


if __name__ == "__main__":
    unittest.main()
