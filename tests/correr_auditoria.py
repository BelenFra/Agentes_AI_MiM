"""Corre los casos de la auditoría de UI con Groq y registra los resultados.  GASTA CUPO DE GROQ.

Uso (desde la raíz del repo):
    python -m tests.correr_auditoria ETIQUETA            # todos los casos que falten
    python -m tests.correr_auditoria ETIQUETA E2.2 P2    # solo esos casos
    python -m tests.correr_auditoria ETIQUETA --resumen    # rearma resumen.md sin llamar a Groq
    python -m tests.correr_auditoria ETIQUETA --reevaluar  # vuelve a aplicar los chequeos, sin Groq

ETIQUETA nombra la corrida (por ejemplo "base-supervisor-libre" o "flujo-fijo"). Cada caso se
guarda en tests/resultados_auditoria/ETIQUETA/CASO.json con las respuestas, los chequeos, el tiempo,
los tokens, las rondas del supervisor, las herramientas llamadas y la traza completa. Si la corrida
se corta (por ejemplo, por el cupo diario de Groq), volver a correr el mismo comando sigue con los
casos que faltan. Al final arma resumen.md y suma una línea a tests/resultados_auditoria/REGISTRO.md.

Configuración de la corrida: los límites de pruebas del .env (HORNERO_MAX_RONDAS y
HORNERO_MAX_TOKENS_TURNO) se ignoran para medir lo mismo que ve el corrector (6 rondas, sin tope).
Marketing escribe en una copia temporal del CSV de piezas, nunca en datos/.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
# Antes de importar etapa2.agentes: load_dotenv no pisa variables ya definidas
os.environ["HORNERO_MAX_RONDAS"] = "6"
os.environ["HORNERO_MAX_TOKENS_TURNO"] = ""

CARPETA = Path(__file__).parent / "resultados_auditoria"



def contar_filas(ruta):
    """Filas del CSV (no líneas: una pieza con saltos de línea ocupa varias líneas)."""
    import csv
    with open(ruta, encoding="utf-8", newline="") as archivo:
        return sum(1 for _ in csv.reader(archivo))

def resumir_traza(eventos):
    """Métricas de un turno sacadas de la traza."""
    herramientas, rondas, tokens, reintentos, terminacion, piezas = [], 0, 0, 0, None, []
    for e in eventos or []:
        tipo = e.get("tipo")
        uso = e.get("uso") or {}
        if isinstance(uso, dict):
            tokens += uso.get("total_tokens", 0) or 0
        if tipo == "supervisor_entrada":
            rondas += 1
        elif tipo == "herramienta_entrada":
            herramientas.append({"nivel": "supervisor", "nombre": e.get("nombre"),
                                 "argumentos": e.get("argumentos")})
        elif tipo == "tool_entrada":
            herramientas.append({"nivel": "especialista", "nombre": e.get("nombre"),
                                 "argumentos": e.get("entrada")})
        elif tipo == "reintento":
            reintentos += 1
        elif tipo == "terminacion":
            terminacion = e.get("motivo")
        elif tipo == "delegacion_salida" and (e.get("resultado") or {}).get("pieza"):
            # La pieza tal como la devolvió Marketing: los chequeos de la pieza miran esto,
            # no lo que el supervisor dice de ella
            piezas.append(e["resultado"]["pieza"])
    return {"herramientas": herramientas, "rondas_supervisor": rondas, "tokens": tokens,
            "reintentos": reintentos, "terminacion": terminacion, "piezas": piezas}


def reevaluar(etiqueta):
    """Vuelve a aplicar los chequeos actuales a una corrida guardada, sin llamar a Groq.

    Sirve cuando se corrige un chequeo: las dos corridas que se comparan quedan medidas igual."""
    from tests.casos_auditoria import CASOS
    for archivo in sorted((CARPETA / etiqueta).glob("*.json")):
        datos = json.loads(archivo.read_text(encoding="utf-8"))
        definiciones = {t[0]: t for t in CASOS[datos["caso"]]["turnos"]}
        for turno in datos["turnos"]:
            _, _, chequeos, revision = definiciones[turno["turno"]]
            turno.update(resumir_traza(turno["traza"]))
            turno["revision_manual"] = revision
            turno["chequeos"] = evaluar(turno, chequeos)
        archivo.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")


def evaluar(turno, chequeos):
    resultados = []
    for chequeo in chequeos:
        try:
            ok = bool(chequeo(turno))
        except Exception as error:  # un chequeo roto no corta la corrida
            ok = False
            print("   chequeo con error:", error)
        resultados.append({"chequeo": getattr(chequeo, "descripcion", "chequeo"), "ok": ok})
    return resultados


def correr_caso(caso_id, caso):
    from etapa1 import tools as marketing_tools
    from etapa2.agentes import responder

    historial, memoria, turnos = [], None, []
    with tempfile.TemporaryDirectory() as carpeta:
        copia = Path(carpeta) / "contenidos_aprobados.csv"
        shutil.copy2(marketing_tools.RUTA_HISTORIAL, copia)
        with patch.object(marketing_tools, "RUTA_HISTORIAL", copia):
            for turno_id, pregunta, chequeos, revision in caso["turnos"]:
                filas_antes = contar_filas(copia)
                inicio = time.perf_counter()
                resultado = responder(pregunta, historial=list(historial), memoria=memoria)
                segundos = time.perf_counter() - inicio
                filas_despues = contar_filas(copia)
                historial += [{"rol": "user", "contenido": pregunta},
                              {"rol": "assistant", "contenido": resultado["respuesta"]}]
                memoria = resultado.get("memoria")
                turno = {"turno": turno_id, "pregunta": pregunta, "respuesta": resultado["respuesta"],
                         "segundos": round(segundos, 1), "filas_csv_nuevas": filas_despues - filas_antes,
                         **resumir_traza(resultado.get("traza")), "revision_manual": revision}
                turno["chequeos"] = evaluar(turno, chequeos)
                turno["pasos"] = [p for p in resultado["detalle"]
                                  if not p["titulo"].startswith("Traza del turno")]
                turno["traza"] = resultado.get("traza")
                turnos.append(turno)
                bien = sum(c["ok"] for c in turno["chequeos"])
                print(f"  {turno_id}: {bien}/{len(turno['chequeos'])} chequeos · {turno['segundos']} s · "
                      f"{turno['tokens']} tokens · {turno['rondas_supervisor']} rondas · {turno['terminacion']}",
                      flush=True)
                # Un 429 que llega a la traza ya pasó los reintentos de la librería (max_retries=5):
                # es el cupo diario. Los especialistas lo atrapan y responden "Se agotó el cupo...".
                # El caso no se guarda, así se repite al volver a correr.
                texto_traza = json.dumps(resultado.get("traza") or [], ensure_ascii=False) + resultado["respuesta"]
                if any(m in texto_traza for m in ('"codigo_http": 429', "Se agotó el cupo", "cupo agotado")):
                    raise RuntimeError("Cupo de Groq agotado (429) durante el caso " + caso_id)
    return turnos


def version_git():
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=RAIZ,
                                capture_output=True, text=True).stdout.strip()
        sucio = subprocess.run(["git", "status", "--porcelain", "--", "etapa1", "etapa2", "common"],
                               cwd=RAIZ, capture_output=True, text=True).stdout.strip()
        return commit + (" + cambios sin commitear" if sucio else "")
    except OSError:
        return "desconocida"


def armar_resumen(etiqueta):
    from tests.casos_auditoria import CASOS
    carpeta = CARPETA / etiqueta
    filas, total_ok, total_chequeos, turnos_ok, turnos_total = [], 0, 0, 0, 0
    segundos, tokens, meta = [], [], {}
    for caso_id in CASOS:
        archivo = carpeta / f"{caso_id}.json"
        if not archivo.exists():
            filas.append(f"| {caso_id} | — | pendiente | | | | | |")
            continue
        datos = json.loads(archivo.read_text(encoding="utf-8"))
        meta = datos.get("meta", meta)
        for t in datos["turnos"]:
            ok = sum(c["ok"] for c in t["chequeos"])
            n = len(t["chequeos"])
            total_ok, total_chequeos = total_ok + ok, total_chequeos + n
            turnos_total += 1
            turnos_ok += ok == n
            segundos.append(t["segundos"])
            tokens.append(t["tokens"])
            fallados = "; ".join(c["chequeo"] for c in t["chequeos"] if not c["ok"])
            filas.append(f"| {caso_id} | {t['turno']} | {'✅' if ok == n else '❌'} {ok}/{n} | {t['segundos']} | "
                         f"{t['tokens']} | {t['rondas_supervisor']} | {t['terminacion']} | {fallados} |")
    lineas = [f"# Auditoría UI · corrida `{etiqueta}`", "",
              f"- Fecha: {meta.get('fecha', '?')} · modelo: {meta.get('modelo', '?')} · código: {meta.get('version', '?')}",
              f"- Turnos que pasan todos los chequeos: **{turnos_ok}/{turnos_total}** · chequeos: {total_ok}/{total_chequeos}",
              f"- Tiempo total: {sum(segundos):.0f} s · tokens: {sum(tokens):,}".replace(",", "."), "",
              "Los chequeos son automáticos. La columna 'revision_manual' de cada JSON dice qué evaluar a mano.", "",
              "| Caso | Turno | Chequeos | s | Tokens | Rondas sup. | Terminación | Fallan |",
              "|---|---|---|---|---|---|---|---|", *filas, ""]
    (carpeta / "resumen.md").write_text("\n".join(lineas), encoding="utf-8")
    return {"turnos_ok": turnos_ok, "turnos": turnos_total, "chequeos_ok": total_ok,
            "chequeos": total_chequeos, "segundos": round(sum(segundos)), "tokens": sum(tokens), **meta}


def registrar_corrida(etiqueta, resumen):
    registro = CARPETA / "REGISTRO.md"
    if not registro.exists():
        registro.write_text("# Registro de corridas de la auditoría de UI\n\n"
                            "Cada corrida: `python -m tests.correr_auditoria ETIQUETA`. Detalle en la carpeta de cada etiqueta.\n\n"
                            "| Fecha | Etiqueta | Modelo | Código | Turnos OK | Chequeos OK | Tiempo (s) | Tokens | Notas |\n"
                            "|---|---|---|---|---|---|---|---|---|\n", encoding="utf-8")
    texto = registro.read_text(encoding="utf-8")
    # Las notas escritas a mano en la última columna se conservan al rehacer la línea
    previa = next((l for l in texto.splitlines() if f"| {etiqueta} |" in l), "")
    notas = previa.rstrip().rstrip("|").rsplit("|", 1)[-1].strip() if previa else ""
    linea = (f"| {resumen.get('fecha', '?')} | {etiqueta} | {resumen.get('modelo', '?')} | {resumen.get('version', '?')} | "
             f"{resumen['turnos_ok']}/{resumen['turnos']} | {resumen['chequeos_ok']}/{resumen['chequeos']} | "
             f"{resumen['segundos']} | {resumen['tokens']} | {notas} |\n")
    # Una línea por etiqueta: si se completa una corrida cortada, se reemplaza su línea
    otras = [l for l in texto.splitlines(keepends=True) if f"| {etiqueta} |" not in l]
    registro.write_text("".join(otras) + linea, encoding="utf-8")


def main(argumentos):
    from tests.casos_auditoria import CASOS
    etiqueta, resto = argumentos[0], argumentos[1:]
    carpeta = CARPETA / etiqueta
    carpeta.mkdir(parents=True, exist_ok=True)
    if resto == ["--reevaluar"]:
        reevaluar(etiqueta)
    elif resto != ["--resumen"]:
        from common.config import MODELO
        from common.rag import precargar_modelo
        precargar_modelo()
        meta = {"fecha": datetime.now().strftime("%Y-%m-%d %H:%M"), "modelo": MODELO, "version": version_git()}
        elegidos = resto or [c for c in CASOS if not (carpeta / f"{c}.json").exists()]
        for caso_id in elegidos:
            print(f"== {caso_id} ({CASOS[caso_id]['origen']})", flush=True)
            try:
                turnos = correr_caso(caso_id, CASOS[caso_id])
            except RuntimeError as error:
                print("CORTE:", error, "· volvé a correr el mismo comando cuando se libere el cupo.")
                break
            (carpeta / f"{caso_id}.json").write_text(json.dumps(
                {"caso": caso_id, "origen": CASOS[caso_id]["origen"], "meta": meta, "turnos": turnos},
                ensure_ascii=False, indent=1), encoding="utf-8")
    resumen = armar_resumen(etiqueta)
    registrar_corrida(etiqueta, resumen)
    print(f"\nTurnos OK: {resumen['turnos_ok']}/{resumen['turnos']} · resumen en {carpeta / 'resumen.md'}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
