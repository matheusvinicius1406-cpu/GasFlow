"""Relay TCP leve: 0.0.0.0:8090 -> 127.0.0.1:8088.

Motivo: o Home Server roda dentro do WSL (GasFlow-HS) e publica a API/frontend
apenas em 127.0.0.1:8088 (encaminhado para o Windows). O app do motorista usa
http://<IP-LAN>:8090 (mesmo endereco do laboratorio de 11/12), entao este relay
devolve essa porta sem recriar containers nem publicar portas novas no Docker.

Nao altera dados. Encerrar com Ctrl+C ou matando o processo.
"""

import socket
import threading

LISTEN_HOST = "0.0.0.0"
LISTEN_PORT = 8090
TARGET_HOST = "127.0.0.1"
TARGET_PORT = 8010
BUFFER = 65536


def pipe(src: socket.socket, dst: socket.socket) -> None:
    try:
        while True:
            data = src.recv(BUFFER)
            if not data:
                break
            dst.sendall(data)
    except OSError:
        pass
    finally:
        for sock in (src, dst):
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()


def handle(client: socket.socket) -> None:
    try:
        upstream = socket.create_connection((TARGET_HOST, TARGET_PORT), timeout=10)
    except OSError:
        client.close()
        return
    threading.Thread(target=pipe, args=(client, upstream), daemon=True).start()
    threading.Thread(target=pipe, args=(upstream, client), daemon=True).start()


def main() -> None:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((LISTEN_HOST, LISTEN_PORT))
    server.listen(64)
    print(
        f"relay {LISTEN_HOST}:{LISTEN_PORT} -> {TARGET_HOST}:{TARGET_PORT}", flush=True
    )
    while True:
        client, _ = server.accept()
        threading.Thread(target=handle, args=(client,), daemon=True).start()


if __name__ == "__main__":
    main()
