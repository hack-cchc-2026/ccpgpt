/** Qué significa cada decisión según quién revisa: el mandante corrige sus bases, el ofertante pregunta en el foro. */
export const ACCIONES = {
  mandante: { aprobar: 'Aprobar', editar: 'Editar', guardar: 'Guardar y aprobar', descartar: 'Descartar',
    aprobado: 'Aprobado', editado: 'Aprobado con edición', descartado: 'Descartado', motivo: '¿Por qué lo descartas?' },
  ofertante: { aprobar: 'Preguntar en el foro', editar: 'Editar pregunta', guardar: 'Guardar pregunta', descartar: 'No me afecta',
    aprobado: 'Para el foro', editado: 'Para el foro, editada', descartado: 'No me afecta', motivo: '¿Por qué no te afecta?' },
} as const
