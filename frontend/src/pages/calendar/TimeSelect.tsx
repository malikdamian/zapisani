import { type ComboboxItem, type OptionsFilter, Select, type SelectProps } from '@mantine/core'
import { useRef } from 'react'

import { matchesTime, timeOptions, toMinutes } from './visitForm'

const TIMES = timeOptions()

const timeFilter: OptionsFilter = ({ options, search }) =>
  search.trim()
    ? (options as ComboboxItem[]).filter((option) => matchesTime(option.label, search))
    : options

type Props = Omit<SelectProps, 'data' | 'filter' | 'searchable'> & {
  /** Where the list opens while no hour is chosen, e.g. "09:00:00". */
  opensAt: string | null
}

/** The start of a service: chosen from the list, or typed and confirmed with Enter or Tab. */
export function TimeSelect({ opensAt, value, ...props }: Props) {
  const viewport = useRef<HTMLDivElement>(null)
  const scrollToOpening = () => {
    if (value || !opensAt) return
    const index = TIMES.findIndex((time) => toMinutes(time.value) >= toMinutes(opensAt))
    // The list is there only after it opened.
    requestAnimationFrame(() => {
      const list = viewport.current
      const option = list?.querySelectorAll('[role="option"]')[index]
      if (!list || !option) return
      list.scrollTop += option.getBoundingClientRect().top - list.getBoundingClientRect().top
    })
  }
  return (
    <Select
      {...props}
      data={TIMES}
      value={value}
      filter={timeFilter}
      searchable
      selectFirstOptionOnChange
      autoSelectOnBlur
      onDropdownOpen={scrollToOpening}
      scrollAreaProps={{ viewportRef: viewport }}
      maxDropdownHeight={240}
    />
  )
}
