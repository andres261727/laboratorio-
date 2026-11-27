"""
BiolabMc - Portal web del laboratorio clínico (Versión Completa Final)
====================================================================
Un solo archivo (Flask + SQLite). Incluye:

- Dos formularios separados en Gestión de Usuarios:
  1. Crear usuario Paciente y generar/asignar contraseña por DNI.
  2. Crear usuario Admin / Personal (eligiendo rol Administrador o Trabajador/Staff
         y marcando qué roles/permisos darle).
- En cada paciente de la lista: ver/verificar su código de sede y darle visto bueno (✓),
    botón "Subir resultado" (PDF directo) y "Eliminar".
- Usuario inicial 'admin' con contraseña 'admin123' y acceso total a todo.
- Logo con la imagen original sin modificar ("Tu salud es nuestra prioridad").
- Método de pago Yape mostrado únicamente en Métodos de pago al finalizar en el carrito/pedido,
    con subida de captura de pago, y código único al elegir pagar en sede.
- Cinta inferior con comentarios de pacientes y botón cerrar, especialidades (Ginecología,
    Pediatría, Medicina General), sede única en Av. El Triunfo 478, Villa María del Triunfo
    con enlace directo a Google Maps, y Asistente IA multi-motor con guía hasta la cita.
"""
import json
import os
import re
import secrets
import sqlite3
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template,
                   request, send_from_directory, session, url_for)
from jinja2 import DictLoader
from werkzeug.security import check_password_hash, generate_password_hash

# --------------------------------------------------------------------------
# Configuración
# --------------------------------------------------------------------------
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
INSTANCE = os.path.join(BASE_DIR, "instance")
RESULT_DIR = os.path.join(INSTANCE, "resultados")
VOUCHER_DIR = os.path.join(INSTANCE, "comprobantes")
DB_PATH = os.path.join(INSTANCE, "biolabmc.db")
LOGO_FILENAME = "logo-biolabmc.jpg"
os.makedirs(RESULT_DIR, exist_ok=True)
os.makedirs(VOUCHER_DIR, exist_ok=True)

LIMA = timezone(timedelta(hours=-5))


def ahora():
    return datetime.now(LIMA)


def clave_secreta():
    env = os.environ.get("SECRET_KEY")
    if env:
        return env
    ruta = os.path.join(INSTANCE, "secret.key")
    if not os.path.exists(ruta):
        with open(ruta, "w") as f:
            f.write(secrets.token_hex(32))
    with open(ruta) as f:
        return f.read().strip()


app = Flask(__name__)
app.config.update(
    SECRET_KEY=clave_secreta(),
    MAX_CONTENT_LENGTH=10 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("PRODUCTION") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
)

# --------------------------------------------------------------------------
# Generador automático de guía clínica por servicio (editable en Admin)
# --------------------------------------------------------------------------
def generar_guia_clinica(nombre, categoria, indicaciones=""):
    nom_low = (nombre or "").lower()
    cat_low = (categoria or "").lower()

    if "hemograma" in nom_low or "cbc" in nom_low:
        return {
            "que_es": "El hemograma es un análisis de sangre que evalúa los glóbulos rojos, glóbulos blancos y plaquetas ayudando a detectar anemia, evaluar la respuesta inmunitaria frente a infecciones e identificar alteraciones de la coagulación sanguínea.",
            "para_que_sirve": "• Saber si se tiene anemia o hemoglobina baja.\n• Identificar signos de infección o inflamación mediante el recuento de leucocitos.\n• Evaluar el recuento de plaquetas, importante para la coagulación sanguínea.\n• Controlar el estado general en chequeos preventivos.\n• Revisar cómo reacciona el paciente a ciertos tratamientos médicos.",
            "cuando_hacerlo": "• Cansancio o debilidad sin razón clara.\n• Mareos, palidez o síntomas de anemia.\n• Fiebre, malestar o sospecha de infección.\n• Sangrado fácil o aparición de moretones.\n• Chequeos anuales de salud, preoperatorios o seguimiento de tratamientos.",
            "interpretacion": "Los valores pueden variar según la edad, sexo y estado de salud. De manera general:\n• Glóbulos rojos y hemoglobina bajos pueden indicar anemia.\n• Leucocitos altos pueden sugerir infección o inflamación; bajos pueden asociarse a defensas disminuidas.\n• Plaquetas muy altas o muy bajas pueden afectar la coagulación.\n• Un profesional de salud es quien debe brindar la interpretación final.",
            "tipo_muestra": "Sangre venosa",
            "preparacion": indicaciones or "No requiere ayuno obligatorio.",
            "condiciones": "Evitar esfuerzos físicos intensos previos a la toma de muestra e informar medicamentos actuales.",
        }

    if "glucosa" in nom_low:
        return {
            "que_es": "La prueba de glucosa mide la concentración de azúcar (glucosa) en sangre para evaluar el metabolismo energético y el control de la glicemia.",
            "para_que_sirve": "• Detectar prediabetes o diabetes mellitus.\n• Evaluar el control de glucosa en pacientes con tratamiento.\n• Investigar episodios de hipoglicemia o hiperglucemia.",
            "cuando_hacerlo": "• Sed excesiva, micción frecuente o pérdida de peso inexplicada.\n• Antecedentes familiares de diabetes o sobrepeso.\n• Controles preventivos o de seguimiento médico.",
            "interpretacion": "Los rangos de referencia dependen del tipo de ayuno y método analítico.\n• Valores elevados pueden sugerir hiperglucemia o alteración metabólica.\n• Valores bajos pueden indicar hipoglicemia.\n• Un profesional de salud es quien debe brindar la interpretación final.",
            "tipo_muestra": "Sangre venosa",
            "preparacion": indicaciones or "Ayuno estricto de 8 horas (solo agua pura).",
            "condiciones": "No consumir dulces, bebidas azucaradas ni alcohol en las horas previas y mantener tu rutina habitual.",
        }

    if "lipídico" in nom_low or "lipidico" in nom_low or "colesterol" in nom_low or "triglicéridos" in nom_low or "trigliceridos" in nom_low:
        return {
            "que_es": "Evalúa los lípidos circulantes en sangre (como colesterol total, HDL, LDL y triglicéridos) para estimar el riesgo cardiovascular y metabólico.",
            "para_que_sirve": "• Evaluar el riesgo cardiovascular y alteraciones de grasas en sangre.\n• Monitorear dietas o tratamientos hipolipemiantes.\n• Complementar chequeos preventivos integrales.",
            "cuando_hacerlo": "• Chequeos médicos preventivos periódicos.\n• Antecedentes familiares de problemas cardíacos, hipertensión o colesterol alto.\n• Control de tratamiento indicado por el médico.",
            "interpretacion": "Cada fracción lipídica cumple una función distinta en el organismo.\n• Alteraciones en LDL o triglicéridos suelen asociarse a mayor riesgo metabólico o cardiovascular.\n• Un profesional de salud es quien debe brindar la interpretación final.",
            "tipo_muestra": "Sangre venosa",
            "preparacion": indicaciones or "Ayuno de 10 a 12 horas (solo agua).",
            "condiciones": "Evitar comidas copiosas o grasas y bebidas alcohólicas al menos 24 horas antes del examen.",
        }

    if "orina" in nom_low:
        return {
            "que_es": "El examen completo de orina analiza las características físicas, químicas y microscópicas de la orina para evaluar la función renal y las vías urinarias.",
            "para_que_sirve": "• Detectar infecciones urinarias o inflamación renal.\n• Evaluar presencia de glucosa, proteínas, sangre o cristales.\n• Apoyar el control clínico general y prenatal.",
            "cuando_hacerlo": "• Ardor, molestia o frecuencia al orinar.\n• Cambios en el color o turbidez de la orina.\n• Chequeos preventivos o indicación médica.",
            "interpretacion": "La presencia de bacterias, leucocitos, hematíes o proteínas orienta hacia distintas condiciones.\n• Un profesional de salud es quien debe brindar la interpretación final.",
            "tipo_muestra": "Muestra de orina en frasco estéril",
            "preparacion": indicaciones or "Primera orina de la mañana en frasco estéril (chorro medio).",
            "condiciones": "Realizar higiene genital previa y entregar la muestra lo antes posible tras recolectarla.",
        }

    if "ginecolog" in cat_low or "ginecolog" in nom_low:
        return {
            "que_es": f"Servicio de consulta y evaluación especializada en {nombre}, orientado a la salud reproductiva y preventiva de la mujer.",
            "para_que_sirve": "• Realizar controles ginecológicos preventivos.\n• Evaluar síntomas, ciclo menstrual o molestias íntimas.\n• Solicitar y orientar exámenes complementarios o de laboratorio.",
            "cuando_hacerlo": "• Controles preventivos periódicos.\n• Molestias, cambios en el ciclo o consultas de orientación.\n• Seguimiento médico programado.",
            "interpretacion": "Cada hallazgo clínico se evalúa junto con la historia médica y exámenes complementarios.\n• Un profesional de salud es quien debe brindar la interpretación final.",
            "tipo_muestra": "Evaluación médica presencial / toma según indicación",
            "preparacion": indicaciones or "Acudir con DNI y traer exámenes previos si los tuviera.",
            "condiciones": "Informar fecha de última menstruación y tratamientos actuales al especialista.",
        }

    if "pediatr" in cat_low or "pediatr" in nom_low:
        return {
            "que_es": f"Atención médica especializada en {nombre} enfocada en la salud, crecimiento y bienestar de niños y adolescentes.",
            "para_que_sirve": "• Evaluar el estado general de salud y desarrollo.\n• Orientar ante fiebre, malestar, cuadros respiratorios o digestivos.\n• Indicar controles o análisis clínicos pediátricos si son necesarios.",
            "cuando_hacerlo": "• Controles de salud infantil o adolescente.\n• Síntomas agudos o dudas sobre alimentación y crecimiento.\n• Revisión de resultados o indicaciones médicas.",
            "interpretacion": "Los parámetros pediátricos varían según la edad y etapa de crecimiento.\n• Un profesional de salud es quien debe brindar la interpretación final.",
            "tipo_muestra": "Evaluación médica / muestra según indicación",
            "preparacion": indicaciones or "Acudir acompañado de padre, madre o apoderado con DNI y carnet/controles previos.",
            "condiciones": "Indicar si el menor presenta fiebre, alergias o está recibiendo algún medicamento.",
        }

    if "medicina general" in cat_low or "consulta" in nom_low:
        return {
            "que_es": f"Evaluación clínica integral en {nombre} para orientar diagnósticos, prevención y seguimiento de la salud.",
            "para_que_sirve": "• Evaluar síntomas generales o malestares frecuentes.\n• Interpretar análisis clínicos y orientar conductas preventivas.\n• Derivar a especialidad o exámenes adicionales cuando corresponda.",
            "cuando_hacerlo": "• Malestar general, controles preventivos o revisión de exámenes.\n• Seguimiento de condiciones crónicas o consulta médica inicial.",
            "interpretacion": "Los resultados se analizan de forma integral según el cuadro clínico del paciente.\n• Un profesional de salud es quien debe brindar la interpretación final.",
            "tipo_muestra": "Evaluación clínica / según indicación",
            "preparacion": indicaciones or "Acudir con DNI y resultados o recetas previas si los tuviera.",
            "condiciones": "Comentar síntomas actuales, alergias y medicamentos que esté tomando.",
        }

    return {
        "que_es": f"{nombre} es un servicio clínico del área de {categoria} realizado en BiolabMc con control de calidad.",
        "para_que_sirve": f"• Apoyar la evaluación preventiva o diagnóstica en {categoria}.\n• Entregar información útil para el seguimiento de tu salud.",
        "cuando_hacerlo": "• Por indicación médica o control preventivo personal.\n• Ante síntomas o seguimiento de un tratamiento.",
        "interpretacion": "Los valores o hallazgos deben evaluarse según el contexto clínico de cada paciente.\n• Un profesional de salud es quien debe brindar la interpretación final.",
        "tipo_muestra": "Sangre / Muestra clínica según el servicio",
        "preparacion": indicaciones or "Consultar requisitos específicos antes de la toma.",
        "condiciones": "Presentar DNI y seguir las indicaciones del personal de salud.",
    }


