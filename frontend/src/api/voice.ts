// Voz a texto (recorrido Asistir, RF-08): manda el audio grabado y devuelve el texto transcripto.

import { apiPost } from './client'
import type { TranscriptionOut } from './types'

const EXTENSIONS: Record<string, string> = { 'audio/webm': 'webm', 'audio/ogg': 'ogg', 'audio/mp4': 'mp4', 'audio/wav': 'wav' }

export function audioFileName(mimeType: string): string {
  const base = mimeType.split(';')[0].trim()
  return `consulta.${EXTENSIONS[base] ?? 'webm'}`
}

export function transcribeAudio(audio: Blob): Promise<TranscriptionOut> {
  const form = new FormData()
  form.append('audio', audio, audioFileName(audio.type))
  return apiPost<TranscriptionOut>('/voice/transcribe', form)
}
