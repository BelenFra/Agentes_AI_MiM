"""Configuración común de pytest para todos los tests."""

import pytest


@pytest.fixture(autouse=True)
def supervisor_libre_en_los_tests(monkeypatch):
    # El diseño por defecto de la etapa 2 es el flujo (etapa2/flujo.py). Los tests del supervisor
    # libre simulan sus piezas internas y llaman a agentes.responder: sin esta variable irían al
    # flujo, que crea un LLM real (llamadas a Groq). tests/test_flujo.py usa el flujo de forma
    # explícita y prueba el valor por defecto borrando la variable.
    monkeypatch.setenv("HORNERO_SUPERVISOR", "libre")