# --------------------------------------------------------------------------
# Base de datos
# --------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS usuarios(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  dni TEXT UNIQUE NOT NULL,
  nombre TEXT NOT NULL,
  email TEXT UNIQUE NOT NULL,
  telefono TEXT DEFAULT '',
  password_hash TEXT NOT NULL,
  rol TEXT NOT NULL DEFAULT 'paciente',      -- admin | staff | paciente
  permisos TEXT DEFAULT '',                  -- citas,resultados,descuentos,catalogo,config
  activo INTEGER NOT NULL DEFAULT 1,
  verificado INTEGER NOT NULL DEFAULT 0,
  creado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ajustes(clave TEXT PRIMARY KEY, valor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pruebas(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  nombre TEXT NOT NULL,
  categoria TEXT DEFAULT 'Análisis Clínicos',
  precio REAL NOT NULL DEFAULT 0,
  indicaciones TEXT DEFAULT '',
  que_es TEXT DEFAULT '',
  para_que_sirve TEXT DEFAULT '',
  cuando_hacerlo TEXT DEFAULT '',
  interpretacion TEXT DEFAULT '',
  tipo_muestra TEXT DEFAULT '',
  preparacion TEXT DEFAULT '',
  condiciones TEXT DEFAULT '',
  frecuente INTEGER NOT NULL DEFAULT 0,
  activo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS combos(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  titulo TEXT NOT NULL,
  descripcion TEXT DEFAULT '',
  precio REAL NOT NULL,
  precio_normal REAL DEFAULT 0,
  vigente_hasta TEXT DEFAULT '',
  activo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS medicos(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  nombre TEXT NOT NULL,
  especialidad TEXT NOT NULL,
  cmp TEXT DEFAULT '',
  sede TEXT DEFAULT '',
  horario TEXT DEFAULT '',
  descripcion TEXT DEFAULT '',
  activo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS sedes_info(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  nombre TEXT NOT NULL,
  direccion TEXT NOT NULL,
  distrito TEXT DEFAULT '',
  maps_url TEXT DEFAULT '',
  horario TEXT NOT NULL,
  servicios TEXT DEFAULT 'Análisis Clínicos,Ginecología,Pediatría,Medicina General',
  tiene_vacunacion INTEGER NOT NULL DEFAULT 0,
  tiene_domicilio INTEGER NOT NULL DEFAULT 1,
  tiene_estacionamiento INTEGER NOT NULL DEFAULT 0,
  activo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS testimonios(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  paciente_nombre TEXT NOT NULL,
  medico_nombre TEXT DEFAULT '',
  calificacion INTEGER NOT NULL DEFAULT 5,
  comentario TEXT NOT NULL,
  visible INTEGER NOT NULL DEFAULT 1,
  creado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS citas(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
  fecha TEXT NOT NULL, hora TEXT NOT NULL, sede TEXT NOT NULL,
  modalidad TEXT NOT NULL DEFAULT 'sede',    -- sede | domicilio
  direccion TEXT DEFAULT '', notas TEXT DEFAULT '',
  metodo_pago TEXT DEFAULT 'yape',           -- yape | sede
  codigo_sede TEXT DEFAULT '',
  yape_celular TEXT DEFAULT '', captura_pago TEXT DEFAULT '', estado_pago TEXT DEFAULT 'pendiente',
  subtotal REAL NOT NULL, descuento_pct REAL NOT NULL, descuento REAL NOT NULL, total REAL NOT NULL,
  estado TEXT NOT NULL DEFAULT 'pendiente',  -- pendiente | confirmada | atendida | cancelada
  creada TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cita_items(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cita_id INTEGER NOT NULL REFERENCES citas(id) ON DELETE CASCADE,
  tipo TEXT NOT NULL, nombre TEXT NOT NULL, precio REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS resultados(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
  titulo TEXT NOT NULL, archivo TEXT NOT NULL, subido TEXT NOT NULL, subido_por INTEGER
);
CREATE TABLE IF NOT EXISTS referidos(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  referente_id INTEGER NOT NULL REFERENCES usuarios(id),
  referido_id INTEGER NOT NULL REFERENCES usuarios(id),
  cita_id INTEGER REFERENCES citas(id) ON DELETE SET NULL,
  descuento_pct REAL NOT NULL DEFAULT 10.0,
  monto_descuento REAL NOT NULL DEFAULT 0.0,
  estado TEXT NOT NULL DEFAULT 'aplicado',
  creado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS descuentos_otorgados(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
  cita_id INTEGER REFERENCES citas(id) ON DELETE SET NULL,
  motivo TEXT NOT NULL,
  detalle TEXT DEFAULT '',
  porcentaje REAL NOT NULL DEFAULT 10.0,
  monto REAL NOT NULL DEFAULT 0.0,
  estado TEXT NOT NULL DEFAULT 'disponible',
  creado TEXT NOT NULL
);
"""

PERMISOS_CATALOGO = [
    ("citas", "Gestionar Citas, Códigos Sede y Capturas de Pago"),
    ("resultados", "Subir y consultar Resultados PDF"),
    ("descuentos", "Ver y otorgar Descuentos / Referidos / Comentarios"),
    ("catalogo", "Crear/editar/borrar Servicios, Guías Clínicas, Precios, Combos, Médicos y Sede"),
    ("config", "Editar Configuración y Datos del Laboratorio"),
]

MAPS_URL_DEFECTO = "https://maps.app.goo.gl/9JXgweMNMdH2MiHr8?g_st=aw"
DIRECCION_DEFECTO = "Av. El Triunfo 478, Villa María del Triunfo"

AJUSTES_DEFECTO = {
    "nombre_lab": "BiolabMc",
    "hero_titulo": "Tu salud en manos expertas, más cerca de lo que imaginas",
    "hero_sub": "Análisis clínicos, Ginecología, Pediatría y Medicina General en Av. El Triunfo 478, Villa María del Triunfo o a domicilio.",
    "frase_institucional": "«Tu salud es nuestra prioridad: detrás de cada muestra hay una vida y una decisión clínica que merece absoluta exactitud.»",
    "video_url": "",
    "descuento_web": "10",
    "descuento_referido": "10",
    "descuento_combos": "1",
    "anuncio_activo": "1",
    "anuncio_texto": "🔬 {descuento}% de descuento web + 10% por referido al pedir · Av. El Triunfo 478, Villa María del Triunfo",
    "celular_contacto": "949219125",
    "yape_numero": "949219125",
    "yape_titular": "BiolabMc",
    "maps_url": MAPS_URL_DEFECTO,
    "direccion_sede": DIRECCION_DEFECTO,
    "whatsapp": "51949219125",
    "facebook_url": "https://www.facebook.com/biolabmc",
    "email_contacto": "contacto@biolabmc.com",
    "sedes": "BiolabMc Villa María del Triunfo",
    "horario_texto": "Lunes a sábado: 06:30 – 19:30 hrs",
    "hora_inicio": "06:30",
    "hora_fin": "19:30",
    "dias_atencion": "0,1,2,3,4,5",
    "cupos_por_turno": "3",
    "dias_anticipacion": "45",
}

PRUEBAS_EJEMPLO = [
    ("Hemograma Completo Automatizado [CBC]", "Análisis Clínicos", 20, "No requiere ayuno obligatorio.", 1),
    ("Glucosa Basal en Ayunas", "Análisis Clínicos", 10, "Ayuno estricto de 8 horas.", 1),
    ("Perfil Lipídico Completo", "Análisis Clínicos", 35, "Ayuno de 12 horas.", 1),
    ("Examen Completo de Orina", "Análisis Clínicos", 8, "Primera orina de la mañana en frasco estéril.", 1),
    ("Perfil Tiroideo (T3, T4, TSH)", "Análisis Clínicos", 60, "Ayuno no obligatorio.", 1),
    ("Consulta y Control Ginecológico", "Ginecología", 40, "Acudir con DNI; si requiere prueba especial se indicará.", 1),
    ("Consulta y Control Pediátrico", "Pediatría", 40, "Traer tarjeta de control o carnet si dispone.", 1),
    ("Consulta de Medicina General", "Medicina General", 35, "Atención integral y evaluación de resultados.", 1),
]

MEDICOS_EJEMPLO = [
    ("Dra. Elena Mendoza Ríos", "Ginecología", "CMP 45812", "Av. El Triunfo 478, Villa María del Triunfo", "Lun-Sáb 08:00 - 14:00", "Atención ginecológica preventiva, control y orientación clínica."),
    ("Dr. Carlos Paredes Huamán", "Pediatría", "CMP 51904", "Av. El Triunfo 478, Villa María del Triunfo", "Lun-Sáb 09:00 - 15:00", "Control de salud infantil, crecimiento y orientación pediátrica."),
    ("Dra. Patricia Salazar Vargas", "Medicina General", "CMP 60231", "Av. El Triunfo 478, Villa María del Triunfo", "Lun-Sáb 07:30 - 19:00", "Evaluación médica general, chequeos preventivos e interpretación de análisis."),
]

SEDES_EJEMPLO = [
    ("BiolabMc Villa María del Triunfo", DIRECCION_DEFECTO, "Villa María del Triunfo", MAPS_URL_DEFECTO,
     "Lunes a sábado: 06:30 - 19:30 hrs", "Análisis Clínicos,Ginecología,Pediatría,Medicina General", 0, 1, 0),
]

TESTIMONIOS_EJEMPLO = [
    ("Lucía Quispe T.", "Dra. Elena Mendoza Ríos", 5, "Me fue excelente: la doctora de Ginecología me atendió con mucha calidez y paciencia."),
    ("Marco Antonio Silva", "Dr. Carlos Paredes Huamán", 5, "Muy buena atención pediátrica y rápida entrega de resultados en PDF."),
    ("Rosa Huamán C.", "Dra. Patricia Salazar Vargas", 5, "La doctora de Medicina General revisó mis análisis con claridad y el trato fue excelente."),
]


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def cerrar_db(_exc):
    c = g.pop("db", None)
    if c is not None:
        c.close()


def q(sql, args=(), one=False):
    cur = db().execute(sql, args)
    rows = cur.fetchall()
    return (rows[0] if rows else None) if one else rows


def ejecutar(sql, args=()):
    cur = db().execute(sql, args)
    db().commit()
    return cur.lastrowid


def ajustes():
    if "ajustes" not in g:
        g.ajustes = {r["clave"]: r["valor"] for r in q("SELECT * FROM ajustes")}
    return g.ajustes


def init_db():
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    cols_u = [r[1] for r in con.execute("PRAGMA table_info(usuarios)").fetchall()]
    if "permisos" not in cols_u:
        con.execute("ALTER TABLE usuarios ADD COLUMN permisos TEXT DEFAULT ''")

    cols_p = [r[1] for r in con.execute("PRAGMA table_info(pruebas)").fetchall()]
    for col, defn in [
        ("que_es", "TEXT DEFAULT ''"),
        ("para_que_sirve", "TEXT DEFAULT ''"),
        ("cuando_hacerlo", "TEXT DEFAULT ''"),
        ("interpretacion", "TEXT DEFAULT ''"),
        ("tipo_muestra", "TEXT DEFAULT ''"),
        ("preparacion", "TEXT DEFAULT ''"),
        ("condiciones", "TEXT DEFAULT ''"),
        ("frecuente", "INTEGER NOT NULL DEFAULT 0"),
    ]:
        if col not in cols_p:
            con.execute(f"ALTER TABLE pruebas ADD COLUMN {col} {defn}")

    cols_c = [r[1] for r in con.execute("PRAGMA table_info(citas)").fetchall()]
    for col, defn in [
        ("metodo_pago", "TEXT DEFAULT 'yape'"),
        ("codigo_sede", "TEXT DEFAULT ''"),
        ("yape_celular", "TEXT DEFAULT ''"),
        ("captura_pago", "TEXT DEFAULT ''"),
        ("estado_pago", "TEXT DEFAULT 'pendiente'"),
    ]:
        if col not in cols_c:
            con.execute(f"ALTER TABLE citas ADD COLUMN {col} {defn}")

    for k, v in AJUSTES_DEFECTO.items():
        con.execute("INSERT OR IGNORE INTO ajustes VALUES (?,?)", (k, v))

    if con.execute("SELECT COUNT(*) FROM pruebas").fetchone()[0] == 0:
        for nom, cat, pre, ind, frec in PRUEBAS_EJEMPLO:
            guia = generar_guia_clinica(nom, cat, ind)
            con.execute(
                """INSERT INTO pruebas(nombre,categoria,precio,indicaciones,que_es,para_que_sirve,
                   cuando_hacerlo,interpretacion,tipo_muestra,preparacion,condiciones,frecuente,activo)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1)""",
                (nom, cat, pre, ind, guia["que_es"], guia["para_que_sirve"], guia["cuando_hacerlo"],
                 guia["interpretacion"], guia["tipo_muestra"], guia["preparacion"], guia["condiciones"], frec)
            )
        con.execute(
            "INSERT INTO combos(titulo,descripcion,precio,precio_normal) VALUES (?,?,?,?)",
            ("Perfil Chequeo Preventivo Integral",
             "Hemograma automatizado + Glucosa basal + Perfil lipídico + Examen completo de orina", 60, 73)
        )
    else:
        for p in con.execute("SELECT id, nombre, categoria, indicaciones, que_es FROM pruebas").fetchall():
            if not (p[4] or "").strip():
                guia = generar_guia_clinica(p[1], p[2], p[3] or "")
                con.execute(
                    """UPDATE pruebas SET que_es=?, para_que_sirve=?, cuando_hacerlo=?,
                       interpretacion=?, tipo_muestra=?, preparacion=?, condiciones=? WHERE id=?""",
                    (guia["que_es"], guia["para_que_sirve"], guia["cuando_hacerlo"],
                     guia["interpretacion"], guia["tipo_muestra"], guia["preparacion"], guia["condiciones"], p[0])
                )

    if con.execute("SELECT COUNT(*) FROM medicos").fetchone()[0] == 0:
        con.executemany(
            "INSERT INTO medicos(nombre,especialidad,cmp,sede,horario,descripcion) VALUES (?,?,?,?,?,?)",
            MEDICOS_EJEMPLO
        )
    if con.execute("SELECT COUNT(*) FROM sedes_info").fetchone()[0] == 0:
        con.executemany(
            """INSERT INTO sedes_info(nombre,direccion,distrito,maps_url,horario,servicios,tiene_vacunacion,tiene_domicilio,tiene_estacionamiento)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            SEDES_EJEMPLO
        )
    if con.execute("SELECT COUNT(*) FROM testimonios").fetchone()[0] == 0:
        ahora_iso = ahora().isoformat()
        con.executemany(
            "INSERT INTO testimonios(paciente_nombre,medico_nombre,calificacion,comentario,visible,creado) VALUES (?,?,?,?,1,?)",
            [(t[0], t[1], t[2], t[3], ahora_iso) for t in TESTIMONIOS_EJEMPLO]
        )

    admin_row = con.execute("SELECT id FROM usuarios WHERE dni='admin' OR rol='admin' ORDER BY id LIMIT 1").fetchone()
    all_perms = "citas,resultados,descuentos,catalogo,config"
    if not admin_row:
        con.execute(
            "INSERT INTO usuarios(dni,nombre,email,password_hash,rol,permisos,verificado,creado) VALUES (?,?,?,?,?,?,?,?)",
            ("admin", "Administrador BiolabMc", "admin@biolabmc.com",
             generate_password_hash("admin123"), "admin", all_perms, 1, ahora().isoformat())
        )
    else:
        con.execute(
            "UPDATE usuarios SET dni='admin', email='admin@biolabmc.com', rol='admin', permisos=?, activo=1, verificado=1, password_hash=? WHERE id=?",
            (all_perms, generate_password_hash("admin123"), admin_row[0])
        )

    con.commit()
    con.close()


# --------------------------------------------------------------------------
# Seguridad: sesión, CSRF, permisos granulares, límite de intentos
# --------------------------------------------------------------------------
@app.before_request
def cargar_usuario():
    g.user = None
    uid = session.get("uid")
    if uid:
        u = q("SELECT * FROM usuarios WHERE id=? AND activo=1", (uid,), one=True)
        if u:
            g.user = u
        else:
            session.clear()


@app.before_request
def verificar_csrf():
    if request.method == "POST":
        if request.path == "/api/chat":
            tok = session.get("csrf", "")
            hdr = request.headers.get("X-CSRF-Token", "")
            if not tok or not secrets.compare_digest(tok, hdr):
                abort(400, "Sesión expirada. Recarga la página.")
            return
        tok = session.get("csrf")
        if not tok or not secrets.compare_digest(tok, request.form.get("csrf_token", "")):
            abort(400, "Formulario vencido o inválido. Recarga la página.")


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


@app.after_request
def cabeceras(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "same-origin"
    if g.get("user"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


def tiene_permiso(permiso):
    u = g.get("user")
    if not u:
        return False
    if u["rol"] == "admin":
        return True
    if u["rol"] != "staff":
        return False
    perms = [p.strip() for p in (u["permisos"] or "").split(",") if p.strip()]
    return permiso in perms


def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if not g.user:
            flash("Inicia sesión con tu DNI/usuario y clave para continuar.", "info")
            return redirect(url_for("login", next=request.path))
        return f(*a, **k)
    return w


def solo_admin(f):
    @wraps(f)
    @login_required
    def w(*a, **k):
        if g.user["rol"] != "admin":
            abort(403)
        return f(*a, **k)
    return w


def personal(f):
    @wraps(f)
    @login_required
    def w(*a, **k):
        if g.user["rol"] not in ("admin", "staff"):
            abort(403)
        return f(*a, **k)
    return w


def requiere_permiso(permiso):
    def deco(f):
        @wraps(f)
        @login_required
        def w(*a, **k):
            if not tiene_permiso(permiso):
                abort(403)
            return f(*a, **k)
        return w
    return deco


_intentos = {}


def bloqueado(clave):
    t = [x for x in _intentos.get(clave, []) if time.time() - x < 600]
    _intentos[clave] = t
    return len(t) >= 5


# --------------------------------------------------------------------------
# Utilidades y lógica
# --------------------------------------------------------------------------
RE_DNI = re.compile(r"^\d{8}$")
RE_MAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def dinero(v):
    return f"S/ {float(v or 0):,.2f}"


def cel_limpio(t):
    return re.sub(r"[^\d]", "", t or "")


def generar_clave_paciente():
    return f"BMC-{secrets.randbelow(90000) + 10000}"


def generar_codigo_sede():
    return f"BMC-SEDE-{secrets.randbelow(90000) + 10000}"


def youtube_embed(url):
    url = (url or "").strip()
    if not url:
        return ""
    m = re.search(r"(?:youtu\.be/|youtube\.com/(?:watch\?v=|embed/|shorts/))([A-Za-z0-9_-]{11})", url)
    if m:
        return f"https://www.youtube.com/embed/{m.group(1)}"
    return ""


def descuento_actual():
    try:
        return max(0.0, min(100.0, float(ajustes().get("descuento_web", 0))))
    except ValueError:
        return 0.0


def descuento_referido_pct():
    try:
        return max(0.0, min(100.0, float(ajustes().get("descuento_referido", 10))))
    except ValueError:
        return 10.0


def sedes_activas_db():
    return q("SELECT * FROM sedes_info WHERE activo=1 ORDER BY id")


def sedes_lista_nombres():
    rows = sedes_activas_db()
    if rows:
        return [r["nombre"] for r in rows]
    return [s.strip() for s in ajustes().get("sedes", "").splitlines() if s.strip()]


def combos_vigentes():
    hoy = ahora().date().isoformat()
    return q("SELECT * FROM combos WHERE activo=1 AND (vigente_hasta='' OR vigente_hasta>=?) ORDER BY id DESC", (hoy,))


def medicos_activos():
    return q("SELECT * FROM medicos WHERE activo=1 ORDER BY id")


def testimonios_visibles():
    return q("SELECT * FROM testimonios WHERE visible=1 ORDER BY id DESC LIMIT 50")


def paciente_atendido(usuario_id):
    if not usuario_id:
        return False
    row = q("SELECT 1 FROM citas WHERE usuario_id=? AND estado='atendida' LIMIT 1", (usuario_id,), one=True)
    return bool(row)


def validar_referido(dni_paciente, dni_referente, usuario_paciente_id=None):
    dni_ref = (dni_referente or "").strip()
    dni_pac = (dni_paciente or "").strip()
    if not dni_ref:
        return None, None
    if not RE_DNI.match(dni_ref):
        return None, "El DNI de la persona que refiere debe tener 8 dígitos."
    if dni_pac and dni_ref == dni_pac:
        return None, "No puedes usar tu propio DNI como referido."
    ref_user = q("SELECT * FROM usuarios WHERE dni=? AND activo=1", (dni_ref,), one=True)
    if not ref_user:
        return None, "No encontramos a un paciente registrado con el DNI del referente."
    if usuario_paciente_id and ref_user["id"] == usuario_paciente_id:
        return None, "No puedes usar tu propio DNI como referido."
    if not paciente_atendido(ref_user["id"]):
        return None, "El DNI ingresado como referente aún no registra una atención completada en el laboratorio."
    return ref_user, None


def horarios_disponibles(fecha_str, sede):
    s = ajustes()
    try:
        d = datetime.strptime(fecha_str, "%Y-%m-%d").date()
    except ValueError:
        return []
    hoy = ahora().date()
    if d < hoy or d > hoy + timedelta(days=int(s["dias_anticipacion"])):
        return []
    if str(d.weekday()) not in s["dias_atencion"].split(","):
        return []
    ocupados = {r["hora"]: r["n"] for r in q(
        "SELECT hora, COUNT(*) n FROM citas WHERE fecha=? AND sede=? AND estado IN ('pendiente','confirmada') GROUP BY hora",
        (fecha_str, sede))}
    t = datetime.strptime(s["hora_inicio"], "%H:%M")
    fin = datetime.strptime(s["hora_fin"], "%H:%M")
    cupos = int(s["cupos_por_turno"])
    salida = []
    while t <= fin:
        h = t.strftime("%H:%M")
        pasado = d == hoy and h <= ahora().strftime("%H:%M")
        if not pasado and ocupados.get(h, 0) < cupos:
            salida.append(h)
        t += timedelta(minutes=30)
    return salida


def guardar_captura_pago(archivo):
    if not archivo or not archivo.filename:
        return ""
    ext = os.path.splitext(archivo.filename.lower())[1]
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".pdf"):
        return None
    nombre = f"{uuid.uuid4().hex}{ext}"
    archivo.save(os.path.join(VOUCHER_DIR, nombre))
    return nombre


def guardar_resultado_pdf_usuario(paciente_id, titulo, archivo, subido_por_id):
    if not archivo or not archivo.filename or not archivo.filename.lower().endswith(".pdf"):
        return False, "Debes seleccionar un archivo en formato PDF."
    cabecera = archivo.stream.read(5)
    archivo.stream.seek(0)
    if cabecera != b"%PDF-":
        return False, "El archivo seleccionado no es un PDF válido."
    nombre = f"{uuid.uuid4().hex}.pdf"
    archivo.save(os.path.join(RESULT_DIR, nombre))
    ejecutar("UPDATE usuarios SET verificado=1 WHERE id=?", (paciente_id,))
    ejecutar("INSERT INTO resultados(usuario_id,titulo,archivo,subido,subido_por) VALUES (?,?,?,?,?)",
             (paciente_id, titulo.strip() or "Resultados de laboratorio", nombre, ahora().isoformat(), subido_por_id))
    return True, "Resultado PDF subido y habilitado para el paciente."


@app.context_processor
def inyectar():
    s = ajustes()
    sedes_db = sedes_activas_db()
    sede_pri = sedes_db[0] if sedes_db else None
    cel_main = s.get("celular_contacto") or s.get("yape_numero") or "949219125"
    yape_num = s.get("yape_numero") or cel_main
    maps_link = (sede_pri["maps_url"] if sede_pri and sede_pri["maps_url"] else s.get("maps_url") or MAPS_URL_DEFECTO)
    dir_sede = (sede_pri["direccion"] if sede_pri and sede_pri["direccion"] else s.get("direccion_sede") or DIRECCION_DEFECTO)
    return dict(
        csrf_token=csrf_token,
        S=s,
        user=g.get("user"),
        tiene_permiso=tiene_permiso,
        PERMISOS_CATALOGO=PERMISOS_CATALOGO,
        descuento=descuento_actual(),
        descuento_ref=descuento_referido_pct(),
        anuncio=s["anuncio_texto"].replace("{descuento}", f"{descuento_actual():g}") if s["anuncio_activo"] == "1" else "",
        cel_contacto=cel_main,
        cel_uri=cel_limpio(cel_main),
        yape_numero=yape_num,
        maps_url=maps_link,
        dir_sede=dir_sede,
        yt_embed=youtube_embed(s.get("video_url", "")),
        sedes_nombres=sedes_lista_nombres(),
        sedes_db=sedes_db,
        medicos_lista=medicos_activos(),
        testimonios_lista=testimonios_visibles(),
    )


app.jinja_env.filters["money"] = dinero
app.jinja_env.filters["urlencode"] = lambda v: urllib.parse.quote(str(v or ""))


@app.route(f"/{LOGO_FILENAME}")
def logo_imagen_original():
    for cand in (
        os.path.join(BASE_DIR, LOGO_FILENAME),
        os.path.join(BASE_DIR, "static", LOGO_FILENAME),
        os.path.join(INSTANCE, LOGO_FILENAME),
    ):
        if os.path.isfile(cand):
            return send_from_directory(os.path.dirname(cand), os.path.basename(cand))
    abort(404)


# --------------------------------------------------------------------------
# Asistente IA Multi-Motor con Flujo Guiado hasta la Cita
# --------------------------------------------------------------------------
def _construir_contexto_lab(s, pruebas, combos, medicos, desc, desc_ref, cel, yape_num, dir_sede):
    catalogo_txt = "\n".join(
        f"- {p['nombre']} [{p['categoria']}]: S/ {p['precio']:.2f}. Preparación: {p['preparacion'] or p['indicaciones'] or 'Consultar'}"
        for p in pruebas
    )
    combos_txt = "\n".join(
        f"- Perfil {c['titulo']}: S/ {c['precio']:.2f} ({c['descripcion']})"
        for c in combos
    )
    medicos_txt = "\n".join(
        f"- {m['nombre']} ({m['especialidad']}): {m['horario']}"
        for m in medicos
    )
    return (
        f"Eres el Asistente Virtual de {s['nombre_lab']} (Laboratorio Clínico y Especialidades). "
        f"Responde siempre en español con claridad, empatía y precisión.\n"
        f"Reglas clínicas y de flujo:\n"
        f"1. Si preguntan por costos, precios, tarifas, cuánto cuesta/sale o qué servicios ofrecen, muestra claramente los precios y servicios reales de {s['nombre_lab']}.\n"
        f"2. Si el usuario menciona síntomas, un examen o quiere agendar, orienta de forma clara (sin dar diagnósticos médicos definitivos) y guía paso a paso hasta agendar su cita en 'Pedir / Agendar' (/cita/nueva), mencionando fecha/hora, sede o domicilio, descuentos ({desc:g}% web / {desc_ref:g}% referido válido) y métodos de pago (Yape al {yape_num} con captura o pago en sede con código único).\n"
        f"3. Sede única: {dir_sede} | Horario: {s['horario_texto']} | Celular: {cel}.\n"
        f"Médicos y especialidades:\n{medicos_txt}\n"
        f"Perfiles:\n{combos_txt or 'Ninguno'}\n"
        f"Servicios y análisis:\n{catalogo_txt}\n"
    )


def _llamar_gemini(contexto, mensaje, historial):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return ""
    hist_txt = "\n".join(
        f"{'Paciente' if h.get('role') == 'user' else 'Asistente'}: {str(h.get('text', ''))[:260]}"
        for h in (historial or [])[-6:]
    )
    prompt = f"{contexto}\n\nConversación reciente:\n{hist_txt}\n\nPaciente: {mensaje}\nAsistente:"
    for modelo in ("gemini-2.5-flash", "gemini-2.0-flash"):
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent?key={api_key}"
            payload = json.dumps({
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.35, "maxOutputTokens": 450}
            }).encode("utf-8")
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                txt = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                if txt:
                    return txt
        except Exception:
            continue
    return ""


def _llamar_groq(contexto, mensaje, historial):
    groq_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not groq_key:
        return ""
    msgs = [{"role": "system", "content": contexto}]
    for h in (historial or [])[-6:]:
        role = "user" if h.get("role") == "user" else "assistant"
        msgs.append({"role": role, "content": str(h.get("text", ""))[:300]})
    msgs.append({"role": "user", "content": mensaje})
    try:
        req = urllib.request.Request(
            "https://api.groq.com/openai/v1/chat/completions",
            data=json.dumps({
                "model": "llama-3.3-70b-versatile",
                "messages": msgs,
                "temperature": 0.35,
                "max_tokens": 450,
            }).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {groq_key}",
            },
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            txt = data["choices"][0]["message"]["content"].strip()
            if txt:
                return txt
    except Exception:
        pass
    return ""


def _llamar_deepseek(contexto, mensaje, historial):
    ds_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not ds_key:
        return ""
    msgs = [{"role": "system", "content": contexto}]
    for h in (historial or [])[-6:]:
        role = "user" if h.get("role") == "user" else "assistant"
        msgs.append({"role": role, "content": str(h.get("text", ""))[:300]})
    msgs.append({"role": "user", "content": mensaje})
    try:
        req = urllib.request.Request(
            "https://api.deepseek.com/chat/completions",
            data=json.dumps({
                "model": "deepseek-chat",
                "messages": msgs,
                "temperature": 0.35,
                "max_tokens": 450,
            }).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {ds_key}",
            },
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            txt = data["choices"][0]["message"]["content"].strip()
            if txt:
                return txt
    except Exception:
        pass
    return ""


def _motor_local_inteligente(mensaje, s, pruebas, combos, medicos, desc, desc_ref, cel, yape_num, dir_sede):
    msg_low = re.sub(r"\s+", " ", (mensaje or "").lower().strip())

    # 1. Costos, precios, tarifas o servicios ofrecidos
    if any(w in msg_low for w in (
        "costo", "costos", "precio", "precios", "tarifa", "tarifas",
        "cuanto cuesta", "cuánto cuesta", "cuanto sale", "cuánto sale",
        "cuanto vale", "cuánto vale", "que servicios", "qué servicios",
        "servicios ofrece", "servicios ofrecen", "servicios tienen",
        "que examenes", "qué exámenes", "que analisis", "qué análisis",
        "catalogo", "catálogo", "lista de servicios"
    )):
        lineas = [f"• {p['nombre']}: S/ {p['precio']:.2f}" for p in pruebas[:8]]
        for c in combos[:3]:
            lineas.append(f"• {c['titulo']} (Perfil): S/ {c['precio']:.2f}")
        promo = []
        if desc > 0:
            promo.append(f"{desc:g}% de descuento web")
        if desc_ref > 0:
            promo.append(f"{desc_ref:g}% adicional por referido válido")
        promo_txt = f"\n🎁 Beneficios al pedir: {' + '.join(promo)}." if promo else ""
        return (
            f"Costos y servicios en {s['nombre_lab']}:\n"
            + "\n".join(lineas)
            + promo_txt
            + "\n\nSi deseas reservar tu atención en sede o a domicilio, haz clic en «Pedir / Agendar cita» para elegir fecha y hora."
        ), False

    # 2. Especialidades y médicos
    if any(w in msg_low for w in ("medico", "médico", "doctora", "doctor", "especialidad", "ginecolog", "pediatr", "medicina general")):
        lista_m = "\n".join(f"• {m['nombre']} — {m['especialidad']} ({m['horario']})" for m in medicos)
        return (
            f"Especialidades y médicos en {s['nombre_lab']} ({dir_sede}):\n"
            f"{lista_m}\n\nPara reservar tu consulta o análisis, entra a «Pedir / Agendar cita» y selecciona fecha y turno."
        ), False

    # 3. Cómo llegar al agendamiento / cita paso a paso
    if any(w in msg_low for w in ("cita", "agendar", "reservar", "pedir", "turno", "como me atiendo", "cómo me atiendo", "paso a paso")):
        return (
            f"Pasos para agendar tu cita en {s['nombre_lab']}:\n"
            f"1. Pulsa «Pedir / Agendar cita» (o agrega servicios al carrito).\n"
            f"2. Elige atención en sede ({dir_sede}) o a domicilio, fecha, hora y médico/análisis.\n"
            f"3. Aplica tu descuento web ({desc:g}%) o de referido ({desc_ref:g}% con DNI de paciente atendido).\n"
            f"4. Al finalizar elige pagar con Yape (al {yape_num} con captura) o pagar en sede (recibirás un código único)."
        ), False

    # 4. Pagos, Yape o código en sede
    if any(w in msg_low for w in ("pago", "pagar", "codigo", "código", "sede", "captura", "yape", "celular", "numero", "número", "asesor", "whatsapp", "wsp", "contacto")):
        return (
            f"📱 Celular de contacto {s['nombre_lab']}: {cel}\n"
            f"Al finalizar tu pedido puedes elegir:\n"
            f"• Pagar con Yape al {yape_num} y subir tu captura para validación.\n"
            f"• Pagar en sede en {dir_sede}, donde recibirás un código único para verificar y pagar el monto.\n"
            f"Validaremos tu pago y nuestro laboratorio se comunicará contigo."
        ), True

    # 5. Referidos y descuentos
    if any(w in msg_low for w in ("referido", "referir", "recomendo", "recomendó", "descuento", "promo", "promocion", "promoción")):
        return (
            f"🎁 Al pedir tu cita puedes ingresar el DNI de un paciente atendido para obtener {desc_ref:g}% de descuento por referido, además de tu {desc:g}% de descuento web."
        ), False

    # 6. Ubicación y horarios
    if any(w in msg_low for w in ("ubicacion", "ubicación", "direccion", "dirección", "triunfo", "maps", "donde queda", "dónde queda", "horario", "hora", "atienden")):
        return (
            f"📍 Sede única: {dir_sede}\n"
            f"🕒 Horario: {s['horario_texto']}\n"
            f"Puedes ver la ubicación en Google Maps o agendar tu cita directamente desde la web."
        ), False

    # 7. Resultados PDF y contraseña
    if any(w in msg_low for w in ("clave", "contraseña", "password", "cuenta", "resultados", "pdf", "descargar", "informe")):
        return (
            "Para descargar tus informes PDF entra a «Resultados» con tu DNI y la contraseña generada o asignada a tu cuenta."
        ), False

    # 8. Búsqueda de un servicio/análisis/síntoma específico
    palabras = [w for w in re.findall(r"[a-záéíóúñ]{3,}", msg_low)
                if w not in ("cuanto", "cuánto", "cuesta", "vale", "precio", "examen", "prueba", "analisis", "análisis",
                            "para", "quiero", "hacerme", "saber", "necesito", "ayuno", "requisitos", "ofrece", "servicio",
                            "servicios", "tiene", "tienen", "como", "cómo", "me", "una", "uno", "los", "las", "del", "por",
                            "cuales", "cuáles", "son", "costo", "costos")]
    encontradas = [p for p in pruebas if any(w in f"{p['nombre']} {p['categoria']} {p['indicaciones']}".lower() for w in palabras)]
    if encontradas:
        detalles = []
        for p in encontradas[:4]:
            prep = p["preparacion"] or p["indicaciones"] or "Consultar preparación"
            detalles.append(f"• {p['nombre']}: S/ {p['precio']:.2f} ({prep})")
        return (
            f"En {s['nombre_lab']} contamos con estas opciones:\n"
            + "\n".join(detalles)
            + "\n\n¿Deseas reservarlo? Entra a «Pedir / Agendar cita» para elegir fecha, hora y método de pago."
        ), False

    return (
        f"Puedo indicarte los costos y servicios de {s['nombre_lab']} (Análisis Clínicos, Ginecología, Pediatría y Medicina General), preparación, ubicación en {dir_sede} o cómo agendar tu cita. ¿Qué examen o consulta buscas?",
        False
    )


def responder_chat_ia(mensaje, historial=None):
    s = ajustes()
    pruebas = q("SELECT nombre, categoria, precio, indicaciones, preparacion FROM pruebas WHERE activo=1 ORDER BY nombre")
    combos = combos_vigentes()
    medicos = medicos_activos()
    desc = descuento_actual()
    desc_ref = descuento_referido_pct()
    cel = s.get("celular_contacto") or s.get("yape_numero") or "949219125"
    yape_num = s.get("yape_numero") or cel
    dir_sede = s.get("direccion_sede") or DIRECCION_DEFECTO

    msg_low = re.sub(r"\s+", " ", (mensaje or "").lower().strip())
    mostrar_asesor = any(w in msg_low for w in ("pago", "pagar", "captura", "celular", "numero", "número", "asesor", "whatsapp", "wsp", "contacto"))

    contexto = _construir_contexto_lab(s, pruebas, combos, medicos, desc, desc_ref, cel, yape_num, dir_sede)

    for motor_fn in (_llamar_gemini, _llamar_groq, _llamar_deepseek):
        txt = motor_fn(contexto, mensaje, historial)
        if txt:
            return txt, mostrar_asesor

    return _motor_local_inteligente(mensaje, s, pruebas, combos, medicos, desc, desc_ref, cel, yape_num, dir_sede)


# --------------------------------------------------------------------------
# Rutas públicas
# --------------------------------------------------------------------------
@app.route("/")
def index():
    frecuentes = q("SELECT * FROM pruebas WHERE activo=1 AND frecuente=1 ORDER BY id LIMIT 6")
    if not frecuentes:
        frecuentes = q("SELECT * FROM pruebas WHERE activo=1 ORDER BY id LIMIT 6")
    return render_template("index.html", combos=combos_vigentes(), pruebas=frecuentes)


@app.route("/servicio/<int:pid>")
def servicio_detalle(pid):
    p = q("SELECT * FROM pruebas WHERE id=? AND activo=1", (pid,), one=True)
    if not p:
        abort(404)
    guia_auto = generar_guia_clinica(p["nombre"], p["categoria"], p["indicaciones"] or "")
    detalle = {
        "que_es": (p["que_es"] or "").strip() or guia_auto["que_es"],
        "para_que_sirve": (p["para_que_sirve"] or "").strip() or guia_auto["para_que_sirve"],
        "cuando_hacerlo": (p["cuando_hacerlo"] or "").strip() or guia_auto["cuando_hacerlo"],
        "interpretacion": (p["interpretacion"] or "").strip() or guia_auto["interpretacion"],
        "tipo_muestra": (p["tipo_muestra"] or "").strip() or guia_auto["tipo_muestra"],
        "preparacion": (p["preparacion"] or "").strip() or guia_auto["preparacion"],
        "condiciones": (p["condiciones"] or "").strip() or guia_auto["condiciones"],
    }
    return render_template("servicio_detalle.html", p=p, d=detalle)


@app.route("/medicos")
def medicos_page():
    esp = request.args.get("esp", "").strip()
    if esp:
        rows = q("SELECT * FROM medicos WHERE activo=1 AND especialidad LIKE ? ORDER BY id", (f"%{esp}%",))
    else:
        rows = q("SELECT * FROM medicos WHERE activo=1 ORDER BY id")
    especialidades = ["Ginecología", "Pediatría", "Medicina General"]
    extras = [r["especialidad"] for r in q("SELECT DISTINCT especialidad FROM medicos WHERE activo=1") if r["especialidad"] not in especialidades]
    return render_template("medicos.html", medicos=rows, especialidades=especialidades + extras, esp=esp)


@app.route("/referencias", methods=["GET", "POST"])
def referencias_page():
    if request.method == "POST":
        f = request.form
        nombre_pac = (f.get("paciente_nombre") or "").strip()
        medico_nom = (f.get("medico_nombre") or "").strip()
        comentario = (f.get("comentario") or "").strip()
        try:
            cal = int(f.get("calificacion", "5"))
            if cal < 1 or cal > 5:
                cal = 5
        except ValueError:
            cal = 5

        if len(nombre_pac) < 2:
            flash("Escribe tu nombre o iniciales para publicar tu comentario.", "error")
        elif len(comentario) < 6:
            flash("Escribe un comentario contando cómo te fue o cómo fueron los médicos contigo.", "error")
        else:
            ejecutar(
                """INSERT INTO testimonios(paciente_nombre,medico_nombre,calificacion,comentario,visible,creado)
                   VALUES (?,?,?,?,1,?)""",
                (nombre_pac[:80], medico_nom[:100], cal, comentario[:600], ahora().isoformat())
            )
            flash("¡Gracias por compartir tu experiencia y cómo fueron los médicos contigo!", "ok")
        return redirect(url_for("referencias_page"))

    return render_template("referencias.html")


@app.route("/servicios")
@app.route("/pruebas")
def catalogo():
    texto = request.args.get("q", "").strip()
    cat = request.args.get("cat", "").strip()
    sql = "SELECT * FROM pruebas WHERE activo=1"
    args = []
    if texto:
        sql += " AND (nombre LIKE ? OR categoria LIKE ? OR indicaciones LIKE ?)"
        args.extend([f"%{texto}%", f"%{texto}%", f"%{texto}%"])
    if cat:
        sql += " AND categoria LIKE ?"
        args.append(f"%{cat}%")
    sql += " ORDER BY categoria, nombre"
    rows = q(sql, args)
    categorias = ["Análisis Clínicos", "Ginecología", "Pediatría", "Medicina General"]
    extras = [r["categoria"] for r in q("SELECT DISTINCT categoria FROM pruebas WHERE activo=1") if r["categoria"] not in categorias]
    return render_template("catalogo.html", pruebas=rows, combos=combos_vigentes(),
                           texto=texto, cat=cat, categorias=categorias + extras)


@app.route("/domicilio")
def domicilio():
    pruebas = q("SELECT * FROM pruebas WHERE activo=1 ORDER BY frecuente DESC, nombre LIMIT 8")
    return render_template("domicilio.html", combos=combos_vigentes(), pruebas=pruebas)


@app.route("/sedes")
def sedes_page():
    return render_template("sedes.html")


@app.route("/api/chat", methods=["POST"])
def api_chat():
    data = request.get_json(silent=True) or {}
    mensaje = str(data.get("mensaje", "")).strip()[:500]
    historial_raw = data.get("historial")
    historial = historial_raw if isinstance(historial_raw, list) else []
    if not mensaje:
        return jsonify({"respuesta": "Escribe tu consulta y con gusto te ayudo.", "mostrar_asesor": False, "mostrar_cita": True})
    respuesta, mostrar_asesor = responder_chat_ia(mensaje, historial)
    return jsonify({"respuesta": respuesta, "mostrar_asesor": mostrar_asesor, "mostrar_cita": True})


@app.route("/api/validar-referido")
def api_validar_referido():
    dni_pac = request.args.get("dni_paciente", "").strip()
    dni_ref = request.args.get("dni_referente", "").strip()
    if not dni_ref:
        return jsonify({"valido": False, "mensaje": ""})
    uid_pac = g.user["id"] if g.user else None
    ref_user, err = validar_referido(dni_pac, dni_ref, uid_pac)
    if err:
        return jsonify({"valido": False, "mensaje": err})
    return jsonify({
        "valido": True,
        "porcentaje": descuento_referido_pct(),
        "mensaje": f"Referido válido: {ref_user['nombre']} (DNI {ref_user['dni']}) registra atención previa. Se aplicará {descuento_referido_pct():g}% de descuento."
    })


@app.route("/login", methods=["GET", "POST"])
def login():
    modo = request.args.get("modo", "paciente")
    if request.method == "POST":
        ident = request.form.get("ident", "").strip().lower()
        clave_rl = (request.remote_addr, ident)
        if bloqueado(clave_rl):
            flash("Demasiados intentos fallidos. Espera 10 minutos.", "error")
            return render_template("login.html", modo=modo)
        u = q("SELECT * FROM usuarios WHERE (lower(dni)=? OR lower(email)=?) AND activo=1", (ident, ident), one=True)
        if u and check_password_hash(u["password_hash"], request.form.get("password", "")):
            _intentos.pop(clave_rl, None)
            session.clear()
            session.permanent = True
            session["uid"] = u["id"]
            nxt = request.args.get("next", "")
            if not nxt.startswith("/") or nxt.startswith("//"):
                nxt = url_for("admin_inicio") if u["rol"] in ("admin", "staff") else url_for("panel")
            return redirect(nxt)
        _intentos.setdefault(clave_rl, []).append(time.time())
        flash("Usuario/DNI o contraseña incorrectos.", "error")
    return render_template("login.html", modo=modo)


@app.route("/salir", methods=["POST"])
def salir():
    session.clear()
    return redirect(url_for("index"))


@app.route("/cuenta", methods=["GET", "POST"])
@login_required
def cuenta():
    if request.method == "POST":
        if not check_password_hash(g.user["password_hash"], request.form.get("actual", "")):
            flash("La contraseña actual no es correcta.", "error")
        elif len(request.form.get("nueva", "")) < 6:
            flash("La nueva contraseña debe tener al menos 6 caracteres.", "error")
        else:
            ejecutar("UPDATE usuarios SET password_hash=? WHERE id=?",
                     (generate_password_hash(request.form["nueva"]), g.user["id"]))
            flash("Contraseña actualizada.", "ok")
    return render_template("cuenta.html")


# --------------------------------------------------------------------------
# Paciente (Resultados y Citas)
# --------------------------------------------------------------------------
@app.route("/paciente")
@login_required
def panel():
    citas = q("SELECT * FROM citas WHERE usuario_id=? ORDER BY fecha DESC, hora DESC", (g.user["id"],))
    res = q("SELECT * FROM resultados WHERE usuario_id=? ORDER BY id DESC", (g.user["id"],))
    descs = q("SELECT * FROM descuentos_otorgados WHERE usuario_id=? ORDER BY id DESC", (g.user["id"],))
    return render_template("panel.html", citas=citas, resultados=res, descuentos_lista=descs)


@app.route("/resultado/<int:rid>/descargar")
@login_required
def descargar(rid):
    r = q("SELECT * FROM resultados WHERE id=?", (rid,), one=True)
    if not r:
        abort(404)
    es_personal = g.user["rol"] in ("admin", "staff")
    dueno = r["usuario_id"] == g.user["id"] and g.user["verificado"]
    if not (es_personal or dueno):
        abort(403)
    return send_from_directory(RESULT_DIR, r["archivo"], as_attachment=True,
                               download_name=f"BiolabMc-resultado-{rid}.pdf")


@app.route("/comprobante/<int:cid>")
@login_required
def ver_comprobante(cid):
    c = q("SELECT * FROM citas WHERE id=?", (cid,), one=True)
    if not c or not c["captura_pago"]:
        abort(404)
    if c["usuario_id"] != g.user["id"] and g.user["rol"] not in ("admin", "staff"):
        abort(403)
    return send_from_directory(VOUCHER_DIR, c["captura_pago"])


@app.route("/api/horarios")
def api_horarios():
    return jsonify(horarios_disponibles(request.args.get("fecha", ""), request.args.get("sede", "")))


@app.route("/cita/nueva", methods=["GET", "POST"])
def cita_nueva():
    pruebas = q("SELECT * FROM pruebas WHERE activo=1 ORDER BY categoria,nombre")
    combos = combos_vigentes()
    sedes_nom = sedes_lista_nombres()
    pre_sede = request.args.get("sede") or (sedes_nom[0] if sedes_nom else "")
    pre_mod = request.args.get("modalidad", "sede")
    pre_ref = request.args.get("ref", "")
    pre_medico = request.args.get("medico", "")
    pre_p = [x for x in request.args.get("p", "").split(",") if x.isdigit()]
    pre_c = [x for x in request.args.get("c", "").split(",") if x.isdigit()]

    if request.method == "POST":
        f = request.form
        fecha, hora = f.get("fecha", ""), f.get("hora", "")
        sede = f.get("sede") or (sedes_nom[0] if sedes_nom else "")
        modalidad = "domicilio" if f.get("modalidad") == "domicilio" else "sede"
        dni_referente = f.get("dni_referente", "").strip()
        medico_sel = f.get("medico", "").strip()
        metodo_pago = "sede" if f.get("metodo_pago") == "sede" else "yape"
        yape_cel = f.get("yape_celular", "").strip()
        archivo_cap = request.files.get("captura_pago")
        notas_txt = f.get("notas", "").strip()
        if medico_sel and f"Médico: {medico_sel}" not in notas_txt:
            notas_txt = f"Médico: {medico_sel}" + (f" | {notas_txt}" if notas_txt else "")

        ids_p = [int(x) for x in f.getlist("pruebas") if x.isdigit()]
        ids_c = [int(x) for x in f.getlist("combos") if x.isdigit()]
        items = []
        for p in pruebas:
            if p["id"] in ids_p:
                items.append(("prueba", p["nombre"], p["precio"]))
        for c in combos:
            if c["id"] in ids_c:
                items.append(("combo", c["titulo"], c["precio"]))

        err = None
        usuario_id = None
        dni_paciente_actual = None
        clave_generada = None

        if g.user:
            usuario_id = g.user["id"]
            dni_paciente_actual = g.user["dni"]
        else:
            dni = f.get("dni", "").strip()
            nombre = f.get("nombre", "").strip()
            telefono = f.get("telefono", "").strip()
            email = f.get("email", "").strip().lower()
            dni_paciente_actual = dni

            if not RE_DNI.match(dni):
                err = "Ingresa un DNI válido de 8 dígitos."
            elif len(nombre) < 3:
                err = "Ingresa tus nombres y apellidos completos."
            elif len(telefono) < 6:
                err = "Ingresa un número de celular de contacto."
            elif email and not RE_MAIL.match(email):
                err = "El correo electrónico no tiene un formato válido."
            else:
                existente = q("SELECT * FROM usuarios WHERE dni=?", (dni,), one=True)
                if existente:
                    if not existente["activo"]:
                        err = "Esta cuenta se encuentra inactiva. Comunícate al celular de contacto."
                    else:
                        usuario_id = existente["id"]
                else:
                    email_final = email or f"paciente.{dni}@biolabmc.local"
                    if email and q("SELECT 1 FROM usuarios WHERE email=?", (email_final,), one=True):
                        err = "Ese correo ya está registrado con otro DNI. Ingresa con tu cuenta o usa otro correo."
                    else:
                        clave_generada = generar_clave_paciente()
                        usuario_id = ejecutar(
                            "INSERT INTO usuarios(dni,nombre,email,telefono,password_hash,rol,verificado,creado) VALUES (?,?,?,?,?,?,?,?)",
                            (dni, nombre, email_final, telefono, generate_password_hash(clave_generada), "paciente", 0, ahora().isoformat())
                        )

        ref_user = None
        if not err and dni_referente:
            ref_user, err_ref = validar_referido(dni_paciente_actual, dni_referente, usuario_id)
            if err_ref:
                err = err_ref

        captura_guardada = ""
        if not err and metodo_pago == "yape" and archivo_cap and archivo_cap.filename:
            res_cap = guardar_captura_pago(archivo_cap)
            if res_cap is None:
                err = "La captura de pago debe ser imagen (JPG, PNG, WEBP) o PDF."
            else:
                captura_guardada = res_cap

        if not err:
            if sede not in sedes_nom:
                err = "Elige una sede válida."
            elif hora not in horarios_disponibles(fecha, sede):
                err = "Ese horario ya no está disponible. Elige otro."
            elif not items:
                err = "Selecciona al menos un análisis, especialidad o perfil."
            elif modalidad == "domicilio" and len(f.get("direccion", "").strip()) < 8:
                err = "Indica la dirección completa para la atención a domicilio."
            elif q("SELECT 1 FROM citas WHERE usuario_id=? AND fecha=? AND hora=? AND estado IN ('pendiente','confirmada')",
                   (usuario_id, fecha, hora), one=True):
                err = "Ya tienes una cita agendada en ese mismo horario."

        if err:
            flash(err, "error")
            return render_template("cita_nueva.html", pruebas=pruebas, combos=combos, f=f,
                                   pre_sede=sede, pre_mod=modalidad, pre_ref=dni_referente,
                                   pre_medico=medico_sel, pre_p=ids_p, pre_c=ids_c)

        pct_web = descuento_actual()
        pct_ref = descuento_referido_pct() if ref_user else 0.0
        pct_total = min(100.0, pct_web + pct_ref)
        aplica_combos = ajustes()["descuento_combos"] == "1"

        subtotal = sum(i[2] for i in items)
        base = sum(i[2] for i in items if i[0] == "prueba" or aplica_combos)
        monto_web = round(base * pct_web / 100, 2)
        monto_ref = round(base * pct_ref / 100, 2)
        desc = round(monto_web + monto_ref, 2)
        total_final = max(0.0, round(subtotal - desc, 2))

        codigo_sede = generar_codigo_sede() if metodo_pago == "sede" else ""
        estado_pago = "por_validar" if (metodo_pago == "yape" and captura_guardada) else ("codigo_sede" if metodo_pago == "sede" else "pendiente")

        cid = ejecutar("""INSERT INTO citas(usuario_id,fecha,hora,sede,modalidad,direccion,notas,
                          metodo_pago,codigo_sede,yape_celular,captura_pago,estado_pago,
                          subtotal,descuento_pct,descuento,total,creada) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (usuario_id, fecha, hora, sede, modalidad, f.get("direccion", "").strip(),
                        notas_txt[:500], metodo_pago, codigo_sede,
                        yape_cel[:20] if metodo_pago == "yape" else "",
                        captura_guardada, estado_pago,
                        subtotal, pct_total, desc, total_final, ahora().isoformat()))

        for t, n, p in items:
            ejecutar("INSERT INTO cita_items(cita_id,tipo,nombre,precio) VALUES (?,?,?,?)", (cid, t, n, p))

        if monto_web > 0:
            ejecutar("""INSERT INTO descuentos_otorgados(usuario_id,cita_id,motivo,detalle,porcentaje,monto,estado,creado)
                        VALUES (?,?,?,?,?,?,?,?)""",
                     (usuario_id, cid, "promo_web", "Descuento por reserva en la web", pct_web, monto_web, "aplicado", ahora().isoformat()))

        if ref_user:
            ejecutar("""INSERT INTO referidos(referente_id,referido_id,cita_id,descuento_pct,monto_descuento,estado,creado)
                        VALUES (?,?,?,?,?,?,?)""",
                     (ref_user["id"], usuario_id, cid, pct_ref, monto_ref, "aplicado", ahora().isoformat()))
            ejecutar("""INSERT INTO descuentos_otorgados(usuario_id,cita_id,motivo,detalle,porcentaje,monto,estado,creado)
                        VALUES (?,?,?,?,?,?,?,?)""",
                     (usuario_id, cid, "referido", f"Referido por {ref_user['nombre']} (DNI {ref_user['dni']})",
                      pct_ref, monto_ref, "aplicado", ahora().isoformat()))

        if not g.user:
            session.permanent = True
            session["uid"] = usuario_id

        if clave_generada:
            session["clave_recien_creada"] = {"cid": cid, "clave": clave_generada}

        if codigo_sede:
            flash(f"¡Pedido #{cid} registrado! Código para pagar en sede: {codigo_sede} (Monto: {dinero(total_final)}).", "ok")
        else:
            flash(f"¡Solicitud #{cid} registrada! Validaremos tu pago y nuestro laboratorio se comunicará contigo.", "ok")
        return redirect(url_for("cita_ver", cid=cid))

    return render_template("cita_nueva.html", pruebas=pruebas, combos=combos, f=request.form,
                           pre_sede=pre_sede, pre_mod=pre_mod, pre_ref=pre_ref,
                           pre_medico=pre_medico, pre_p=pre_p, pre_c=pre_c)


@app.route("/cita/<int:cid>")
@login_required
def cita_ver(cid):
    c = q("SELECT c.*, u.nombre paciente, u.dni, u.telefono FROM citas c JOIN usuarios u ON u.id=c.usuario_id WHERE c.id=?",
          (cid,), one=True)
    if not c or (c["usuario_id"] != g.user["id"] and g.user["rol"] not in ("admin", "staff")):
        abort(404)
    cred = session.pop("clave_recien_creada", None)
    clave_nueva = cred["clave"] if cred and cred.get("cid") == cid else None
    ref_info = q("""SELECT r.*, u.nombre referente_nombre, u.dni referente_dni
                    FROM referidos r JOIN usuarios u ON u.id=r.referente_id
                    WHERE r.cita_id=?""", (cid,), one=True)
    return render_template("cita_ver.html", c=c, items=q("SELECT * FROM cita_items WHERE cita_id=?", (cid,)),
                           clave_nueva=clave_nueva, ref_info=ref_info)


@app.route("/cita/<int:cid>/cancelar", methods=["POST"])
@login_required
def cita_cancelar(cid):
    c = q("SELECT * FROM citas WHERE id=? AND usuario_id=?", (cid, g.user["id"]), one=True)
    if c and c["estado"] in ("pendiente", "confirmada"):
        ejecutar("UPDATE citas SET estado='cancelada' WHERE id=?", (cid,))
        ejecutar("UPDATE descuentos_otorgados SET estado='anulado' WHERE cita_id=? AND estado='aplicado'", (cid,))
        ejecutar("UPDATE referidos SET estado='anulado' WHERE cita_id=? AND estado='aplicado'", (cid,))
        flash("Cita cancelada.", "info")
    return redirect(url_for("panel"))


# --------------------------------------------------------------------------
# Administración y Personal con Permisos Granulares
# --------------------------------------------------------------------------
@app.route("/admin")
@personal
def admin_inicio():
    hoy = ahora().date().isoformat()
    datos = dict(
        hoy=q("SELECT COUNT(*) n FROM citas WHERE fecha=? AND estado IN ('pendiente','confirmada')", (hoy,), one=True)["n"],
        pendientes=q("SELECT COUNT(*) n FROM citas WHERE estado='pendiente'", one=True)["n"],
        pagos_por_validar=q("SELECT COUNT(*) n FROM citas WHERE (captura_pago != '' OR codigo_sede != '') AND estado_pago NOT IN ('validado','cobrado_sede')", one=True)["n"],
        referidos_total=q("SELECT COUNT(*) n FROM referidos WHERE estado='aplicado'", one=True)["n"],
        ingresos=q("SELECT COALESCE(SUM(total),0) n FROM citas WHERE estado='atendida' AND substr(fecha,1,7)=?",
                   (hoy[:7],), one=True)["n"],
    )
    proximas = q("""SELECT c.*, u.nombre paciente, u.dni FROM citas c JOIN usuarios u ON u.id=c.usuario_id
                    WHERE c.fecha>=? AND c.estado IN ('pendiente','confirmada') ORDER BY fecha,hora LIMIT 10""", (hoy,))
    return render_template("admin_inicio.html", d=datos, proximas=proximas)


@app.route("/admin/descuentos", methods=["GET", "POST"])
@requiere_permiso("descuentos")
def admin_descuentos():
    if request.method == "POST":
        accion = request.form.get("accion", "")
        if accion == "otorgar_manual":
            dni = request.form.get("dni", "").strip()
            motivo = request.form.get("motivo", "manual").strip() or "manual"
            detalle = request.form.get("detalle", "").strip() or "Descuento otorgado por el laboratorio"
            try:
                pct = float(request.form.get("porcentaje", "10"))
                monto = float(request.form.get("monto", "0") or 0)
                assert 0 < pct <= 100 and monto >= 0
            except (ValueError, AssertionError):
                flash("Porcentaje o monto inválido.", "error")
                return redirect(url_for("admin_descuentos"))
            pac = q("SELECT * FROM usuarios WHERE dni=?", (dni,), one=True)
            if not pac:
                flash("No existe un paciente con ese DNI.", "error")
            else:
                ejecutar("""INSERT INTO descuentos_otorgados(usuario_id,motivo,detalle,porcentaje,monto,estado,creado)
                            VALUES (?,?,?,?,?,?,?)""",
                         (pac["id"], motivo, detalle, pct, monto, "disponible", ahora().isoformat()))
                flash(f"Descuento de {pct:g}% registrado para {pac['nombre']} (DNI {pac['dni']}).", "ok")
        elif accion == "registrar_referencia":
            dni_ref = request.form.get("dni_referente", "").strip()
            dni_pac = request.form.get("dni_referido", "").strip()
            if not RE_DNI.match(dni_ref) or not RE_DNI.match(dni_pac):
                flash("Ambos DNIs deben tener 8 dígitos.", "error")
            elif dni_ref == dni_pac:
                flash("El DNI referente y el referido no pueden ser iguales.", "error")
            else:
                u_ref = q("SELECT * FROM usuarios WHERE dni=?", (dni_ref,), one=True)
                u_pac = q("SELECT * FROM usuarios WHERE dni=?", (dni_pac,), one=True)
                if not u_ref or not u_pac:
                    flash("Verifica que ambos DNIs existan en usuarios/pacientes.", "error")
                else:
                    pct_r = descuento_referido_pct()
                    ejecutar("""INSERT INTO referidos(referente_id,referido_id,descuento_pct,monto_descuento,estado,creado)
                                VALUES (?,?,?,?,?,?)""",
                             (u_ref["id"], u_pac["id"], pct_r, 0.0, "aplicado", ahora().isoformat()))
                    flash(f"Referencia registrada: {u_ref['nombre']} -> {u_pac['nombre']} ({pct_r:g}%).", "ok")
        elif accion == "estado":
            did = int(request.form.get("did", "0"))
            nuevo_estado = request.form.get("estado", "")
            if nuevo_estado in ("disponible", "aplicado", "usado", "anulado"):
                ejecutar("UPDATE descuentos_otorgados SET estado=? WHERE id=?", (nuevo_estado, did))
                flash("Estado del descuento actualizado.", "ok")
        elif accion == "visibilidad_comentario":
            tid = int(request.form.get("tid", "0"))
            ejecutar("UPDATE testimonios SET visible = 1 - visible WHERE id=?", (tid,))
            flash("Visibilidad del comentario actualizada.", "ok")
        elif accion == "borrar_comentario":
            tid = int(request.form.get("tid", "0"))
            ejecutar("DELETE FROM testimonios WHERE id=?", (tid,))
            flash("Comentario eliminado.", "info")
        return redirect(url_for("admin_descuentos", estado=request.form.get("filtro_estado", "")))

    estado = request.args.get("estado", "")
    buscar = request.args.get("q", "").strip()
    sql = """SELECT d.*, u.nombre paciente, u.dni, u.telefono, c.fecha cita_fecha, c.hora cita_hora
             FROM descuentos_otorgados d
             JOIN usuarios u ON u.id=d.usuario_id
             LEFT JOIN citas c ON c.id=d.cita_id
             WHERE 1=1"""
    args = []
    if estado in ("disponible", "aplicado", "usado", "anulado"):
        sql += " AND d.estado=?"
        args.append(estado)
    if buscar:
        sql += " AND (u.dni LIKE ? OR u.nombre LIKE ? OR d.detalle LIKE ?)"
        args.extend([f"%{buscar}%", f"%{buscar}%", f"%{buscar}%"])
    sql += " ORDER BY d.id DESC LIMIT 200"

    ref_rows = q("""SELECT r.*, u1.nombre referente_nombre, u1.dni referente_dni,
                           u2.nombre referido_nombre, u2.dni referido_dni, c.fecha cita_fecha
                    FROM referidos r
                    JOIN usuarios u1 ON u1.id=r.referente_id
                    JOIN usuarios u2 ON u2.id=r.referido_id
                    LEFT JOIN citas c ON c.id=r.cita_id
                    ORDER BY r.id DESC LIMIT 100""")
    todos_test = q("SELECT * FROM testimonios ORDER BY id DESC LIMIT 100")
    return render_template("admin_descuentos.html", rows=q(sql, args), estado=estado, buscar=buscar,
                           referidos=ref_rows, todos_test=todos_test)


@app.route("/admin/config", methods=["GET", "POST"])
@requiere_permiso("config")
def admin_config():
    if request.method == "POST":
        f = request.form
        try:
            pct = float(f.get("descuento_web", "0"))
            pct_ref = float(f.get("descuento_referido", "10"))
            assert 0 <= pct <= 100 and 0 <= pct_ref <= 100
            datetime.strptime(f["hora_inicio"], "%H:%M")
            datetime.strptime(f["hora_fin"], "%H:%M")
            assert int(f["cupos_por_turno"]) >= 1 and int(f["dias_anticipacion"]) >= 1
        except (ValueError, AssertionError, KeyError):
            flash("Revisa los datos: porcentajes 0–100, horas HH:MM y números válidos.", "error")
            return redirect(url_for("admin_config"))
        dias = ",".join(d for d in f.getlist("dias_atencion") if d in "0123456")
        cel = f.get("celular_contacto", "").strip() or f.get("yape_numero", "").strip() or "949219125"
        yape_n = f.get("yape_numero", "").strip() or cel
        maps_u = f.get("maps_url", "").strip() or MAPS_URL_DEFECTO
        dir_s = f.get("direccion_sede", "").strip() or DIRECCION_DEFECTO
        nuevos = {
            "nombre_lab": f.get("nombre_lab", "").strip(),
            "hero_titulo": f.get("hero_titulo", "").strip(),
            "hero_sub": f.get("hero_sub", "").strip(),
            "frase_institucional": f.get("frase_institucional", "").strip(),
            "video_url": f.get("video_url", "").strip(),
            "anuncio_texto": f.get("anuncio_texto", "").strip(),
            "celular_contacto": cel,
            "yape_numero": yape_n,
            "yape_titular": f.get("yape_titular", "").strip() or "BiolabMc",
            "maps_url": maps_u,
            "direccion_sede": dir_s,
            "whatsapp": "51" + cel_limpio(cel) if not cel_limpio(cel).startswith("51") else cel_limpio(cel),
            "facebook_url": f.get("facebook_url", "").strip(),
            "email_contacto": f.get("email_contacto", "").strip(),
            "sedes": f.get("sedes", "").strip() or "BiolabMc Villa María del Triunfo",
            "horario_texto": f.get("horario_texto", "").strip(),
            "hora_inicio": f["hora_inicio"].strip(),
            "hora_fin": f["hora_fin"].strip(),
            "cupos_por_turno": f["cupos_por_turno"].strip(),
            "dias_anticipacion": f["dias_anticipacion"].strip(),
            "descuento_web": str(pct),
            "descuento_referido": str(pct_ref),
            "dias_atencion": dias,
            "anuncio_activo": "1" if f.get("anuncio_activo") else "0",
            "descuento_combos": "1" if f.get("descuento_combos") else "0",
        }
        for k, v in nuevos.items():
            ejecutar("INSERT INTO ajustes VALUES (?,?) ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor", (k, v))
        ejecutar("UPDATE sedes_info SET direccion=?, maps_url=?, horario=? WHERE id=(SELECT MIN(id) FROM sedes_info)",
                 (dir_s, maps_u, nuevos["horario_texto"]))
        flash("Datos del laboratorio, celular, Yape y dirección guardados.", "ok")
        return redirect(url_for("admin_config"))
    return render_template("admin_config.html")


# ---- CRUD para pruebas (con guía clínica editable), combos, médicos y sede ----
def campos_prueba(v=None):
    v = v or {}
    nom = v.get("nombre", "")
    cat = v.get("categoria", "Análisis Clínicos")
    ind = v.get("indicaciones", "")
    guia = generar_guia_clinica(nom, cat, ind) if nom else {
        "que_es": "", "para_que_sirve": "", "cuando_hacerlo": "",
        "interpretacion": "", "tipo_muestra": "", "preparacion": "", "condiciones": ""
    }
    return [
        dict(n="nombre", l="Nombre del análisis o consulta", t="text", v=nom),
        dict(n="categoria", l="Categoría (Análisis Clínicos, Ginecología, Pediatría, Medicina General)", t="text", v=cat),
        dict(n="precio", l="Precio (S/)", t="number", v=v.get("precio", "")),
        dict(n="indicaciones", l="Resumen rápido / Indicaciones", t="textarea", v=ind),
        dict(n="que_es", l="¿Qué es? (editable)", t="textarea", v=v.get("que_es") or guia["que_es"]),
        dict(n="para_que_sirve", l="¿Para qué sirve? (editable)", t="textarea", v=v.get("para_que_sirve") or guia["para_que_sirve"]),
        dict(n="cuando_hacerlo", l="¿Cuándo hacerlo? (editable)", t="textarea", v=v.get("cuando_hacerlo") or guia["cuando_hacerlo"]),
        dict(n="interpretacion", l="¿Cómo interpretar los resultados? (editable)", t="textarea", v=v.get("interpretacion") or guia["interpretacion"]),
        dict(n="tipo_muestra", l="Tipo de muestra (editable)", t="text", v=v.get("tipo_muestra") or guia["tipo_muestra"]),
        dict(n="preparacion", l="Preparación para el examen (editable)", t="text", v=v.get("preparacion") or guia["preparacion"]),
        dict(n="condiciones", l="Condiciones preanalíticas (editable)", t="textarea", v=v.get("condiciones") or guia["condiciones"]),
        dict(n="frecuente", l="Destacar en 'Más frecuentes' en inicio", t="check", v=v.get("frecuente", 0)),
        dict(n="activo", l="Visible en el catálogo web", t="check", v=v.get("activo", 1)),
    ]


def campos_combo(v=None):
    v = v or {}
    return [dict(n="titulo", l="Nombre del perfil de bienestar / combo", t="text", v=v.get("titulo", "")),
            dict(n="descripcion", l="Análisis que incluye", t="textarea", v=v.get("descripcion", "")),
            dict(n="precio", l="Precio promocional (S/)", t="number", v=v.get("precio", "")),
            dict(n="precio_normal", l="Precio regular tachado (S/, opcional)", t="number", v=v.get("precio_normal", 0)),
            dict(n="vigente_hasta", l="Vigente hasta (vacío = sin límite)", t="date", v=v.get("vigente_hasta", "")),
            dict(n="activo", l="Publicado", t="check", v=v.get("activo", 1))]


def campos_medico(v=None):
    v = v or {}
    return [dict(n="nombre", l="Nombre completo del médico", t="text", v=v.get("nombre", "")),
            dict(n="especialidad", l="Especialidad (Ginecología, Pediatría, Medicina General)", t="text", v=v.get("especialidad", "Medicina General")),
            dict(n="cmp", l="CMP / Registro colegiado (opcional)", t="text", v=v.get("cmp", "")),
            dict(n="sede", l="Sede / Dirección", t="text", v=v.get("sede", DIRECCION_DEFECTO)),
            dict(n="horario", l="Horario de atención", t="text", v=v.get("horario", "Lun-Sáb 08:00 - 14:00")),
            dict(n="descripcion", l="Detalle o orientación clínica", t="textarea", v=v.get("descripcion", "")),
            dict(n="activo", l="Visible para pacientes", t="check", v=v.get("activo", 1))]


def campos_sede(v=None):
    v = v or {}
    return [dict(n="nombre", l="Nombre de la sede", t="text", v=v.get("nombre", "BiolabMc Villa María del Triunfo")),
            dict(n="direccion", l="Dirección", t="text", v=v.get("direccion", DIRECCION_DEFECTO)),
            dict(n="distrito", l="Distrito", t="text", v=v.get("distrito", "Villa María del Triunfo")),
            dict(n="maps_url", l="Enlace Google Maps", t="text", v=v.get("maps_url", MAPS_URL_DEFECTO)),
            dict(n="horario", l="Horario de atención", t="text", v=v.get("horario", "Lunes a sábado: 06:30 - 19:30 hrs")),
            dict(n="servicios", l="Servicios separados por coma", t="text", v=v.get("servicios", "Análisis Clínicos,Ginecología,Pediatría,Medicina General")),
            dict(n="tiene_vacunacion", l="Cuenta con Vacunación", t="check", v=v.get("tiene_vacunacion", 0)),
            dict(n="tiene_domicilio", l="Cobertura de atención a domicilio", t="check", v=v.get("tiene_domicilio", 1)),
            dict(n="tiene_estacionamiento", l="Cuenta con estacionamiento", t="check", v=v.get("tiene_estacionamiento", 0)),
            dict(n="activo", l="Sede activa en la web", t="check", v=v.get("activo", 1))]


CRUD = {
    "pruebas": (campos_prueba, ("precio",), ("frecuente", "activo")),
    "combos": (campos_combo, ("precio", "precio_normal"), ("activo",)),
    "medicos": (campos_medico, (), ("activo",)),
    "sedes_info": (campos_sede, (), ("tiene_vacunacion", "tiene_domicilio", "tiene_estacionamiento", "activo")),
}


def guardar_crud(tabla, rid=None):
    campos, nums, checks = CRUD[tabla]
    datos = {}
    for c in campos():
        n = c["n"]
        if n in checks:
            datos[n] = 1 if request.form.get(n) else 0
        elif n in nums:
            try:
                datos[n] = float(request.form.get(n) or 0)
                assert datos[n] >= 0
            except (ValueError, AssertionError):
                flash(f"Valor numérico inválido en {c['l']}.", "error")
                return False
        else:
            datos[n] = request.form.get(n, "").strip()
    obligatorio = "titulo" if tabla == "combos" else "nombre"
    if not datos[obligatorio]:
        flash("Falta el nombre/título.", "error")
        return False

    if tabla == "pruebas":
        guia_auto = generar_guia_clinica(datos["nombre"], datos["categoria"], datos.get("indicaciones", ""))
        for campo_g in ("que_es", "para_que_sirve", "cuando_hacerlo", "interpretacion", "tipo_muestra", "preparacion", "condiciones"):
            if not datos.get(campo_g):
                datos[campo_g] = guia_auto[campo_g]

    cols = list(datos)
    if rid:
        ejecutar(f"UPDATE {tabla} SET " + ",".join(f"{c}=?" for c in cols) + " WHERE id=?",
                 [datos[c] for c in cols] + [rid])
    else:
        ejecutar(f"INSERT INTO {tabla}({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                 [datos[c] for c in cols])
    return True


@app.route("/admin/<tabla>")
@requiere_permiso("catalogo")
def admin_lista(tabla):
    if tabla not in CRUD:
        abort(404)
    return render_template("admin_lista.html", tabla=tabla, rows=q(f"SELECT * FROM {tabla} ORDER BY id DESC"))


@app.route("/admin/<tabla>/nuevo", methods=["GET", "POST"])
@app.route("/admin/<tabla>/<int:rid>/editar", methods=["GET", "POST"])
@requiere_permiso("catalogo")
def admin_form(tabla, rid=None):
    if tabla not in CRUD:
        abort(404)
    fila = q(f"SELECT * FROM {tabla} WHERE id=?", (rid,), one=True) if rid else None
    if rid and not fila:
        abort(404)
    if request.method == "POST":
        if guardar_crud(tabla, rid):
            flash("Guardado correctamente.", "ok")
            return redirect(url_for("admin_lista", tabla=tabla))
    return render_template("admin_form.html", tabla=tabla, campos=CRUD[tabla][0](dict(fila) if fila else None))


@app.route("/admin/<tabla>/<int:rid>/precio", methods=["POST"])
@requiere_permiso("catalogo")
def admin_precio_rapido(tabla, rid):
    if tabla not in ("pruebas", "combos"):
        abort(404)
    try:
        nuevo_precio = float(request.form.get("precio", "0"))
        assert nuevo_precio >= 0
        ejecutar(f"UPDATE {tabla} SET precio=? WHERE id=?", (nuevo_precio, rid))
        flash("Precio actualizado.", "ok")
    except (ValueError, AssertionError):
        flash("Precio inválido.", "error")
    return redirect(url_for("admin_lista", tabla=tabla))


@app.route("/admin/<tabla>/<int:rid>/borrar", methods=["POST"])
@requiere_permiso("catalogo")
def admin_borrar(tabla, rid):
    if tabla not in CRUD:
        abort(404)
    ejecutar(f"DELETE FROM {tabla} WHERE id=?", (rid,))
    flash("Eliminado.", "info")
    return redirect(url_for("admin_lista", tabla=tabla))


# ---- Usuarios: Crear Paciente, Crear Admin/Personal con Roles, Códigos Sede y PDF ----
@app.route("/admin/usuarios", methods=["GET", "POST"])
@solo_admin
def admin_usuarios():
    if request.method == "POST":
        f = request.form
        accion = f.get("accion", "crear_personal")

        if accion == "verificar_codigo_usuario":
            uid = int(f.get("uid", "0"))
            cod_ingresado = (f.get("codigo_ingresado") or "").strip().upper()
            visto_bueno = f.get("visto_bueno") == "1"
            cita_obj = q(
                "SELECT * FROM citas WHERE usuario_id=? AND codigo_sede != '' ORDER BY id DESC LIMIT 1",
                (uid,), one=True
            )
            if not cita_obj:
                flash("Este usuario no tiene un código de sede registrado.", "error")
            elif cod_ingresado and cod_ingresado != (cita_obj["codigo_sede"] or "").upper():
                flash(f"El código '{cod_ingresado}' NO coincide con el código asignado ({cita_obj['codigo_sede']}).", "error")
            else:
                if visto_bueno:
                    ejecutar("UPDATE citas SET estado_pago='cobrado_sede', estado='confirmada' WHERE id=?", (cita_obj["id"],))
                    flash(
                        f"✓ Código correcto ({cita_obj['codigo_sede']}) · Visto bueno dado para cobro de {dinero(cita_obj['total'])}.",
                        "ok"
                    )
                else:
                    flash(
                        f"Código correcto: {cita_obj['codigo_sede']} · Monto a cobrar: {dinero(cita_obj['total'])} · Estado: {cita_obj['estado_pago']}.",
                        "info"
                    )
            return redirect(url_for("admin_usuarios", q=f.get("q_filtro", "")))

        if accion == "crear_paciente":
            dni_pac = f.get("dni_paciente", "").strip()
            nombre_pac = f.get("nombre_paciente", "").strip()
            tel_pac = f.get("telefono_paciente", "").strip()
            email_pac = f.get("email_paciente", "").strip().lower()
            clave_pac = (f.get("clave_paciente", "").strip() or generar_clave_paciente())
            if not RE_DNI.match(dni_pac):
                flash("Ingresa un DNI de 8 dígitos válido para el paciente.", "error")
                return redirect(url_for("admin_usuarios"))
            if len(nombre_pac) < 3:
                flash("Ingresa el nombre completo del paciente.", "error")
                return redirect(url_for("admin_usuarios"))
            if email_pac and not RE_MAIL.match(email_pac):
                flash("El correo electrónico no tiene un formato válido.", "error")
                return redirect(url_for("admin_usuarios"))

            u_pac = q("SELECT * FROM usuarios WHERE dni=?", (dni_pac,), one=True)
            email_final = email_pac or f"paciente.{dni_pac}@biolabmc.local"
            if u_pac:
                ejecutar(
                    "UPDATE usuarios SET nombre=?, telefono=?, password_hash=?, rol='paciente', verificado=1, activo=1 WHERE id=?",
                    (nombre_pac, tel_pac, generate_password_hash(clave_pac), u_pac["id"])
                )
                flash(f"Paciente actualizado ({nombre_pac} · DNI {dni_pac}). Contraseña: {clave_pac}", "ok")
            elif q("SELECT 1 FROM usuarios WHERE email=?", (email_final,), one=True):
                flash("Ese correo ya está registrado con otro usuario.", "error")
            else:
                ejecutar(
                    "INSERT INTO usuarios(dni,nombre,email,telefono,password_hash,rol,verificado,creado) VALUES (?,?,?,?,?,?,?,?)",
                    (dni_pac, nombre_pac, email_final, tel_pac,
                     generate_password_hash(clave_pac), "paciente", 1, ahora().isoformat())
                )
                flash(f"Paciente creado ({nombre_pac} · DNI {dni_pac}). Contraseña: {clave_pac}", "ok")
            return redirect(url_for("admin_usuarios"))

        if accion == "subir_resultado_paciente":
            uid = int(f.get("uid", "0"))
            pac = q("SELECT * FROM usuarios WHERE id=?", (uid,), one=True)
            if not pac:
                flash("Paciente no encontrado.", "error")
                return redirect(url_for("admin_usuarios"))
            ok, msg = guardar_resultado_pdf_usuario(
                pac["id"], f.get("titulo", ""), request.files.get("archivo"), g.user["id"]
            )
            flash(f"{msg} ({pac['nombre']} - {pac['dni']})", "ok" if ok else "error")
            return redirect(url_for("admin_usuarios", q=f.get("q_filtro", "")))

        if accion == "eliminar_paciente":
            uid = int(f.get("uid", "0"))
            pac = q("SELECT * FROM usuarios WHERE id=?", (uid,), one=True)
            if not pac:
                flash("Usuario no encontrado.", "error")
            elif pac["id"] == g.user["id"] or pac["rol"] == "admin":
                flash("No puedes eliminar una cuenta de administrador.", "error")
            else:
                for r in q("SELECT archivo FROM resultados WHERE usuario_id=?", (uid,)):
                    try:
                        os.remove(os.path.join(RESULT_DIR, r["archivo"]))
                    except OSError:
                        pass
                for c in q("SELECT captura_pago FROM citas WHERE usuario_id=? AND captura_pago != ''", (uid,)):
                    try:
                        os.remove(os.path.join(VOUCHER_DIR, c["captura_pago"]))
                    except OSError:
                        pass
                ejecutar("DELETE FROM resultados WHERE usuario_id=?", (uid,))
                ejecutar("DELETE FROM descuentos_otorgados WHERE usuario_id=?", (uid,))
                ejecutar("DELETE FROM referidos WHERE referente_id=? OR referido_id=?", (uid, uid))
                for ct in q("SELECT id FROM citas WHERE usuario_id=?", (uid,)):
                    ejecutar("DELETE FROM cita_items WHERE cita_id=?", (ct["id"],))
                ejecutar("DELETE FROM citas WHERE usuario_id=?", (uid,))
                ejecutar("DELETE FROM usuarios WHERE id=?", (uid,))
                flash(f"Usuario '{pac['nombre']}' ({pac['dni']}) eliminado.", "info")
            return redirect(url_for("admin_usuarios", q=f.get("q_filtro", "")))

        if accion == "permisos":
            uid = int(f.get("uid", "0"))
            u = q("SELECT * FROM usuarios WHERE id=?", (uid,), one=True)
            if u and u["rol"] == "staff":
                validos = {p[0] for p in PERMISOS_CATALOGO}
                elegidos = ",".join(p for p in f.getlist("permisos") if p in validos)
                ejecutar("UPDATE usuarios SET permisos=? WHERE id=?", (elegidos, uid))
                flash(f"Roles/permisos actualizados para {u['nombre']}.", "ok")
            return redirect(url_for("admin_usuarios"))

        dni, email = f.get("dni", "").strip(), f.get("email", "").strip().lower()
        rol = f.get("rol") if f.get("rol") in ("admin", "staff") else "staff"
        clave = f.get("password") or generar_clave_paciente()
        validos = {p[0] for p in PERMISOS_CATALOGO}
        perms_str = (
            "citas,resultados,descuentos,catalogo,config"
            if rol == "admin"
            else ",".join(p for p in f.getlist("permisos") if p in validos)
        )
        if not dni or not RE_MAIL.match(email) or len(f.get("nombre", "").strip()) < 3:
            flash("Usuario/DNI, correo y nombre son obligatorios.", "error")
        elif q("SELECT 1 FROM usuarios WHERE dni=? OR email=?", (dni, email), one=True):
            flash("Ya existe un usuario con ese DNI/usuario o correo.", "error")
        else:
            ejecutar("INSERT INTO usuarios(dni,nombre,email,telefono,password_hash,rol,permisos,verificado,creado) VALUES (?,?,?,?,?,?,?,?,?)",
                     (dni, f["nombre"].strip(), email, f.get("telefono", "").strip(),
                      generate_password_hash(clave), rol, perms_str, 1, ahora().isoformat()))
            flash(f"Usuario ({rol}) creado. Contraseña inicial: {clave}", "ok")
        return redirect(url_for("admin_usuarios"))

    texto = request.args.get("q", "").strip()
    rows = q("SELECT * FROM usuarios WHERE dni LIKE ? OR nombre LIKE ? OR email LIKE ? ORDER BY id DESC LIMIT 200",
             (f"%{texto}%",) * 3)
    codigos_por_usuario = {}
    for u in rows:
        c_last = q(
            "SELECT codigo_sede, total, estado_pago FROM citas WHERE usuario_id=? AND codigo_sede != '' ORDER BY id DESC LIMIT 1",
            (u["id"],), one=True
        )
        if c_last:
            codigos_por_usuario[u["id"]] = dict(c_last)
    return render_template("admin_usuarios.html", rows=rows, texto=texto, codigos_por_usuario=codigos_por_usuario)


@app.route("/admin/usuarios/<int:uid>/<accion>", methods=["POST"])
@solo_admin
def admin_usuario_accion(uid, accion):
    u = q("SELECT * FROM usuarios WHERE id=?", (uid,), one=True)
    if not u:
        abort(404)
    if accion == "activo":
        if u["id"] == g.user["id"]:
            flash("No puedes desactivarte a ti mismo.", "error")
        else:
            ejecutar("UPDATE usuarios SET activo=1-activo WHERE id=?", (uid,))
    elif accion == "verificado":
        ejecutar("UPDATE usuarios SET verificado=1-verificado WHERE id=?", (uid,))
    elif accion == "clave":
        nueva = generar_clave_paciente()
        ejecutar("UPDATE usuarios SET password_hash=? WHERE id=?", (generate_password_hash(nueva), uid))
        flash(f"Nueva contraseña de {u['nombre']} ({u['dni']}): {nueva}", "ok")
    else:
        abort(404)
    return redirect(request.referrer or url_for("admin_usuarios"))


# ---- Citas, Códigos Sede y Capturas de Pago (requiere permiso 'citas') ----
@app.route("/admin/citas", methods=["GET", "POST"])
@requiere_permiso("citas")
def admin_citas():
    if request.method == "POST" and request.form.get("accion") == "verificar_codigo_sede":
        cod_in = (request.form.get("codigo_sede") or "").strip().upper()
        c_match = q(
            """SELECT c.*, u.nombre paciente, u.dni
               FROM citas c JOIN usuarios u ON u.id=c.usuario_id
               WHERE upper(c.codigo_sede)=?""",
            (cod_in,), one=True
        )
        if not c_match:
            flash(f"No se encontró ninguna cita con el código '{cod_in}'.", "error")
        else:
            if request.form.get("confirmar_cobro") == "1":
                ejecutar("UPDATE citas SET estado_pago='cobrado_sede', estado='confirmada' WHERE id=?", (c_match["id"],))
                flash(f"Código {c_match['codigo_sede']} verificado y cobrado: {dinero(c_match['total'])} ({c_match['paciente']}).", "ok")
            else:
                flash(
                    f"Código válido: {c_match['codigo_sede']} · Pedido #{c_match['id']} · Paciente: {c_match['paciente']} (DNI {c_match['dni']}) · Monto a cobrar: {dinero(c_match['total'])} · Estado pago: {c_match['estado_pago']}",
                    "info"
                )
        return redirect(url_for("admin_citas", codigo=cod_in))

    estado = request.args.get("estado", "")
    codigo_busq = request.args.get("codigo", "").strip()
    sql = "SELECT c.*, u.nombre paciente, u.dni, u.telefono FROM citas c JOIN usuarios u ON u.id=c.usuario_id WHERE 1=1"
    args = []
    if estado in ("pendiente", "confirmada", "atendida", "cancelada"):
        sql += " AND c.estado=?"
        args.append(estado)
    if codigo_busq:
        sql += " AND (upper(c.codigo_sede) LIKE ? OR upper(u.dni) LIKE ? OR upper(u.nombre) LIKE ?)"
        args.extend([f"%{codigo_busq.upper()}%"] * 3)
    rows = q(sql + " ORDER BY c.fecha DESC, c.hora DESC LIMIT 200", args)
    return render_template("admin_citas.html", rows=rows, estado=estado, codigo_busq=codigo_busq)


@app.route("/admin/citas/<int:cid>/estado", methods=["POST"])
@requiere_permiso("citas")
def admin_cita_estado(cid):
    nuevo = request.form.get("estado")
    c = q("SELECT * FROM citas WHERE id=?", (cid,), one=True)
    if not c or nuevo not in ("pendiente", "confirmada", "atendida", "cancelada"):
        abort(400)
    ejecutar("UPDATE citas SET estado=? WHERE id=?", (nuevo, cid))
    if nuevo == "atendida":
        ejecutar("UPDATE usuarios SET verificado=1 WHERE id=?", (c["usuario_id"],))
        ejecutar("UPDATE descuentos_otorgados SET estado='usado' WHERE cita_id=? AND estado='aplicado'", (cid,))
    return redirect(request.referrer or url_for("admin_citas"))


@app.route("/admin/citas/<int:cid>/pago", methods=["POST"])
@requiere_permiso("citas")
def admin_cita_pago(cid):
    nuevo_pago = request.form.get("estado_pago")
    if nuevo_pago in ("pendiente", "codigo_sede", "cobrado_sede", "por_validar", "validado", "rechazado"):
        ejecutar("UPDATE citas SET estado_pago=? WHERE id=?", (nuevo_pago, cid))
        flash("Estado de pago actualizado.", "ok")
    return redirect(request.referrer or url_for("admin_citas"))


# ---- Resultados (requiere permiso 'resultados') ----
@app.route("/admin/resultados", methods=["GET", "POST"])
@requiere_permiso("resultados")
def admin_resultados():
    if request.method == "POST":
        dni = request.form.get("dni", "").strip()
        paciente = q("SELECT * FROM usuarios WHERE dni=? AND rol='paciente'", (dni,), one=True)
        if not paciente:
            flash("No hay un paciente registrado con ese DNI. Créale una clave por DNI en Usuarios primero.", "error")
        else:
            ok, msg = guardar_resultado_pdf_usuario(
                paciente["id"], request.form.get("titulo", ""), request.files.get("archivo"), g.user["id"]
            )
            flash(f"{msg} ({paciente['nombre']})", "ok" if ok else "error")
        return redirect(url_for("admin_resultados"))
    rows = q("""SELECT r.*, u.nombre paciente, u.dni, u.verificado FROM resultados r
                JOIN usuarios u ON u.id=r.usuario_id ORDER BY r.id DESC LIMIT 100""")
    return render_template("admin_resultados.html", rows=rows)


@app.route("/admin/resultados/<int:rid>/borrar", methods=["POST"])
@solo_admin
def admin_resultado_borrar(rid):
    r = q("SELECT * FROM resultados WHERE id=?", (rid,), one=True)
    if r:
        try:
            os.remove(os.path.join(RESULT_DIR, r["archivo"]))
        except OSError:
            pass
        ejecutar("DELETE FROM resultados WHERE id=?", (rid,))
        flash("Resultado eliminado.", "info")
    return redirect(url_for("admin_resultados"))


@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(400)
def error(e):
    return render_template("error.html", e=e), e.code


# --------------------------------------------------------------------------
# Plantillas
# --------------------------------------------------------------------------
T = {}

T["base.html"] = r"""<!doctype html>
<html lang="es"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ S.nombre_lab }} · Tu salud es nuestra prioridad</title>
<style>
:root{
  --p:#008dc9;
  --p2:#072d54;
  --p-dark:#041c36;
  --p-soft:#ebf6fc;
  --ink:#0d2238;
  --muted:#4b647d;
  --bg:#f4f7fa;
  --card:#ffffff;
  --accent:#00a896;
  --warn:#e86f2c;
  --line:#d6e3ee;
}
*{box-sizing:border-box}
body{margin:0;font-family:'Segoe UI',system-ui,-apple-system,Roboto,sans-serif;color:var(--ink);background:var(--bg);line-height:1.5;padding-bottom:86px}
a{color:var(--p)}
.wrap{max-width:1180px;margin:auto;padding:0 20px}
.top{background:var(--p-dark);color:#e6f4fc;text-align:center;padding:8px 12px;font-weight:600;font-size:.86rem;border-bottom:2px solid var(--p)}

header.nav{background:#fff;border-bottom:1px solid var(--line);position:sticky;top:0;z-index:30;box-shadow:0 3px 16px rgba(7,45,84,.07)}
header.nav .wrap{display:flex;align-items:center;gap:14px;flex-wrap:wrap;padding:10px 20px}
.logo{display:flex;align-items:center;text-decoration:none}
.logo-img{height:82px;width:auto;max-width:420px;object-fit:contain;display:block;border-radius:6px}
@media(max-width:600px){.logo-img{height:64px;max-width:290px}}
.main-links{display:flex;gap:13px;align-items:center;margin-left:12px;flex-wrap:wrap}
.main-links a{text-decoration:none;color:var(--p2);font-weight:700;font-size:.91rem;padding:6px 4px;border-bottom:2px solid transparent;transition:.15s}
.main-links a:hover{color:var(--p);border-bottom-color:var(--p)}
nav.actions{display:flex;gap:8px;flex-wrap:wrap;margin-left:auto;align-items:center}

.btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;background:var(--p);color:#fff!important;border:0;border-radius:9px;padding:9px 16px;font-weight:700;cursor:pointer;text-decoration:none;font-size:.9rem;transition:.16s;box-shadow:0 2px 6px rgba(0,141,201,.18)}
.btn:hover{filter:brightness(1.06);transform:translateY(-1px)}
.btn.alt{background:var(--p2);box-shadow:0 2px 6px rgba(7,45,84,.2)}
.btn.teal{background:var(--accent)}
.btn.warn{background:var(--warn)}
.btn.ghost{background:#fff;color:var(--p2)!important;border:1.5px solid var(--p2);box-shadow:none}
.btn.wa{background:#25d366}
.btn.sm{padding:6px 12px;font-size:.82rem}.btn.red{background:#c93b3b}

.slider{position:relative;overflow:hidden;background:var(--p-dark);color:#fff}
.slide{display:none;min-height:420px;padding:54px 0;background-size:cover;background-position:center;align-items:center}
.slide.active{display:flex;animation:fadeIn .45s ease}
@keyframes fadeIn{from{opacity:.65}to{opacity:1}}
.slide-inner{max-width:650px}
.slide h1,.slide h2{font-size:2.4rem;margin:0 0 14px;line-height:1.14;font-weight:800;color:#fff}
.slide p{font-size:1.06rem;opacity:.95;margin:0 0 24px}
.badge{display:inline-block;background:rgba(255,255,255,.15);border:1px solid rgba(255,255,255,.35);color:#fff;border-radius:999px;padding:5px 14px;font-weight:700;margin-bottom:14px;font-size:.84rem}
.slider-ctrl{position:absolute;bottom:18px;left:0;right:0;display:flex;justify-content:center;gap:8px;z-index:5}
.dot{width:11px;height:11px;border-radius:999px;border:0;background:rgba(255,255,255,.4);cursor:pointer;padding:0}
.dot.active{width:28px;background:#fff}
.slider-arrow{position:absolute;top:50%;transform:translateY(-50%);background:rgba(7,45,84,.65);color:#fff;border:1px solid rgba(255,255,255,.25);width:40px;height:40px;border-radius:50%;cursor:pointer;font-size:1.1rem;z-index:5}
.slider-arrow.prev{left:14px}.slider-arrow.next{right:14px}

.quick-bar{margin-top:-28px;position:relative;z-index:10}
.quick-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}
@media(max-width:860px){.quick-grid{grid-template-columns:repeat(2,1fr)}}
@media(max-width:480px){.quick-grid{grid-template-columns:1fr}}
.q-card{background:#fff;border:1px solid var(--line);border-radius:14px;padding:18px 16px;text-decoration:none;color:var(--p2);display:flex;align-items:center;gap:12px;box-shadow:0 8px 24px rgba(7,45,84,.08);transition:.18s}
.q-card:hover{transform:translateY(-3px);border-color:var(--p)}
.q-ico{width:44px;height:44px;border-radius:12px;background:var(--p-soft);color:var(--p);display:flex;align-items:center;justify-content:center;font-size:1.35rem;flex-shrink:0}
.q-card strong{display:block;font-size:.98rem;color:var(--p2)}
.q-card small{color:var(--muted);font-size:.8rem}

.quote-bar{background:#fff;border-bottom:1px solid var(--line);padding:18px 0;text-align:center;margin-top:26px}
.quote-bar blockquote{margin:0 auto;max-width:840px;font-style:italic;color:var(--p2);font-size:1.04rem;font-weight:600}

.grid{display:grid;gap:20px;grid-template-columns:repeat(auto-fit,minmax(265px,1fr))}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:22px;box-shadow:0 4px 16px rgba(7,45,84,.04)}
.card h3{margin:.2rem 0 .5rem;color:var(--p2)}
.lab-img{width:100%;height:175px;object-fit:cover;border-radius:10px;margin-bottom:12px;border:1px solid var(--line)}
.price{font-size:1.42rem;font-weight:800;color:var(--p)}.old{text-decoration:line-through;color:#8aa;margin-right:6px}
.combo{border:2px solid var(--p);position:relative}.combo .tag{position:absolute;top:-12px;right:14px;background:var(--p2);color:#fff;border-radius:999px;padding:3px 12px;font-size:.75rem;font-weight:800}
section{padding:38px 0}h2{margin:0 0 14px;color:var(--p2);font-size:1.68rem}
.sub-h{color:var(--muted);margin:-6px 0 22px;font-size:.97rem}
.tag-chip{display:inline-block;background:var(--p-soft);color:var(--p2);border-radius:999px;padding:3px 10px;font-size:.76rem;font-weight:700;margin:2px 3px 2px 0}

.detail-grid{display:grid;grid-template-columns:1.55fr .95fr;gap:22px;align-items:start}
@media(max-width:860px){.detail-grid{grid-template-columns:1fr}}
.acc-card{background:#fff;border:1px solid var(--line);border-radius:12px;margin-bottom:14px;overflow:hidden;box-shadow:0 3px 12px rgba(7,45,84,.04)}
.acc-head{padding:14px 18px;font-weight:800;color:var(--p2);background:#fff;cursor:pointer;display:flex;justify-content:space-between;align-items:center;border:0;width:100%;text-align:left;font-size:1rem}
.acc-body{padding:0 18px 16px;color:var(--ink);font-size:.94rem;white-space:pre-line}
.acc-card.closed .acc-body{display:none}
.side-box{background:#fff;border:1px solid var(--line);border-radius:12px;padding:18px;margin-bottom:14px;box-shadow:0 3px 12px rgba(7,45,84,.04)}

.ref-float-bar{position:fixed;left:0;right:0;bottom:0;z-index:45;background:linear-gradient(90deg,var(--p2),#0a447d);color:#fff;padding:8px 14px;box-shadow:0 -6px 24px rgba(7,45,84,.24);border-top:2px solid var(--p);display:flex;align-items:center;gap:10px}
.ref-float-bar.hidden{display:none}
.ticker-wrap{flex:1;overflow:hidden;position:relative;white-space:nowrap}
.ticker-track{display:inline-flex;align-items:center;gap:28px;animation:tickerMove 36s linear infinite}
.ticker-wrap:hover .ticker-track{animation-play-state:paused}
@keyframes tickerMove{0%{transform:translateX(0)}100%{transform:translateX(-50%)}}
.ticker-item{display:inline-flex;align-items:center;gap:6px;font-size:.86rem}
.ref-float-actions{display:flex;align-items:center;gap:6px;flex-shrink:0}
.ref-close-btn{background:rgba(255,255,255,.18);border:1px solid rgba(255,255,255,.35);color:#fff;border-radius:8px;padding:5px 10px;font-weight:800;cursor:pointer;font-size:.8rem}
.ref-close-btn:hover{background:rgba(255,255,255,.28)}

.cart-drawer{position:fixed;top:0;right:-410px;width:390px;max-width:94vw;height:100vh;background:#fff;box-shadow:-10px 0 36px rgba(7,45,84,.22);z-index:60;transition:.25s;display:flex;flex-direction:column}
.cart-drawer.open{right:0}
.cart-head{background:var(--p2);color:#fff;padding:16px 18px;display:flex;justify-content:space-between;align-items:center}
.cart-body{flex:1;overflow-y:auto;padding:16px}
.cart-foot{padding:16px;border-top:1px solid var(--line);background:#f8fbfd}
.cart-item{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:10px 0;border-bottom:1px solid var(--line)}

.flash{padding:12px 16px;border-radius:10px;margin:14px 0;font-weight:600}.flash.ok{background:#dff6ee;color:#0a6b4f}.flash.error{background:#fde3e3;color:#9b2222}.flash.info{background:var(--p-soft);color:var(--p2)}
form.box{max-width:500px;margin:30px auto}label{display:block;margin:12px 0 4px;font-weight:700;color:var(--p2);font-size:.92rem}
input,select,textarea{width:100%;padding:10px 12px;border:1px solid #bfd4e2;border-radius:9px;font:inherit;background:#fff}input:focus,select:focus,textarea:focus{outline:2px solid var(--p);border-color:var(--p)}
input[type=checkbox],input[type=radio]{width:auto}
table{width:100%;border-collapse:collapse;background:#fff;border-radius:12px;overflow:hidden}th,td{padding:10px;border-bottom:1px solid var(--line);text-align:left;font-size:.91rem;vertical-align:top}
th{background:var(--p-soft);color:var(--p2)}.scroll{overflow-x:auto}
.pill{padding:3px 10px;border-radius:999px;font-size:.77rem;font-weight:700;background:var(--p-soft);color:var(--p2)}
.pill.pendiente,.pill.disponible,.pill.por_validar,.pill.codigo_sede{background:#fff0d6;color:#8a5a00}.pill.confirmada,.pill.aplicado{background:#dff0ff;color:#0b5ea8}.pill.atendida,.pill.usado,.pill.validado,.pill.cobrado_sede{background:#dff6ee;color:#0a6b4f}.pill.cancelada,.pill.anulado,.pill.rechazado{background:#eee;color:#666}
.stat{font-size:2rem;font-weight:800;color:var(--p)}
footer{background:var(--p-dark);color:#d7e8f5;padding:38px 0;margin-top:46px;border-top:3px solid var(--p)}footer a{color:#7cd4ff}
.inline{display:inline}.inline button{font:inherit}.row{display:flex;gap:12px;flex-wrap:wrap;align-items:end}.row>*{flex:1;min-width:150px}

.video-wrap{position:relative;padding-bottom:56.25%;height:0;overflow:hidden;border-radius:14px;border:1px solid var(--line);background:#000}
.video-wrap iframe,.video-wrap video{position:absolute;top:0;left:0;width:100%;height:100%;border:0}

.chat-fab{position:fixed;right:20px;bottom:68px;z-index:50;background:linear-gradient(135deg,var(--p2),var(--p));color:#fff;border:0;border-radius:999px;padding:12px 18px;font-weight:800;font-size:.9rem;cursor:pointer;box-shadow:0 8px 24px rgba(7,45,84,.32);display:flex;align-items:center;gap:8px}
.chat-box{position:fixed;right:20px;bottom:124px;width:375px;max-width:calc(100vw - 32px);height:500px;max-height:calc(100vh - 150px);background:#fff;border:1px solid var(--line);border-radius:18px;box-shadow:0 14px 40px rgba(7,45,84,.25);display:none;flex-direction:column;overflow:hidden;z-index:50}
.chat-box.open{display:flex}
.chat-head{background:linear-gradient(135deg,var(--p2),var(--p));color:#fff;padding:12px 14px;display:flex;align-items:center;justify-content:space-between}
.chat-head strong{font-size:1rem;display:block}.chat-head small{opacity:.9;font-size:.78rem}
.chat-close{background:rgba(255,255,255,.2);border:0;color:#fff;border-radius:8px;width:30px;height:30px;cursor:pointer;font-weight:800}
.chat-asesor-bar{background:var(--p-soft);padding:8px 10px;border-bottom:1px solid var(--line);display:flex;gap:6px;flex-wrap:wrap;align-items:center;justify-content:space-between}
.chat-asesor-bar span{font-size:.76rem;font-weight:700;color:var(--p2)}
.call-chip{display:inline-flex;align-items:center;gap:4px;background:#fff;border:1px solid var(--p);color:var(--p2);border-radius:999px;padding:4px 9px;font-size:.75rem;font-weight:700;text-decoration:none}
.call-chip.wa{background:#25d366;border-color:#25d366;color:#fff}
.call-chip.cita{background:var(--warn);border-color:var(--warn);color:#fff}
.chat-msgs{flex:1;padding:12px;overflow-y:auto;display:flex;flex-direction:column;gap:9px;background:#f8fbfd}
.msg{max-width:88%;padding:9px 12px;border-radius:14px;font-size:.9rem;white-space:pre-line}
.msg.bot{background:#fff;border:1px solid var(--line);color:var(--ink);align-self:flex-start;border-bottom-left-radius:4px}
.msg.usr{background:var(--p2);color:#fff;align-self:flex-end;border-bottom-right-radius:4px}
.chat-quick{padding:6px 10px;display:flex;gap:6px;overflow-x:auto;background:#fff;border-top:1px solid var(--line)}
.chat-quick button{background:var(--p-soft);color:var(--p2);border:0;border-radius:999px;padding:4px 10px;font-size:.76rem;font-weight:700;white-space:nowrap;cursor:pointer}
.chat-form{display:flex;padding:8px;gap:6px;background:#fff;border-top:1px solid var(--line)}
.chat-form input{flex:1;padding:8px 10px;font-size:.9rem}
.chat-form button{background:var(--p);color:#fff;border:0;border-radius:9px;padding:0 14px;font-weight:700;cursor:pointer}
.cred-box{background:linear-gradient(135deg,#e8f6fc,#ffffff);border:2px solid var(--p);border-radius:14px;padding:18px;margin-bottom:18px}
.cred-code{font-family:monospace;font-size:1.35rem;font-weight:900;background:var(--p2);color:#fff;padding:6px 14px;border-radius:8px;letter-spacing:1px;display:inline-block}
.sede-code-badge{font-family:monospace;font-size:1.25rem;font-weight:900;background:#e86f2c;color:#fff;padding:6px 14px;border-radius:8px;letter-spacing:1px;display:inline-block}
.ref-status{margin-top:6px;font-size:.88rem;font-weight:700;padding:8px 12px;border-radius:8px;display:none}
.ref-status.ok{display:block;background:#dff6ee;color:#0a6b4f}
.ref-status.bad{display:block;background:#fde3e3;color:#9b2222}
.stars{color:#f59e0b;font-weight:800;letter-spacing:1px}
.pay-box{background:#f8fbfd;border:1.5px solid var(--p);border-radius:12px;padding:16px;margin:16px 0}
.yape-detail{background:#f7f2fc;border:1px solid #d4b8e0;border-radius:10px;padding:12px 14px;margin-top:10px}
.sede-pay-detail{background:#fff6ef;border:1px solid #f2c5a2;border-radius:10px;padding:12px 14px;margin-top:10px}
.up-inline{margin-top:8px;padding:10px;background:var(--p-soft);border:1px solid #b8dff5;border-radius:9px;display:none}
.up-inline.open{display:block}
</style></head><body>
{% if anuncio %}<div class="top">{{ anuncio }}</div>{% endif %}

<header class="nav"><div class="wrap">
  <a class="logo" href="{{ url_for('index') }}">
    <img src="/logo-biolabmc.jpg" alt="{{ S.nombre_lab }} · Tu salud es nuestra prioridad" class="logo-img">
  </a>

  <div class="main-links">
    <a href="{{ url_for('index') }}">Inicio</a>
    <a href="{{ url_for('catalogo') }}">Servicios</a>
    <a href="{{ url_for('medicos_page') }}">Médicos</a>
    <a href="{{ url_for('referencias_page') }}">Comentarios</a>
    <a href="{{ url_for('domicilio') }}">Domicilio</a>
    <a href="{{ url_for('sedes_page') }}">Sede y Mapa</a>
  </div>

  <nav class="actions">
    <a class="btn sm warn" href="{{ url_for('cita_nueva') }}">📅 Pedir / Agendar</a>
    <button type="button" class="btn sm" onclick="abrirCarrito()">🛒 Carrito (<span id="cartCount">0</span>)</button>
    {% if user %}
      {% if user.rol in ('admin','staff') %}
        <a class="btn sm alt" href="{{ url_for('admin_inicio') }}">⚙️ Admin</a>
      {% endif %}
      <a class="btn sm teal" href="{{ url_for('panel') }}">📄 Resultados</a>
      <form class="inline" method="post" action="{{ url_for('salir') }}"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button class="btn ghost sm">Salir</button></form>
    {% else %}
      <a class="btn sm teal" href="{{ url_for('login', modo='paciente') }}">📄 Resultados</a>
      <a class="btn sm alt" href="{{ url_for('login', modo='admin') }}">🔐 Admin</a>
    {% endif %}
  </nav>
</div></header>

<aside class="cart-drawer" id="cartDrawer" aria-label="Carrito de servicios">
  <div class="cart-head">
    <strong>🛒 Carrito {{ S.nombre_lab }}</strong>
    <button type="button" class="chat-close" onclick="cerrarCarrito()">✕</button>
  </div>
  <div class="cart-body" id="cartBody">
    <p style="color:var(--muted)">Aún no has agregado análisis o perfiles a tu pedido.</p>
  </div>
  <div class="cart-foot">
    <div style="display:flex;justify-content:space-between;margin-bottom:4px">
      <span>Subtotal:</span><strong id="cartSub">S/ 0.00</strong>
    </div>
    <div style="display:flex;justify-content:space-between;margin-bottom:8px;color:var(--accent)">
      <span>Descuento web ({{ '%g'|format(descuento) }}%):</span><strong id="cartDesc">− S/ 0.00</strong>
    </div>
    <div style="display:flex;justify-content:space-between;font-size:1.15rem;margin-bottom:12px;color:var(--p2)">
      <strong>Total estimado:</strong><strong id="cartTot">S/ 0.00</strong>
    </div>
    <button type="button" class="btn warn" style="width:100%" onclick="irAgendarDesdeCarrito()">Finalizar pedido y métodos de pago</button>
  </div>
</aside>

<div class="wrap">{% for cat,msg in get_flashed_messages(with_categories=true) %}<div class="flash {{ cat }}">{{ msg }}</div>{% endfor %}</div>
{% block body %}{% endblock %}

<footer><div class="wrap">
  <div class="row">
    <div>
      <strong style="font-size:1.15rem;color:#fff">{{ S.nombre_lab }} · Laboratorio Clínico</strong><br>
      <span style="font-size:.88rem;opacity:.9">Tu salud es nuestra prioridad · Ginecología, Pediatría, Medicina General y Análisis Clínicos.</span><br><br>
      🕒 {{ S.horario_texto }}<br>
      📘 <a href="{{ S.facebook_url }}" target="_blank" rel="noopener">Facebook Oficial {{ S.nombre_lab }}</a><br>
      ✉️ <a href="mailto:{{ S.email_contacto }}">{{ S.email_contacto }}</a>
    </div>
    <div>
      <strong>Sede Única</strong><br>
      📍 {{ dir_sede }}<br>
      🗺️ <a href="{{ maps_url }}" target="_blank" rel="noopener">Abrir en Google Maps →</a><br>
      <a href="{{ url_for('medicos_page') }}">Especialidades y Médicos</a><br>
      <a href="{{ url_for('referencias_page') }}">Comentarios de Pacientes</a>
    </div>
    <div>
      <strong>Contacto</strong><br>
      📱 Celular: <a href="tel:{{ cel_uri }}">{{ cel_contacto }}</a><br>
      💬 <a target="_blank" rel="noopener" href="https://wa.me/{{ S.whatsapp }}?text=Hola%20{{ S.nombre_lab|urlencode }}%2C%20quisiera%20hacer%20una%20consulta">WhatsApp {{ cel_contacto }}</a>
    </div>
  </div>
</div></footer>

<div class="ref-float-bar" id="refFloatBar" role="region" aria-label="Cinta de comentarios de pacientes">
  <div class="ticker-wrap">
    <div class="ticker-track" id="tickerTrack">
      {% if testimonios_lista %}
        {% for _ in [1, 2] %}
          {% for t in testimonios_lista %}
            <span class="ticker-item">
              <span class="stars">{{ '★' * t.calificacion }}</span>
              <b>{{ t.paciente_nombre }}</b>{% if t.medico_nombre %} ({{ t.medico_nombre }}){% endif %}:
              <span>«{{ t.comentario }}»</span> ·
            </span>
          {% endfor %}
        {% endfor %}
      {% else %}
        <span class="ticker-item">💬 Comparte tu experiencia y cómo fueron los médicos contigo en {{ S.nombre_lab }}.</span>
        <span class="ticker-item">💬 Comparte tu experiencia y cómo fueron los médicos contigo en {{ S.nombre_lab }}.</span>
      {% endif %}
    </div>
  </div>
  <div class="ref-float-actions">
    <a class="btn sm warn" href="{{ url_for('referencias_page') }}">✍️ Comentar</a>
    <button type="button" class="ref-close-btn" id="btnCerrarRefBar" title="Cerrar cinta">✕ Cerrar</button>
  </div>
</div>

<button class="chat-fab" id="chatToggle" type="button">💬 Asistente IA</button>
<div class="chat-box" id="chatBox" aria-live="polite">
  <div class="chat-head">
    <div>
      <strong>Asistente Virtual {{ S.nombre_lab }}</strong>
      <small>Costos, preparación y citas</small>
    </div>
    <button class="chat-close" id="chatClose" type="button" title="Cerrar">✕</button>
  </div>
  <div class="chat-asesor-bar">
    <span>Contacto:</span>
    <div style="display:flex;gap:4px;flex-wrap:wrap">
      <a class="call-chip" href="tel:{{ cel_uri }}">📱 {{ cel_contacto }}</a>
      <a class="call-chip wa" target="_blank" rel="noopener" href="https://wa.me/{{ S.whatsapp }}?text=Hola%2C%20quisiera%20comunicarme%20con%20{{ S.nombre_lab|urlencode }}">WhatsApp</a>
    </div>
  </div>
  <div class="chat-msgs" id="chatMsgs">
    <div class="msg bot">Bienvenido a <b>{{ S.nombre_lab }}</b> 🔬. Pregúntame por costos, análisis, especialidades, preparación o cómo agendar tu cita paso a paso.</div>
  </div>
  <div class="chat-quick">
    <button type="button" onclick="enviarRapido('¿Cuáles son los costos?')">💰 Costos</button>
    <button type="button" onclick="enviarRapido('¿Cómo agendo mi cita paso a paso?')">📅 Agendar cita</button>
    <button type="button" onclick="enviarRapido('¿Dónde queda la sede y cómo llego en Google Maps?')">📍 Sede / Maps</button>
  </div>
  <form class="chat-form" id="chatForm">
    <input type="text" id="chatInput" placeholder="Escribe tu consulta aquí..." autocomplete="off" required>
    <button type="submit">Enviar</button>
  </form>
</div>

<script>
(function(){
  const bar = document.getElementById('refFloatBar');
  const btn = document.getElementById('btnCerrarRefBar');
  if (sessionStorage.getItem('biolabmc_refbar_closed') === '1') {
    bar.classList.add('hidden');
    document.body.style.paddingBottom = '16px';
  }
  btn.onclick = function(){
    bar.classList.add('hidden');
    document.body.style.paddingBottom = '16px';
    sessionStorage.setItem('biolabmc_refbar_closed', '1');
  };
})();

const CART_KEY = 'biolabmc_cart_v1';
const PCT_WEB_CART = {{ descuento }};
function getCart(){try{return JSON.parse(localStorage.getItem(CART_KEY)||'[]');}catch(e){return [];}}
function saveCart(arr){localStorage.setItem(CART_KEY,JSON.stringify(arr));renderCart();}
function agregarCarrito(tipo,id,nombre,precio){
  const c=getCart();
  if(!c.some(x=>x.tipo===tipo && x.id===id)){
    c.push({tipo,id,nombre,precio:parseFloat(precio)});
    saveCart(c);
  }
  abrirCarrito();
}
function quitarCarrito(idx){const c=getCart();c.splice(idx,1);saveCart(c);}
function abrirCarrito(){document.getElementById('cartDrawer').classList.add('open');}
function cerrarCarrito(){document.getElementById('cartDrawer').classList.remove('open');}
function renderCart(){
  const c=getCart();
  document.getElementById('cartCount').textContent=c.length;
  const body=document.getElementById('cartBody');
  if(!c.length){
    body.innerHTML='<p style="color:var(--muted)">Aún no has agregado análisis o perfiles a tu pedido.</p>';
    document.getElementById('cartSub').textContent='S/ 0.00';
    document.getElementById('cartDesc').textContent='− S/ 0.00';
    document.getElementById('cartTot').textContent='S/ 0.00';
    return;
  }
  let sub=0;
  body.innerHTML=c.map((item,i)=>{
    sub+=item.precio;
    return `<div class="cart-item">
      <div><strong style="font-size:.9rem;color:var(--p2)">${item.nombre}</strong><br><small style="color:var(--muted)">S/ ${item.precio.toFixed(2)}</small></div>
      <button type="button" class="btn red sm" onclick="quitarCarrito(${i})">✕</button>
    </div>`;
  }).join('');
  const desc=Math.round(sub*PCT_WEB_CART)/100;
  document.getElementById('cartSub').textContent='S/ '+sub.toFixed(2);
  document.getElementById('cartDesc').textContent='− S/ '+desc.toFixed(2);
  document.getElementById('cartTot').textContent='S/ '+Math.max(0,sub-desc).toFixed(2);
}
function irAgendarDesdeCarrito(){
  const c=getCart();
  const ps=c.filter(x=>x.tipo==='prueba').map(x=>x.id).join(',');
  const cs=c.filter(x=>x.tipo==='combo').map(x=>x.id).join(',');
  window.location.href="{{ url_for('cita_nueva') }}?p="+ps+"&c="+cs;
}
renderCart();

(function(){
  const box=document.getElementById('chatBox'),
        btn=document.getElementById('chatToggle'),
        cls=document.getElementById('chatClose'),
        msgs=document.getElementById('chatMsgs'),
        form=document.getElementById('chatForm'),
        inp=document.getElementById('chatInput');
  const hist=[];
  btn.onclick=()=>{box.classList.toggle('open');if(box.classList.contains('open'))inp.focus();};
  cls.onclick=()=>box.classList.remove('open');

  function addMsg(txt, who){
    const d=document.createElement('div');
    d.className='msg '+who;
    d.textContent=txt;
    msgs.appendChild(d);
    msgs.scrollTop=msgs.scrollHeight;
    return d;
  }
  window.enviarRapido=function(t){inp.value=t;form.dispatchEvent(new Event('submit'));};
  form.onsubmit=async function(e){
    e.preventDefault();
    const txt=inp.value.trim();
    if(!txt)return;
    addMsg(txt,'usr');
    hist.push({role:'user',text:txt});
    inp.value='';
    const wait=addMsg('Consultando...','bot');
    try{
      const r=await fetch('/api/chat',{
        method:'POST',
        headers:{'Content-Type':'application/json','X-CSRF-Token':'{{ csrf_token() }}'},
        body:JSON.stringify({mensaje:txt,historial:hist.slice(-6)})
      });
      const data=await r.json();
      const respTxt=data.respuesta||'No pude procesar tu consulta.';
      wait.textContent=respTxt;
      hist.push({role:'bot',text:respTxt});
      const actDiv=document.createElement('div');
      actDiv.style.marginTop='8px';actDiv.style.display='flex';actDiv.style.gap='5px';actDiv.style.flexWrap='wrap';
      if(data.mostrar_cita){
        actDiv.innerHTML+='<a class="call-chip cita" href="{{ url_for('cita_nueva') }}">📅 Pedir / Agendar cita</a>';
      }
      if(data.mostrar_asesor){
        actDiv.innerHTML+=
          '<a class="call-chip" href="tel:{{ cel_uri }}">📱 {{ cel_contacto }}</a>' +
          '<a class="call-chip wa" target="_blank" rel="noopener" href="https://wa.me/{{ S.whatsapp }}?text=Hola%2C%20quisiera%20comunicarme%20con%20{{ S.nombre_lab|urlencode }}">💬 WhatsApp</a>';
      }
      if(actDiv.innerHTML)wait.appendChild(actDiv);
    }catch(err){
      wait.textContent='Error de conexión. Puedes escribirnos o llamar al {{ cel_contacto }}.';
    }
    msgs.scrollTop=msgs.scrollHeight;
  };
})();
</script>
</body></html>"""

T["index.html"] = r"""{% extends 'base.html' %}{% block body %}
<div class="slider" id="heroSlider">
  <div class="slide active" style="background-image:linear-gradient(115deg,rgba(4,28,54,.92) 0%,rgba(7,45,84,.84) 55%,rgba(0,141,201,.75) 100%),url('https://images.unsplash.com/photo-1579154204601-01588f351e67?auto=format&fit=crop&w=1500&q=80')">
    <div class="wrap"><div class="slide-inner">
      <span class="badge">🔬 {{ S.nombre_lab }} · Ginecología · Pediatría · Medicina General</span>
      <h1>{{ S.hero_titulo }}</h1>
      <p>{{ S.hero_sub }}</p>
      <div style="display:flex;gap:10px;flex-wrap:wrap">
        <a class="btn warn" href="{{ url_for('cita_nueva') }}">📅 Pedir / Agendar cita</a>
        <a class="btn teal" href="{{ url_for('panel') if user else url_for('login', modo='paciente') }}">📄 Resultados PDF</a>
        <a class="btn ghost" style="background:#fff" href="{{ maps_url }}" target="_blank" rel="noopener">📍 {{ dir_sede }}</a>
      </div>
    </div></div>
  </div>

  <div class="slide" style="background-image:linear-gradient(115deg,rgba(4,28,54,.92) 0%,rgba(7,45,84,.82) 55%,rgba(0,168,150,.78) 100%),url('https://images.unsplash.com/photo-1584515933487-779824d29309?auto=format&fit=crop&w=1500&q=80')">
    <div class="wrap"><div class="slide-inner">
      <span class="badge">🏠 Laboratorio a Domicilio {{ S.nombre_lab }}</span>
      <h2>Llevamos el laboratorio a la puerta de tu casa</h2>
      <p>Toma de muestras clínicas y atención en la comodidad de tu hogar o en {{ dir_sede }}.</p>
      <div style="display:flex;gap:10px;flex-wrap:wrap">
        <a class="btn warn" href="{{ url_for('cita_nueva', modalidad='domicilio') }}">🏠 Pedir servicio a domicilio</a>
        <a class="btn ghost" style="background:#fff" href="{{ url_for('domicilio') }}">Ver cómo funciona</a>
      </div>
    </div></div>
  </div>

  <button type="button" class="slider-arrow prev" onclick="moverSlide(-1)" aria-label="Anterior">❮</button>
  <button type="button" class="slider-arrow next" onclick="moverSlide(1)" aria-label="Siguiente">❯</button>
  <div class="slider-ctrl" id="sliderDots"></div>
</div>

<div class="quick-bar"><div class="wrap">
  <div class="quick-grid">
    <a class="q-card" href="{{ url_for('cita_nueva') }}">
      <div class="q-ico">📅</div>
      <div><strong>Pedir / Agendar</strong><small>Elige tus análisis y fecha</small></div>
    </a>
    <a class="q-card" href="{{ url_for('medicos_page') }}">
      <div class="q-ico">🩺</div>
      <div><strong>Especialidades</strong><small>Gineco · Pediatría · Med. Gral.</small></div>
    </a>
    <a class="q-card" href="{{ url_for('referencias_page') }}">
      <div class="q-ico">💬</div>
      <div><strong>Comentarios</strong><small>Experiencias y trato médico</small></div>
    </a>
    <a class="q-card" href="{{ maps_url }}" target="_blank" rel="noopener">
      <div class="q-ico">📍</div>
      <div><strong>Google Maps</strong><small>Av. El Triunfo 478, VMT</small></div>
    </a>
  </div>
</div></div>

{% if S.frase_institucional %}
<div class="quote-bar"><div class="wrap">
  <blockquote>{{ S.frase_institucional }}</blockquote>
</div></div>
{% endif %}

<section><div class="wrap">
  <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:16px">
    <div>
      <h2 style="margin:0">Especialidades y Médicos · {{ S.nombre_lab }}</h2>
      <p class="sub-h" style="margin:4px 0 0">Ginecología, Pediatría y Medicina General en {{ dir_sede }}.</p>
    </div>
    <a class="btn alt sm" href="{{ url_for('medicos_page') }}">Ver todos los médicos</a>
  </div>
  <div class="grid">
    {% for m in medicos_lista %}
    <div class="card">
      <span class="tag-chip">{{ m.especialidad }}</span>
      <h3>{{ m.nombre }}</h3>
      {% if m.cmp %}<p style="margin:2px 0;font-size:.84rem;color:var(--muted)">Registro: <b>{{ m.cmp }}</b></p>{% endif %}
      <p style="margin:6px 0;font-size:.88rem">🕒 {{ m.horario }}</p>
      {% if m.descripcion %}<p style="font-size:.86rem;color:var(--muted)">{{ m.descripcion }}</p>{% endif %}
      <a class="btn sm warn" style="margin-top:8px" href="{{ url_for('cita_nueva', medico=m.nombre) }}">Agendar con {{ m.especialidad }}</a>
    </div>
    {% endfor %}
  </div>
</div></section>

<section style="background:#fff;border-top:1px solid var(--line);border-bottom:1px solid var(--line)"><div class="wrap">
  <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:16px">
    <div>
      <h2 style="margin:0">Cómo les fue a nuestros pacientes y cómo fueron los médicos</h2>
      <p class="sub-h" style="margin:4px 0 0">Testimonios reales de atención en {{ S.nombre_lab }}.</p>
    </div>
    <a class="btn warn sm" href="{{ url_for('referencias_page') }}">✍️ Dejar mi comentario</a>
  </div>
  <div class="grid">
    {% for t in testimonios_lista[:3] %}
    <div class="card">
      <div class="stars">{{ '★' * t.calificacion }}{{ '☆' * (5 - t.calificacion) }}</div>
      <p style="margin:10px 0;font-size:.93rem">«{{ t.comentario }}»</p>
      <div style="font-size:.85rem;color:var(--p2);font-weight:700">— {{ t.paciente_nombre }}</div>
      {% if t.medico_nombre %}<div style="font-size:.82rem;color:var(--muted)">Médico: {{ t.medico_nombre }}</div>{% endif %}
    </div>
    {% endfor %}
  </div>
</div></section>

<section><div class="wrap">
  <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:16px">
    <div>
      <h2 style="margin:0">Servicios y Análisis más frecuentes</h2>
      <p class="sub-h" style="margin:4px 0 0">Haz clic en un servicio para ver qué es, para qué sirve, cuándo hacerlo y cómo interpretar resultados.</p>
    </div>
    <a class="btn alt sm" href="{{ url_for('catalogo') }}">Ver todos los servicios</a>
  </div>
  <div class="grid">
    {% for p in pruebas %}
    <div class="card">
      <small style="color:var(--p);font-weight:700">{{ p.categoria }}</small>
      <h3><a style="color:var(--p2);text-decoration:none" href="{{ url_for('servicio_detalle', pid=p.id) }}">{{ p.nombre }}</a></h3>
      <div class="price">{{ p.precio|money }}</div>
      {% if p.indicaciones %}<p style="font-size:.86rem;color:var(--muted)">ℹ️ {{ p.indicaciones }}</p>{% endif %}
      <div style="display:flex;gap:8px;margin-top:12px;flex-wrap:wrap">
        <a class="btn sm ghost" href="{{ url_for('servicio_detalle', pid=p.id) }}">Ver guía</a>
        <button type="button" class="btn sm" onclick="agregarCarrito('prueba',{{ p.id }},{{ p.nombre|tojson }},{{ p.precio }})">+ Carrito</button>
        <a class="btn sm warn" href="{{ url_for('cita_nueva', p=p.id) }}">Pedir</a>
      </div>
    </div>
    {% endfor %}
  </div>
</div></section>

{% if combos %}
<section id="perfiles" style="background:#fff;border-top:1px solid var(--line);border-bottom:1px solid var(--line)"><div class="wrap">
  <h2>Perfiles de Bienestar y Chequeos</h2>
  <div class="grid">
    {% for c in combos %}
    <div class="card combo">
      <span class="tag">PERFIL</span>
      <h3>{{ c.titulo }}</h3>
      <p>{{ c.descripcion }}</p>
      <div>{% if c.precio_normal %}<span class="old">{{ c.precio_normal|money }}</span>{% endif %}<span class="price">{{ c.precio|money }}</span></div>
      <div style="display:flex;gap:8px;margin-top:12px">
        <button type="button" class="btn sm" onclick="agregarCarrito('combo',{{ c.id }},{{ c.titulo|tojson }},{{ c.precio }})">+ Al carrito</button>
        <a class="btn sm warn" href="{{ url_for('cita_nueva', c=c.id) }}">Pedir perfil</a>
      </div>
    </div>
    {% endfor %}
  </div>
</div></section>
{% endif %}

{% if yt_embed or S.video_url %}
<section><div class="wrap">
  <h2>Conoce {{ S.nombre_lab }}</h2>
  <div class="video-wrap">
    {% if yt_embed %}
      <iframe src="{{ yt_embed }}" title="Video institucional {{ S.nombre_lab }}" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
    {% else %}
      <video controls preload="metadata"><source src="{{ S.video_url }}"></video>
    {% endif %}
  </div>
</div></section>
{% endif %}

<section><div class="wrap">
  <h2>Nuestra Sede · {{ S.nombre_lab }}</h2>
  <div class="card">
    <h3 style="margin-top:0">📍 {{ dir_sede }}</h3>
    <p style="margin:4px 0 12px;color:var(--muted)">🕒 {{ S.horario_texto }} · 📱 Celular: <b>{{ cel_contacto }}</b></p>
    <div style="margin-bottom:14px">
      <span class="tag-chip">Análisis Clínicos</span>
      <span class="tag-chip">Ginecología</span>
      <span class="tag-chip">Pediatría</span>
      <span class="tag-chip">Medicina General</span>
      <span class="tag-chip">🏠 A domicilio</span>
    </div>
    <div style="display:flex;gap:10px;flex-wrap:wrap">
      <a class="btn" href="{{ maps_url }}" target="_blank" rel="noopener">🗺️ Ver ubicación en Google Maps</a>
      <a class="btn warn" href="{{ url_for('cita_nueva') }}">📅 Agendar en esta sede</a>
    </div>
  </div>
</div></section>

<script>
(function(){
  const slides=document.querySelectorAll('#heroSlider .slide');
  const dotsBox=document.getElementById('sliderDots');
  let idx=0, timer;
  slides.forEach((_,i)=>{
    const b=document.createElement('button');
    b.className='dot'+(i===0?' active':'');
    b.onclick=()=>irSlide(i);
    dotsBox.appendChild(b);
  });
  function irSlide(n){
    slides[idx].classList.remove('active');
    dotsBox.children[idx].classList.remove('active');
    idx=(n+slides.length)%slides.length;
    slides[idx].classList.add('active');
    dotsBox.children[idx].classList.add('active');
    clearInterval(timer);
    timer=setInterval(()=>irSlide(idx+1),6500);
  }
  window.moverSlide=d=>irSlide(idx+d);
  timer=setInterval(()=>irSlide(idx+1),6500);
})();
</script>
{% endblock %}"""

T["servicio_detalle.html"] = r"""{% extends 'base.html' %}{% block body %}<section><div class="wrap">
<p><a href="{{ url_for('catalogo') }}">← Volver a servicios</a></p>
<h2>{{ p.nombre }}</h2>
<p class="sub-h">Categoría: <b>{{ p.categoria }}</b> · Sede: {{ dir_sede }}</p>

<div class="detail-grid">
  <div>
    <div class="acc-card">
      <button type="button" class="acc-head" onclick="this.parentElement.classList.toggle('closed')">
        <span>¿Qué es?</span><span>⌃</span>
      </button>
      <div class="acc-body">{{ d.que_es }}</div>
    </div>

    <div class="acc-card">
      <button type="button" class="acc-head" onclick="this.parentElement.classList.toggle('closed')">
        <span>¿Para qué sirve?</span><span>⌃</span>
      </button>
      <div class="acc-body">{{ d.para_que_sirve }}</div>
    </div>

    <div class="acc-card">
      <button type="button" class="acc-head" onclick="this.parentElement.classList.toggle('closed')">
        <span>¿Cuándo hacerlo?</span><span>⌃</span>
      </button>
      <div class="acc-body">{{ d.cuando_hacerlo }}</div>
    </div>

    <div class="acc-card">
      <button type="button" class="acc-head" onclick="this.parentElement.classList.toggle('closed')">
        <span>¿Cómo interpretar los resultados?</span><span>⌃</span>
      </button>
      <div class="acc-body">{{ d.interpretacion }}</div>
    </div>
  </div>

  <div>
    <div class="side-box">
      <small style="color:var(--muted);font-weight:700">Precio del Servicio</small>
      <div class="price" style="font-size:1.85rem;margin:6px 0 14px">{{ p.precio|money }}</div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <a class="btn warn" style="flex:1" href="{{ url_for('cita_nueva', p=p.id) }}">+ Agendar</a>
        <button type="button" class="btn" onclick="agregarCarrito('prueba',{{ p.id }},{{ p.nombre|tojson }},{{ p.precio }})">+ Carrito</button>
      </div>
    </div>

    <div class="side-box">
      <h3 style="margin-top:0;font-size:1rem">🧪 Tipo de muestra</h3>
      <p style="margin:0;font-size:.92rem">{{ d.tipo_muestra }}</p>
    </div>

    <div class="side-box">
      <h3 style="margin-top:0;font-size:1rem">📋 Preparación para el examen</h3>
      <p style="margin:0;font-size:.92rem">• {{ d.preparacion }}</p>
    </div>

    <div class="side-box">
      <h3 style="margin-top:0;font-size:1rem">📌 Condiciones preanalíticas</h3>
      <p style="margin:0;font-size:.92rem;white-space:pre-line">• {{ d.condiciones }}</p>
    </div>
  </div>
</div>
</div></section>{% endblock %}"""

T["medicos.html"] = r"""{% extends 'base.html' %}{% block body %}<section><div class="wrap">
<h2>Especialidades y Médicos · {{ S.nombre_lab }}</h2>
<p class="sub-h">Contamos con Ginecología, Pediatría y Medicina General en {{ dir_sede }}.</p>

<div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:20px">
  <a class="btn sm {{ '' if not esp else 'ghost' }}" href="{{ url_for('medicos_page') }}">Todas las especialidades</a>
  {% for e in especialidades %}
    <a class="btn sm {{ '' if e==esp else 'ghost' }}" href="{{ url_for('medicos_page', esp=e) }}">{{ e }}</a>
  {% endfor %}
</div>

<div class="grid">
  {% for m in medicos %}
  <div class="card">
    <span class="tag-chip">{{ m.especialidad }}</span>
    <h3>{{ m.nombre }}</h3>
    {% if m.cmp %}<p style="margin:4px 0;font-size:.86rem;color:var(--muted)"><b>CMP:</b> {{ m.cmp }}</p>{% endif %}
    <p style="margin:6px 0;font-size:.9rem">📍 {{ m.sede or dir_sede }}</p>
    <p style="margin:6px 0;font-size:.9rem">🕒 <b>Horario:</b> {{ m.horario }}</p>
    {% if m.descripcion %}<p style="font-size:.88rem;color:var(--muted)">{{ m.descripcion }}</p>{% endif %}
    <a class="btn sm warn" style="margin-top:10px" href="{{ url_for('cita_nueva', medico=m.nombre) }}">📅 Agendar consulta</a>
  </div>
  {% else %}<p>No hay médicos registrados con ese filtro.</p>{% endfor %}
</div>
</div></section>{% endblock %}"""

T["referencias.html"] = r"""{% extends 'base.html' %}{% block body %}<section><div class="wrap">
<h2>Comentarios de Pacientes y Trato Médico · {{ S.nombre_lab }}</h2>
<p class="sub-h">Cuéntanos cómo te fue y cómo fueron los médicos contigo en {{ S.nombre_lab }}. (El 10% por referido se aplica al pedir o agendar).</p>

<form method="post" class="card" style="margin-bottom:24px;max-width:780px">
  <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
  <h3 style="margin-top:0">✍️ Dejar tu comentario sobre cómo te fue y los médicos</h3>
  <div class="row">
    <div>
      <label>Tu nombre o iniciales *</label>
      <input name="paciente_nombre" required placeholder="Ej: Ana Torres R.">
    </div>
    <div>
      <label>Médico o especialidad (opcional)</label>
      <select name="medico_nombre">
        <option value="">— Seleccionar médico —</option>
        {% for m in medicos_lista %}<option value="{{ m.nombre }}">{{ m.nombre }} ({{ m.especialidad }})</option>{% endfor %}
        <option value="Ginecología">Ginecología</option>
        <option value="Pediatría">Pediatría</option>
        <option value="Medicina General">Medicina General</option>
      </select>
    </div>
    <div>
      <label>Calificación</label>
      <select name="calificacion">
        <option value="5" selected>★★★★★ (5 - Excelente)</option>
        <option value="4">★★★★☆ (4 - Muy buena)</option>
        <option value="3">★★★☆☆ (3 - Buena)</option>
        <option value="2">★★☆☆☆ (2 - Regular)</option>
        <option value="1">★☆☆☆☆ (1 - A mejorar)</option>
      </select>
    </div>
  </div>
  <label>¿Cómo te fue y cómo fueron los médicos contigo? *</label>
  <textarea name="comentario" rows="3" required placeholder="Escribe aquí tu experiencia: cómo te trataron los médicos, la atención y cómo te fue..."></textarea><br>
  <button class="btn teal">Publicar comentario</button>
</form>

<h3>💬 Todos los comentarios de pacientes</h3>
<div class="grid">
  {% for t in testimonios_lista %}
  <div class="card">
    <div style="display:flex;justify-content:space-between;align-items:center">
      <span class="stars">{{ '★' * t.calificacion }}{{ '☆' * (5 - t.calificacion) }}</span>
      <small style="color:var(--muted)">{{ t.creado[:10] }}</small>
    </div>
    <p style="margin:10px 0;font-size:.93rem">«{{ t.comentario }}»</p>
    <div style="font-size:.86rem;color:var(--p2);font-weight:700">— {{ t.paciente_nombre }}</div>
    {% if t.medico_nombre %}<div style="font-size:.82rem;color:var(--muted)">🩺 {{ t.medico_nombre }}</div>{% endif %}
  </div>
  {% else %}<p>Aún no hay comentarios publicados.</p>{% endfor %}
</div>
</div></section>{% endblock %}"""

T["catalogo.html"] = r"""{% extends 'base.html' %}{% block body %}<section><div class="wrap">
<h2>Servicios, Análisis y Especialidades · {{ S.nombre_lab }}</h2>
<p class="sub-h">Haz clic en <b>Ver guía</b> para ver qué es, para qué sirve, cuándo hacerlo y cómo interpretar resultados.</p>

<form class="row" method="get">
  <input name="q" value="{{ texto }}" placeholder="Buscar: hemograma, glucosa, ginecología, pediatría…">
  <select name="cat">
    <option value="">Todas las categorías</option>
    {% for c in categorias %}<option value="{{ c }}" {{ 'selected' if c==cat }}>{{ c }}</option>{% endfor %}
  </select>
  <button class="btn">Buscar</button>
</form>

<div style="display:flex;gap:8px;flex-wrap:wrap;margin:14px 0 22px">
  <a class="btn sm {{ '' if not cat else 'ghost' }}" href="{{ url_for('catalogo') }}">Todos</a>
  {% for c in categorias %}
    <a class="btn sm {{ '' if c==cat else 'ghost' }}" href="{{ url_for('catalogo', cat=c) }}">{{ c }}</a>
  {% endfor %}
</div>

<div class="grid">
  {% for p in pruebas %}
  <div class="card">
    <small style="color:var(--p);font-weight:700">{{ p.categoria }}</small>
    <h3><a style="color:var(--p2);text-decoration:none" href="{{ url_for('servicio_detalle', pid=p.id) }}">{{ p.nombre }}</a></h3>
    <div class="price">{{ p.precio|money }}</div>
    {% if p.indicaciones %}<p style="font-size:.86rem;color:var(--muted)">ℹ️ {{ p.indicaciones }}</p>{% endif %}
    <div style="display:flex;gap:8px;margin-top:12px;flex-wrap:wrap">
      <a class="btn sm ghost" href="{{ url_for('servicio_detalle', pid=p.id) }}">Ver guía</a>
      <button type="button" class="btn sm" onclick="agregarCarrito('prueba',{{ p.id }},{{ p.nombre|tojson }},{{ p.precio }})">+ Carrito</button>
      <a class="btn sm warn" href="{{ url_for('cita_nueva', p=p.id) }}">Pedir</a>
    </div>
  </div>
  {% else %}<p>No se encontraron servicios con ese criterio.</p>{% endfor %}
</div>
</div></section>{% endblock %}"""

T["domicilio.html"] = r"""{% extends 'base.html' %}{% block body %}
<div class="slider" style="background:linear-gradient(115deg,rgba(4,28,54,.92),rgba(0,168,150,.85)),url('https://images.unsplash.com/photo-1584515933487-779824d29309?auto=format&fit=crop&w=1500&q=80') center/cover">
  <div class="wrap" style="padding:52px 20px"><div class="slide-inner">
    <span class="badge">🏠 Laboratorio a Domicilio {{ S.nombre_lab }}</span>
    <h1>Llevamos el laboratorio a la puerta de tu casa</h1>
    <p>Toma de muestras clínicas y atención en la comodidad de tu hogar o en {{ dir_sede }}.</p>
    <a class="btn warn" href="{{ url_for('cita_nueva', modalidad='domicilio') }}">📅 Pedir servicio a domicilio</a>
  </div></div>
</div>

<section><div class="wrap">
  <h2>¿Cómo pedir tu atención a domicilio?</h2>
  <div class="grid">
    <div class="card"><h3>1. Elige tus servicios</h3><p>Selecciona tus análisis o consultas en el carrito o al pedir tu cita.</p></div>
    <div class="card"><h3>2. Pon tu referido y dirección</h3><p>Si vienes referido, ingresa el DNI de quien te refiere para tu {{ '%g'|format(descuento_ref) }}% de descuento.</p></div>
    <div class="card"><h3>3. Elige tu método de pago</h3><p>Al finalizar podrás elegir pagar con Yape (subiendo tu captura) o pagar en sede con código único.</p></div>
    <div class="card"><h3>4. Validación y contacto</h3><p>Validamos tu pago o código y nuestro laboratorio se comunicará contigo.</p></div>
  </div>
</div></section>{% endblock %}"""

T["sedes.html"] = r"""{% extends 'base.html' %}{% block body %}<section><div class="wrap">
<h2>Sede y Ubicación en Google Maps · {{ S.nombre_lab }}</h2>
<div class="card">
  <h3 style="margin-top:0">📍 {{ dir_sede }}</h3>
  <p style="margin:6px 0">🕒 <b>Horario:</b> {{ S.horario_texto }}</p>
  <p style="margin:6px 0">📱 <b>Celular de contacto:</b> {{ cel_contacto }}</p>
  <p style="margin:6px 0 14px">🩺 <b>Especialidades:</b> Ginecología, Pediatría, Medicina General y Análisis Clínicos</p>
  <div style="display:flex;gap:10px;flex-wrap:wrap">
    <a class="btn" href="{{ maps_url }}" target="_blank" rel="noopener">🗺️ Abrir en Google Maps (Av. El Triunfo 478, VMT)</a>
    <a class="btn warn" href="{{ url_for('cita_nueva') }}">📅 Agendar cita</a>
  </div>
</div>
</div></section>{% endblock %}"""

T["login.html"] = r"""{% extends 'base.html' %}{% block body %}<div class="wrap">
<form class="box card" method="post">
  <div style="display:flex;gap:8px;margin-bottom:14px">
    <a class="btn sm {{ 'teal' if modo!='admin' else 'ghost' }}" style="flex:1" href="{{ url_for('login', modo='paciente') }}">📄 Resultados de Pacientes</a>
    <a class="btn sm {{ 'alt' if modo=='admin' else 'ghost' }}" style="flex:1" href="{{ url_for('login', modo='admin') }}">🔐 Admin / Personal</a>
  </div>
  <h2>{{ 'Portal de Resultados de Pacientes' if modo!='admin' else 'Acceso Administrador y Personal' }}</h2>
  <p style="font-size:.9rem;color:var(--muted)">
    {% if modo!='admin' %}
      Ingresa con tu <b>DNI</b> y la <b>contraseña entregada o generada para tu cuenta</b> para descargar tus informes en PDF.
    {% else %}
      Usuario inicial: <b>admin</b> · Contraseña inicial: <b>admin123</b>.
    {% endif %}
  </p>
  <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
  <label>{{ 'DNI del Paciente (8 dígitos)' if modo!='admin' else 'Usuario / DNI o Correo' }}</label>
  <input name="ident" placeholder="{{ 'Ej: 12345678' if modo!='admin' else 'admin' }}" required autofocus>
  <label>Contraseña</label>
  <input type="password" name="password" placeholder="{{ 'Tu contraseña' if modo!='admin' else 'admin123' }}" required><br>
  <button class="btn {{ 'teal' if modo!='admin' else 'alt' }}" style="width:100%">Ingresar</button>
</form></div>{% endblock %}"""

T["cuenta.html"] = r"""{% extends 'base.html' %}{% block body %}<div class="wrap"><form class="box card" method="post">
<h2>Seguridad de la Cuenta</h2><p><b>{{ user.nombre }}</b><br>Usuario: <b>{{ user.dni }}</b> · Rol: <b>{{ user.rol }}</b></p>
<input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
<label>Contraseña actual</label><input type="password" name="actual" required>
<label>Nueva contraseña (mín. 6 caracteres)</label><input type="password" name="nueva" required><br><button class="btn">Actualizar contraseña</button>
</form></div>{% endblock %}"""

T["panel.html"] = r"""{% extends 'base.html' %}{% block body %}<section><div class="wrap">
<h2>Portal del Paciente · {{ user.nombre }}</h2>
{% if not user.verificado and user.rol=='paciente' %}<div class="flash info">Tu cuenta está activa. La descarga de resultados en PDF se habilitará automáticamente en cuanto se procese tu atención o se publique tu informe.</div>{% endif %}
<p><a class="btn warn" href="{{ url_for('cita_nueva') }}">📅 Pedir / Agendar cita</a> <a class="btn ghost" href="{{ url_for('cuenta') }}">🔑 Cambiar mi clave</a></p>

<h3>📄 Mis Resultados de Laboratorio (PDF)</h3><div class="scroll"><table><tr><th>Fecha de emisión</th><th>Estudio / Informe Clínico</th><th>Descarga</th></tr>
{% for r in resultados %}<tr><td>{{ r.subido[:10] }}</td><td><b>{{ r.titulo }}</b></td>
<td>{% if user.verificado %}<a class="btn sm teal" href="{{ url_for('descargar', rid=r.id) }}">⬇️ Descargar Informe PDF</a>{% else %}<small>Disponible tras verificación</small>{% endif %}</td></tr>
{% else %}<tr><td colspan="3">Aún no tienes informes publicados en tu cuenta.</td></tr>{% endfor %}</table></div>

<h3>🎁 Mis Descuentos Aplicados</h3>
<div class="scroll"><table><tr><th>Fecha</th><th>Concepto</th><th>Detalle</th><th>Porcentaje</th><th>Ahorro</th><th>Estado</th></tr>
{% for d in descuentos_lista %}<tr><td>{{ d.creado[:10] }}</td><td>{{ d.motivo }}</td><td>{{ d.detalle }}</td><td>{{ '%g'|format(d.porcentaje) }}%</td><td>{{ d.monto|money }}</td><td><span class="pill {{ d.estado }}">{{ d.estado }}</span></td></tr>
{% else %}<tr><td colspan="6">Aún no tienes descuentos registrados.</td></tr>{% endfor %}</table></div>

<h3>📅 Historial de Pedidos y Citas</h3><div class="scroll"><table><tr><th>Fecha</th><th>Hora</th><th>Pago / Código</th><th>Total</th><th>Estado</th><th></th></tr>
{% for c in citas %}<tr>
  <td>{{ c.fecha }}</td><td>{{ c.hora }}</td>
  <td>
    <span class="pill {{ c.estado_pago }}">{{ c.metodo_pago }} · {{ c.estado_pago }}</span>
    {% if c.codigo_sede %}<br><small>Código sede: <b>{{ c.codigo_sede }}</b></small>{% endif %}
    {% if c.captura_pago %} <a href="{{ url_for('ver_comprobante', cid=c.id) }}" target="_blank">Ver captura</a>{% endif %}
  </td>
  <td>{{ c.total|money }}</td>
  <td><span class="pill {{ c.estado }}">{{ c.estado }}</span></td>
  <td><a href="{{ url_for('cita_ver', cid=c.id) }}">Ver detalle</a>
  {% if c.estado in ('pendiente','confirmada') %}<form class="inline" method="post" action="{{ url_for('cita_cancelar', cid=c.id) }}" onsubmit="return confirm('¿Cancelar esta cita?')"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"> <button class="btn red sm">Cancelar</button></form>{% endif %}</td>
</tr>{% else %}<tr><td colspan="6">No tienes citas registradas.</td></tr>{% endfor %}</table></div>
</div></section>{% endblock %}"""

T["cita_nueva.html"] = r"""{% extends 'base.html' %}{% block body %}<section><div class="wrap">
<h2>Finalizar Pedido / Agendar Cita · {{ S.nombre_lab }}</h2>
<form method="post" enctype="multipart/form-data" class="card" id="f"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">

{% if not user %}
<div style="background:var(--p-soft);padding:16px;border-radius:12px;margin-bottom:18px;border:1px solid #bce2f5">
  <h3 style="margin-top:0">1. Datos del Paciente</h3>
  <p style="margin:0 0 10px;font-size:.9rem">Al confirmar tu pedido, <b>generaremos tu clave de acceso</b> para descargar tus resultados PDF y nuestro laboratorio se comunicará contigo.</p>
  <div class="row">
    <div><label>DNI del paciente (8 dígitos) *</label><input name="dni" id="dni_pac" value="{{ f.get('dni','') }}" inputmode="numeric" maxlength="8" placeholder="Ej: 12345678" required></div>
    <div><label>Nombres y apellidos completos *</label><input name="nombre" value="{{ f.get('nombre','') }}" placeholder="Ej: Juan Pérez Quispe" required></div>
  </div>
  <div class="row">
    <div><label>Celular de contacto *</label><input name="telefono" value="{{ f.get('telefono','') }}" placeholder="Ej: 987654321" required></div>
    <div><label>Correo electrónico (opcional)</label><input type="email" name="email" value="{{ f.get('email','') }}" placeholder="correo@ejemplo.com"></div>
  </div>
</div>
{% else %}
<div class="flash info">Pidiendo para: <b>{{ user.nombre }}</b> (DNI <span id="dni_pac_txt">{{ user.dni }}</span>)</div>
{% endif %}

<div style="background:#f9fcff;padding:16px;border-radius:12px;margin-bottom:18px;border:1px dashed var(--p)">
  <h3 style="margin-top:0">🎁 Descuento por Referido al Pedir ({{ '%g'|format(descuento_ref) }}% adicional)</h3>
  <p style="margin:0 0 8px;font-size:.9rem">Si vienes referido por un paciente atendido en {{ S.nombre_lab }}, ingresa su <b>DNI</b> aquí para aplicar el {{ '%g'|format(descuento_ref) }}% de descuento.</p>
  <div class="row">
    <div><label>DNI de quien te refiere (opcional)</label><input name="dni_referente" id="dni_ref" value="{{ f.get('dni_referente') or pre_ref }}" inputmode="numeric" maxlength="8" placeholder="Ej: 87654321"></div>
    <div><button type="button" class="btn sm alt" id="btnValidarRef">Validar DNI referente</button></div>
  </div>
  <div id="refStatus" class="ref-status"></div>
</div>

<h3>Sede, Fecha, Turno y Especialidad / Médico</h3>
<div class="row">
 <div><label>Sede</label><select name="sede" id="sede">{% for s in sedes_nombres %}<option {{ 'selected' if (f.get('sede') or pre_sede)==s }}>{{ s }}</option>{% endfor %}</select></div>
 <div><label>Fecha</label><input type="date" name="fecha" id="fecha" value="{{ f.get('fecha','') }}" required></div>
 <div><label>Hora disponible</label><select name="hora" id="hora" required><option value="">Elige fecha primero…</option></select></div>
 <div><label>Médico / Especialidad (opcional)</label>
   <select name="medico">
     <option value="">— Sin preferencia —</option>
     {% set med_act = f.get('medico') or pre_medico %}
     {% for m in medicos_lista %}<option value="{{ m.nombre }}" {{ 'selected' if med_act==m.nombre }}>{{ m.nombre }} ({{ m.especialidad }})</option>{% endfor %}
   </select>
 </div>
</div>

<label>Modalidad de atención</label>
{% set mod_act = f.get('modalidad') or pre_mod %}
<label style="font-weight:400;display:inline-block;margin-right:16px"><input type="radio" name="modalidad" value="sede" {{ 'checked' if mod_act!='domicilio' }}> En sede ({{ dir_sede }})</label>
<label style="font-weight:400;display:inline-block"><input type="radio" name="modalidad" value="domicilio" {{ 'checked' if mod_act=='domicilio' }}> A domicilio</label>
<div id="dir" style="display:none"><label>Dirección exacta para atención a domicilio *</label><input name="direccion" value="{{ f.get('direccion','') }}" placeholder="Av. / Jr. / Mz. Lt. / Referencia"></div>

{% if combos %}<h3>Perfiles de Bienestar</h3><div class="grid">{% for c in combos %}
{% set chk_c = (c.id|string in f.getlist('combos')) or (c.id|string in pre_c) or (c.id in pre_c) %}
<label class="card combo" style="font-weight:400;cursor:pointer"><input type="checkbox" name="combos" value="{{ c.id }}" data-p="{{ c.precio }}" data-c="1" {{ 'checked' if chk_c }}> <b>{{ c.titulo }}</b><br>{{ c.descripcion }}<br><span class="price">{{ c.precio|money }}</span></label>{% endfor %}</div>{% endif %}

<h3>Selecciona tus Análisis o Consultas</h3><div class="grid">{% for p in pruebas %}
{% set chk_p = (p.id|string in f.getlist('pruebas')) or (p.id|string in pre_p) or (p.id in pre_p) %}
<div class="card" style="font-weight:400">
  <label style="margin:0;cursor:pointer"><input type="checkbox" name="pruebas" value="{{ p.id }}" data-p="{{ p.precio }}" {{ 'checked' if chk_p }}> <b>{{ p.nombre }}</b> <small>({{ p.categoria }})</small></label>
  <div class="price" style="font-size:1.15rem;margin-top:6px">{{ p.precio|money }}</div>
  {% if p.indicaciones %}<small style="color:var(--muted)">ℹ️ {{ p.indicaciones }}</small><br>{% endif %}
  <a href="{{ url_for('servicio_detalle', pid=p.id) }}" style="font-size:.82rem;font-weight:700">Ver qué es, preparación e interpretación →</a>
</div>{% endfor %}</div>

<label>Observaciones adicionales (opcional)</label><textarea name="notas" rows="2">{{ f.get('notas','') }}</textarea>

<h3>
  Subtotal: <span id="sub">S/ 0.00</span><br>
  Descuento web ({{ '%g'|format(descuento) }}%): <span id="desWeb">S/ 0.00</span> · Descuento referido (<span id="pctRefLbl">0</span>%): <span id="desRef">S/ 0.00</span><br>
  Total a pagar: <span class="price" id="tot">S/ 0.00</span>
</h3>

<div class="pay-box">
  <h3 style="margin-top:0;color:var(--p2)">💳 Métodos de pago</h3>
  {% set mp_act = f.get('metodo_pago') or 'yape' %}
  <label style="font-weight:700;display:inline-block;margin-right:18px;cursor:pointer">
    <input type="radio" name="metodo_pago" value="yape" id="mpYape" {{ 'checked' if mp_act=='yape' }}> Pagar con Yape
  </label>
  <label style="font-weight:700;display:inline-block;cursor:pointer">
    <input type="radio" name="metodo_pago" value="sede" id="mpSede" {{ 'checked' if mp_act=='sede' }}> Pagar en sede / atención
  </label>

  <div class="yape-detail" id="yapePanel">
    <p style="margin:0 0 10px;font-size:.92rem;color:#4a1256">
      <b>Pagar con Yape:</b> Envía el total al número <b>{{ yape_numero }}</b> y sube aquí la <b>captura de tu pago</b> para validarlo; nuestro laboratorio se comunicará contigo.
    </p>
    <div class="row">
      <div><label>Celular desde donde yapearás (opcional)</label><input name="yape_celular" value="{{ f.get('yape_celular','') }}" inputmode="numeric" maxlength="12" placeholder="Ej: 987654321"></div>
      <div><label>Subir captura de pago (JPG, PNG o PDF)</label><input type="file" name="captura_pago" accept="image/*,application/pdf"></div>
    </div>
  </div>

  <div class="sede-pay-detail" id="sedePanel" style="display:none">
    <p style="margin:0;font-size:.92rem;color:#7a3808">
      <b>Pagar en sede / atención:</b> Al confirmar recibirás un <b>código único de sede</b>. Preséntalo en <b>{{ dir_sede }}</b> para verificar el código y cobrar el monto correspondiente.
    </p>
  </div>
</div>

<button class="btn warn" onclick="localStorage.removeItem('biolabmc_cart_v1')">Confirmar pedido y generar clave</button></form></div></section>
<script>
const PCT_WEB={{ descuento }}, PCT_REF_BASE={{ descuento_ref }}, COMBOS={{ 'true' if S.descuento_combos=='1' else 'false' }};
let pctRefActivo=0;
const $=id=>document.getElementById(id), m=v=>'S/ '+v.toFixed(2);

function calc(){
  let sub=0,base=0;
  document.querySelectorAll('input[data-p]:checked').forEach(i=>{const p=+i.dataset.p;sub+=p;if(!i.dataset.c||COMBOS)base+=p});
  const dWeb=Math.round(base*PCT_WEB)/100;
  const dRef=Math.round(base*pctRefActivo)/100;
  const dTot=Math.min(sub, dWeb+dRef);
  $('sub').textContent=m(sub);
  $('desWeb').textContent='− '+m(dWeb);
  $('pctRefLbl').textContent=pctRefActivo;
  $('desRef').textContent='− '+m(dRef);
  $('tot').textContent=m(Math.max(0, sub-dTot));
}
document.querySelectorAll('input[data-p]').forEach(i=>i.onchange=calc);calc();

async function checkRef(){
  const box=$('refStatus');
  const dniRef=$('dni_ref').value.trim();
  const dniPacEl=$('dni_pac');
  const dniPac=dniPacEl ? dniPacEl.value.trim() : ('{{ user.dni if user else "" }}');
  if(!dniRef){pctRefActivo=0;box.className='ref-status';box.textContent='';calc();return;}
  const r=await fetch('/api/validar-referido?dni_paciente='+encodeURIComponent(dniPac)+'&dni_referente='+encodeURIComponent(dniRef));
  const data=await r.json();
  if(data.valido){
    pctRefActivo=data.porcentaje||PCT_REF_BASE;
    box.className='ref-status ok';
    box.textContent='✅ '+data.mensaje;
  }else{
    pctRefActivo=0;
    box.className='ref-status bad';
    box.textContent='⚠️ '+(data.mensaje||'Referido no válido.');
  }
  calc();
}
$('btnValidarRef').onclick=checkRef;
$('dni_ref').onchange=checkRef;
if($('dni_ref').value.trim())checkRef();

const hoy=new Date(Date.now()-5*3600*1000).toISOString().slice(0,10);$('fecha').min=hoy;
async function horas(){const f=$('fecha').value,s=$('sede').value;if(!f)return;
 const r=await (await fetch('/api/horarios?fecha='+f+'&sede='+encodeURIComponent(s))).json();
 $('hora').innerHTML=r.length?r.map(h=>`<option>${h}</option>`).join(''):'<option value="">Sin horarios ese día</option>'}
$('fecha').onchange=horas;$('sede').onchange=horas;if($('fecha').value)horas();
document.querySelectorAll('[name=modalidad]').forEach(r=>r.onchange=()=>$('dir').style.display=document.querySelector('[name=modalidad]:checked').value=='domicilio'?'block':'none');
$('dir').style.display=document.querySelector('[name=modalidad]:checked').value=='domicilio'?'block':'none';

function toggleMetodoPago(){
  const esYape=document.querySelector('[name=metodo_pago]:checked').value==='yape';
  $('yapePanel').style.display=esYape?'block':'none';
  $('sedePanel').style.display=esYape?'none':'block';
}
document.querySelectorAll('[name=metodo_pago]').forEach(r=>r.onchange=toggleMetodoPago);
toggleMetodoPago();
</script>{% endblock %}"""

T["cita_ver.html"] = r"""{% extends 'base.html' %}{% block body %}<section><div class="wrap">
{% if clave_nueva %}
<div class="cred-box">
  <h3 style="margin-top:0;color:var(--p2)">🔐 Credenciales de Acceso para tus Resultados</h3>
  <p style="margin:6px 0">Guarda estos datos para ingresar en <b>«Resultados»</b> y descargar tus informes PDF:</p>
  <p style="margin:10px 0;display:flex;gap:8px;flex-wrap:wrap;align-items:center">
    Usuario (DNI): <span class="cred-code">{{ c.dni }}</span>
    Contraseña: <span class="cred-code">{{ clave_nueva }}</span>
    <button type="button" class="btn sm alt" onclick="navigator.clipboard.writeText('DNI: {{ c.dni }} | Clave: {{ clave_nueva }}');this.textContent='✅ Copiado'">📋 Copiar</button>
    <a class="btn sm wa" target="_blank" rel="noopener" href="https://wa.me/{{ S.whatsapp }}?text={{ ('Hola ' ~ S.nombre_lab ~ ', envié mi pedido #' ~ c.id ~ ' (' ~ c.fecha ~ ' ' ~ c.hora ~ '). Mi DNI es ' ~ c.dni)|urlencode }}">💬 Enviar por WhatsApp</a>
  </p>
</div>
{% endif %}

{% if c.codigo_sede %}
<div class="cred-box" style="border-color:var(--warn);background:linear-gradient(135deg,#fff6ef,#ffffff)">
  <h3 style="margin-top:0;color:#7a3808">🏷️ Código Único para Pagar en Sede</h3>
  <p style="margin:6px 0">Presenta este código en <b>{{ dir_sede }}</b> para verificarlo y pagar el monto de <b>{{ c.total|money }}</b>:</p>
  <p style="margin:10px 0;display:flex;gap:8px;flex-wrap:wrap;align-items:center">
    <span class="sede-code-badge">{{ c.codigo_sede }}</span>
    <button type="button" class="btn sm alt" onclick="navigator.clipboard.writeText('{{ c.codigo_sede }}');this.textContent='✅ Código copiado'">📋 Copiar código</button>
  </p>
</div>
{% endif %}

<div class="card">
<h2>Comprobante de Pedido / Cita #{{ c.id }} <span class="pill {{ c.estado }}">{{ c.estado }}</span></h2>
<p><b>{{ c.paciente }}</b> · DNI {{ c.dni }}{% if c.telefono %} · Cel. {{ c.telefono }}{% endif %}<br>📅 {{ c.fecha }} {{ c.hora }} · 📍 {{ c.sede }} ({{ c.modalidad }}){% if c.direccion %}<br>🏠 {{ c.direccion }}{% endif %}</p>
<p>💳 <b>Método de pago ({{ c.metodo_pago }}):</b> <span class="pill {{ c.estado_pago }}">{{ c.estado_pago }}</span>
{% if c.codigo_sede %} · Código: <b>{{ c.codigo_sede }}</b>{% endif %}
{% if c.captura_pago %} · <a href="{{ url_for('ver_comprobante', cid=c.id) }}" target="_blank">Ver captura subída</a>{% endif %}
<br><small style="color:var(--muted)">Validaremos tu pago y nuestro laboratorio se comunicará contigo.</small></p>
{% if ref_info %}<div class="flash ok">🎁 Referido validado: <b>{{ ref_info.referente_nombre }}</b> (DNI {{ ref_info.referente_dni }}) · Descuento referido: <b>{{ '%g'|format(ref_info.descuento_pct) }}%</b> ({{ ref_info.monto_descuento|money }})</div>{% endif %}
<table>{% for i in items %}<tr><td>{{ i.nombre }}{% if i.tipo=='combo' %} (Perfil){% endif %}</td><td>{{ i.precio|money }}</td></tr>{% endfor %}
<tr><td>Subtotal</td><td>{{ c.subtotal|money }}</td></tr><tr><td>Descuento total ({{ '%g'|format(c.descuento_pct) }}%)</td><td>− {{ c.descuento|money }}</td></tr>
<tr><th>Total</th><th>{{ c.total|money }}</th></tr></table>
{% if c.notas %}<p>📝 {{ c.notas }}</p>{% endif %}
</div></div></section>{% endblock %}"""

T["admin_nav.html"] = r"""<div style="display:flex;gap:9px;flex-wrap:wrap;margin-bottom:18px;align-items:center">
<a class="btn sm" href="{{ url_for('admin_inicio') }}">Resumen</a>
{% if tiene_permiso('citas') %}<a class="btn sm" href="{{ url_for('admin_citas') }}">Citas, Códigos y Pagos</a>{% endif %}
{% if tiene_permiso('resultados') %}<a class="btn sm teal" href="{{ url_for('admin_resultados') }}">Resultados PDF</a>{% endif %}
{% if tiene_permiso('descuentos') %}<a class="btn sm warn" href="{{ url_for('admin_descuentos') }}">🎁 Descuentos y Comentarios</a>{% endif %}
{% if tiene_permiso('catalogo') %}
  <a class="btn sm alt" href="{{ url_for('admin_lista', tabla='pruebas') }}">🧪 Servicios y Guías</a>
  <a class="btn sm alt" href="{{ url_for('admin_lista', tabla='combos') }}">Perfiles</a>
  <a class="btn sm alt" href="{{ url_for('admin_lista', tabla='medicos') }}">🩺 Médicos</a>
  <a class="btn sm alt" href="{{ url_for('admin_lista', tabla='sedes_info') }}">📍 Sede</a>
{% endif %}
{% if tiene_permiso('config') %}<a class="btn sm alt" href="{{ url_for('admin_config') }}">Datos y Mapa</a>{% endif %}
{% if user.rol=='admin' %}<a class="btn sm alt" href="{{ url_for('admin_usuarios') }}">👥 Usuarios, Roles y Claves</a>{% endif %}
</div>"""

T["admin_inicio.html"] = r"""{% extends 'base.html' %}{% block body %}<section><div class="wrap">{% include 'admin_nav.html' %}
<h2>Panel {{ 'Administrador General' if user.rol=='admin' else 'de Personal Autorizado' }} · {{ S.nombre_lab }}</h2>
<div class="grid">
<div class="card">Citas programadas hoy<div class="stat">{{ d.hoy }}</div></div>
<div class="card">Pendientes de confirmar<div class="stat">{{ d.pendientes }}</div></div>
<div class="card">Pagos / Códigos por validar<div class="stat">{{ d.pagos_por_validar }}</div><small><a href="{{ url_for('admin_citas') }}">Verificar códigos y pagos</a></small></div>
<div class="card">Atendido este mes<div class="stat">{{ d.ingresos|money }}</div></div>
</div>

{% if tiene_permiso('citas') %}
<h3>Próximas citas</h3><div class="scroll"><table><tr><th>Fecha</th><th>Hora</th><th>Paciente</th><th>Pago / Código</th><th>Total</th><th>Estado</th></tr>
{% for c in proximas %}<tr><td>{{ c.fecha }}</td><td>{{ c.hora }}</td><td>{{ c.paciente }} ({{ c.dni }})</td><td><span class="pill {{ c.estado_pago }}">{{ c.estado_pago }}</span>{% if c.codigo_sede %}<br><small><b>{{ c.codigo_sede }}</b></small>{% endif %}</td><td>{{ c.total|money }}</td><td><span class="pill {{ c.estado }}">{{ c.estado }}</span></td></tr>
{% else %}<tr><td colspan="6">Sin citas próximas.</td></tr>{% endfor %}</table></div>
{% endif %}
</div></section>{% endblock %}"""

T["admin_descuentos.html"] = r"""{% extends 'base.html' %}{% block body %}<section><div class="wrap">{% include 'admin_nav.html' %}
<h2>Descuentos, Referidos y Comentarios</h2>

<div class="row" style="margin-bottom:20px;align-items:stretch">
  <form method="post" class="card" style="flex:1">
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
    <input type="hidden" name="accion" value="otorgar_manual">
    <h3 style="margin-top:0">➕ Otorgar descuento directo por DNI</h3>
    <div class="row">
      <div><label>DNI del paciente *</label><input name="dni" maxlength="8" required placeholder="8 dígitos"></div>
      <div><label>Porcentaje (%)</label><input type="number" step="0.5" min="0.5" max="100" name="porcentaje" value="10" required></div>
      <div><label>Monto aprox. (S/)</label><input type="number" step="0.01" min="0" name="monto" value="0"></div>
    </div>
    <div class="row">
      <div><label>Motivo</label><select name="motivo"><option value="manual">Cortesía / Campaña</option><option value="referido">Referido</option><option value="promo_web">Promoción</option></select></div>
      <div><label>Detalle</label><input name="detalle" placeholder="Ej: Descuento 10% campaña"></div>
    </div><br>
    <button class="btn">Registrar descuento</button>
  </form>

  <form method="post" class="card" style="flex:1">
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
    <input type="hidden" name="accion" value="registrar_referencia">
    <h3 style="margin-top:0">🤝 Registrar referencia entre DNIs</h3>
    <div class="row">
      <div><label>DNI Referente (8 dígitos) *</label><input name="dni_referente" maxlength="8" required placeholder="DNI quien refiere"></div>
      <div><label>DNI Referido (8 dígitos) *</label><input name="dni_referido" maxlength="8" required placeholder="DNI paciente referido"></div>
    </div><br>
    <button class="btn warn">Guardar referencia</button>
  </form>
</div>

<h3 style="margin-top:24px">💬 Comentarios de pacientes sobre su atención y médicos</h3>
<div class="scroll"><table><tr><th>Fecha</th><th>Paciente</th><th>Médico / Calificación</th><th>Comentario</th><th>Estado</th><th>Acciones</th></tr>
{% for t in todos_test %}<tr>
  <td>{{ t.creado[:10] }}</td>
  <td><b>{{ t.paciente_nombre }}</b></td>
  <td>{{ t.medico_nombre or '—' }}<br><span class="stars">{{ '★' * t.calificacion }}</span></td>
  <td>{{ t.comentario }}</td>
  <td><span class="pill {{ 'atendida' if t.visible else 'cancelada' }}">{{ 'Visible' if t.visible else 'Oculto' }}</span></td>
  <td>
    <form class="inline" method="post" action="{{ url_for('admin_descuentos') }}">
      <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
      <input type="hidden" name="accion" value="visibilidad_comentario">
      <input type="hidden" name="tid" value="{{ t.id }}">
      <button class="btn sm alt">{{ 'Ocultar' if t.visible else 'Mostrar' }}</button>
    </form>
    <form class="inline" method="post" action="{{ url_for('admin_descuentos') }}" onsubmit="return confirm('¿Eliminar este comentario?')">
      <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
      <input type="hidden" name="accion" value="borrar_comentario">
      <input type="hidden" name="tid" value="{{ t.id }}">
      <button class="btn sm red">Borrar</button>
    </form>
  </td>
</tr>{% else %}<tr><td colspan="6">Sin comentarios registrados.</td></tr>{% endfor %}</table></div>

<form class="row" method="get" style="margin:24px 0 14px">
  <div><input name="q" value="{{ buscar }}" placeholder="Buscar por DNI, nombre o detalle…"></div>
  <div><select name="estado">
    <option value="" {{ 'selected' if not estado }}>Todos los estados</option>
    {% for e in ['disponible','aplicado','usado','anulado'] %}<option value="{{ e }}" {{ 'selected' if e==estado }}>{{ e }}</option>{% endfor %}
  </select></div>
  <div><button class="btn alt">Filtrar</button></div>
</form>

<h3>📋 Listado de pacientes con descuentos</h3>
<div class="scroll"><table><tr><th>Fecha</th><th>Paciente</th><th>Motivo / Detalle</th><th>%</th><th>Monto</th><th>Cita</th><th>Estado</th></tr>
{% for r in rows %}<tr>
  <td>{{ r.creado[:10] }}</td>
  <td><b>{{ r.paciente }}</b><br><small>DNI {{ r.dni }}{% if r.telefono %} · {{ r.telefono }}{% endif %}</small></td>
  <td><b>{{ r.motivo }}</b><br><small>{{ r.detalle }}</small></td>
  <td><b>{{ '%g'|format(r.porcentaje) }}%</b></td>
  <td>{{ r.monto|money }}</td>
  <td>{% if r.cita_id %}<a href="{{ url_for('cita_ver', cid=r.cita_id) }}">#{{ r.cita_id }}</a><br><small>{{ r.cita_fecha }}</small>{% else %}—{% endif %}</td>
  <td>
    <form method="post" action="{{ url_for('admin_descuentos') }}" style="display:flex;gap:4px">
      <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
      <input type="hidden" name="accion" value="estado">
      <input type="hidden" name="did" value="{{ r.id }}">
      <input type="hidden" name="filtro_estado" value="{{ estado }}">
      <select name="estado" style="padding:4px;font-size:.82rem">
        {% for e in ['disponible','aplicado','usado','anulado'] %}<option value="{{ e }}" {{ 'selected' if e==r.estado }}>{{ e }}</option>{% endfor %}
      </select>
      <button class="btn sm alt">OK</button>
    </form>
  </td>
</tr>{% else %}<tr><td colspan="7">No hay descuentos registrados con ese filtro.</td></tr>{% endfor %}</table></div>
</div></section>{% endblock %}"""

T["admin_config.html"] = r"""{% extends 'base.html' %}{% block body %}<section><div class="wrap">{% include 'admin_nav.html' %}
<h2>Datos Institucionales, Celular, Pago Yape, Sede y Google Maps</h2>
<form method="post" class="card"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
<h3>💸 Porcentajes de Descuento</h3>
<div class="row">
  <div><label>Descuento Web (%)</label><input type="number" step="0.5" min="0" max="100" name="descuento_web" value="{{ S.descuento_web }}"></div>
  <div><label>Descuento por Referido válido (%)</label><input type="number" step="0.5" min="0" max="100" name="descuento_referido" value="{{ S.descuento_referido }}"></div>
  <div><label> </label><label style="font-weight:400"><input type="checkbox" name="descuento_combos" {{ 'checked' if S.descuento_combos=='1' }}> Aplicar también a perfiles/combos</label></div>
</div>
<h3>📢 Cintillo Superior</h3>
<label style="font-weight:400"><input type="checkbox" name="anuncio_activo" {{ 'checked' if S.anuncio_activo=='1' }}> Mostrar anuncio superior</label>
<label>Texto (usa {descuento} para insertar el % web)</label><input name="anuncio_texto" value="{{ S.anuncio_texto }}">

<h3>🏥 Identidad, Frase y Video</h3>
<div class="row">
  <div><label>Nombre del laboratorio</label><input name="nombre_lab" value="{{ S.nombre_lab }}"></div>
  <div><label>Video institucional (link YouTube o MP4)</label><input name="video_url" value="{{ S.video_url }}" placeholder="https://www.youtube.com/watch?v=..."></div>
</div>
<label>Título principal de portada</label><input name="hero_titulo" value="{{ S.hero_titulo }}">
<label>Subtítulo de portada</label><input name="hero_sub" value="{{ S.hero_sub }}">
<label>Frase institucional destacada</label><input name="frase_institucional" value="{{ S.frase_institucional }}">

<h3>📱 Celular, Método Yape y Sede (Google Maps)</h3>
<div class="row">
  <div><label>Celular de contacto</label><input name="celular_contacto" value="{{ cel_contacto }}" required></div>
  <div><label>Número Yape (para método de pago)</label><input name="yape_numero" value="{{ yape_numero }}" required></div>
  <div><label>Dirección de la sede</label><input name="direccion_sede" value="{{ dir_sede }}" required></div>
  <div><label>Enlace Google Maps</label><input name="maps_url" value="{{ maps_url }}" required></div>
</div>
<div class="row">
  <div><label>URL Facebook Oficial</label><input name="facebook_url" value="{{ S.facebook_url }}"></div>
  <div><label>Correo</label><input name="email_contacto" value="{{ S.email_contacto }}"></div>
  <div><label>Horario general (texto visible)</label><input name="horario_texto" value="{{ S.horario_texto }}"></div>
</div>
<input type="hidden" name="sedes" value="{{ S.sedes }}">

<h3>⏰ Configuración de Agenda</h3>
<div class="row">
  <div><label>Primera hora</label><input name="hora_inicio" value="{{ S.hora_inicio }}"></div>
  <div><label>Última hora</label><input name="hora_fin" value="{{ S.hora_fin }}"></div>
  <div><label>Cupos por turno (30 min)</label><input type="number" name="cupos_por_turno" value="{{ S.cupos_por_turno }}"></div>
  <div><label>Días anticipación máx.</label><input type="number" name="dias_anticipacion" value="{{ S.dias_anticipacion }}"></div>
</div>
<label>Días de atención</label>{% for n,d in [('0','Lun'),('1','Mar'),('2','Mié'),('3','Jue'),('4','Vie'),('5','Sáb'),('6','Dom')] %}
<label style="display:inline;font-weight:400;margin-right:12px"><input type="checkbox" name="dias_atencion" value="{{ n }}" {{ 'checked' if n in S.dias_atencion.split(',') }}> {{ d }}</label>{% endfor %}<br><br>
<button class="btn">Guardar cambios</button></form></div></section>{% endblock %}"""

T["admin_lista.html"] = r"""{% extends 'base.html' %}{% block body %}<section><div class="wrap">{% include 'admin_nav.html' %}
<h2>
  {% if tabla=='combos' %}Perfiles de Bienestar y Combos
  {% elif tabla=='medicos' %}Médicos (Ginecología · Pediatría · Medicina General)
  {% elif tabla=='sedes_info' %}Sede y Enlace Google Maps
  {% else %}Catálogo de Servicios, Guías Clínicas y Precios{% endif %}
  <a class="btn sm warn" href="{{ url_for('admin_form', tabla=tabla) }}">+ Crear / Agregar</a>
</h2>
<div class="scroll"><table>
  <tr>
    <th>Nombre / Detalle</th>
    <th>
      {% if tabla=='medicos' %}Especialidad y Horario
      {% elif tabla=='sedes_info' %}Dirección y Google Maps
      {% else %}Cambio Rápido de Precio (S/){% endif %}
    </th>
    <th>Estado</th>
    <th>Acciones</th>
  </tr>
{% for r in rows %}<tr>
  <td>
    <b>{{ r.titulo if tabla=='combos' else r.nombre }}</b>
    {% if tabla=='pruebas' %}<br><small style="color:var(--muted)">{{ r.categoria }} {% if r.frecuente %}· ⭐ Frecuente{% endif %}</small> · <a href="{{ url_for('servicio_detalle', pid=r.id) }}" target="_blank" style="font-size:.8rem">Ver guía</a>
    {% elif tabla=='combos' and r.vigente_hasta %}<br><small>Vigente hasta {{ r.vigente_hasta }}</small>
    {% elif tabla=='medicos' and r.cmp %}<br><small style="color:var(--muted)">CMP: {{ r.cmp }}</small>{% endif %}
  </td>
  <td>
    {% if tabla=='medicos' %}
      <b>{{ r.especialidad }}</b><br><small>{{ r.horario }}</small>
    {% elif tabla=='sedes_info' %}
      <b>{{ r.direccion }}</b><br><small>{{ r.horario }}</small>{% if r.maps_url %}<br><a href="{{ r.maps_url }}" target="_blank" rel="noopener">Ver en Google Maps</a>{% endif %}
    {% else %}
      <form method="post" action="{{ url_for('admin_precio_rapido', tabla=tabla, rid=r.id) }}" style="display:flex;gap:6px;align-items:center;max-width:210px">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <input type="number" step="0.01" min="0" name="precio" value="{{ '%.2f'|format(r.precio) }}" style="padding:5px 8px">
        <button class="btn sm">Guardar</button>
      </form>
    {% endif %}
  </td>
  <td><span class="pill {{ 'atendida' if r.activo else 'cancelada' }}">{{ 'Publicado' if r.activo else 'Oculto' }}</span></td>
  <td>
    <a class="btn sm alt" href="{{ url_for('admin_form', tabla=tabla, rid=r.id) }}">Editar</a>
    <form class="inline" method="post" action="{{ url_for('admin_borrar', tabla=tabla, rid=r.id) }}" onsubmit="return confirm('¿Eliminar este registro?')"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"> <button class="btn red sm">Borrar</button></form>
  </td>
</tr>{% else %}<tr><td colspan="4">Sin registros aún.</td></tr>{% endfor %}</table></div></div></section>{% endblock %}"""

T["admin_form.html"] = r"""{% extends 'base.html' %}{% block body %}<section><div class="wrap">{% include 'admin_nav.html' %}
<form method="post" class="card" style="max-width:740px"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
{% for c in campos %}{% if c.t=='check' %}<label style="font-weight:400"><input type="checkbox" name="{{ c.n }}" {{ 'checked' if c.v }}> {{ c.l }}</label>
{% elif c.t=='textarea' %}<label>{{ c.l }}</label><textarea name="{{ c.n }}" rows="3">{{ c.v }}</textarea>
{% else %}<label>{{ c.l }}</label><input type="{{ c.t }}" {% if c.t=='number' %}step="0.01" min="0"{% endif %} name="{{ c.n }}" value="{{ c.v }}">{% endif %}{% endfor %}<br>
<button class="btn">Guardar</button> <a href="{{ url_for('admin_lista', tabla=tabla) }}">Volver</a></form></div></section>{% endblock %}"""

T["admin_usuarios.html"] = r"""{% extends 'base.html' %}{% block body %}<section><div class="wrap">{% include 'admin_nav.html' %}
<h2>Gestión de Usuarios: Pacientes, Admin / Personal y Roles</h2>

<div class="row" style="margin-bottom:20px;align-items:stretch">
  <form method="post" class="card" style="flex:1;border:2px solid var(--accent)">
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
    <input type="hidden" name="accion" value="crear_paciente">
    <h3 style="margin-top:0;color:var(--p2)">🩺 Crear usuarios pacientes y contraseña por DNI</h3>
    <p style="margin:0 0 10px;font-size:.86rem;color:var(--muted)">Crea o actualiza el acceso de un paciente con su DNI para ver y descargar sus resultados en PDF.</p>
    <div class="row">
      <div><label>DNI del paciente (8 dígitos) *</label><input name="dni_paciente" maxlength="8" inputmode="numeric" required placeholder="Ej: 73828889"></div>
      <div><label>Nombre completo *</label><input name="nombre_paciente" required placeholder="Ej: María López"></div>
    </div>
    <div class="row">
      <div><label>Celular (opcional)</label><input name="telefono_paciente" placeholder="Ej: 949219125"></div>
      <div><label>Correo (opcional)</label><input type="email" name="email_paciente" placeholder="paciente@correo.com"></div>
      <div><label>Contraseña (vacío = automática)</label><input name="clave_paciente" placeholder="Ej: 123456 o BMC-48291"></div>
    </div><br>
    <button class="btn teal">Crear usuario paciente</button>
  </form>

  <form method="post" class="card" style="flex:1;border:2px solid var(--p2)">
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
    <input type="hidden" name="accion" value="crear_personal">
    <h3 style="margin-top:0;color:var(--p2)">🔐 Crear usuarios admin / personal y asignar roles</h3>
    <p style="margin:0 0 10px;font-size:.86rem;color:var(--muted)">Elige si será Administrador (acceso total) o Trabajador (Staff) y selecciona qué roles/permisos darle.</p>
    <div class="row">
      <div><label>Usuario o DNI *</label><input name="dni" required placeholder="Ej: admin2 o 12345678"></div>
      <div><label>Nombre completo *</label><input name="nombre" required placeholder="Ej: Carlos Gómez"></div>
      <div><label>Correo *</label><input type="email" name="email" required placeholder="admin2@biolabmc.com"></div>
    </div>
    <div class="row">
      <div><label>Celular</label><input name="telefono" placeholder="Ej: 949219125"></div>
      <div><label>Tipo de usuario</label><select name="rol" id="selRol" onchange="document.getElementById('boxPerms').style.display=this.value=='staff'?'block':'none'">
        <option value="staff">Trabajador (Staff — elegir roles)</option>
        <option value="admin">Administrador (Acceso total)</option>
      </select></div>
      <div><label>Contraseña (vacío = automática)</label><input name="password" placeholder="Ej: admin123"></div>
    </div>
    <div id="boxPerms" style="display:block;background:var(--p-soft);padding:12px;border-radius:10px;margin-top:12px">
      <strong style="font-size:.88rem;color:var(--p2)">Selecciona qué roles / módulos podrá usar este trabajador:</strong><br>
      {% for cod, desc in PERMISOS_CATALOGO %}
        <label style="display:inline-block;margin-right:14px;font-weight:400;font-size:.84rem;cursor:pointer">
          <input type="checkbox" name="permisos" value="{{ cod }}" {{ 'checked' if cod in ('citas','resultados') }}> {{ desc }}
        </label>
      {% endfor %}
    </div><br>
    <button class="btn alt">Crear usuario admin / personal</button>
  </form>
</div>

<form class="row" method="get"><input name="q" value="{{ texto }}" placeholder="Buscar por DNI/usuario, nombre o correo"><button class="btn">Buscar</button></form><br>
<div class="scroll"><table><tr><th>Usuario / DNI</th><th>Nombre / Contacto</th><th>Rol</th><th>Código Sede / Roles asignados</th><th>Estado</th><th>Acciones</th></tr>
{% for u in rows %}
{% set info_cod = codigos_por_usuario.get(u.id) %}
<tr>
  <td>{{ u.dni }}</td>
  <td><b>{{ u.nombre }}</b><br><small>{{ u.telefono }} · {{ u.email }}</small></td>
  <td><b>{{ u.rol }}</b></td>
  <td>
    {% if info_cod %}
      <div style="margin-bottom:6px;padding:7px 9px;border-radius:8px;background:#fff6ef;border:1px solid #f2c5a2">
        <small style="color:#7a3808;font-weight:700">Código Sede:</small> <b>{{ info_cod.codigo_sede }}</b><br>
        <small>Monto: <b>{{ info_cod.total|money }}</b></small>
        {% if info_cod.estado_pago == 'cobrado_sede' %}
          <br><span class="pill cobrado_sede">✓ Visto bueno (Cobrado)</span>
        {% else %}
          <br><span class="pill codigo_sede">Pendiente visto bueno</span>
        {% endif %}
      </div>
    {% endif %}

    {% if u.rol=='admin' %}
      <span class="pill atendida">Acceso Total (Admin)</span>
    {% elif u.rol=='staff' %}
      <form method="post" action="{{ url_for('admin_usuarios') }}">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <input type="hidden" name="accion" value="permisos">
        <input type="hidden" name="uid" value="{{ u.id }}">
        {% set u_perms = (u.permisos or '').split(',') %}
        {% for cod, desc in PERMISOS_CATALOGO %}
          <label style="display:block;margin:2px 0;font-weight:400;font-size:.82rem;cursor:pointer">
            <input type="checkbox" name="permisos" value="{{ cod }}" {{ 'checked' if cod in u_perms }}> {{ desc }}
          </label>
        {% endfor %}
        <button class="btn sm" style="margin-top:4px">Guardar roles</button>
      </form>
    {% elif not info_cod %}
      <small>Portal de paciente (PDF)</small>
    {% endif %}
  </td>
  <td>{{ '✅ Activo' if u.activo else '⛔ Inactivo' }}<br><small>{{ 'Verificado' if u.verificado else 'Sin verificar' }}</small></td>
  <td>
    {% for a,t in [('verificado','Verificar'),('activo','Activar/desact.'),('clave','Nueva clave')] %}
      <form class="inline" method="post" action="{{ url_for('admin_usuario_accion', uid=u.id, accion=a) }}"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><button class="btn sm alt" style="margin-bottom:4px">{{ t }}</button></form>
    {% endfor %}

    {% if u.rol == 'paciente' %}
      {% if info_cod %}
        <button type="button" class="btn sm warn" style="margin-bottom:4px" onclick="var c=document.getElementById('codBox{{ u.id }}');c.classList.toggle('open')">✓ Verificar código</button>
      {% endif %}
      <button type="button" class="btn sm teal" style="margin-bottom:4px" onclick="var p=document.getElementById('upBox{{ u.id }}');p.classList.toggle('open')">📄 Subir resultado</button>
      <form class="inline" method="post" action="{{ url_for('admin_usuarios') }}" onsubmit="return confirm('¿Eliminar al paciente {{ u.nombre }} (DNI {{ u.dni }}) y sus registros?')">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <input type="hidden" name="accion" value="eliminar_paciente">
        <input type="hidden" name="uid" value="{{ u.id }}">
        <input type="hidden" name="q_filtro" value="{{ texto }}">
        <button class="btn sm red" style="margin-bottom:4px">🗑️ Eliminar</button>
      </form>

      {% if info_cod %}
      <div class="up-inline" id="codBox{{ u.id }}">
        <form method="post" action="{{ url_for('admin_usuarios') }}">
          <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
          <input type="hidden" name="accion" value="verificar_codigo_usuario">
          <input type="hidden" name="uid" value="{{ u.id }}">
          <input type="hidden" name="q_filtro" value="{{ texto }}">
          <label style="margin-top:0;font-size:.8rem">Código que lleva el paciente</label>
          <input name="codigo_ingresado" value="{{ info_cod.codigo_sede }}" style="padding:6px 8px;font-size:.82rem;text-transform:uppercase" required>
          <label style="font-weight:600;font-size:.82rem;cursor:pointer">
            <input type="checkbox" name="visto_bueno" value="1" {{ 'checked' if info_cod.estado_pago=='cobrado_sede' }}> Dar visto bueno (✓ Cobrado)
          </label>
          <button class="btn sm warn" style="margin-top:6px">✓ Validar y dar visto bueno</button>
        </form>
      </div>
      {% endif %}

      <div class="up-inline" id="upBox{{ u.id }}">
        <form method="post" action="{{ url_for('admin_usuarios') }}" enctype="multipart/form-data">
          <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
          <input type="hidden" name="accion" value="subir_resultado_paciente">
          <input type="hidden" name="uid" value="{{ u.id }}">
          <input type="hidden" name="q_filtro" value="{{ texto }}">
          <label style="margin-top:0;font-size:.8rem">Título del estudio</label>
          <input name="titulo" placeholder="Ej: Hemograma / Análisis" style="padding:6px 8px;font-size:.82rem">
          <label style="font-size:.8rem">Archivo PDF *</label>
          <input type="file" name="archivo" accept="application/pdf" required style="padding:5px;font-size:.8rem">
          <button class="btn sm teal" style="margin-top:6px">Subir PDF</button>
        </form>
      </div>
    {% endif %}
  </td>
</tr>{% endfor %}</table></div>
</div></section>{% endblock %}"""

T["admin_citas.html"] = r"""{% extends 'base.html' %}{% block body %}<section><div class="wrap">{% include 'admin_nav.html' %}
<h2>Gestión de Citas, Códigos de Sede y Capturas de Pago</h2>

<form method="post" class="card" style="margin-bottom:20px;border:2px solid var(--warn)">
  <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
  <input type="hidden" name="accion" value="verificar_codigo_sede">
  <h3 style="margin-top:0;color:var(--p2)">🏷️ Verificar Código de Pago en Sede y Cobrar</h3>
  <p style="margin:0 0 10px;font-size:.88rem;color:var(--muted)">Ingresa el código de sede que presenta el paciente para comprobar si es correcto, ver el monto a cobrar y marcarlo como cobrado.</p>
  <div class="row">
    <div><label>Código de sede *</label><input name="codigo_sede" value="{{ codigo_busq }}" required placeholder="Ej: BMC-SEDE-48291" style="text-transform:uppercase"></div>
    <div>
      <label style="font-weight:600;cursor:pointer">
        <input type="checkbox" name="confirmar_cobro" value="1" checked> Marcar pago como cobrado y confirmar cita
      </label>
    </div>
    <div><button class="btn warn">Verificar código</button></div>
  </div>
</form>

<p>{% for e in ['','pendiente','confirmada','atendida','cancelada'] %}<a class="btn sm {{ '' if e==estado else 'ghost' }}" href="?estado={{ e }}{% if codigo_busq %}&codigo={{ codigo_busq|urlencode }}{% endif %}">{{ e or 'todas' }}</a> {% endfor %}</p>

<div class="scroll"><table><tr><th>Fecha / Hora</th><th>Paciente y Celular</th><th>Modalidad / Dir.</th><th>Pago / Código Sede</th><th>Total</th><th>Estado Cita</th></tr>
{% for c in rows %}<tr>
  <td>{{ c.fecha }}<br>{{ c.hora }}</td>
  <td><b>{{ c.paciente }}</b><br><small>DNI {{ c.dni }}{% if c.telefono %} · Cel. {{ c.telefono }}{% endif %}</small></td>
  <td>{{ c.modalidad }}{% if c.direccion %}<br><small>{{ c.direccion }}</small>{% endif %}</td>
  <td>
    <small>Método: <b>{{ c.metodo_pago }}</b></small><br>
    {% if c.codigo_sede %}<small>Código: <b>{{ c.codigo_sede }}</b></small><br>{% endif %}
    {% if c.yape_celular %}<small>Cel: {{ c.yape_celular }}</small><br>{% endif %}
    {% if c.captura_pago %}<a class="btn sm" href="{{ url_for('ver_comprobante', cid=c.id) }}" target="_blank">Ver captura</a><br>{% endif %}
    <form method="post" action="{{ url_for('admin_cita_pago', cid=c.id) }}" style="margin-top:4px;display:flex;gap:4px">
      <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
      <select name="estado_pago" onchange="this.form.submit()" style="padding:3px 6px;font-size:.8rem">
        {% for ep in ['pendiente','codigo_sede','cobrado_sede','por_validar','validado','rechazado'] %}<option value="{{ ep }}" {{ 'selected' if ep==c.estado_pago }}>{{ ep }}</option>{% endfor %}
      </select>
    </form>
  </td>
  <td><b>{{ c.total|money }}</b><br><a href="{{ url_for('cita_ver', cid=c.id) }}"><small>Detalle #{{ c.id }}</small></a></td>
  <td><form method="post" action="{{ url_for('admin_cita_estado', cid=c.id) }}"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
    <select name="estado" onchange="this.form.submit()">{% for e in ['pendiente','confirmada','atendida','cancelada'] %}<option {{ 'selected' if e==c.estado }}>{{ e }}</option>{% endfor %}</select></form></td>
</tr>{% else %}<tr><td colspan="6">Sin citas registradas.</td></tr>{% endfor %}</table></div></div></section>{% endblock %}"""

T["admin_resultados.html"] = r"""{% extends 'base.html' %}{% block body %}<section><div class="wrap">{% include 'admin_nav.html' %}
<h2>Publicación de Resultados Clínicos (PDF)</h2>
<form method="post" enctype="multipart/form-data" class="card"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"><h3>Subir informe PDF a paciente por DNI</h3>
<div class="row"><div><label>DNI del paciente</label><input name="dni" maxlength="8" required></div><div><label>Título del estudio</label><input name="titulo" placeholder="Ej: Hemograma automatizado"></div>
<div><label>Archivo PDF</label><input type="file" name="archivo" accept="application/pdf" required></div></div><br><button class="btn teal">Publicar resultado</button></form><br>
<div class="scroll"><table><tr><th>Fecha</th><th>Paciente</th><th>Estudio</th><th></th></tr>
{% for r in rows %}<tr><td>{{ r.subido[:10] }}</td><td>{{ r.paciente }} ({{ r.dni }}) {{ '' if r.verificado else '⚠️ pendiente atención' }}</td><td>{{ r.titulo }}</td>
<td><a class="btn sm" href="{{ url_for('descargar', rid=r.id) }}">Ver PDF</a>
{% if user.rol=='admin' %}<form class="inline" method="post" action="{{ url_for('admin_resultado_borrar', rid=r.id) }}" onsubmit="return confirm('¿Eliminar?')"><input type="hidden" name="csrf_token" value="{{ csrf_token() }}"> <button class="btn red sm">Borrar</button></form>{% endif %}</td></tr>
{% else %}<tr><td colspan="4">Sin resultados cargados.</td></tr>{% endfor %}</table></div></div></section>{% endblock %}"""

T["error.html"] = r"""{% extends 'base.html' %}{% block body %}<div class="wrap"><div class="card" style="margin-top:30px"><h2>{{ e.code }} · {{ e.name }}</h2>
<p>{{ e.description }}</p><a class="btn" href="{{ url_for('index') }}">Volver al inicio</a></div></div>{% endblock %}"""

app.jinja_loader = DictLoader(T)

init_db()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
