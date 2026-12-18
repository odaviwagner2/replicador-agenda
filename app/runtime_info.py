"""Versão da "base" do aplicativo (Python + bibliotecas que vão dentro do instalador).

Suba este número quando uma atualização precisar de uma biblioteca nova: aí o app avisa que é
preciso rodar o instalador novo, em vez de baixar só o código.
O launcher instalado grava aqui o número da base com que foi construído.
"""
import os
import sys

RUNTIME = 1
if getattr(sys, "frozen", False):
    try:
        RUNTIME = int(os.environ.get("REPLICADOR_RUNTIME", RUNTIME))
    except ValueError:
        pass
