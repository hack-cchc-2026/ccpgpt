# Flujo propuesto del agente revisor de licitaciones

Hack CChC 2026 · propuesta del 18-dic-2026, pendiente de aprobación.

## Diagrama

```mermaid
flowchart TD
    U["Usuario: código de licitación<br/>(modo mandante u ofertante)"] --> EX

    subgraph RED["Única zona con red"]
        EX["Extractor (código)<br/>MCP propio · dominios fijos · solo GET<br/>API / datos abiertos ChileCompra"]
    end

    EX --> FOTO[("Foto local<br/>JSON + PDF de bases<br/>con fecha y hash")]

    subgraph LOCAL["Sin red: todo lee la foto local"]
        FOTO --> F0["F0 Ingesta (código)<br/>PDF a texto por página · borrado de RUT y nombres · índice FTS5"]
        F0 --> F1["F1 Ficha (LLM + parse)<br/>monto, plazo, tipo de contrato, mandante"]
        F1 --> F2["F2 Reglas (código)<br/>candidatos de problemas"]
        F2 --> AG["F3 Agente (LLM con herramientas)"]

        AG <-->|"lee"| T1["docs_buscar · docs_leer_pagina<br/>itemizado_ver · licitacion_ver"]
        AG <-->|"valida"| T2["dato_validar (código)<br/>¿monto redondeado? ¿IVA mezclado?<br/>¿mandante fuera del entrenamiento?"]
        AG <-->|"predice"| ML["riesgo_predecir<br/>Modelo ML local<br/>variables armadas por el código<br/>→ predicción + intervalo + confianza + calculo_id"]
        AG <-->|"pondera"| PO["riesgo_ponderar (código)<br/>pesos en YAML del equipo<br/>→ puntaje + desglose + calculo_id"]
        AG -->|"propone"| CO["dato_corregir_proponer<br/>con cita, sin sobrescribir el original"]
        AG -->|"registra"| HA["hallazgo_registrar"]

        CO --> F4{"F4 Verificador (código)<br/>¿la cita está en la página?<br/>¿cada número viene de un calculo_id?"}
        HA --> F4
        F4 -->|"falla"| AG
        F4 -->|"pasa"| F5["F5 Informe (LLM redacta)<br/>las cifras las inserta el código"]
    end

    F5 --> ESP["esperando_aprobacion"]
    ESP --> HUM["Humano aprueba, edita o descarta"]
    HUM --> COR[("Tabla de correcciones")]
    COR -.->|"correcciones_consultar"| AG
    COR -.->|"el equipo ajusta pesos y reglas"| PO
```

## ¿Cumple con lo que buscamos?

| Lo que buscan | En la propuesta | ¿Cumple? |
| --- | --- | --- |
| Conectarse mediante un MCP a páginas públicas (ChileCompra, Mercado Público) | Un MCP propio (el extractor) descarga los datos y los guarda en una foto local | **Sí**. El agente no navega libre, pero pide la licitación por su código. |
| Llevar los datos al modelo de ML | La herramienta `riesgo_predecir` le pasa al modelo variables armadas por el código | **Sí** |
| Que el modelo prediga y se lo devuelva a la IA | La predicción vuelve con intervalo, confianza y `calculo_id` | **Sí**, y con más información que un número suelto |
| Que la IA actualice sus datos | La IA *propone* correcciones con cita, el código las valida y un humano las aprueba | **Cambia**: no sobrescribe datos por su cuenta |
| Que la IA genere la ponderación del riesgo | La calcula el código con pesos del equipo; la IA la interpreta y la explica | **Cambia**: el número es reproducible y la IA no lo inventa |
| Herramientas que validen | `dato_validar`, el verificador de citas y el de números | **Sí** |
