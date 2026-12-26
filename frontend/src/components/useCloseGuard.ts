import { useCallback, useEffect, useRef, useState } from 'react'

/** For a form in a window: closing it with Esc, the X or a click outside asks first when the form
 * has unsaved changes. The form reports them with `useReportChanges`. */
export function useCloseGuard(onClose: () => void) {
  const changed = useRef(false)
  const [asking, setAsking] = useState(false)
  const onChanged = useCallback((value: boolean) => {
    changed.current = value
  }, [])
  return {
    onChanged,
    modal: {
      // The question listens to Esc too, so it opens only after the key press that asked for it.
      onClose: () => (changed.current ? setTimeout(() => setAsking(true)) : onClose()),
      // Esc then answers the question and does not reach the window under it.
      closeOnEscape: !asking,
    },
    dialog: {
      opened: asking,
      onStay: () => setAsking(false),
      onLeave: () => {
        setAsking(false)
        onClose()
      },
    },
  }
}

/** Reports whether ``values`` differ from the ones the form opened with. */
export function useReportChanges(values: unknown, onChanged: (changed: boolean) => void) {
  const current = JSON.stringify(values)
  const [first] = useState(current)
  const changed = current !== first
  useEffect(() => {
    onChanged(changed)
    return () => onChanged(false)
  }, [changed, onChanged])
}
