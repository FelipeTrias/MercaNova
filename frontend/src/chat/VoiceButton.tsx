// Botón de micrófono del chat (RF-08): graba con MediaRecorder, transcribe en el backend (faster-whisper, D-30)
// y entrega el texto al panel, que lo manda como una consulta normal.

import { useEffect, useRef, useState } from 'react'
import { ApiError } from '../api/client'
import { transcribeAudio } from '../api/voice'
import { MAX_RECORDING_MS, VOICE_ERRORS } from './voiceRules'

const PREFERRED_TYPES = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4']

type Phase = 'idle' | 'recording' | 'transcribing'

interface VoiceButtonProps {
  disabled?: boolean
  onTranscript: (text: string) => void
  onError: (message: string | null) => void
}

function pickMimeType(): string | undefined {
  if (typeof MediaRecorder.isTypeSupported !== 'function') return undefined
  return PREFERRED_TYPES.find((type) => MediaRecorder.isTypeSupported(type))
}

function microphoneError(error: unknown): string {
  const name = error instanceof DOMException || error instanceof Error ? error.name : ''
  if (name === 'NotAllowedError' || name === 'SecurityError') return VOICE_ERRORS.denied
  if (name === 'NotFoundError' || name === 'OverconstrainedError') return VOICE_ERRORS.noMicrophone
  return VOICE_ERRORS.unsupported
}

export function VoiceButton({ disabled = false, onTranscript, onError }: VoiceButtonProps) {
  const [phase, setPhase] = useState<Phase>('idle')
  const [seconds, setSeconds] = useState(0)
  const recorder = useRef<MediaRecorder | null>(null)
  const timers = useRef<number[]>([])

  const clearTimers = () => {
    timers.current.forEach((id) => window.clearTimeout(id))
    timers.current = []
  }

  useEffect(
    () => () => {
      clearTimers()
      if (recorder.current?.state === 'recording') recorder.current.stop()
    },
    [],
  )

  const transcribe = async (audio: Blob) => {
    if (audio.size === 0) {
      setPhase('idle')
      onError(VOICE_ERRORS.empty)
      return
    }
    setPhase('transcribing')
    try {
      const result = await transcribeAudio(audio)
      onTranscript(result.text)
    } catch (error: unknown) {
      onError(error instanceof ApiError ? error.message : VOICE_ERRORS.failed)
    } finally {
      setPhase('idle')
    }
  }

  const start = async () => {
    onError(null)
    if (typeof MediaRecorder === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
      onError(VOICE_ERRORS.unsupported)
      return
    }
    let stream: MediaStream
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    } catch (error: unknown) {
      onError(microphoneError(error))
      return
    }
    const mimeType = pickMimeType()
    const media = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream)
    const chunks: Blob[] = []
    media.ondataavailable = (event: BlobEvent) => {
      if (event.data.size > 0) chunks.push(event.data)
    }
    media.onstop = () => {
      clearTimers()
      stream.getTracks().forEach((track) => track.stop())
      recorder.current = null
      void transcribe(new Blob(chunks, { type: media.mimeType || mimeType || 'audio/webm' }))
    }
    recorder.current = media
    media.start()
    setSeconds(0)
    setPhase('recording')
    for (let s = 1; s * 1000 < MAX_RECORDING_MS; s += 1) timers.current.push(window.setTimeout(() => setSeconds(s), s * 1000))
    timers.current.push(window.setTimeout(() => media.state === 'recording' && media.stop(), MAX_RECORDING_MS))
  }

  const stop = () => {
    if (recorder.current?.state === 'recording') recorder.current.stop()
  }

  const recording = phase === 'recording'
  const label = recording ? 'Detener grabación y enviar' : 'Grabar consulta por voz'
  return (
    <div className="flex flex-col items-center">
      <button
        type="button"
        onClick={() => (recording ? stop() : void start())}
        disabled={phase === 'transcribing' || (disabled && !recording)}
        aria-label={label}
        aria-pressed={recording}
        title={label}
        className={`flex h-10 w-10 items-center justify-center rounded-md border focus-visible:ring-2 focus-visible:ring-indigo-400 focus-visible:outline-none disabled:opacity-50 ${
          recording ? 'animate-pulse border-red-300 bg-red-50 text-red-700' : 'border-slate-300 text-slate-600 hover:border-indigo-300 hover:bg-indigo-50'
        }`}
      >
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          {recording ? <rect x="7" y="7" width="10" height="10" rx="1" /> : <path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3ZM5 11a7 7 0 0 0 14 0M12 18v3" />}
        </svg>
      </button>
      {phase !== 'idle' && (
        <span role="status" className="mt-1 text-[11px] whitespace-nowrap text-slate-500">
          {recording ? `Grabando… 0:${String(seconds).padStart(2, '0')}` : 'Transcribiendo…'}
        </span>
      )}
    </div>
  )
}
