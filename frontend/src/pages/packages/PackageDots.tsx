import { Box, Group } from '@mantine/core'

type Props = { treatments: number; left: number }

// More dots than this say less than the text next to them.
const MAX_DOTS = 12

/** A dot for each treatment, the used ones grey. Decoration: the text next to it says the same. */
export function PackageDots({ treatments, left }: Props) {
  if (treatments > MAX_DOTS) return null
  return (
    <Group gap={4} aria-hidden>
      {Array.from({ length: treatments }, (_, index) => {
        const color = `var(--mantine-color-${index < treatments - left ? 'gray-4' : 'brand-filled'})`
        return <Box key={index} w={11} h={11} bg={color} style={{ borderRadius: '50%' }} />
      })}
    </Group>
  )
}
