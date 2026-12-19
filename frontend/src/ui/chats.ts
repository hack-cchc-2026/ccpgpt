import { useEffect, useState } from 'react'
import { api, type ConversacionGuardada } from '../api.ts'

/**
 * Canal entre la barra lateral y el copiloto: la barra lista las conversaciones guardadas en la memoria
 * del agente y pide abrir una; el copiloto avisa cuál está abierta y cuándo cambió la lista.
 */
const ABRIR = 'ccpgpt:abrir-chat'
const CAMBIO = 'ccpgpt:chats'
const ACTUAL = 'ccpgpt:chat-actual'

/** Abre una conversación guardada en el copiloto (null = charla nueva). */
export const abrirChat = (id: string | null) => {
  // Queda anotada también para el copiloto que todavía no se ha montado (lo lee al partir).
  if (id) sessionStorage.setItem('ccpgpt:chat-actual', id)
  else sessionStorage.removeItem('ccpgpt:chat-actual')
  window.dispatchEvent(new CustomEvent(ABRIR, { detail: id }))
}
export const alAbrirChat = (fn: (id: string | null) => void) => {
  const h = (e: Event) => fn((e as CustomEvent<string | null>).detail)
  window.addEventListener(ABRIR, h)
  return () => window.removeEventListener(ABRIR, h)
}

/** El copiloto avisa que la lista cambió (terminó un turno, se borró o empezó una charla). */
export const avisarChats = () => window.dispatchEvent(new Event(CAMBIO))

/** El copiloto avisa qué conversación tiene abierta. */
export const avisarChatActual = (id: string | null) => window.dispatchEvent(new CustomEvent(ACTUAL, { detail: id }))

export function useChatActual(): string | null {
  const [id, setId] = useState<string | null>(() => sessionStorage.getItem('ccpgpt:chat-actual'))
  useEffect(() => {
    const h = (e: Event) => setId((e as CustomEvent<string | null>).detail)
    window.addEventListener(ACTUAL, h)
    return () => window.removeEventListener(ACTUAL, h)
  }, [])
  return id
}

export function useChatsRecientes(limite = 6): ConversacionGuardada[] {
  const [lista, setLista] = useState<ConversacionGuardada[]>([])
  useEffect(() => {
    let vivo = true
    const cargar = () => api.conversaciones(limite).then((l) => { if (vivo) setLista(l) }).catch(() => undefined)
    cargar()
    window.addEventListener(CAMBIO, cargar)
    return () => { vivo = false; window.removeEventListener(CAMBIO, cargar) }
  }, [limite])
  return lista
}
