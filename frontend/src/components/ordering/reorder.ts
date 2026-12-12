import { createContext } from 'react'

/** On while a list is in "Zmień kolejność" mode: only then do its rows show move arrows. */
export const ReorderContext = createContext(false)
