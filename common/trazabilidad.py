"""Observación por turno, sin alterar prompts, permisos ni decisiones de los agentes.

No persiste a disco ni envía la traza al modelo. Los eventos quedan en el detalle
de la sesión. Solo se registran mensajes públicos, uso y llamadas de herramientas.
"""
from contextvars import ContextVar
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from threading import RLock
import time
from uuid import uuid4

ACTUAL = ContextVar("hornero_traza", default=None)
PADRE = ContextVar("hornero_span", default=None)
OCULTOS = {"reasoning", "reasoning_content", "analysis", "thinking", "additional_kwargs",
           "api_key", "authorization", "password", "secret", "token", "access_token"}


def error_publico(error):
    datos = {"clase": type(error).__name__, "codigo_http": getattr(error, "status_code", None)}
    cuerpo = getattr(error, "body", None)
    if isinstance(cuerpo, dict):
        detalle = cuerpo.get("error", cuerpo)
        if isinstance(detalle, dict) and isinstance(detalle.get("code"), str):
            datos["codigo_proveedor"] = detalle["code"]
    return datos


def seguro(valor):
    if isinstance(valor, dict):
        return {str(k): seguro(v) for k, v in valor.items() if str(k).casefold() not in OCULTOS
                and not any(n in str(k).casefold() for n in ("api_key", "password", "access_token", "secret"))}
    if isinstance(valor, (list, tuple)):
        return [seguro(v) for v in valor if not isinstance(v, dict) or
                v.get("type") not in {"reasoning", "analysis", "thinking"}]
    if isinstance(valor, str):
        for nombre, secreto in os.environ.items():
            if len(secreto) >= 8 and any(n in nombre.upper() for n in ("API_KEY", "SECRET", "PASSWORD", "ACCESS_TOKEN")):
                valor = valor.replace(secreto, "[CREDENCIAL OCULTA]")
        valor = re.sub(r"gsk_[A-Za-z0-9_-]+|Bearer\s+\S+", "[CREDENCIAL OCULTA]", valor, flags=re.I)
        return re.sub(r"<think>.*?</think>", "[RAZONAMIENTO OMITIDO]", valor, flags=re.S)
    if valor is None or isinstance(valor, (int, float, bool)):
        return valor
    return f"<{type(valor).__name__}>"


def mensajes_publicos(mensajes):
    salida = []
    for m in mensajes:
        if isinstance(m, dict):
            salida.append(seguro({k: v for k, v in m.items() if k in
                                  {"role", "content", "tool_call_id", "tool_calls", "name"}}))
        else:
            salida.append(seguro({"role": getattr(m, "type", "desconocido"),
                "content": getattr(m, "content", ""), "tool_calls": getattr(m, "tool_calls", []),
                "tool_call_id": getattr(m, "tool_call_id", None),
                "finalizacion": {k: v for k, v in (getattr(m, "response_metadata", None) or {}).items()
                                 if k in {"finish_reason", "model_name", "system_fingerprint"}}}))
    return salida


def version_codigo():
    raiz = Path(__file__).resolve().parents[1]
    huella = hashlib.sha256()
    # Incluye cambios sin commit; no lee datos, .env, cachés ni artefactos predictivos.
    for carpeta in ("common", "etapa1", "etapa2"):
        for ruta in sorted((raiz / carpeta).rglob("*.py")):
            huella.update(str(ruta.relative_to(raiz)).encode())
            huella.update(ruta.read_bytes())
    return huella.hexdigest()[:16]


