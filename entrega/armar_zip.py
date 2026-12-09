"""Arma el zip de la entrega a partir de lo que está en git (nunca .env, venv ni cachés).

Uso, desde la raíz del repo:
    python entrega/armar_zip.py                      # TP_IAGen_2026_FRANCO_APELLIDO.zip
    python entrega/armar_zip.py FRANCO APELLIDO2     # TP_IAGen_2026_FRANCO_APELLIDO2.zip

Qué lleva (consigna, sección 6, y la decisión anotada en CLAUDE.md):
- etapa1/ y etapa2/: cada una corre sola con `streamlit run main.py` desde su carpeta.
- common/ y datos/: las dos etapas los importan y los leen, por eso van en la raíz.
- contenidos_aprobados.csv también suelto en la raíz, porque la consigna lo pide como entregable aparte.
- El informe en PDF (informe/Informe_TP_Hornero.pdf): exportarlo antes desde Word.
- requirements.txt, .env.example y LEEME.txt para ponerlo en marcha.

Solo toma archivos versionados: commiteá antes de armarlo. Los cambios sin commitear avisan y no entran.
"""

import subprocess
import sys
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CARPETAS = ["etapa1", "etapa2", "common", "datos"]
SUELTOS = ["requirements.txt", ".env.example"]
CSV = "datos/etapa1/contenidos_aprobados.csv"
PDF = Path("informe/Informe_TP_Hornero.pdf")
# Notas internas entre nosotras: no son parte de la entrega.
EXCLUIDOS = {"etapa2/rrhh/HANDOFF.md", "etapa2/rrhh/HANDOFF_SOFI.md"}

LEEME = """TP Hornero: sistema multiagente (IA Generativa, UTDT 2026)

Contenido
- etapa1/: pipeline de Marketing (estratega -> redactor -> revisor, LangGraph).
- etapa2/: asistente único con supervisor y especialistas de Marketing, RRHH y Supply Chain.
- common/: código que usan las dos etapas (configuración del LLM, RAG, helpers).
- datos/: los CSV y PDF de la consigna. contenidos_aprobados.csv tiene las 8 filas originales
  más las piezas guardadas por el sistema con las consultas de prueba (también va suelto en la raíz).
- Informe_TP_Hornero.pdf: el informe.

Puesta en marcha (desde esta carpeta)
  python -m venv venv
  venv\\Scripts\\activate
  pip install -r requirements.txt
  copy .env.example .env      (y poner la GROQ_API_KEY)
  cd etapa1 && streamlit run main.py      (etapa 1)
  cd etapa2 && streamlit run main.py      (etapa 2)

Los índices FAISS, las bases SQLite y los modelos .joblib ya están generados dentro de cada etapa;
si se borran, se vuelven a armar solos (los modelos, con los scripts entrenar_*.py).
"""


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=RAIZ, capture_output=True, text=True,
                          encoding="utf-8", check=True).stdout


def main(apellidos: list[str]) -> Path:
    pendientes = git("status", "--porcelain", "--", *CARPETAS, *SUELTOS).strip()
    if pendientes:
        print("Aviso: hay cambios sin commitear que NO van a entrar al zip:\n" + pendientes)
    archivos = [a for a in git("ls-files", "--", *CARPETAS, *SUELTOS).splitlines()
                if a not in EXCLUIDOS]
    pdf = RAIZ / PDF
    if not pdf.exists():
        sys.exit(f"Falta {PDF}: exportá el informe a PDF desde Word y volvé a correr.")
    nombre = RAIZ / "entrega" / f"TP_IAGen_2026_{'_'.join(a.upper() for a in apellidos)}.zip"
    with zipfile.ZipFile(nombre, "w", zipfile.ZIP_DEFLATED) as z:
        for archivo in archivos:
            # El contenido commiteado, no el de la carpeta: así no se cuela un cambio a medio hacer.
            z.writestr(archivo, subprocess.run(["git", "show", f"HEAD:{archivo}"], cwd=RAIZ,
                                               capture_output=True, check=True).stdout)
        z.writestr("contenidos_aprobados.csv",
                   subprocess.run(["git", "show", f"HEAD:{CSV}"], cwd=RAIZ,
                                  capture_output=True, check=True).stdout)
        z.write(pdf, "Informe_TP_Hornero.pdf")
        z.writestr("LEEME.txt", LEEME)
    print(f"{nombre.name}: {len(archivos) + 3} archivos, {nombre.stat().st_size / 1e6:.1f} MB")
    return nombre


if __name__ == "__main__":
    main(sys.argv[1:] or ["FRANCO", "APELLIDO"])
