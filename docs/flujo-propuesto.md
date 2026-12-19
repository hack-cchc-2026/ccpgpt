# Flujo del copiloto de ofertas para constructoras (`ccpgpt`)

Hack CChC 2026 · actualizado al 19-dic-2026 (enfoque **100% privado / constructora ofertante**).

## Diagrama

```mermaid
flowchart TD
    U["Constructora (ofertante): pedido libre, código MP o BIP"] --> RT["1. Router único (pedido_enrutar)<br/>Clasifica Condición 1 vs Condición 2 (modo ofertante por defecto)"]

    RT -->|"Condición 2 (fast-path)<br/>dato puntual: fechas, monto, garantías, admisibilidad"| FAST["MP / BIP → Foto local → licitacion_ver + dato_validar<br/>(+ oferta_revisar_admisibilidad si aplica)"]
    FAST --> OUT2["Output 2: respuesta directa<br/>con cita verificada y calculo_id"]

    RT -->|"Condición 1 (vida del proyecto / decisión de ofertar)"| RED

    subgraph RED["Única zona con red (solo lectura, dominios fijos)"]
        EX["Extractor MP (Ficha + OCDS + PresupuestoMOP + UF mindicador)<br/>+ Buscador MP + Mercado en vivo (mindicador/INE)"]
        BIP["BIP (proyecto_historial) + SEIA asistido (seia_expediente)"]
    end

    EX --> FOTO[("Foto local inmutable<br/>JSON + adjuntos .pdf/.docx/.xlsx + hash SHA-256")]
    BIP --> HIST["Línea de tiempo BIP + MP + SEIA"]

    subgraph LOCAL["Núcleo Harness Local (sin red, determinista + F4)"]
        FOTO --> F02["F0 Ingesta/OCR/PII/FTS5 + F2 Reglas<br/>consistencia itemizado/EETT + dato_validar"]
        F02 --> PRES["presupuesto_actualizar (INE IPMIC)<br/>por partida o global · freno de cuadratura · sensibilidad rezago"]
        PRES --> HIB["riesgo_hibrido_evaluar<br/>M7 + Logit O1 brecha + P(ganar) calibrado O1<br/>+ Monte Carlo con acoplamiento de cola + Matriz 3x3 + Reducción incertidumbre"]
        F02 --> ADM["oferta_revisar_admisibilidad<br/>checklist garantías, anexos y cierre"]
        HIB --> DIAG["diagnostico_armar (Output 1)<br/>puertos conectados + supuestos_activos + preguntas foro + calculo_id inmutable"]
        ADM --> DIAG
        HIST --> DIAG
        F02 --> F3["Revisión documental F3 → hallazgo_registrar"]
        F3 --> F4{"F4 Verificador (código)<br/>¿citas en página? ¿números ligados a calculo_id?"}
        F4 -->|"rechaza"| F3
        F4 -->|"aprueba"| ESP["esperando_aprobacion"]
        DIAG --> ESP
    end

    ESP --> HUM["Equipo de estudios aprueba, edita o descarta"]
```

## Principios operativos

| Regla | Cómo se cumple en código |
| :--- | :--- |
| **Foco 100% constructora privada** | `agente/router.py` y `conector/servidor.py` operan en modo `ofertante` por defecto, sin preguntar por modo estatal. |
| **Frontera red vs. local** | Toda lectura externa pasa por `extractor/red.py` (dominios fijos: `mercadopublico.cl`, `mindicador.cl`, `ine.gob.cl`); `agente/` es 100% sin red. |
| **Cero cifras inventadas (F4)** | Cada cálculo emite un `calculo_id` inmutable (`agente/herramientas/registro.py`); `hallazgo_registrar` rechaza citas inexistentes o números huérfanos. |
| **Freno de cuadratura** | Si el itemizado no calza con la ficha (fuera de `[0,80, 1,22]`), `presupuesto.py` ancla el monto a la ficha oficial y propone pregunta al foro. |
| **Supuestos a la vista** | `diagnostico_armar` devuelve explícitamente `supuestos_activos` (fecha base, costo base 88%, competidores, alcance MOP O1) y `sensibilidad_rezago`. |
| **Humano en el ciclo** | Ninguna herramienta envía ofertas ni publica nada; todos los hallazgos quedan en estado `pendiente`. |
