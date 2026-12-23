import { Badge, Button, Group, Skeleton, Stack, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { ServiceCategory, StationType } from '../../api/generated/model'
import { cardContent } from './stations'

type Props = {
  stationType: StationType
  /** The type's part of the price list; undefined until it loads. */
  categories: ServiceCategory[] | undefined
  /** Opens the panel, with one category unfolded when it is given. */
  onShow: (categoryId?: number) => void
}

/** A station type's services on its card: a few names, or the categories when there are more. */
export function StationServices({ stationType, categories, onShow }: Props) {
  const { t } = useTranslation()
  const content = cardContent(stationType.services, categories ?? [])
  if (content.kind === 'none')
    return (
      <Text size="sm" c="dimmed" mt="xs">
        {t('stations.noServices')}
      </Text>
    )

  return (
    <Stack gap={6} mt="xs">
      <Group justify="space-between" wrap="nowrap">
        <Text size="sm" fw={500}>
          {t('stations.servicesCount', { count: stationType.services.length })}
        </Text>
        <Button variant="subtle" size="compact-sm" onClick={() => onShow()}>
          {t('stations.showServices')}
        </Button>
      </Group>
      {content.kind === 'names' ? (
        <Text size="sm" c="dimmed">
          {content.names.join(', ')}
        </Text>
      ) : categories ? (
        <CategoryChips shown={content.shown} hidden={content.hidden} onShow={onShow} />
      ) : (
        <Skeleton h={26} />
      )}
    </Stack>
  )
}

function CategoryChips({
  shown,
  hidden,
  onShow,
}: {
  shown: ServiceCategory[]
  hidden: number
  onShow: Props['onShow']
}) {
  const { t } = useTranslation()
  const chip = {
    component: 'button',
    type: 'button',
    size: 'lg',
    tt: 'none',
    fw: 500,
    maw: '100%',
    // A long name takes two lines instead of being cut off.
    styles: {
      root: { cursor: 'pointer', height: 'auto', minHeight: 26, paddingBlock: 2 },
      label: { whiteSpace: 'normal', textAlign: 'left' },
    },
  } as const

  return (
    <Group gap={6}>
      {shown.map((category) => (
        <Badge
          key={category.id}
          {...chip}
          variant="light"
          color="gray"
          title={category.name}
          rightSection={category.services.length}
          onClick={() => onShow(category.id)}
        >
          {category.name}
        </Badge>
      ))}
      {hidden > 0 && (
        <Badge {...chip} variant="outline" color="gray" onClick={() => onShow()}>
          {t('stations.moreCategories', { count: hidden })}
        </Badge>
      )}
    </Group>
  )
}
