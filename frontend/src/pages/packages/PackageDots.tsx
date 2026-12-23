import { Box, Group } from '@mantine/core'

type Props = {
  treatments: number
  left: number
  /** The last used one is being used now, so it stands out. */
  current?: boolean
}

// More dots than this say less than the text next to them.
const MAX_DOTS = 12

/** A dot for each treatment, the used ones grey. Decoration: the text next to it says the same. */
export function PackageDots({ treatments, left, current = false }: Props) {
  if (treatments > MAX_DOTS) return null
  const used = treatments - left
  const color = (index: number) => {
    if (index >= used) return 'brand-filled'
    return current && index === used - 1 ? 'orange-5' : 'gray-4'
  }
  return (
    <Group gap={4} aria-hidden>
      {Array.from({ length: treatments }, (_, index) => (
        <Box
          key={index}
          w={11}
          h={11}
          bg={`var(--mantine-color-${color(index)})`}
          style={{ borderRadius: '50%' }}
        />
      ))}
    </Group>
  )
}