class Traza:
    def __init__(self, turno):
        self.id = str(uuid4())
        self.turno = turno
        self.inicio = time.perf_counter()
        self.eventos = []
        self.candado = RLock()
        self._callback = None
        self.repeticiones = {}

    def registrar(self, tipo, **datos):
        with self.candado:
            if tipo in {"herramienta_entrada", "tool_entrada"}:
                clave = json.dumps(seguro([tipo, datos.get("nombre"), datos.get("argumentos", datos.get("entrada"))]),
                                   ensure_ascii=False, sort_keys=True)
                self.repeticiones[clave] = self.repeticiones.get(clave, 0) + 1
                datos["repeticion_en_turno"] = self.repeticiones[clave]
            evento = seguro({"secuencia": len(self.eventos) + 1, "turno_id": self.id,
                "turno": self.turno, "tipo": tipo, "fecha_utc": datetime.now(timezone.utc).isoformat(),
                "segundos_desde_inicio": round(time.perf_counter() - self.inicio, 4), **datos})
            self.eventos.append(evento)
            return evento

    def callback(self):
        if self._callback is None:
            from langchain_core.callbacks import BaseCallbackHandler
            traza = self

            class Observador(BaseCallbackHandler):
                raise_error = False

                def on_chain_start(self, serialized, inputs, *, run_id, parent_run_id=None, **kwargs):
                    traza.registrar("cadena_entrada", run_id=str(run_id), parent_run_id=str(parent_run_id),
                                    nombre=kwargs.get("name") or (serialized or {}).get("name"))

                def on_chain_end(self, outputs, *, run_id, parent_run_id=None, **kwargs):
                    traza.registrar("cadena_salida", run_id=str(run_id), parent_run_id=str(parent_run_id))

                def on_chain_error(self, error, *, run_id, parent_run_id=None, **kwargs):
                    traza.registrar("cadena_error", run_id=str(run_id), parent_run_id=str(parent_run_id),
                                    **error_publico(error))

                def on_chat_model_start(self, serialized, messages, *, run_id, parent_run_id=None, **kwargs):
                    parametros = kwargs.get("invocation_params") or {}
                    traza.registrar("llm_entrada", run_id=str(run_id), parent_run_id=str(parent_run_id),
                        mensajes=[mensajes_publicos(grupo) for grupo in messages],
                        configuracion={k: parametros[k] for k in
                            ("model", "model_name", "temperature", "max_tokens", "reasoning_effort") if k in parametros},
                        herramientas_disponibles=[t.get("function", {}).get("name") for t in parametros.get("tools", [])
                                                  if isinstance(t, dict)])

                def on_llm_end(self, response, *, run_id, parent_run_id=None, **kwargs):
                    generaciones = [g.message for grupo in response.generations for g in grupo if hasattr(g, "message")]
                    traza.registrar("llm_salida", run_id=str(run_id), parent_run_id=str(parent_run_id),
                        mensajes=mensajes_publicos(generaciones), uso=(response.llm_output or {}).get("token_usage", {}),
                        finalizacion=[{k: v for k, v in (getattr(g, "generation_info", None) or {}).items()
                                      if k == "finish_reason"} for grupo in response.generations for g in grupo])

                def on_llm_error(self, error, *, run_id, parent_run_id=None, **kwargs):
                    traza.registrar("llm_error", run_id=str(run_id), parent_run_id=str(parent_run_id),
                                    **error_publico(error))

                def on_tool_start(self, serialized, input_str, *, run_id, parent_run_id=None, inputs=None, **kwargs):
                    traza.registrar("tool_entrada", run_id=str(run_id), parent_run_id=str(parent_run_id),
                                    nombre=(serialized or {}).get("name"), entrada=inputs if inputs is not None else input_str)

                def on_tool_end(self, output, *, run_id, parent_run_id=None, **kwargs):
                    traza.registrar("tool_salida", run_id=str(run_id), parent_run_id=str(parent_run_id),
                        salida=getattr(output, "content", output), estado=getattr(output, "status", "success"),
                        tool_call_id=getattr(output, "tool_call_id", None))

                def on_tool_error(self, error, *, run_id, parent_run_id=None, **kwargs):
                    traza.registrar("tool_error", run_id=str(run_id), parent_run_id=str(parent_run_id),
                                    **error_publico(error))

            self._callback = Observador()
        return self._callback


def invocar_observado(agente, entrada, nombre):
    traza = ACTUAL.get()
    if traza is None:
        return agente.invoke(entrada)
    span_uuid = uuid4()
    span = str(span_uuid)
    traza.registrar("agente_entrada", span_id=span, parent_span_id=PADRE.get(), agente=nombre,
                    entrada={"messages": mensajes_publicos(entrada["messages"])}
                    if isinstance(entrada, dict) and "messages" in entrada else entrada)
    token = PADRE.set(span)
    inicio = time.perf_counter()
    try:
        resultado = agente.invoke(entrada, config={"callbacks": [traza.callback()],
                                                  "metadata": {"hornero_span": span}, "run_id": span_uuid})
        traza.registrar("agente_salida", span_id=span, agente=nombre,
            salida=mensajes_publicos(resultado.get("messages", [])) if isinstance(resultado, dict) else {},
            segundos=round(time.perf_counter() - inicio, 4))
        return resultado
    except Exception as error:
        traza.registrar("agente_error", span_id=span, agente=nombre, **error_publico(error),
                        segundos=round(time.perf_counter() - inicio, 4))
        raise
    finally:
        PADRE.reset(token)


def registrar(tipo, **datos):
    traza = ACTUAL.get()
    if traza is not None:
        traza.registrar(tipo, **datos)
