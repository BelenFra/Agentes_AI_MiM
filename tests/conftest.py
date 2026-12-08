"""Configuración común de pytest para todos los tests."""

import pytest


@pytest.fixture(autouse=True)
def conversaciones_en_carpeta_temporal(tmp_path, monkeypatch):
    # Las apps de las dos etapas guardan el historial de chats en conversaciones.json. Los tests
    # que abren las apps con AppTest escriben ahí: así lo hacen en una carpeta temporal y no
    # mezclan conversaciones simuladas con el historial real.
    monkeypatch.setenv("HORNERO_DIR_CONVERSACIONES", str(tmp_path))
