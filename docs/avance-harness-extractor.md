# Avance del Harness: Extractor de Mercado Público y Mejoras de Contrato

**Fecha:** 18 de diciembre de 2026  
**Rama:** `feat/extractor-mercadopublico` (basada en `origin/main` `99848de`, PR #1)  
**Detalle técnico del extractor:** ver [`docs/extractor.md`](extractor.md).

---

## 1. Resumen de lo implementado en esta rama

Este avance implementa la pieza que faltaba antes de **F0** según la decisión del 18-dic-2026 en `investigacion-harness.md`: **la red vive solo en el extractor**, se dispara por código (nunca por el LLM) y deja una **foto local** en `fotos/<código>/licitacion.json` que el resto del harness consume sin red.

### Código nuevo y modificado

| Archivo | Cambio |
| --- | --- |
| `extractor/` (`__init__.py`, `__main__.py`, `red.py`, `ficha.py`, `ocds.py`, `normalizar.py`, `foto.py`) | Nuevo módulo CLI (`extraer` y `adjuntar`). Consulta 3 fuentes públicas **sin ticket, login ni CAPTCHA** (ficha HTML `DetailsAcquisition.aspx`, OCDS `tender` y OCDS `award`), solo `GET` en 2 dominios fijos con TLS verificado vía `certifi` y pausa de 1 s por dominio. Registra trazabilidad (`url`, `http`, `ms`, `bytes`, `sha256`), descarta contactos/PII antes de guardar la foto normalizada y detecta `discrepancias` entre ficha y OCDS. |
| `agente/herramientas/catalogo.py` | Amplía `licitacion_ver` con nuevas secciones: `evaluacion`, `condiciones`, `fuentes` y `todo` (permite traer toda la ficha en **1 sola llamada** en vez de varias, reduciendo latencia). Advierte explícitamente que los textos de la ficha son dato no confiable. |
| `agente/herramientas/ejecutor.py` | Implementa las nuevas secciones de `licitacion_ver` y agrega `avisos` cuando existen `discrepancias` entre la ficha pública y OCDS (ej. `6-36-LP26`: adjudicación `31-03-2027` en ficha vs `01-02-2027` en OCDS). |
| `tests/golden/prefijo_mandante.json` y `prefijo_ofertante.json` | Actualiza el golden de caché tras el cambio en `catalogo.py` (invalida caché una sola vez). |
| `pyproject.toml` | Agrega dependencia `certifi>=2024.2` y `[tool.setuptools.packages.find] include = ["agente*", "evals*", "extractor*"]` para corregir el error de flat-layout en `pip/uv install -e .`. |
| `.gitignore` | Ignora `fotos/` (las respuestas crudas traen nombres/correos de funcionarios) y `*.egg-info/`. |
| `tests/fixtures/mercadopublico/` y `tests/test_extractor.py` | Fixtures saneadas (sin PII) de `6-36-LP26`, `5048-94-O126`, `5061-55-L125` y `9-9-XX26`, más pruebas unitarias del extractor. |
| `docs/extractor.md` | Documentación de uso, fuentes, límites conocidos, TLS y tratamiento de adjuntos/CAPTCHA. |

---

## 2. Verificación y resultados de pruebas

### 2.1 Suite automatizada (`pytest`)
- **Estado en esta rama:** **`115 passed, 1 skipped` (2.56 s)** — incluye las 100 pruebas previas del harness + las pruebas nuevas de `tests/test_extractor.py`.
- **Sin PII en fixtures:** verificado que `tests/fixtures/mercadopublico/` no contiene correos ni RUTs personales.

### 2.2 Prueba en vivo del extractor (18-dic-2026)
- Medido sobre licitaciones reales (`6-36-LP26`, `5048-94-O126`, `5061-55-L125`): **~2 s por licitación** con las 3 fuentes respondiendo (la mayor parte es la pausa de 1 s entre llamadas al mismo dominio).
- **Caso real `6-36-LP26` (Iquique, SERVIU Tarapacá):** detectó discrepancia real de fecha de adjudicación (`31-03-2027` en ficha oficial vs `01-02-2027` en OCDS), `61` reclamos por plazo de pago (12 meses), monto estimado `90.000.000` CLP y `4` adjuntos pendientes de descarga manual (`adjuntos.estado = "pendiente_humano"`).

### 2.3 Prueba ciega del harness en `C01` (F0 → F2 → F3 → F4)
Antes de integrar el extractor se ejecutó una corrida ciega de `C01` (módulo C, modo `mandante`, sin leer `evals/verdad/C01.json` previamente) actuando con las herramientas reales y el verificador F4:
- **Precisión:** `1.0` (`3/3`) · **Cobertura:** `1.0` (`3/3`: `media 2/2`, `dificil 1/1`).
- **Falsos positivos:** `0` · **Casi-defectos marcados:** `0` (`K1`, `K2`, `K4` descartados).
- **Citas válidas:** `1.0` (`4/4` propuestas).
- **Números huérfanos detectados por F4:** `1` (rechazo esperado en `H-003` al mencionar `20` de `ET-01` p.5 citando solo `LA-01` p.2; corregido en el reintento).

---

## 3. Hallazgos y próximos pasos abiertos

1. **Soporte de múltiples citas en `hallazgo_registrar` (F4):** actualmente solo admite una cita (`doc_id`, `pagina`, `cita_textual`), lo que obliga a omitir la cifra del segundo documento en conflictos cruzados entre planos y EETT. Agregar una lista `citas` (o cita secundaria opcional) permitirá conservar ambas cifras verificadas.
2. **Falso positivo de `pii.py` con códigos BIP:** los códigos BIP de glosas (ej. `40077951-0`) calzan con el patrón de RUT y F0 los enmascara. Conviene ajustar la heurística para distinguirlos de RUTs personales.
3. **Adjuntos con CAPTCHA en lote:** en `ViewAttachmentLC.aspx`, el botón **Ver** individual descarga sin CAPTCHA desde navegador, mientras que **Descargar seleccionados** pide CAPTCHA de imagen; fuera de navegador la tabla no entrega filas. El flujo `adjuntar` cubre el registro manual con `sha256` sin duplicados.
4. **Herramientas del catálogo aún pendientes en `ejecutor.py`:** `dato_validar` (stub), `riesgo_predecir` (ML local o tablas agregadas), `riesgo_ponderar` (YAML), `dato_corregir_proponer`, `normativa_consultar`, `perfil_empresa_ver` y `correcciones_consultar`.
5. **Escáner local de carpetas de constructora (próxima etapa):** para empresas con IA empresarial bajo contrato de confidencialidad, sumar un escáner de solo lectura (inventario por `sha256`/`mtime`, detección de códigos MP, deduplicación, priorización de proyectos activos y extracción automática de `perfil_empresa.json` + APU internos) que alimente la misma `foto/<código>/` y `perfil_empresa_ver`.
