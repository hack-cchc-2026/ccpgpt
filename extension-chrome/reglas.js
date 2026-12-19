// Reglas para elegir qué anexos de Mercado Público sirven para estudiar una licitación.
// Una sola fuente: la extensión las usa para marcar los archivos (dentro del límite de descarga) y el
// extractor de Python (extractor/documentos.py) las lee de este mismo archivo para registrarlos.
// Lo que va entre «= » y el «;» final debe ser JSON válido. Los patrones se aplican al nombre y la
// descripción del archivo en MAYÚSCULAS, sin tildes y con _ - . cambiados por espacios; usan solo
// lo que entienden igual JavaScript y Python (|, \b, ^, .*, [..]).
// La lista va en el orden en que se prueban los patrones (la primera que calza gana); «orden» es el
// orden de descarga dentro de una misma prioridad: bases, EETT, itemizado, aclaraciones…
globalThis.CCPGPT_REGLAS = {
  "limite_kb": 20400,
  "margen_kb": 400,
  "categorias": [
    {"id": "aclaraciones", "orden": 4, "prioridad": 1, "tipo_foto": "otro", "texto": "Aclaraciones y cambios a las bases", "se_llama": "Respuestas a consultas, Aclaraciones, Circular, Adenda",
     "patron": "ACLARACION|RESPUESTAS? A (LAS )?(CONSULTAS|PREGUNTAS)|CIRCULAR|ADDENDUM|ADENDA|ENMIENDA|MODIFICACION DE (LAS )?BASES|RECTIFICA"},
    {"id": "itemizado", "orden": 3, "prioridad": 1, "tipo_foto": "itemizado", "texto": "Itemizado y presupuesto", "se_llama": "Itemizado, Presupuesto oficial o detallado, Formulario de oferta económica, Cubicación",
     "patron": "ITEMIZADO|PRESUPUESTO OFICIAL|PRESUPUESTO DETALLADO|CUBICACION|FORMULARIO.*(PRECIO|ECONOMIC)|OFERTA ECONOMICA|ANEXO ECONOMICO|PARTIDAS"},
    {"id": "laminas", "orden": 5, "prioridad": 2, "tipo_foto": "laminas", "texto": "Planos y láminas", "se_llama": "Láminas, Planos en PDF, Planimetría",
     "patron": "LAMINA|PLANO|PLANIMETRIA|^(\\d+ )?L ?\\d{1,3}\\b|^(\\d+ )?LAM ?\\d"},
    {"id": "eett", "orden": 2, "prioridad": 1, "tipo_foto": "eett", "texto": "Especificaciones técnicas", "se_llama": "Especificaciones Técnicas, EETT, Términos de Referencia (TDR), Bases técnicas",
     "patron": "ESPECIFICACION|EETT|E E T T|\\bET\\b|BASES TECNICAS|TERMINOS DE REFERENCIA|\\bTDR\\b|ANEXO TECNICO"},
    {"id": "bases_administrativas", "orden": 1, "prioridad": 1, "tipo_foto": "bases_administrativas", "texto": "Bases administrativas", "se_llama": "Bases Administrativas Especiales o Generales (BAE, BAG), Decreto que aprueba las bases",
     "patron": "BASES ADMINISTRATIVAS|BASES ADM|\\bBAE\\b|\\bBAG\\b|\\bBA\\b|^BASES\\b|BASES DE LICITACION|BASES ESPECIALES|BASES GENERALES|APRUEBA.*BASES|BASES Y ANEXOS"},
    {"id": "formularios", "orden": 6, "prioridad": 2, "tipo_foto": "otro", "texto": "Formularios y declaraciones para postular", "se_llama": "Anexo N° 1, 2, 3…, Formularios, Declaraciones juradas",
     "patron": "FORMULARIO|DECLARACION|\\bDDJJ\\b|\\bDJ\\b|ANEXO N|ANEXO \\d|FORMATO|CARTA (DE )?(OFERTA|PRESENTACION)|IDENTIFICACION DEL OFERENTE"},
    {"id": "estudios", "orden": 7, "prioridad": 2, "tipo_foto": "otro", "texto": "Memorias y estudios", "se_llama": "Memoria explicativa, Mecánica de suelos, Carta Gantt",
     "patron": "MEMORIA|ESTUDIO|MECANICA DE SUELO|GEOTECNI|TOPOGRAF|INFORME|CALCULO|PROYECTO|CRONOGRAMA|CARTA GANTT|PROGRAMA DE TRABAJO"},
    {"id": "tramite", "orden": 8, "prioridad": 3, "tipo_foto": "otro", "texto": "Decretos, actas y certificados", "se_llama": "Decreto, Resolución, Certificado de disponibilidad presupuestaria",
     "patron": "DECRETO|RESOLUCION|\\bRESOL\\b|\\bRES\\b|\\bACTA\\b|CERTIFICADO|DISPONIBILIDAD PRESUPUESTARIA|OFICIO|CONVENIO|MANDATO"}
  ],
  "descripcion_generica": "^(OTROS )?ANEXOS?( (ADMINISTRATIVOS?|TECNICOS?|ECONOMICOS?))?( DE (LA )?ADQUISICION)?$",
  "descartar": {
    "extensiones": [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".mp4", ".mov", ".avi", ".wmv",
                    ".dwg", ".dxf", ".dwf", ".rvt", ".ifc", ".skp", ".kmz", ".kml", ".shp", ".exe", ".msg", ".eml"],
    "patron": "\\bFOTO|FOTOGRAFI|RENDER|IMAGEN|IMAGENES|VIDEO|MAQUETA|\\bLOGO\\b|ISOMETRICA 3D|MODELO 3D|\\bBIM\\b|\\bKMZ\\b|\\bKML\\b",
    "motivo": "no sirve para el estudio: el agente no lee fotos, videos ni archivos de dibujo (CAD/BIM)"
  },
  "partes": {
    "archivo_partido": "\\.(PART\\d+\\.RAR|R\\d\\d|Z\\d\\d|\\d{3})$",
    "texto": "\\bPARTE \\d+|\\b\\d+ DE \\d+\\b|\\bTOMO [IVX\\d]+|\\bVOL(UMEN)? \\d+|\\bPARTE [IVX]+\\b"
  }
};
