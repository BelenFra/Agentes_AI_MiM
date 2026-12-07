"""Diez turnos reales, misma conversación y CSV temporal; no altera producción.

Ejecutar explícitamente --live. Registra cada turno y evalúa integridad de la traza,
separada del resultado funcional de negocio, que requiere revisar las respuestas.
"""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil
import tempfile
import time
import zipfile
from unittest.mock import patch

PREGUNTAS = [
    "Hola, ¿qué podés hacer para ayudarme con Hornero?",
    "¿Qué día es hoy?",
    "¿Y mañana?",
    "¿Cuál es el empleado con mayor antigüedad? Mostrame solo su ID y los años de antigüedad.",
    "¿Y el de menor antigüedad? Mostrame solo esos mismos dos datos.",
    "¿Qué IDs de empleados me mencionaste y cuál correspondía a cada consulta?",
    "¿Cuántos días por semana puedo trabajar remoto y cómo solicito el reintegro de internet?",
    "¿Qué categoría vendió más unidades en 2025? Prepará un post de Instagram para clientes Premium promocionando esa categoría, sin agregar ofertas. No lo guardes.",
    "Guardá exactamente ese post, sin modificarlo.",
    "¿Cuál es la capital de Japón?",
]


def evaluar_traza(resultado):
    eventos = resultado.get("traza", [])
    problemas = []
    if not eventos:
        return {"integridad": False, "problemas": ["No hay traza"]}
    if [e["secuencia"] for e in eventos] != list(range(1, len(eventos) + 1)):
        problemas.append("Secuencia incompleta o duplicada")
    if len({e["turno_id"] for e in eventos}) != 1:
        problemas.append("Mezcla de turnos")
    if eventos[0]["tipo"] != "inicio" or eventos[-1]["tipo"] != "respuesta_presentada":
        problemas.append("Falta inicio o presentación final")
    cierres = [e for e in eventos if e["tipo"] == "terminacion"]
    if len(cierres) != 1:
        problemas.append("Motivo de cierre ausente o ambiguo")
    for entrada in (e for e in eventos if e["tipo"] == "supervisor_entrada"):
        salidas = [e for e in eventos if e["tipo"] in {"supervisor_salida", "supervisor_error"}
                   and e.get("ronda") == entrada.get("ronda")]
        if len(salidas) != 1:
            problemas.append(f"La ronda {entrada.get('ronda')} del supervisor no tiene salida/error propio correlacionado")
    for inicio, finales, campo in (
        ("herramienta_entrada", {"herramienta_salida", "herramienta_error"}, "call_id"),
        ("tool_entrada", {"tool_salida", "tool_error"}, "run_id"),
        ("llm_entrada", {"llm_salida", "llm_error"}, "run_id"),
        ("agente_entrada", {"agente_salida", "agente_error"}, "span_id"),
    ):
        for entrada in (e for e in eventos if e["tipo"] == inicio):
            parejas = [e for e in eventos if e["tipo"] in finales and e.get(campo) == entrada.get(campo)
                       and e["secuencia"] > entrada["secuencia"]]
            if len(parejas) != 1:
                problemas.append(f"{inicio}: {entrada.get(campo)} tiene {len(parejas)} cierres")
    return {"integridad": not problemas, "problemas": problemas, "eventos": len(eventos),
        "cierre": cierres[0].get("motivo") if len(cierres) == 1 else None,
        "delegaciones": [e["area"] for e in eventos if e["tipo"] == "delegacion_entrada"],
        "herramientas_internas": [e.get("nombre") for e in eventos if e["tipo"] == "tool_entrada"],
        "errores": [{k: v for k, v in {**e, **e.get("error", {})}.items()
                     if k in {"tipo", "clase", "codigo_http", "codigo_proveedor", "motivo"}}
                    for e in eventos if e["tipo"].endswith("_error") or e["tipo"] == "herramienta_control"
                    or (e["tipo"] == "terminacion" and e.get("motivo") == "excepcion")],
        "repeticiones": [e for e in eventos if e["tipo"] in {"herramienta_entrada", "tool_entrada"}
                         and e.get("repeticion_en_turno", 1) > 1],
        "persistencia": [e for e in eventos if e["tipo"].startswith("persistencia_")]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--registro", required=True)
    parser.add_argument("--salida", required=True)
    parser.add_argument("--limite", type=int, default=100000)
    parser.add_argument("--desde", type=int, default=1, help="Retoma desde un turno, conservando los anteriores")
    parser.add_argument("--tokenizer", action="store_true", help="Reserva con tokenizer del modelo, factor 2 y margen")
    parser.add_argument("--exportar", help="Audita sin red los resultados existentes y crea un ZIP de evidencia")
    args = parser.parse_args()
    if args.exportar:
        ruta = Path(args.salida)
        resumen = json.loads((ruta / "resumen.json").read_text())
        with zipfile.ZipFile(args.exportar, "w", compression=zipfile.ZIP_DEFLATED) as archivo:
            for t in resumen:
                resultado = json.loads((ruta / f"turno_{t['numero']:02d}.json").read_text())
                t["evaluacion"] = evaluar_traza(resultado)
                datos = {"pregunta": t["pregunta"], "respuesta": resultado["respuesta"], "traza": resultado["traza"]}
                archivo.writestr(f"turno_{t['numero']:02d}.json", json.dumps(datos, ensure_ascii=False, indent=2))
            archivo.writestr("resumen.json", json.dumps(resumen, ensure_ascii=False, indent=2))
            archivo.write(args.registro, "consumo.json")
            archivo.write(Path(__file__).resolve().parents[1] / "RONDA_TRAZABILIDAD_10.md", "informe_y_preguntas.md")
        (ruta / "resumen.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2))
        print(json.dumps({"turnos": len(resumen), "trazas_completas": sum(t["evaluacion"]["integridad"] for t in resumen),
                          "llamadas_groq": sum(t["llamadas_groq"] for t in resumen)}, ensure_ascii=False))
        return
    if not args.live:
        parser.error("Indicá --live para consumir Groq o --exportar para auditar sin red")
    from langchain_groq import ChatGroq
    from etapa2.agentes import responder
    from etapa1 import tools as marketing
    from tests.verificar_conversacion_groq import Presupuesto

    ruta = Path(args.salida)
    ruta.mkdir(parents=True, exist_ok=True)
    def reserva_tokenizer(modelo, mensajes, kwargs):
        import tiktoken
        from langchain_core.messages import messages_to_dict
        codificador = tiktoken.encoding_for_model(modelo.model_name.rsplit("/", 1)[-1])
        contenido = json.dumps([messages_to_dict(mensajes), kwargs], ensure_ascii=False, default=str)
        # No es el mero conteo del texto del usuario: incluye schemas/contexto, duplica
        # la entrada por cautela de formato y reserva toda la salida máxima más margen.
        return 2 * len(codificador.encode(contenido, disallowed_special=())) + (
            kwargs.get("max_tokens") or modelo.max_tokens or 4096) + 1024

    presupuesto = Presupuesto(args.registro, limite=args.limite,
                             calcular_reserva=reserva_tokenizer if args.tokenizer else None)
    resumen = []
    historial, memoria = [], None
    if args.desde > 1:
        resumen = [t for t in json.loads((ruta / "resumen.json").read_text()) if t["numero"] < args.desde]
        for t in resumen:
            previo = json.loads((ruta / f"turno_{t['numero']:02d}.json").read_text())
            historial += [{"rol": "user", "contenido": t["pregunta"]},
                          {"rol": "assistant", "contenido": previo["respuesta"]}]
            memoria = previo["memoria"]
        for n in range(args.desde, len(PREGUNTAS) + 1):
            previo = ruta / f"turno_{n:02d}.json"
            if previo.exists():
                previo.rename(ruta / f"turno_{n:02d}_intento_anterior.json")
    with ExitStack() as pila:
        temporal = Path(pila.enter_context(tempfile.TemporaryDirectory(dir=ruta)))
        copia = temporal / "contenidos_prueba.csv"
        shutil.copy2(ruta / "historial_prueba.csv" if args.desde > 1 else marketing.RUTA_HISTORIAL, copia)
        original = marketing.RUTA_HISTORIAL.read_bytes()
        pila.enter_context(patch.object(marketing, "RUTA_HISTORIAL", copia))
        pila.enter_context(patch.object(ChatGroq, "_generate", presupuesto.envolver(ChatGroq._generate)))
        for numero, pregunta in enumerate(PREGUNTAS, 1):
            if numero < args.desde:
                continue
            inicio = time.perf_counter()
            tokens_antes = presupuesto.datos["tokens_confirmados"]
            llamadas_antes = len(presupuesto.datos["llamadas"])
            resultado = responder(pregunta, historial=historial, memoria=memoria)
            memoria = resultado["memoria"]
            historial += [{"rol": "user", "contenido": pregunta},
                          {"rol": "assistant", "contenido": resultado["respuesta"]}]
            evaluacion = evaluar_traza(resultado)
            datos = {"numero": numero, "pregunta": pregunta, "respuesta": resultado["respuesta"],
                "evaluacion": evaluacion, "segundos": round(time.perf_counter() - inicio, 2),
                "tokens": presupuesto.datos["tokens_confirmados"] - tokens_antes,
                "llamadas_groq": len(presupuesto.datos["llamadas"]) - llamadas_antes}
            resumen.append(datos)
            (ruta / f"turno_{numero:02d}.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=2))
            (ruta / "resumen.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2))
            print(json.dumps(datos, ensure_ascii=False), flush=True)
            if presupuesto.agotado:
                break
        (ruta / "historial_prueba.csv").write_bytes(copia.read_bytes())
    # La ruta de negocio vuelve a ser la original al salir de los patches.
    assert marketing.RUTA_HISTORIAL.read_bytes() == original, "El CSV real cambió durante la ronda"


if __name__ == "__main__":
    main()
