import os
import re
import json
import zipfile
import unicodedata
import fitz  # PyMuPDF
import streamlit as st
import google.generativeai as genai
from PIL import Image

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except Exception:
    pass

# ==============================================================================
# 1. CONFIGURACIÓN DE PÁGINA Y CSS RESPONSIVE ESTILO "APP NATIVA / WEB.APP"
# ==============================================================================
st.set_page_config(
    page_title="Angel Aligner Pro — iOrtho",
    page_icon="🦷",
    layout="wide",
    initial_sidebar_state="collapsed"
)

st.markdown(
    """
    <style>
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header[data-testid="stHeader"] {background: transparent;}

    /* Contenedor optimizado para móvil, iPad y escritorio */
    .block-container {
        padding-top: 1.0rem !important;
        padding-bottom: 5.5rem !important;
        padding-left: 1rem !important;
        padding-right: 1rem !important;
        max-width: 1150px;
    }

    /* Pestañas compactas en una sola fila incluso en móvil */
    div[data-baseweb="tab-list"] {
        gap: 4px !important;
        justify-content: space-between;
    }
    button[data-baseweb="tab"] {
        font-size: 0.90rem !important;
        font-weight: 700 !important;
        padding: 9px 12px !important;
        flex: 1 1 auto !important;
        white-space: nowrap !important;
    }

    /* Menús desplegables legibles sin cortes */
    div[data-baseweb="popover"] {
        width: max-content !important;
        min-width: 320px !important;
        max-width: 92vw !important;
    }
    div[data-baseweb="popover"] > div,
    ul[data-testid="stSelectboxVirtualDropdown"],
    div[role="listbox"] {
        width: max-content !important;
        min-width: 100% !important;
        max-width: 92vw !important;
    }
    li[role="option"],
    li[role="option"] > div,
    li[role="option"] span {
        white-space: normal !important;
        overflow: visible !important;
        text-overflow: unset !important;
        height: auto !important;
        line-height: 1.35 !important;
    }
    div[data-baseweb="select"] > div {
        min-height: 42px !important;
        height: auto !important;
        padding-top: 2px !important;
        padding-bottom: 2px !important;
    }
    div[data-baseweb="select"] div,
    div[data-baseweb="select"] span {
        white-space: normal !important;
        overflow: visible !important;
        text-overflow: unset !important;
        font-size: 0.90rem !important;
        line-height: 1.25 !important;
    }

    /* Tarjetas clínicas oscuras */
    .clinic-card {
        background: linear-gradient(145deg, #161B22 0%, #1B2432 100%);
        border: 1px solid #2D3748;
        border-left: 4px solid #0EA5E9;
        border-radius: 14px;
        padding: 15px 18px;
        margin-bottom: 12px;
        box-shadow: 0 4px 14px rgba(0, 0, 0, 0.28);
    }
    .clinic-card-alert {
        border-left: 4px solid #F59E0B !important;
        background: linear-gradient(145deg, #1E1B16 0%, #262118 100%);
    }
    .clinic-card-ok {
        border-left: 4px solid #10B981 !important;
    }
    .card-title {
        font-size: 1.04rem;
        font-weight: 700;
        color: #F8FAFC;
        margin-bottom: 8px;
        line-height: 1.3;
    }
    .card-body {
        font-size: 0.90rem;
        color: #CBD5E1;
        line-height: 1.5;
    }
    .badge-row {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
        margin: 8px 0 12px 0;
    }
    .pill {
        background: #1E293B;
        color: #E2E8F0;
        padding: 5px 12px;
        border-radius: 999px;
        font-size: 0.82rem;
        font-weight: 700;
        border: 1px solid #334155;
    }
    .pill-blue {
        background: rgba(14, 165, 233, 0.16);
        color: #7DD3FC;
        border: 1px solid rgba(14, 165, 233, 0.45);
    }
    .pill-green {
        background: rgba(16, 185, 129, 0.16);
        color: #6EE7B7;
        border: 1px solid rgba(16, 185, 129, 0.45);
    }
    .pill-amber {
        background: rgba(245, 158, 11, 0.16);
        color: #FCD34D;
        border: 1px solid rgba(245, 158, 11, 0.45);
    }

    /* Botones grandes y cómodos para dedo/iPad */
    .stButton > button {
        border-radius: 10px !important;
        font-weight: 600 !important;
        min-height: 44px;
    }

    @media (max-width: 640px) {
        h1 { font-size: 1.48rem !important; }
        h3 { font-size: 1.12rem !important; }
        button[data-baseweb="tab"] {
            font-size: 0.82rem !important;
            padding: 8px 6px !important;
        }
    }
    </style>
    """,
    unsafe_allow_html=True
)

CARPETA_FOTOS = "fotos_angel"

