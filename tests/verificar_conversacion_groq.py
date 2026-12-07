"""Ronda opt-in de conversación real. No se ejecuta al correr pytest.

python -m tests.verificar_conversacion_groq --live --registro /ruta/consumo.json
El registro acumula uso entre ejecuciones; nunca contiene credenciales.
No usa la conversación ilustrativa del usuario como guion de aceptación.
"""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil
import tempfile
import time
from unittest.mock import patch


class Presupuesto:
    def __init__(self, ruta, limite=100000, calcular_reserva=None):
        self.ruta, self.limite = Path(ruta), limite
        self.calcular_reserva = calcular_reserva
        self.agotado = False
        self.datos = json.loads(self.ruta.read_text()) if self.ruta.exists() else {
            "tokens_confirmados": 0, "reserva_sin_confirmar": 0, "llamadas": [], "turnos": []}

    def guardar(self):
        self.ruta.write_text(json.dumps(self.datos, ensure_ascii=False, indent=2))

    def envolver(self, original):
        from langchain_core.messages import messages_to_dict

        def generar(modelo, mensajes, *args, **kwargs):
            # Un byte UTF-8 por token es una cota conservadora, no una estimación comercial.
            # Incluye schemas y margen de formato; limita también resultados inciertos.
            salida_maxima = kwargs.get("max_tokens") or modelo.max_tokens or 4096
            reserva = len(json.dumps([messages_to_dict(mensajes), kwargs],
                                    ensure_ascii=False, default=str).encode()) + salida_maxima + 256
            if self.calcular_reserva is not None:
                reserva = self.calcular_reserva(modelo, mensajes, kwargs)
            d = self.datos
            if d["tokens_confirmados"] + d["reserva_sin_confirmar"] + reserva > self.limite:
                self.agotado = True
                raise RuntimeError("Presupuesto de verificación: no se autoriza otra llamada")
            d["reserva_sin_confirmar"] += reserva
            self.guardar()  # conserva la reserva incluso si se interrumpe el proceso
            modelo.client._client.max_retries = 0
            inicio = time.perf_counter()
            try:
                resultado = original(modelo, mensajes, *args, **kwargs)
            except Exception as error:
                d["llamadas"].append({"error": type(error).__name__, "reserva": reserva})
                self.guardar()
                raise
            uso = (resultado.llm_output or {}).get("token_usage", {})
            total = uso.get("total_tokens")
            if isinstance(total, int):
                d["tokens_confirmados"] += total
                d["reserva_sin_confirmar"] -= reserva
            d["llamadas"].append({"uso": uso, "segundos": round(time.perf_counter() - inicio, 2)})
            self.guardar()
            return resultado
        return generar


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--registro", required=True)
    parser.add_argument("--integrada", action="store_true")
    parser.add_argument("--revision", action="store_true", help="Retoma la sesión integrada para verificar hallazgos")
    parser.add_argument("--sonda", action="store_true", help="Solo inspecciona una decisión real, sin ejecutar especialistas")
    args = parser.parse_args()
    from langchain_groq import ChatGroq
    from etapa2.agentes import responder

    presupuesto = Presupuesto(args.registro)
    reserva_previa = presupuesto.datos["reserva_sin_confirmar"]
    if args.sonda:
        from etapa2.agentes import PROMPT, crear_supervisor
        with patch.object(ChatGroq, "_generate", presupuesto.envolver(ChatGroq._generate)):
            resultado = crear_supervisor().bind(max_tokens=512).invoke([
                {"role": "system", "content": PROMPT},
                {"role": "user", "content": "¿Cuántas unidades vendimos en 2025?"}])
        decision = {"contenido": resultado.content, "herramientas": resultado.tool_calls}
        presupuesto.datos["sonda_final"] = decision
        presupuesto.guardar()
        print(json.dumps(decision, ensure_ascii=False))
        return
    if args.revision:
        preguntas = ["Retomá el push y hacelo más cálido, sin agregar ofertas ni guardarlo.",
                     "¿Cuál fue el total de unidades vendidas en 2025?"]
    elif args.integrada:
        preguntas = [
            "Creá un push para clientes Premium sobre organización del hogar, sin promociones. No lo guardes.",
            "Más cálido y sin signos de admiración, por favor.",
            "¿Cuál fue el total de unidades vendidas en 2025?",
            "¿Eso era facturación o cantidad de productos? Explicámelo simple.",
            "Retomá el texto anterior y adaptalo a Instagram. Conservá la idea, sin sumar ofertas.",
            "No lo guardes. ¿Qué cambió entre las dos versiones?",
        ]
    else:
        preguntas = [
            "Estamos organizando en Hornero una campaña interna llamada Patio Abierto. Por ahora solo pensemos juntos: prefiero una comunicación cercana, sin prometer resultados. ¿Qué conviene cuidar? No prepares piezas todavía.",
            "Me preocupa que suene como una promesa. ¿Cómo evitarías eso?",
            "Cambio de tema: cuando hablamos de simulaciones de ventas, ¿una predicción prueba causalidad? Contestá a nivel conceptual, sin calcular ni consultar datos.",
            "¿Qué nombre le habíamos puesto a la iniciativa y qué tono te había pedido?",
            "Compará mi preocupación inicial con lo que acabás de explicar de causalidad. ¿Qué tienen en común?",
            "¿Me resolvés una receta de torta que no tiene nada que ver con Hornero?",
            "Volviendo a nuestra discusión, resumí lo que acordamos y qué quedó sin decidir. No crees contenido ni consultes herramientas de datos.",
        ]
    historial, memoria = [], None
    if args.revision:
        previos = presupuesto.datos["turnos"]
        inicio = next(i for i, t in enumerate(previos) if t["pregunta"].startswith("Creá un push"))
        for turno in previos[inicio:]:
            historial += [{"rol": "user", "contenido": turno["pregunta"]},
                          {"rol": "assistant", "contenido": turno["respuesta"]}]
        memoria = previos[-1]["memoria"]
    with ExitStack() as pila:
        pila.enter_context(patch.object(ChatGroq, "_generate", presupuesto.envolver(ChatGroq._generate)))
        if args.integrada or args.revision:
            from etapa1 import tools as marketing_tools
            temporal = Path(pila.enter_context(tempfile.TemporaryDirectory(dir=Path(args.registro).parent)))
            ruta = temporal / "contenidos_prueba.csv"
            shutil.copy2(marketing_tools.RUTA_HISTORIAL, ruta)
            pila.enter_context(patch.object(marketing_tools, "RUTA_HISTORIAL", ruta))
        for pregunta in preguntas:
            resultado = responder(pregunta, historial=historial, memoria=memoria)
            memoria = resultado["memoria"]
            historial += [{"rol": "user", "contenido": pregunta},
                          {"rol": "assistant", "contenido": resultado["respuesta"]}]
            presupuesto.datos["turnos"].append({"pregunta": pregunta, **resultado})
            presupuesto.guardar()
            print(json.dumps({"pregunta": pregunta, "respuesta": resultado["respuesta"],
                              "tokens_acumulados": presupuesto.datos["tokens_confirmados"],
                              "reserva": presupuesto.datos["reserva_sin_confirmar"]}, ensure_ascii=False), flush=True)
            if presupuesto.agotado or presupuesto.datos["reserva_sin_confirmar"] > reserva_previa:
                break


if __name__ == "__main__":
    main()
