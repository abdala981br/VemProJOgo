"""Ponto de entrada do sistema Vem pro Jogo - Agendamento das Quadras da UNESP."""

from __future__ import annotations

import argparse
import os

from backend.server import create_server


def main() -> None:
    parser = argparse.ArgumentParser(description="Servidor Web Vem pro Jogo (UNESP)")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8080")))
    args = parser.parse_args()

    server, service = create_server(host=args.host, port=args.port)
    health = service.get_health()
    print(f"Vem pro Jogo (UNESP) rodando em http://{args.host}:{args.port}")
    print(f"Motor de Banco ativo: {health['engine_label']}")
    print(f"Registros iniciais -> Quadras: {health['tabelas']['quadra']}, Modalidades: {health['tabelas']['modalidade']}, Reservas: {health['tabelas']['reserva']}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando servidor...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