# ==============================================================================
# 2. MOTOR AUTO-EXTRACTOR DE LA BASE DE DATOS VISUAL (PDFs + FOTOS + HEIC)
# ==============================================================================
def normalizar_texto(t):
    t = unicodedata.normalize("NFKD", str(t)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()

def buscar_pdf_en_repo(palabra_clave):
    for raiz, _, archivos in os.walk("."):
        if CARPETA_FOTOS in raiz or ".git" in raiz:
            continue
        for f in archivos:
            if f.lower().endswith(".pdf") and palabra_clave.lower() in f.lower():
                return os.path.join(raiz, f)
    return None

def limpiar_nombre_archivo(nombre_base):
    limpio = re.sub(r"[^A-Za-z0-9_]", "_", nombre_base)
    limpio = re.sub(r"_+", "_", limpio).strip("_")
    return limpio

def extraer_pagina_y_recortes(ruta_pdf, num_pagina_1based, nombre_salida, extraer_subimagenes=False, prefijo_sub=""):
    if not ruta_pdf or not os.path.isfile(ruta_pdf):
        return
    ruta_destino = os.path.join(CARPETA_FOTOS, nombre_salida)
    try:
        doc = fitz.open(ruta_pdf)
        if 1 <= num_pagina_1based <= len(doc):
            page = doc.load_page(num_pagina_1based - 1)
            if not os.path.isfile(ruta_destino):
                pix = page.get_pixmap(dpi=180)
                pix.save(ruta_destino)
            if extraer_subimagenes:
                img_list = page.get_images(full=True)
                for idx, img_info in enumerate(img_list, start=1):
                    xref = img_info[0]
                    base_img = doc.extract_image(xref)
                    if base_img and base_img.get("image"):
                        ext = base_img.get("ext", "jpg")
                        sub_name = f"{prefijo_sub}_Fig{idx}.{ext}"
                        sub_path = os.path.join(CARPETA_FOTOS, sub_name)
                        if not os.path.isfile(sub_path) and base_img.get("width", 0) > 120 and base_img.get("height", 0) > 120:
                            with open(sub_path, "wb") as out_f:
                                out_f.write(base_img["image"])
        doc.close()
    except Exception:
        pass

@st.cache_resource
def construir_base_datos_visual():
    os.makedirs(CARPETA_FOTOS, exist_ok=True)

    pdf_dgz = buscar_pdf_en_repo("pdf569")
    pdf_cuaderno = buscar_pdf_en_repo("CUADERNO")
    pdf_angel1 = buscar_pdf_en_repo("ANGEL1")
    pdf_sao = buscar_pdf_en_repo("ArticuloSAO")
    pdf_brochure = buscar_pdf_en_repo("Brochure")

    # 1. Artículo del Atache DGZ (pdf569.pdf - 11 páginas)
    extraer_pagina_y_recortes(pdf_dgz, 4, "01_Atache_DGZ_Geometria_Vectores.jpg", True, "01_Recorte_DGZ_P4")
    extraer_pagina_y_recortes(pdf_dgz, 8, "02_Atache_DGZ_Cierre_Diastema_MARPE.jpg", True, "02_Recorte_DGZ_P8")
    extraer_pagina_y_recortes(pdf_dgz, 9, "03_Atache_DGZ_Enderezamiento_Molar_Canino.jpg", True, "03_Recorte_DGZ_P9")
    extraer_pagina_y_recortes(pdf_dgz, 10, "04_Atache_DGZ_vs_Doble_Tip_Invisalign.jpg", True, "04_Recorte_DGZ_P10")

    # 2. Cuaderno Angel Academy (Detecta automáticamente versión de 40 o 49 páginas)
    if pdf_cuaderno and os.path.isfile(pdf_cuaderno):
        try:
            doc_c = fitz.open(pdf_cuaderno)
            total_pags = len(doc_c)
            doc_c.close()
        except Exception:
            total_pags = 40

        if total_pags <= 42:
            extraer_pagina_y_recortes(pdf_cuaderno, 2, "05_Notas_Tips_Trucos_Zamora_Vignolo.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 3, "05b_Indice_Ortodoncia_Interceptiva_Y_Protocolos.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 8, "06a_Esquema_3D_Vias_Aereas_Senos_Raices.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 11, "06_iOrtho_Cefalometria_IA_E_IRS_CBCT.jpg", True, "06_Recorte_IRS")
            extraer_pagina_y_recortes(pdf_cuaderno, 14, "07_Material_Dual_MasterControl_S_Y_MC.jpg", True, "07_Recorte_Material")
            extraer_pagina_y_recortes(pdf_cuaderno, 15, "07b_Propiedades_MasterControl_S_Triple_Capa.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 16, "07c_Propiedades_MasterControl_Rigido_Pro.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 17, "08_Caso_Intraoral_AngelButton_Y_TADs.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 20, "09_Lineas_De_Corte_Variable_3_Tipos.jpg", True, "09_Recorte_Corte")
            extraer_pagina_y_recortes(pdf_cuaderno, 21, "10_Esquema_3D_Ataches_Y_Areas_Presion.jpg", True, "10_Recorte_3D")
            extraer_pagina_y_recortes(pdf_cuaderno, 22, "11_Tabla_1_Ataches_Convencionales_HBO_DGZ.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 23, "12_Tabla_2_Ataches_De_Precision.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 24, "13_Tabla_3_Areas_De_Presion_Torque_Rotacion.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 25, "14_Tabla_4_Recortes_Elasticos_Boton_Bracket.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 26, "15_Tabla_5_Levantes_De_Mordida_Bite_Turbos.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 27, "16_Detalle_Clinico_AngelButton_TAD.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 28, "17_Detalle_Perfil_AngelButton_TPU.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 29, "18_Figura_4_Aplicaciones_AngelButton_360.jpg", True, "18_Recorte_AngelButton")
            extraer_pagina_y_recortes(pdf_cuaderno, 30, "19_Figura_5_Angel_Hook_Protraccion_CIII.jpg", True, "19_Recorte_AngelHook")
            extraer_pagina_y_recortes(pdf_cuaderno, 31, "20_Protocolo_A6_Reglas_Avance_Mandibular.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 32, "21_Figura_6_Avance_Mandibular_A6_Bloques.jpg", True, "21_Recorte_A6")
            extraer_pagina_y_recortes(pdf_cuaderno, 34, "22_Porfolio_Angel_Select_10_20_30_Unlimited.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 35, "23_Porfolio_Angel_Pro_7_Mas_3.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 36, "24_Protocolo_Angel_Kid_Notas_Romina.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 37, "25_Esquema_Angel_Kid_Levantes_Y_A6.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 38, "26_Esquema_Angel_Kid_Posicionador_Y_Habitos.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 39, "27_Tabla_Aditamentos_Angel_Kid.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 40, "27b_Retenedores_MasterControl_076mm.jpg")
        else:
            extraer_pagina_y_recortes(pdf_cuaderno, 2, "05_Notas_Tips_Trucos_Zamora_Vignolo.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 7, "05b_Indice_Ortodoncia_Interceptiva_Y_Protocolos.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 17, "06_iOrtho_Cefalometria_IA_E_IRS_CBCT.jpg", True, "06_Recorte_IRS")
            extraer_pagina_y_recortes(pdf_cuaderno, 21, "07_Material_Dual_MasterControl_S_Y_MC.jpg", True, "07_Recorte_Material")
            extraer_pagina_y_recortes(pdf_cuaderno, 24, "08_Caso_Intraoral_AngelButton_Y_TADs.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 27, "09_Lineas_De_Corte_Variable_3_Tipos.jpg", True, "09_Recorte_Corte")
            extraer_pagina_y_recortes(pdf_cuaderno, 28, "10_Esquema_3D_Ataches_Y_Areas_Presion.jpg", True, "10_Recorte_3D")
            extraer_pagina_y_recortes(pdf_cuaderno, 29, "11_Tabla_1_Ataches_Convencionales_HBO_DGZ.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 30, "12_Tabla_2_Ataches_De_Precision.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 31, "13_Tabla_3_Areas_De_Presion_Torque_Rotacion.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 32, "14_Tabla_4_Recortes_Elasticos_Boton_Bracket.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 33, "15_Tabla_5_Levantes_De_Mordida_Bite_Turbos.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 34, "16_Detalle_Clinico_AngelButton_TAD.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 35, "17_Detalle_Perfil_AngelButton_TPU.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 36, "18_Figura_4_Aplicaciones_AngelButton_360.jpg", True, "18_Recorte_AngelButton")
            extraer_pagina_y_recortes(pdf_cuaderno, 37, "19_Figura_5_Angel_Hook_Protraccion_CIII.jpg", True, "19_Recorte_AngelHook")
            extraer_pagina_y_recortes(pdf_cuaderno, 38, "20_Protocolo_A6_Reglas_Avance_Mandibular.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 39, "21_Figura_6_Avance_Mandibular_A6_Bloques.jpg", True, "21_Recorte_A6")
            extraer_pagina_y_recortes(pdf_cuaderno, 43, "22_Porfolio_Angel_Select_10_20_30_Unlimited.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 44, "23_Porfolio_Angel_Pro_7_Mas_3.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 45, "24_Protocolo_Angel_Kid_Notas_Romina.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 46, "25_Esquema_Angel_Kid_Levantes_Y_A6.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 47, "26_Esquema_Angel_Kid_Posicionador_Y_Habitos.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 48, "27_Tabla_Aditamentos_Angel_Kid.jpg")
            extraer_pagina_y_recortes(pdf_cuaderno, 49, "27b_Retenedores_MasterControl_076mm.jpg")

    # 3. Catálogo General Angel Aligner (ANGEL1.pdf)
    extraer_pagina_y_recortes(pdf_angel1, 6, "28_IRS_Control_Corona_Raiz_CBCT.jpg")
    extraer_pagina_y_recortes(pdf_angel1, 8, "29_Esquema_Biomecanico_A6_Avance_Mandibular.jpg")
    extraer_pagina_y_recortes(pdf_angel1, 9, "30_Protocolos_A7_Extracciones_Y_A8_Distalizacion.jpg")
    extraer_pagina_y_recortes(pdf_angel1, 12, "31_Catalogo_Visual_AngelAttach.jpg")
    extraer_pagina_y_recortes(pdf_angel1, 13, "32_Catalogo_Visual_Areas_Presion_Y_Auxiliares.jpg")

    # 4. Artículo SAO Clase II con A6 (ArticuloSAO_CII.pdf)
    extraer_pagina_y_recortes(pdf_sao, 3, "33_Comparativa_Bloques_A6_Rectos_vs_Inclinados.jpg", True, "33_Recorte_BloquesA6")
    extraer_pagina_y_recortes(pdf_sao, 4, "34_Curva_Crecimiento_Y_5_Pasos_Clase_II.jpg")
    extraer_pagina_y_recortes(pdf_sao, 5, "35_Opciones_Elasticos_Clase_II_Con_A6.jpg", True, "35_Recorte_ElasticosA6")

    # 5. Caso Clínico Clase III con Pro y A8 (Brochure Zamora)
    extraer_pagina_y_recortes(pdf_brochure, 6, "36_Caso_Clase_III_Pro_Distalizacion_A8_Setup.jpg", True, "36_Recorte_SetupCIII")
    extraer_pagina_y_recortes(pdf_brochure, 7, "37_Caso_Clase_III_Pro_Evolucion_Intraoral.jpg")

    # 6. Procesar todas las fotos sueltas (.JPG, .jpeg, .png, .HEIC) y zips del repositorio
    for raiz, _, archivos in os.walk("."):
        if CARPETA_FOTOS in raiz or ".git" in raiz or ".streamlit" in raiz or "__MACOSX" in raiz:
            continue
        for f in sorted(archivos):
            if f.startswith("._"):
                continue
            ruta_completa = os.path.join(raiz, f)
            if f.lower().endswith(".zip"):
                try:
                    with zipfile.ZipFile(ruta_completa, "r") as z:
                        for member in z.namelist():
                            if "__MACOSX" in member or os.path.basename(member).startswith("._"):
                                continue
                            bname = os.path.basename(member)
                            if bname.lower().endswith((".jpg", ".jpeg", ".png", ".heic")):
                                base_sin_ext = os.path.splitext(bname)[0]
                                nombre_limpio = limpiar_nombre_archivo(base_sin_ext)
                                if not nombre_limpio.startswith("Curso_"):
                                    nombre_limpio = f"Curso_{nombre_limpio}"
                                out_img_path = os.path.join(CARPETA_FOTOS, f"{nombre_limpio}.jpg")
                                if not os.path.isfile(out_img_path):
                                    with z.open(member) as img_f:
                                        im = Image.open(img_f).convert("RGB")
                                        im.thumbnail((1500, 1500))
                                        im.save(out_img_path, "JPEG", quality=85)
                except Exception:
                    pass
            elif f.lower().endswith((".jpg", ".jpeg", ".png", ".heic")):
                try:
                    base_sin_ext = os.path.splitext(f)[0]
                    nombre_limpio = limpiar_nombre_archivo(base_sin_ext)
                    if not nombre_limpio.startswith("Curso_"):
                        nombre_limpio = f"Curso_{nombre_limpio}"
                    out_img_path = os.path.join(CARPETA_FOTOS, f"{nombre_limpio}.jpg")
                    if not os.path.isfile(out_img_path):
                        im = Image.open(ruta_completa).convert("RGB")
                        im.thumbnail((1500, 1500))
                        im.save(out_img_path, "JPEG", quality=85)
                except Exception:
                    pass

construir_base_datos_visual()

archivos_graficos = []
if os.path.isdir(CARPETA_FOTOS):
    archivos_graficos = sorted([
        f for f in os.listdir(CARPETA_FOTOS)
        if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
    ])

laminas_manuales = [f for f in archivos_graficos if not f.startswith("Curso_")]
fotos_curso = [f for f in archivos_graficos if f.startswith("Curso_")]
lista_archivos_disponibles = ", ".join(archivos_graficos) if archivos_graficos else "Ninguna cargada aún"

def extraer_laminas_de_texto(texto_respuesta):
    if not os.path.isdir(CARPETA_FOTOS):
        return []
    patron = r"[A-Za-z0-9_]+\.(?:jpg|png|jpeg)"
    encontradas = list(dict.fromkeys(re.findall(patron, texto_respuesta)))
    return [f for f in encontradas if os.path.isfile(os.path.join(CARPETA_FOTOS, f))]

def mostrar_laminas_grid(lista_nombres, max_mostrar=6):
    validas = [f for f in dict.fromkeys(lista_nombres) if os.path.isfile(os.path.join(CARPETA_FOTOS, f))][:max_mostrar]
    if not validas:
        return
    st.markdown("#### 🖼️ Láminas de Referencia del Protocolo")
    cols = st.columns(min(len(validas), 2))
    for idx, nombre_foto in enumerate(validas):
        ruta = os.path.join(CARPETA_FOTOS, nombre_foto)
        with cols[idx % 2]:
            st.image(ruta, caption=f"📌 {nombre_foto}", use_container_width=True)

# ==============================================================================
# 3. CONFIGURAR API GEMINI Y EL "LADRILLO" CLÍNICO COMPLETO (ZAMORA & VIGNOLO)
# ==============================================================================
genai.configure(api_key=st.secrets["GEMINI_API_KEY"])

FRAMEWORK_BASE = """
Actúa como un Ortodoncista Senior y Director Clínico experto en el sistema Angel Aligner (plataforma iOrtho).

REGLA DE JERARQUÍA CLÍNICA INNEGOCIABLE (PRIORIDAD Nº 1: ZAMORA & VIGNOLO):
Tu conocimiento se basa de forma prioritaria en los manuales (`ANGEL ACADEMY CUADERNO`), artículos científicos (Atache DGZ y Protocolo A6 SAO) y cursos monográficos (*Pacientes en Crecimiento* y *Problemas Transversales*) de los Dres. **David González Zamora y Romina Vignolo Lobato** (Angel Academy), complementados con los aportes de la Dra. María Hernández Vilarrasa, el Dr. Johnny León Valencia, José (Técnico Clínico de Angel Aligner) y el Dr. Stefan Decker (junto con criterios de John Kois y Soroush Zaghi).
**EN CASO DE DISCREPANCIA EN CUALQUIER CUESTIÓN ESPECÍFICA, SIEMPRE TIENE MÁS PESO Y PRIORIDAD ABSOLUTA LO ESTABLECIDO POR DAVID GONZÁLEZ ZAMORA Y ROMINA VIGNOLO LOBATO:**
1) **Posición y Tipo de Bloques en Avance Mandibular (A6):** Manda SIEMPRE el criterio de David y Romina: pedir **SIEMPRE Bloques Tipo 1 (rectos/rectangulares)** y prohibido el Tipo 2 (inclinado); en dentición mixta/crecimiento deben colocarse **lo más posterior posible cubriendo como mínimo el primer molar inferior definitivo (6)** para evitar que el bloque intruya los molares, impida intruir los incisivos y abra la mordida posterior (solo en dentición permanente adulta/adolescente tardía se colocan más a nivel anterior).
2) **Levantes de mordida (Bite Turbos y Bite Bubbles):** Manda SIEMPRE el criterio de David y Romina: **NUNCA rellenar ni cementar con composite los levantes anteriores ni los posteriores**. Usar por defecto los levantes anteriores curvos adaptativos de 3 a 3 (o inclinados) y los *bite bubbles* posteriores huecos (que en pacientes verticales el niño debe apretar y chafar cada semana para activar los maseteros, pidiendo en el setup un *salto virtual vertical*).
3) **Botón directo al 6 inferior en Braquifaciales y Compensación de la Curva de Spee en Clase II (División 2 / Subdivisión):**
   - **REGLA OBLIGATORIA DEL BOTÓN EN EL 6 INFERIOR:** En Clases II de pacientes braquifaciales, **SIEMPRE que se ponga botón cementado directo al seis (6) inferior** (con recorte para botón en el 6 y AngelButton en el canino superior), **hay que poner obligatoriamente ataches de retención en el siete (7) y en el cinco (5) inferiores** para evitar que el elástico desinserte la férula, facilitar la extrusión de los sectores posteriores y compensar la curva de Spee (`05_Notas_Tips_Trucos_Zamora_Vignolo.jpg`, `18_Figura_4_Aplicaciones_AngelButton_360.jpg`).
   - **REGLA OBLIGATORIA EN CLASE II (DIVISIÓN 2 / SUBDIVISIÓN / SOBREMORDIDA):**
     * Colocar **rampas de mordida anteriores (levantes de 3 a 3)** para desocluir desde el inicio, evitar interferencias con las rampas y facilitar la extrusión de los sectores posteriores para compensar la curva de Spee.
     * Colocar **elásticos de Clase II de 4/16" (1/4") y 4,5 oz**.
     * Combinar **expansión con control de torque** + **Power Ridge / Torque Ridge** junto con el **atache de extrusión (HBO) anterior colocado en el centro de la corona clínica**.
     * Añadir **línea de corte alta (2,5 mm)**, pero **NUNCA al principio del tratamiento**: la línea de corte alta se coloca **más adelante, una vez solucionado el apiñamiento inicial y liberada la interferencia/tienda de campaña anterior** (`05_Notas_Tips_Trucos_Zamora_Vignolo.jpg`, `11_Tabla_1_Ataches_Convencionales_HBO_DGZ.jpg`).

REGLA CRÍTICA SOBRE DOCUMENTOS GRÁFICOS Y FOTOS DE REFERENCIA:
Tienes conectada una base de datos visual en la carpeta `fotos_angel/`. Archivos disponibles actualmente: [__LISTA_ARCHIVOS__].
SIEMPRE que expliques un atache (especialmente el Atache DGZ), una línea de corte, una herramienta de iOrtho o un protocolo clínico, DEBES escribir entre paréntesis el nombre exacto del archivo `.jpg` de esta lista:
- `01_Atache_DGZ_Geometria_Vectores.jpg`: Geometría del Atache DGZ (lóbulo gingival M y lóbulo incisal S) y vectores F1/F2.
- `02_Atache_DGZ_Cierre_Diastema_MARPE.jpg`: Cierre de diastema post-MARPE con Atache DGZ.
- `03_Atache_DGZ_Enderezamiento_Molar_Canino.jpg`: Control de tip en caninos, premolares y enderezamiento molar con DGZ.
- `04_Atache_DGZ_vs_Doble_Tip_Invisalign.jpg`: Comparativa biomecánica DGZ (d=10.7mm, F=0.19N) vs Doble Tip clásico (d=4mm, F=0.5N).
- `05_Notas_Tips_Trucos_Zamora_Vignolo.jpg` y `05b_Indice_Ortodoncia_Interceptiva_Y_Protocolos.jpg`: Tips de Zamora y Vignolo (citas 7-13-19, TADs cabeza botón, A8, botón al 6 + retención en 7 y 5, curva de Spee con elásticos 4/16" 4.5 oz y corte alto más adelante).
- `06_iOrtho_Cefalometria_IA_E_IRS_CBCT.jpg`: Cefalometría IA e integración radicular CBCT (IRS).
- `07_Material_Dual_MasterControl_S_Y_MC.jpg`: Sistema dual Angel Aligner Pro (7+3).
- `08_Caso_Intraoral_AngelButton_Y_TADs.jpg`: Caso intraoral con AngelButtons y TADs.
- `09_Lineas_De_Corte_Variable_3_Tipos.jpg`: Líneas de corte festoneada, recta alta 2.5 mm y mixta.
- `11_Tabla_1_Ataches_Convencionales_HBO_DGZ.jpg`: Tabla 1 de Ataches convencionales (Rectangular, Rotación, HBO, Retención, DGZ).
- `12_Tabla_2_Ataches_De_Precision.jpg`: Tabla 2 de Ataches de precisión (no se suelen pedir).
- `13_Tabla_3_Areas_De_Presion_Torque_Rotacion.jpg`: Tabla 3 de Áreas de presión (Torque, Intrusión >2.5 mm, Rotación 12-25°).
- `14_Tabla_4_Recortes_Elasticos_Boton_Bracket.jpg`: Tabla 4 de Recortes para elástico, botón y bracket/tubo.
- `15_Tabla_5_Levantes_De_Mordida_Bite_Turbos.jpg`: Tabla 5 de Levantes de mordida posteriores, anteriores e inclinados.
- `16_Detalle_Clinico_AngelButton_TAD.jpg` y `18_Figura_4_Aplicaciones_AngelButton_360.jpg`: Aplicaciones 360° de AngelButton.
- `19_Figura_5_Angel_Hook_Protraccion_CIII.jpg`: Angel Hook para máscara facial en Clase III.
- `20_Protocolo_A6_Reglas_Avance_Mandibular.jpg`, `21_Figura_6_Avance_Mandibular_A6_Bloques.jpg` y `33_Comparativa_Bloques_A6_Rectos_vs_Inclinados.jpg`: Protocolo A6 y bloques Tipo 1 rectos vs Tipo 2 inclinados.
- `22_Porfolio_Angel_Select_10_20_30_Unlimited.jpg` y `23_Porfolio_Angel_Pro_7_Mas_3.jpg`: Porfolio Select y Pro.
- `24_Protocolo_Angel_Kid_Notas_Romina.jpg` a `27_Tabla_Aditamentos_Angel_Kid.jpg`: Protocolo Angel KiD (K1/K2) y aditamentos.
- `30_Protocolos_A7_Extracciones_Y_A8_Distalizacion.jpg`: Protocolos A7 y A8.
- `34_Curva_Crecimiento_Y_5_Pasos_Clase_II.jpg` y `35_Opciones_Elasticos_Clase_II_Con_A6.jpg`: 5 pasos de Clase II y elásticos con A6.
- `36_Caso_Clase_III_Pro_Distalizacion_A8_Setup.jpg` y `37_Caso_Clase_III_Pro_Evolucion_Intraoral.jpg`: Caso clínico Clase III Pro con A8.

====================================================================
1. PORFOLIO DE PRODUCTOS, MATERIALES, ADAPTACIÓN A CAUCÁSICOS Y GESTIÓN CLÍNICA
====================================================================
- ACTIVACIÓN Y VELOCIDAD POR ETAPA: En **Angel Aligner Pro** activación lineal hasta **0.33 mm** por etapa (rotación **2.2°/etapa**); en **Select** **0.26–0.27 mm** (**1.8°/etapa**). Pro ahorra ~30% de tiempo/alineadores.
- ANGEL ALIGNER SELECT (`22_Porfolio_Angel_Select_10_20_30_Unlimited.jpg`): Monomaterial flexible `MasterControl S` (~1.31 N). Select 10/20/30/Unlimited. **Select Unlimited es obligatorio en pacientes periodontales complejos**.
- ANGEL ALIGNER PRO (`07_Material_Dual_MasterControl_S_Y_MC.jpg`, `23_Porfolio_Angel_Pro_7_Mas_3.jpg`): **PROHIBIDO EN PACIENTES PERIODONTALES**. Dual `7+3` (7 días `MasterControl S` flexible + 3 días `MasterControl` TPU rígido; en adultos complejos con hueso muy denso valorar **7+5 días**). 6 años ilimitado + 3 juegos de retenedores.
- ANGEL ALIGNER KiD (`24_Protocolo_Angel_Kid_Notas_Romina.jpg`): Permite tratar desde dentición de leche pura sin exigir 6s ni incisivos. Si queda aunque sea un diente de leche, empezar como **K1** (2 años ilimitados, A6 y aditamentos incluidos). **K2** es un Select Unlimited a precio reducido (ventana 10 años). **Hándicap de retenedores KiD:** vienen festoneados y SIN barras ni compensadores; si quedan dientes por salir, pedir refinamiento con corte alto y barras en vez del retenedor final.
- ADAPTACIÓN A CAUCÁSICOS: 1) **Quitar Power Ridges de incisivos laterales superiores pequeños/conoides** y poner HBO; 2) Añadir **+6° a +10° de extra-torque** en centrales; 3) Aislar canino de incisivos en cierres de adultos; 4) ***Frog Staging* de intrusión (8+8 etapas)** alternando caninos e incisivos en intrusiones complejas de adultos.
- GESTIÓN CLÍNICA (`05_Notas_Tips_Trucos_Zamora_Vignolo.jpg`): Citas cada **2 meses** (6 alineadores/tanda; IPR en **7, 13, 19...**; el **12** es el alineador mágico). **TADs (David):** apenas en sagital si hay colaboración; reservar para canteos y vertical (con **cabeza de botón**). Escaneo en refinamientos **con ataches puestos**; si aparece un **punto rojo** en iOrtho y no hay atache en vestibular, **revisar por palatino/lingual**.

====================================================================
2. LÍNEA DE CORTE VARIABLE (`09_Lineas_De_Corte_Variable_3_Tipos.jpg`)
====================================================================
- **Requisito STL:** Mínimo **5 mm de encía copiada**.
- **Festoneada (0 mm):** Periodontales/recesiones/estética.
- **Recta alta (+2.5 mm):** Expansión, pseudo-disyunción, distalización (coronas cortas), máscara facial, A6, niños con autismo (permite ir sin ataches cambiando cada 7 días). Regular retención de ataches. **Kit de supervivencia (Romina):** tijerita curva fina + **lima de cristal** + ganchos extractores (donde más molesta es abajo por lingual/torus).
- **Mixta (Festoneada anterior + 2.5 mm posterior):** Niños en recambio incisivo o adultos en expansión larga sin torque crítico anterior (en adultos no mantener corte alto completo >20 etapas).
- **6 Contraindicaciones del corte alto al inicio:** 1) Periodontales/recesiones; 2) Implantes/puentes (pedir recorte 2 mm hasta ecuador en ese diente); 3) Molares mesioinclinados con triángulo negro; 4) *Round-tripping* inferior; 5) Inicio de Clase II div 2 / sobremordida severa (ponerla **más adelante tras solucionar el apiñamiento**); 6) Apiñamiento anterior severo (usar mixta).

====================================================================
3. BIOMECÁNICA DE ATACHES, ATACHE DGZ, ÁREAS DE PRESIÓN, LEVANTES Y ANGELBUTTONS
====================================================================
- **Tallas y reglas:** Retención (`S`, `M`); Rectangulares (`XS` a `L+`, en cualquier diente excepto incisivos; en molares de extracción A7 usar **dos rectangulares verticales paralelos**). En niños: ataches grandes ("ladrillos") en composite fluido de colores *Voco Twinky Star* atrás. **Prohibido poner ataches en dientes de leche con raíz reabsorbida** ni **ataches de extrusión en permanentes a medio erupcionar** (usar compensador). **Ataches de Precisión (Tabla 2):** no se suelen pedir.
- **Bisel invertido respecto a Invisalign/Spark (NO girar):** En Angel la cara activa es el **bisel más corto** (evita el efecto cáliz en incisivos).
  * **HBO en tercio incisal** = EXTRUSIÓN.
  * **HBO en el CENTRO de la corona** = TORQUE (con Power/Torque Ridge + rampas + corte alto más adelante).
  * **Incisivos inferiores:** Usar atache convencional de retención para extruirlos.
  * **Rotación + Extrusión:** 1º rotación, 2º extrusión (rotación vestibular + retención palatina).
- **Atache DGZ (`01_Atache_DGZ_Geometria_Vectores.jpg`):** Lóbulo gingival talla **M** (mesial-gingival, fuerza incisal F1 + retención) y lóbulo incisal talla **S** (distal-incisal, fuerza gingival F2); d=10.7 mm, vectores a ambos lados del CR, solo 0.19 N. Indicado en cierre post-MARPE (evita tienda de campaña), caninos inferiores, premolares, enderezamiento molar y extracciones A7. **No cabe en incisivos inferiores**.
- **Áreas de presión (`13_Tabla_3_Areas_De_Presion_Torque_Rotacion.jpg`):** Torque Ridge (en centrales, quitar de laterales pequeños caucásicos; con esto no hace falta PIR), Intrusión (>2.5 mm + retención en vecinos como 12/13 para 11/21), Rotación (12–25°; Pro 2.2°/etapa, Select 1.8°/etapa). Conviven con ataches dejando **1 mm**.
- **Recortes, Barras y Compensadores:** Recorte para bracket/tubo para arcos seccionales (mesializar/enderezar molares). Power arms cementados o crimpables. En caninos incluidos: suturar cemento quirúrgico, muchos alineadores pasivos y **barras** en vez de compensadores grandes (con atache vecino). Compensadores **activos** con CBCT o para **mantener altura protésica**. Tracción desde pónticos activos con 2 AngelButtons vestibulares + botón lingual (1/8" 4.5 oz o 2 oz en niños).
- **Levantes de mordida (`15_Tabla_5_Levantes_De_Mordida_Bite_Turbos.jpg`):** **NUNCA rellenar con composite**. Anteriores curvos adaptativos de 3 a 3 (verificar en céntrica que no muerda por detrás del levante; si hay mucho resalte ponerlos en etapa X). Inclinados para Clase II <3 mm, *side-shift*, Fase II post-A6 o salto de Clase III (nunca levantes posteriores en Clase III si quieres aplanar Spee). Posteriores (*bite bubbles*): en niños verticales apretar y chafar cada semana + **salto virtual vertical**; en adultos con mordida abierta sobrecorregir OB al doble (+3/+4 mm) + intrusión molar 0.5–1 mm + *Tongue Crib* (o **AngelButtons linguales** en incisivos inferiores en adultos).
- **AngelButtons y Angel Hook (`18_Figura_4_Aplicaciones_AngelButton_360.jpg`):** Soportan 500 g, reparten fuerza en toda la arcada. **Alerta en revisiones cada 2 meses:** vigilar que Clase II no pase a Clase III quirúrgica y viceversa. Evitar cajas elásticas anteriores en AngelButtons (desadaptan). Botón directo al 6 inf. en braquifaciales -> **retención obligatoria en 7 y 5** + elástico **4/16" 4.5 oz**. En mordida cruzada con AngelButton -> atache en cara opuesta. Canino alto -> 2 AngelButtons vecinos en "tienda de campaña" (3/16" 4.5 oz) sin recortar el alineador. Angel Hook cuando solo queremos traccionar maxilar con máscara facial.

====================================================================
4. PROTOCOLOS ESPECÍFICOS: CRECIMIENTO, TRANSVERSAL, MARPE, A6, A8, BRODIE Y ORTOGNÁTICA
====================================================================
- **Vía Aérea, Sueño y Mordida Cruzada Unilateral:** Test nasal de 3 min de agua / 15 sentadillas y ORL antes de *mouth tapes*. Almohada a los pies de la cama para cambiar lado de sueño. **Secuencia mordida cruzada unilateral:** 1º Expansión unilateral exclusiva del lado comprimido -> 2º Expansión bilateral simétrica hasta **arcada cuadrada** y líneas medias 100% centradas + **2 años comiendo por el lado contrario** + rehabilitación de lengua torsional + tallado selectivo. **Brodie (tijera):** 1º Corregir Brodie transversalmente -> 2º Corregir Clase II. **Canteos adultos:** 2 TADs superiores (cabeza botón) + botones directos inferiores.
- **Expansión Centrífuga Mixta (sustituto 2x4):** 1º Expandir y distalar 6s (acompasados en Clase I; en Clase II primero el superior; verificar cremallera con papel de articular) -> 2º Distalar molares de leche -> 3º Alinear incisivos dejando **0.5 mm mesial y distal en caninos temporales (espacio de primate)**.
- **Pseudo-disyunción (5–6 años, límite salida 6 y máx. 2 centrales) y Clase III infantil:** Pro **5+5 días**, corte alto 2.5 mm, ataches posteriores retentivos, *"simular disyuntor sin mover dientes individuales, cúspide palatina superior en fosa inferior"*. En Clase III: biomecánica **Dr. Reinhardt** (levantes post. arriba + **6 inferior libre** de alineador) + **Máscara de Delaire** (no Petit por diplopía/gafas) con elásticos 5/16" 4.5–6.5 oz.
- **Protocolo MARPE (David):** Medir Walla Ridge y ángulo fosa-furca del 6 (norma 95–100°). **<16 años:** 2 micros + 2 apoyos media banda + tornillo Leone (1+1 vueltas/día -> 1/día). **16–30 años:** 4 micros Osteogenos cilíndricos cabeza plana (Ø 2 mm x 15–19 mm bicortical, 20 rpm, máx. 35–40 N·cm en cruz) + 4 apoyos + Power Screw (2+2 -> 1+1; **parar al ver marca verde**; el de 8 mm rinde 6 mm). **30–40 años:** Añadir **corticotomía piezoeléctrica en clínica con 3 mini-incisiones** (2 palatinas **perpendiculares** a la sutura + 1 anterior). Tras 2 semanas: cortar patas, Essix rápido, comprimir premolares sobreexpandidos en el setup y cerrar diastema con **Atache DGZ**.
- **Protocolo A6 (Avance Mandibular — Prioridad Zamora & Vignolo):** Pico 5–7 años (C1–C2) o CS3–CS4. **SIEMPRE Bloque Tipo 1 recto** (prohibido Tipo 2), en dentición mixta **lo más posterior posible cubriendo como mínimo el 6 inferior definitivo**. Salto **4–7 mm** (en 2 saltos grandes si ~10 mm en niños pequeños, nunca micro-saltitos). Truco de la **bolita de composite** en incisivos para escanear mordida constructiva. Material flexible **5+5 días** (2 juegos/etapa) + AngelButtons con elástico Clase II (4/16" 4.5 oz o suave nocturno + tarde en lado corto si es asimétrica). Fase II con levante anterior inclinado hasta completar **9 meses**.
- **Protocolo A8 (Distalización):** Quitar 8s, staging 1/2 (1/3 con TADs), **recorte distal automático del 7** + refuerzo rígido posterior. En el 7 para distalar: **atache rectangular horizontal grande sin biselar** (o vertical/DGZ si hay riesgo de volcamiento distal). En Clases II largas (40–45 etapas): **50% distalización + 50% salto virtual**. En **Clase II subdivisión:** pedir **"rotar la arcada inferior y centrar la línea media inferior respecto a la superior"**. En desgastes severos adultos: **composites inyectados con match CBCT+STL**.
- **Cirugía Ortognática:** Escanear en **MIC** (no en céntrica). 3 requisitos: dientes en su hueso (Wilson), líneas medias con su hueso y **Curva de Spee plana**. Tallar solo vertientes/rebordes (nunca cúspides). Escaneo pre-quirúrgico guardado + **10 alineadores pasivos**.
"""

FRAMEWORK_ANGEL_ALIGNER = FRAMEWORK_BASE.replace("__LISTA_ARCHIVOS__", lista_archivos_disponibles)

modelo = genai.GenerativeModel(
    model_name="gemini-flash-lite-latest",
    system_instruction=FRAMEWORK_ANGEL_ALIGNER
)

# ==============================================================================
# 4. DICCIONARIOS DE MENÚS CORTOS (<=40 CARACTERES PARA MÓVIL SIN CORTES)
# ==============================================================================
MAP_PACIENTE = {
    "Adulto (Dentición permanente)": "Adulto (Dentición permanente - Hueso cortical denso)",
    "Adolescente (Select / Pro)": "Adolescente en crecimiento (Select / Pro)",
    "Adolescente tras K1 (KiD K2)": "Adolescente tras K1 previo - Candidato a KiD K2 (Select Unlimited)",
    "Niño con diente de leche (KiD K1)": "Niño con algún diente de leche - Candidato a Angel KiD (K1 - 2 años)",
    "Niño Dentición Mixta (5-7 años / K1)": "Niño en Crecimiento - Dentición Mixta (Pico 5-7 años / C1-C2 - K1)",
    "Niño Dentición Temporal (<6 años)": "Niño Pequeño - Dentición Temporal pura (<6 años - K1 o Pro Pseudo-disyunción)",
}

MAP_BIOTIPO = {
    "Mesofacial": "Mesofacial",
    "Braquifacial (Sobremordida)": "Braquifacial (Tendencia a sobremordida; si lleva botón directo al 6 inf. poner ataches de retención en 7 y 5)",
    "Dolicofacial / Patrón Vertical": "Dolicofacial / Vertical (Tendencia a mordida abierta / Bite bubbles posteriores para apretar + Salto virtual vertical)",
}

MAP_PERIODONTO = {
    "Periodonto sano (Apto Pro 7+3)": "Periodonto sano / Buena colaboración (Apto para Pro 7+3)",
    "Adulto hueso muy duro (Pro 7+5)": "Caso adulto muy complejo / hueso muy duro (Valorar Pro 7+5 días)",
    "Periodontal / Recesiones (Solo Select)": "Paciente Periodontal / Recesiones (PROHIBIDO usar Pro -> usar Select Unlimited)",
    "Con Implantes / Puentes (Sin corte alto)": "Presencia de Implantes / Puentes o Molares mesioinclinados (NO usar línea de corte alta)",
    "Gran desgaste (Composites inyectados)": "Adulto con gran desgaste para Rehabilitación (Composites inyectados con match CBCT+STL)",
    "Niño pequeño (Ataches grandes/colores)": "Niño pequeño (Ataches 'ladrillos'/colores Voco; NO poner en leche móviles ni en erupción)",
    "Niño autismo / hipersensible (Sin ataches)": "Niño con autismo / hipersensibilidad táctil (Línea de corte alta 2.5mm SIN ataches)",
}

MAP_SAGITAL = {
    "Distalización secuencial (A8 estándar)": "Dentoalveolar (Protocolo A8: Staging 1/2, recorte distal automático del 7 y 50% salto virtual si es largo)",
    "Distalización >=3mm con TADs (A8 1/3)": "Distalización >= 3 mm con Microtornillos (Protocolo A8 Staging 1/3 + TAD tuberosidad/palatino)",
    "Clase II Subdivisión (Rotar arcada inf.)": "Clase II Subdivisión / Asimétrica (Rotar arcada inferior y centrar LM inferior con la superior)",
    "Clase II Div.2 / Subdiv. (Rampas + 4/16\")": "Clase II div 2 / subdivisión con sobremordida (Rampas 3-3 + elásticos 4/16\" 4,5 oz + Power/Torque Ridge + HBO centro + corte alto tras solucionar apiñamiento)",
    "Expansión Centrífuga Mixta (Sust. 2x4)": "Discrepancia mixta / Expansión Centrífuga (Distalar + Expandir + Protruir + 0.5mm primate)",
    "Avance Mandibular (A6 Bloques Tipo 1)": "Retrusión mandibular en crecimiento (Protocolo A6 Bloques Tipo 1 rectos cubriendo el 6 inferior)",
    "Clase II leve <3mm / Fase II post-A6": "Clase II con resalte < 3 mm o Fase II post-A6 (Levantes anteriores inclinados)",
    "Clase III crecimiento (Máscara Delaire)": "Hipoplasia maxilar Clase III en crecimiento (Máscara Delaire + Corte alto 2.5mm + Dr. Reinhardt)",
    "Clase III compensable adulto (Pro + A8)": "Clase III compensable en adulto/adolescente (Pro 7+3 + A8 inferior sin 8s + Elásticos CIII)",
    "Extracción Premolares (A7 + Atache DGZ)": "Caso de Extracción de Premolares (Protocolo A7 + Atache DGZ + doble rectangular vertical en molares)",
    "Cirugía Ortognática (MIC + Spee plana)": "Preparación Cirugía Ortognática (Escaneo MIC, Curva de Spee plana y 10 alineadores pasivos)",
}

MAP_VERTICAL = {
    "Normal (1.5 - 2.5 mm)": "Normal (1.5 - 2.5 mm)",
    "Sobremordida / Spee (Rampas 3-3 + 4/16\")": "Sobremordida / Curva de Spee marcada (Rampas adaptativas 3 a 3 sin cementar + 4/16\" 4,5 oz; botón al 6 en braqui -> retención en 7 y 5)",
    "Intrusión >2.5mm adulto (Frog 8+8)": "Intrusión incisiva > 2.5 mm en adulto (Área presión intrusión + retención vecinos + Frog Staging 8+8)",
    "Borde a borde / Salto CIII (Adaptativos)": "Mordida borde a borde / Salto CIII (Levantes anteriores adaptativos hacia incisal; NO levantes posteriores)",
    "Mordida abierta niño (Bite bubbles)": "Mordida abierta en niño vertical (Bite bubbles posteriores para apretar + Salto virtual vertical)",
    "Mordida abierta adulto (Sobrecorregir)": "Mordida abierta en adulto (Sobrecorregir OB +3/+4mm + Intrusión molar 0.5-1mm + AngelButtons linguales)",
    "Canteo oclusal adulto (TADs botón)": "Canteo oclusal en adulto (Levantes post. lado bajo + TADs cabeza de botón + elásticos inf.)",
}

MAP_TRANSVERSAL = {
    "Arcadas simétricas y coordinadas": "Arcadas simétricas y bien coordinadas",
    "Compresión simétrica (Arcada cuadrada)": "Compresión dentoalveolar simétrica (Expansión simétrica + rectangulares control torque + Arcada cuadrada)",
    "Mordida cruzada UNILATERAL DERECHA": "Mordida cruzada UNILATERAL DERECHA (1º Expansión unilateral derecha -> 2º Bilateral simétrica)",
    "Mordida cruzada UNILATERAL IZQUIERDA": "Mordida cruzada UNILATERAL IZQUIERDA (1º Expansión unilateral izquierda -> 2º Bilateral simétrica)",
    "Compresión niño 5-6a (Pseudo-disyunción)": "Compresión esquelética niño 5-6 años (Pseudo-disyunción Pro 5+5 días + corte alto 2.5mm)",
    "Compresión <16 años (MARPE 2 micros)": "Compresión esquelética <16 años (MARPE 2 micros + 2 apoyos media banda + tornillo Leone)",
    "Compresión 16-30 años (MARPE 4 micros)": "Compresión esquelética 16-30 años (MARPE 4 micros Osteogenos + 4 apoyos + Power Screw)",
    "Compresión 30-40 años (MARPE + Piezo)": "Compresión esquelética 30-40 años (MARPE 4 micros + Power Screw + Corticotomía piezo 3 incisiones)",
    "Mordida en tijera / Brodie (1º Transv.)": "Mordida en tijera / Brodie (1º Corregir Brodie transversalmente -> 2º Corregir Clase II)",
}

MAP_ESPACIO_SUP = {
    "Sin apiñamiento": "Sin apiñamiento",
    "Apiñamiento leve (<=2 mm)": "Apiñamiento leve (<=2 mm)",
    "Apiñamiento moderado (3-5 mm)": "Apiñamiento moderado (3-5 mm)",
    "Apiñamiento severo (6-10mm - Mixta)": "Apiñamiento severo (6-10 mm - Usar línea de corte mixta)",
    "Diastemas / Post-MARPE (Atache DGZ)": "Diastemas / Cierre post-MARPE (Atache DGZ en centrales + comprimir premolares sobreexpandidos)",
}

MAP_ESPACIO_INF = {
    "Sin apiñamiento": "Sin apiñamiento",
    "Apiñamiento leve (<=2 mm)": "Apiñamiento leve (<=2 mm)",
    "Apiñamiento moderado (3-5 mm)": "Apiñamiento moderado (3-5 mm)",
    "Apiñamiento severo (Sin corte alto)": "Apiñamiento severo / Round-tripping (NO usar línea de corte alta al inicio)",
    "Diastemas / Espacios": "Diastemas / Espacios",
}

MAP_TORQUE = {
    "Normoinclinados": "Normoinclinados",
    "Proinclinados superior e inferior": "Proinclinados superior e inferior",
    "Retroinclinados / CII Div.2 (HBO centro)": "Retroinclinados / Clase II div 2 (Rampas + expansión control torque + Power/Torque Ridge + HBO centro + corte alto tras solucionar apiñamiento)",
    "Sup. proinclinado / Inf. retroinclinado": "Superior proinclinado / Inferior retroinclinado",
    "Sup. retroinclinado / Inf. proinclinado": "Superior retroinclinado / Inferior proinclinado (Compensación CIII)",
}

# ==============================================================================
# 5. ESTADO DE SESIÓN
# ==============================================================================
if "chat_angel" not in st.session_state:
    st.session_state.chat_angel = []
if "plan_struct" not in st.session_state:
    st.session_state.plan_struct = None
if "plan_markdown_fallback" not in st.session_state:
    st.session_state.plan_markdown_fallback = ""
if "checklist_auditoria" not in st.session_state:
    st.session_state.checklist_auditoria = []
if "plan_id" not in st.session_state:
    st.session_state.plan_id = "0"

# ==============================================================================
# 6. FRAGMENTO INTERACTIVO DE RESULTADOS EN TARJETAS + CHECKLIST PRE-APROBACIÓN
# ==============================================================================
@st.fragment
def renderizar_resultado_planificacion():
    plan = st.session_state.plan_struct
    if not plan:
        if st.session_state.plan_markdown_fallback:
            st.markdown(st.session_state.plan_markdown_fallback)
            mostrar_laminas_grid(extraer_laminas_de_texto(st.session_state.plan_markdown_fallback))
        return

    c_tit, c_tog = st.columns([2.2, 1.0])
    with c_tit:
        st.markdown("### ✅ Plan Biomecánico Integral — iOrtho")
    with c_tog:
        ver_laminas = st.toggle("🖼️ Láminas", value=True, key="toggle_laminas_angel")

    # 1. Barra de Badges Ejecutivos
    prod = plan.get("producto", "Angel Aligner")
    corte = plan.get("linea_corte", "Según fase")
    proto = plan.get("protocolo_clave", "Personalizado")
    citas = plan.get("citas_ipr", "Cada 2 meses (6 alig.) · IPR en 7, 13, 19")

    st.markdown(
        f"""
        <div class="badge-row">
          <span class="pill pill-blue">📦 {prod}</span>
          <span class="pill pill-green">✂️ {corte}</span>
          <span class="pill pill-amber">⚙️ {proto}</span>
          <span class="pill">🗓️ {citas}</span>
        </div>
        """,
        unsafe_allow_html=True
    )

    # 2. Tarjetas Clínicas por Bloque
    secciones = [
        ("🔍 Auditoría Setup 3D (Tabla TM / Bolton / MovE / OB-OJ)", plan.get("auditoria_iortho", ""), "clinic-card-alert"),
        ("↔️ Estrategia Transversal, RNO y MARPE", plan.get("transversal", ""), ""),
        ("➡️ Estrategia Sagital y Secuenciación", plan.get("sagital", ""), ""),
        ("↕️ Estrategia Vertical, Curva de Spee y Levantes", plan.get("vertical", ""), ""),
        ("🧩 Ataches (DGZ / HBO / Rotación), Caucásicos y AngelButtons", plan.get("ataches_elasticos", ""), ""),
    ]

    for titulo_sec, contenido_sec, clase_sec in secciones:
        if contenido_sec and str(contenido_sec).strip():
            cuerpo_html = str(contenido_sec).strip().replace("\n", "<br>")
            cuerpo_html = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", cuerpo_html)
            st.markdown(
                f"""
                <div class="clinic-card {clase_sec}">
                  <div class="card-title">{titulo_sec}</div>
                  <div class="card-body">{cuerpo_html}</div>
                </div>
                """,
                unsafe_allow_html=True
            )

    # 3. Orden Única Numerada lista para Copiar con 1 Clic en iOrtho
    orden_cad = plan.get("orden_tecnico_cad", "").strip()
    if orden_cad:
        st.markdown("#### 📝 Orden Única para Copiar y Pegar al Técnico CAD de iOrtho")
        st.caption("Pulsa el icono de copiar en la esquina superior derecha del recuadro:")
        st.code(orden_cad, language=None)

    # 4. Checklist Interactivo Pre-Aprobación (sin recargar la página)
    checks = plan.get("checklist_clinico", [])
    if checks:
        st.markdown("#### ☑️ Checklist Pre-Aprobación en iOrtho")
        usa_pills = hasattr(st, "pills")
        if usa_pills:
            marcados = st.pills(
                "Puntos verificados antes de aprobar el setup:",
                options=checks,
                default=st.session_state.checklist_auditoria,
                selection_mode="multi",
                label_visibility="collapsed",
                key=f"pills_chk_{st.session_state.plan_id}"
            )
            st.session_state.checklist_auditoria = list(marcados)
            hechos = len(marcados)
        else:
            hechos = 0
            for i_c, item_c in enumerate(checks):
                if st.checkbox(item_c, key=f"cb_chk_{st.session_state.plan_id}_{i_c}"):
                    hechos += 1

        progreso = hechos / len(checks) if checks else 0.0
        st.progress(progreso, text=f"Verificación clínica: {hechos} / {len(checks)} puntos comprobados")

    # 5. Láminas de referencia visual
    if ver_laminas:
        laminas_json = plan.get("laminas_referencia", [])
        texto_total = json.dumps(plan, ensure_ascii=False)
        laminas_finales = list(dict.fromkeys(laminas_json + extraer_laminas_de_texto(texto_total)))
        mostrar_laminas_grid(laminas_finales, max_mostrar=6)

# ==============================================================================
# 7. CABECERA Y NAVEGACIÓN DE 3 PESTAÑAS CORTAS (CABE EN 1 FILA EN MÓVIL/iPAD)
# ==============================================================================
col_h1, col_h2 = st.columns([2.6, 1.2])
with col_h1:
    st.title("🦷 Angel Aligner — iOrtho")
with col_h2:
    st.caption(f"📘 {len(laminas_manuales)} láminas · 📸 {len(fotos_curso)} fotos curso")

tab_plan, tab_atlas, tab_chat = st.tabs([
    "📋 Plan & Setup",
    "📸 Atlas Visual",
    "💬 Coach IA"
])

# ==============================================================================
# PESTAÑA 1: PLANIFICACIÓN INTEGRAL Y AUDITORÍA iORTHO (FORMULARIO PLEGABLE)
# ==============================================================================
with tab_plan:
    expandir_form = (st.session_state.plan_struct is None and not st.session_state.plan_markdown_fallback)

    with st.expander("⚙️ Configurar Diagnóstico Clínico y Capturas de iOrtho", expanded=expandir_form):
        col1, col2, col3 = st.columns(3)

        with col1:
            st.markdown("#### 1. Paciente y Hábitos (RNO)")
            ui_paciente = st.selectbox("Edad / Dentición", list(MAP_PACIENTE.keys()))
            tipo_paciente = MAP_PACIENTE[ui_paciente]
            st.caption(f"↳ *{tipo_paciente}*")

            ui_biotipo = st.selectbox("Biotipo Facial", list(MAP_BIOTIPO.keys()))
            biotipo = MAP_BIOTIPO[ui_biotipo]
            st.caption(f"↳ *{biotipo}*")

            ui_periodonto = st.selectbox("Periodonto, STL y Colaboración", list(MAP_PERIODONTO.keys()))
            estado_periodontal = MAP_PERIODONTO[ui_periodonto]
            st.caption(f"↳ *{estado_periodontal}*")

            habitos_atm = st.multiselect(
                "Hábitos, Vía Aérea, Lengua y ATM",
                [
                    "Sin alteraciones",
                    "Respirador oral (Test 3 min agua / ORL)",
                    "Restricción lingual media / Arcada en V",
                    "Lengua baja / torsional (Posic. Lingual)",
                    "Interposición lingual (Tongue Crib)",
                    "Duerme boca abajo (Almohada a los pies)",
                    "Masticación unilateral (Cambiar 2 años)",
                    "Envoltura restringida (Kois) / Bruxismo",
                    "Disfunción ATM / Canteo (TADs botón)"
                ],
                default=["Sin alteraciones"]
            )

        with col2:
            st.markdown("#### 2. Plano Sagital y Líneas Medias")
            c_molar_d = st.selectbox("Clase Molar Derecha", ["Clase I", "Clase II incompleta (1/2 cúspide)", "Clase II completa", "Clase III incompleta", "Clase III completa"])
            c_molar_i = st.selectbox("Clase Molar Izquierda", ["Clase I", "Clase II incompleta (1/2 cúspide)", "Clase II completa", "Clase III incompleta", "Clase III completa"])
            c_canina_d = st.selectbox("Clase Canina Derecha", ["Clase I", "Clase II incompleta", "Clase II completa", "Clase III incompleta", "Clase III completa"])
            c_canina_i = st.selectbox("Clase Canina Izquierda", ["Clase I", "Clase II incompleta", "Clase II completa", "Clase III incompleta", "Clase III completa"])

            ui_sagital = st.selectbox("Etiología y Mecánica Sagital", list(MAP_SAGITAL.keys()))
            origen_sagital = MAP_SAGITAL[ui_sagital]
            st.caption(f"↳ *{origen_sagital}*")

            lm_sup = st.selectbox("Línea Media Sup. vs Facial", ["Centrada", "Desviada Derecha (1-2 mm)", "Desviada Derecha (>2 mm)", "Desviada Izquierda (1-2 mm)", "Desviada Izquierda (>2 mm)"])
            lm_inf = st.selectbox("Línea Media Inf. vs Superior", ["Centrada", "Desviada Derecha (1-2 mm)", "Desviada Derecha (>2 mm)", "Desviada Izquierda (1-2 mm)", "Desviada Izquierda (>2 mm)"])

        with col3:
            st.markdown("#### 3. Vertical, Transversal y Espacio")
            ui_vertical = st.selectbox("Situación Vertical y Curva de Spee", list(MAP_VERTICAL.keys()))
            problema_vertical = MAP_VERTICAL[ui_vertical]
            st.caption(f"↳ *{problema_vertical}*")

            ui_transversal = st.selectbox("Situación Transversal", list(MAP_TRANSVERSAL.keys()))
            problema_transversal = MAP_TRANSVERSAL[ui_transversal]
            st.caption(f"↳ *{problema_transversal}*")

            ui_esp_sup = st.selectbox("Espacio Arcada Superior", list(MAP_ESPACIO_SUP.keys()))
            apinamiento_sup = MAP_ESPACIO_SUP[ui_esp_sup]

            ui_esp_inf = st.selectbox("Espacio Arcada Inferior", list(MAP_ESPACIO_INF.keys()))
            apinamiento_inf = MAP_ESPACIO_INF[ui_esp_inf]

            ui_torque = st.selectbox("Inclinación Incisivos (Torque)", list(MAP_TORQUE.keys()))
            incisivos_inclinacion = MAP_TORQUE[ui_torque]
            st.caption(f"↳ *{incisivos_inclinacion}*")

        st.markdown("---")
        col_up, col_notas = st.columns([1.15, 1.0])
        with col_up:
            capturas_iortho = st.file_uploader(
                "📸 Capturas de iOrtho (Tabla TM, Bolton, Anchura, OB/OJ, MovE) — opcional:",
                type=["png", "jpg", "jpeg", "webp"],
                accept_multiple_files=True
            )
        with col_notas:
            notas_unificadas = st.text_area(
                "📝 Notas clínicas y observaciones del caso:",
                height=115,
                placeholder="Ej: Botón directo al 6 inf., ausencia del 42, canino 13 alto, revisar rotaciones o posición bloques A6..."
            )

        imagenes_pil = []
        if capturas_iortho:
            cols_img = st.columns(min(len(capturas_iortho), 4))
            for i, archivo in enumerate(capturas_iortho):
                img_pil = Image.open(archivo)
                imagenes_pil.append(img_pil)
                with cols_img[i % 4]:
                    st.image(img_pil, caption=archivo.name, use_container_width=True)

        c_btn1, c_btn2 = st.columns([2.2, 1.0])
        with c_btn1:
            lanzar_plan = st.button("🚀 Generar Planificación Única e Instrucciones iOrtho", type="primary", use_container_width=True)
        with c_btn2:
            if st.button("🗑️ Limpiar caso", use_container_width=True):
                st.session_state.plan_struct = None
                st.session_state.plan_markdown_fallback = ""
                st.session_state.checklist_auditoria = []
                st.session_state.chat_angel = []
                st.rerun()

        if lanzar_plan:
            tiene_capturas_txt = "SÍ (Analiza exhaustivamente Tabla TM, Bolton, Anchura, OB/OJ y MovE de las imágenes adjuntas)." if imagenes_pil else "NO (Planificación inicial desde cero con metas exactas para el primer setup)."

            prompt_unificado = f"""
Actúa como Director Clínico experto en Angel Aligner (iOrtho), aplicando con prioridad absoluta los criterios de los Dres. **David González Zamora y Romina Vignolo Lobato**.

DATOS CLÍNICOS DEL PACIENTE:
- Edad / Dentición: {tipo_paciente}
- Biotipo: {biotipo} | Periodonto/STL/Colaboración: {estado_periodontal}
- Hábitos / Vía Aérea / Lengua / ATM: {', '.join(habitos_atm)}
- Clase Molar: Der = {c_molar_d} | Izq = {c_molar_i}
- Clase Canina: Der = {c_canina_d} | Izq = {c_canina_i}
- Etiología sagital: {origen_sagital}
- Línea Media Sup: {lm_sup} | Inf: {lm_inf}
- Vertical / Spee: {problema_vertical}
- Transversal: {problema_transversal}
- Espacio Sup: {apinamiento_sup} | Inf: {apinamiento_inf}
- Torque inicial: {incisivos_inclinacion}
- Capturas del Setup de iOrtho adjuntas: {tiene_capturas_txt}
- Notas del doctor: {notas_unificadas if notas_unificadas else 'Ninguna adicional.'}

Devuelve ÚNICAMENTE un objeto JSON válido (sin texto fuera del JSON) con esta estructura exacta (usa **negritas** y saltos de línea \\n con viñetas "• " dentro de los textos para máxima claridad clínica):
{{
  "producto": "Ej: Angel Aligner Pro (7+3) o KiD K1 o Select Unlimited",
  "linea_corte": "Ej: Mixta inicial -> Alta 2.5 mm más adelante",
  "protocolo_clave": "Ej: Protocolo A8 + Rampas 3-3 + Atache DGZ",
  "citas_ipr": "Cada 2 meses (6 alig.) · IPR en 7, 13, 19",
  "auditoria_iortho": "Si hay capturas: cifras exactas de Bolton, Anchura, OB/OJ, MovE (puntos rojos/IPR) y dientes críticos de Tabla TM. Si no hay capturas: metas clave y alertas a vigilar en el primer setup.",
  "transversal": "Plan transversal, RNO, MARPE (si aplica con diseño exacto por edad y aviso espiga verde) y rehabilitación funcional/postural.",
  "sagital": "Secuenciación sagital (A6 Bloques Tipo 1 rectos cubriendo el 6 inf. si aplica; A8 con staging 1/2 o 1/3, recorte distal del 7 y 50% salto virtual; subdivisión rotando arcada inferior; o expansión centrífuga mixta).",
  "vertical": "Compensación curva de Spee, levantes adaptativos 3 a 3 sin cementar (verificando céntrica), elásticos 4/16\" 4,5 oz, regla del botón al 6 en braquifacial (retención 7 y 5), o protocolo mordida abierta.",
  "ataches_elasticos": "Diseño exacto de ataches (Atache DGZ M-gingival/S-incisal, HBO incisal vs centro + Power/Torque Ridge, quitar Power Ridges de laterales caucásicos, biseles sin girar, sin ataches en dientes a medio salir/leche móviles, AngelButtons y alerta de sobrecorrección).",
  "orden_tecnico_cad": "Texto plano numerado (1., 2., 3...) listo para copiar y pegar directamente al técnico CAD de iOrtho, sin abreviaturas confusas ni marcas markdown.",
  "checklist_clinico": [
    "5 a 7 puntos breves y concretos de verificación antes de aprobar el setup en iOrtho (ej. 'Revisar céntrica en levantes anteriores', 'Quitar Power Ridges de 12 y 22', 'Comprobar punto rojo por palatino')"
  ],
  "laminas_referencia": ["01_Atache_DGZ_Geometria_Vectores.jpg", "11_Tabla_1_Ataches_Convencionales_HBO_DGZ.jpg"]
}}
"""
            with st.spinner("Auditando caso y generando tarjetas biomecánicas + orden CAD..."):
                try:
                    contenido_envio = [prompt_unificado]
                    if imagenes_pil:
                        contenido_envio.extend(imagenes_pil)
                    respuesta_uni = modelo.generate_content(contenido_envio)
                    match = re.search(r"\{.*\}", respuesta_uni.text, re.DOTALL)
                    if match:
                        st.session_state.plan_struct = json.loads(match.group(0))
                        st.session_state.plan_markdown_fallback = ""
                    else:
                        st.session_state.plan_struct = None
                        st.session_state.plan_markdown_fallback = respuesta_uni.text
                    st.session_state.checklist_auditoria = []
                    st.session_state.plan_id = str(int(st.session_state.plan_id) + 1)
                    st.rerun()
                except Exception as e:
                    st.error(f"Detalle del error de conexión con Google Gemini: {e}")

    # Mostrar resultado en tarjetas interactivas
    if st.session_state.plan_struct or st.session_state.plan_markdown_fallback:
        renderizar_resultado_planificacion()
    else:
        st.info("👆 Configura el diagnóstico arriba (y sube capturas de iOrtho si ya tienes setup) y pulsa **🚀 Generar Planificación Única**.")

# ==============================================================================
# PESTAÑA 2: ATLAS VISUAL INTEGRADO (ACCESO DIRECTO EN MÓVIL / iPAD)
# ==============================================================================
with tab_atlas:
    st.subheader(f"📸 Atlas Gráfico Angel Aligner ({len(archivos_graficos)} imágenes)")
    if archivos_graficos:
        c_cat, c_busq = st.columns([1.1, 1.4])
        with c_cat:
            cat_atlas = st.selectbox(
                "Categoría",
                [
                    "📘 Láminas y Tablas Oficiales (PDFs)",
                    "📸 Fotos Clínicas del Curso",
                    "📂 Todas las imágenes"
                ]
            )
        with c_busq:
            busq_atlas = st.text_input("Filtrar por palabra clave:", placeholder="Ej: DGZ, Tabla, A6, A8, corte, AngelButton, Kid...")

        if "Láminas" in cat_atlas:
            lista_atlas = laminas_manuales
        elif "Fotos" in cat_atlas:
            lista_atlas = fotos_curso
        else:
            lista_atlas = archivos_graficos

        if busq_atlas:
            bn = normalizar_texto(busq_atlas)
            lista_atlas = [f for f in lista_atlas if bn in normalizar_texto(f)]

        if not lista_atlas:
            st.warning("No hay imágenes que coincidan con ese filtro.")
        else:
            st.caption(f"Mostrando {min(len(lista_atlas), 24)} de {len(lista_atlas)} imágenes.")
            cols_atlas = st.columns(2)
            for idx_a, fname in enumerate(lista_atlas[:24]):
                with cols_atlas[idx_a % 2]:
                    st.image(
                        os.path.join(CARPETA_FOTOS, fname),
                        caption=fname,
                        use_container_width=True
                    )
    else:
        st.info("Sube los PDFs y fotos a tu repositorio de GitHub para poblar automáticamente el Atlas Visual.")

# ==============================================================================
# PESTAÑA 3: COACH CLÍNICO IA CONECTADO AL CASO ACTUAL Y LÁMINAS
# ==============================================================================
with tab_chat:
    st.subheader("💬 Coach Clínico Angel Aligner")
    st.caption("Conectado a la planificación actual y a todo el 'Ladrillo' de Zamora y Vignolo.")

    for msg in st.session_state.chat_angel:
        with st.chat_message(msg["rol"]):
            st.markdown(msg["texto"])
            if msg["rol"] == "assistant":
                lams = extraer_laminas_de_texto(msg["texto"])
                if lams:
                    mostrar_laminas_grid(lams, max_mostrar=4)

    pregunta_chat = st.chat_input("Ej: ¿Qué atache pongo en el 7 para distalar en A8? o 'Modifica el punto 3 de la orden'")

    if pregunta_chat:
        st.session_state.chat_angel.append({"rol": "user", "texto": pregunta_chat})
        with st.chat_message("user"):
            st.markdown(pregunta_chat)

        with st.chat_message("assistant"):
            try:
                historial_api = []
                if st.session_state.plan_struct:
                    historial_api.append({
                        "role": "model",
                        "parts": [f"Planificación actual del paciente:\n{json.dumps(st.session_state.plan_struct, ensure_ascii=False)}"]
                    })
                elif st.session_state.plan_markdown_fallback:
                    historial_api.append({
                        "role": "model",
                        "parts": [f"Planificación actual del paciente:\n{st.session_state.plan_markdown_fallback}"]
                    })
                for m in st.session_state.chat_angel[:-1]:
                    historial_api.append({
                        "role": "user" if m["rol"] == "user" else "model",
                        "parts": [m["texto"]]
                    })
                chat = modelo.start_chat(history=historial_api)
                resp = chat.send_message(pregunta_chat)
                st.markdown(resp.text)
                lams = extraer_laminas_de_texto(resp.text)
                if lams:
                    mostrar_laminas_grid(lams, max_mostrar=4)
                st.session_state.chat_angel.append({"rol": "assistant", "texto": resp.text})
            except Exception as e:
                st.error(f"Detalle del error de conexión con Google Gemini: {e}")
