import socket
import threading
import time
import unittest
from src.protocol import pack_message, unpack_message


class TestProtocolFragmentation(unittest.TestCase):
    def test_large_fragmented_payload(self):
        """Verifica que un mensaje de 1 MB enviado byte-a-byte se reconstruya íntegro."""
        server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_sock.bind(("127.0.0.1", 0))
        server_sock.listen(1)
        port = server_sock.getsockname()[1]

        large_output = "A" * (1024 * 1024)  # 1 MB de stdout simulado
        original = {"status": "OK", "stdout": large_output}
        raw_frame = pack_message(original)

        def fragmented_sender():
            cli = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            cli.connect(("127.0.0.1", port))
            # Simula fragmentación extrema enviando en trozos de 128 bytes
            for i in range(0, len(raw_frame), 128):
                cli.sendall(raw_frame[i : i + 128])
                time.sleep(0.0005)
            cli.close()

        t = threading.Thread(target=fragmented_sender)
        t.start()

        conn, _ = server_sock.accept()
        received = unpack_message(conn)
        conn.close()
        server_sock.close()
        t.join()

        self.assertEqual(received["stdout"], large_output)
