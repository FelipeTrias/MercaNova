// Límites y mensajes de la entrada por voz (RF-08, D-30).

// El backend acepta hasta 30 s: cortamos un poco antes para que la duración decodificada no se pase.
export const MAX_RECORDING_MS = 29_500

export const VOICE_ERRORS = {
  unsupported: 'Tu navegador no permite grabar audio. Escribí tu consulta en el chat.',
  denied: 'No tenemos permiso para usar el micrófono. Habilitalo en la barra del navegador y volvé a intentar.',
  noMicrophone: 'No encontramos un micrófono conectado.',
  empty: 'No se grabó nada. Apretá el micrófono, hablá y volvé a apretarlo para enviar.',
  failed: 'No pudimos transcribir el audio. Probá de nuevo o escribí tu consulta.',
}
