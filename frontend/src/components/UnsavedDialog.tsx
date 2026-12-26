import { Button, Group, Modal, Stack, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'

type Props = { opened: boolean; onStay: () => void; onLeave: () => void }

/** The question before unsaved changes are lost. */
export function UnsavedDialog({ opened, onStay, onLeave }: Props) {
  const { t } = useTranslation()
  return (
    <Modal opened={opened} onClose={onStay} title={t('unsaved.title')}>
      <Stack>
        <Text size="sm">{t('unsaved.text')}</Text>
        <Group justify="flex-end">
          <Button variant="default" color="red" onClick={onLeave}>
            {t('unsaved.leave')}
          </Button>
          <Button onClick={onStay} data-autofocus>
            {t('unsaved.stay')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  )
}
