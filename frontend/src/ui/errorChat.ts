/** El motivo del error cuando se entiende (IA desconectada, límite de uso); si es técnico, un aviso general. */
export function errorLegible(error: string): string {
  if (/no longer supported for Gemini Code Assist/i.test(error)) {
    return 'Google ya no permite usar Gemini CLI con cuentas personales. Hace falta una cuenta de Google Cloud o Workspace de la empresa con un proyecto de Google Cloud. Empieza una charla nueva con otra IA.'
  }
  if (/failed to fetch|network ?error|load failed/i.test(error)) {
    return 'Se cortó la conexión con Blueprint. Revisa que siga abierto y vuelve a intentarlo.'
  }
  if (/hit your .*limit|usage limit|rate limit|l[ií]mite de uso/i.test(error)) {
    return 'Se acabó el límite de uso de esta IA por ahora. Prueba más tarde, o conecta otra en «Conecta tu IA» y empieza una charla nueva.'
  }
  if (/c[oó]digo|code \d|traceback|sigterm|\bnull\b|error:/i.test(error) || error.length > 240) {
    return 'Blueprint se detuvo antes de terminar. Puedes volver a intentarlo.'
  }
  return error
}
