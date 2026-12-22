import { Badge } from '@mantine/core'

import type { ClientTag } from '../../api/generated/model'

type Props = { ids: readonly number[]; tags: ReadonlyMap<number, ClientTag>; size?: 'sm' | 'md' }

/** A client's tags: a pale tint of each tag's colour with dark text, readable whatever colour the
 * salon chose, and quieter than the things to act on (UX-5). */
export function ClientTags({ ids, tags, size = 'md' }: Props) {
  return ids.map((id) => {
    const tag = tags.get(id)
    return (
      tag && (
        <Badge
          key={id}
          size={size}
          radius="sm"
          tt="none"
          fw={500}
          c="dark.7"
          bg={`color-mix(in srgb, ${tag.color} 22%, white)`}
          // The default grey tag would vanish on white without a border.
          bd={`1px solid color-mix(in srgb, ${tag.color} 50%, #ced4da)`}
        >
          {tag.name}
        </Badge>
      )
    )
  })
}
