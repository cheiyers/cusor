import { useEffect, useRef, useState } from 'react'

const PREFIX = 'bom-draft:'
const UI_PREFIX = 'bom-ui:'

function storageKey(prefix, key) {
  return prefix + key
}

export function readStored(prefix, key) {
  try {
    const raw = sessionStorage.getItem(storageKey(prefix, key))
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

export function readDraft(key) {
  return readStored(PREFIX, key)
}

function writeStored(prefix, key, value) {
  try {
    sessionStorage.setItem(storageKey(prefix, key), JSON.stringify(value))
  } catch {
    /* ignore quota errors; in-memory keep-alive still holds the value */
  }
  window.dispatchEvent(new Event('bom-draft'))
}

function removeStored(prefix, key) {
  sessionStorage.removeItem(storageKey(prefix, key))
  window.dispatchEvent(new Event('bom-draft'))
}

export function writeDraft(key, value) {
  writeStored(PREFIX, key, value)
}

export function removeDraft(key) {
  removeStored(PREFIX, key)
}

function clearPrefix(prefix) {
  Object.keys(sessionStorage)
    .filter((key) => key.startsWith(prefix))
    .forEach((key) => sessionStorage.removeItem(key))
}

export function clearAllDrafts() {
  clearPrefix(PREFIX)
  clearPrefix(UI_PREFIX)
  window.dispatchEvent(new Event('bom-draft'))
}

export function draftModules() {
  const found = new Set()
  Object.keys(sessionStorage).forEach((key) => {
    if (!key.startsWith(PREFIX)) return
    const module = key.slice(PREFIX.length).split('.')[0]
    if (module) found.add(module)
  })
  return found
}

function same(a, b) {
  return JSON.stringify(a) === JSON.stringify(b)
}

export function usePersistedState(key, initialValue, options = {}) {
  const [initial] = useState(() => (typeof initialValue === 'function' ? initialValue() : initialValue))
  const draft = options.draft !== false
  const prefix = draft ? PREFIX : UI_PREFIX
  const blankRef = useRef(options.isBlank)
  const [restored] = useState(() => readStored(prefix, key) !== null)
  const [value, setValue] = useState(() => {
    const saved = readStored(prefix, key)
    return saved === null ? initial : saved
  })

  useEffect(() => {
    blankRef.current = options.isBlank
  })

  useEffect(() => {
    const blank = blankRef.current ? blankRef.current(value, initial) : same(value, initial)
    if (blank) removeStored(prefix, key)
    else writeStored(prefix, key, value)
  }, [key, value, prefix, initial])

  function clear(next) {
    removeStored(prefix, key)
    setValue(next === undefined ? initial : next)
  }

  return [value, setValue, clear, restored]
}
