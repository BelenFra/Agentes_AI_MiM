"""Sonda opt-in: callbacks reales Groq + LangGraph + tool de solo lectura de prueba.

No valida la conversación de negocio: valida la captura de eventos sin escrituras.
Reutiliza el registro acumulado de presupuesto, sin reiniciar su límite de 100k.
"""
import argparse
import json
from pathlib import Path
from unittest.mock import patch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--registro", required=True)
    parser.add_argument("--salida", required=True)
    args = parser.parse_args()
    from langchain.agents import create_agent
    from langchain_core.tools import tool
    from langchain_groq import ChatGroq
    from common.config import crear_llm
    from common.trazabilidad import ACTUAL, Traza, invocar_observado
    from tests.verificar_conversacion_groq import Presupuesto

    @tool
    def consultar_registro_prueba(referencia: str) -> dict:
        """Lee un registro sintético; no accede a datos de negocio ni escribe archivos."""
        return {"referencia": referencia, "estado": "disponible", "fuente": "fixture_de_prueba"}

    modelo = crear_llm(esfuerzo="low")
    modelo.max_tokens = 512
    agente = create_agent(modelo, tools=[consultar_registro_prueba],
        system_prompt="Consultá la herramienta para informar el estado de un registro. No inventes su estado.")
    presupuesto = Presupuesto(args.registro)
    antes = presupuesto.datos["tokens_confirmados"]
    traza = Traza(1)
    token = ACTUAL.set(traza)
    try:
        with patch.object(ChatGroq, "_generate", presupuesto.envolver(ChatGroq._generate)):
            invocar_observado(agente, {"messages": [{"role": "user", "content":
                "Consultá el estado del registro de prueba referencia A."}]}, "sonda_trazabilidad")
    finally:
        ACTUAL.reset(token)
        Path(args.salida).write_text(json.dumps(traza.eventos, ensure_ascii=False, indent=2))
    entradas = {e["run_id"] for e in traza.eventos if e["tipo"] == "tool_entrada"}
    salidas = {e["run_id"] for e in traza.eventos if e["tipo"] == "tool_salida"}
    assert entradas and entradas == salidas, "La sonda no completó una herramienta correlacionada"
    assert any(e["tipo"] == "llm_entrada" for e in traza.eventos)
    assert any(e["tipo"] == "llm_salida" for e in traza.eventos)
    assert not any(e["tipo"].endswith("_error") for e in traza.eventos)
    print(json.dumps({"eventos": len(traza.eventos), "herramientas_completadas": len(salidas),
        "tokens_sonda": presupuesto.datos["tokens_confirmados"] - antes,
        "tokens_acumulados": presupuesto.datos["tokens_confirmados"],
        "reserva_acumulada": presupuesto.datos["reserva_sin_confirmar"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
