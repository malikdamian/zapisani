import { Modal } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useTranslation } from 'react-i18next'

import { useStationsUnitsPartialUpdate } from '../../api/generated/stations/stations'
import type { Station } from '../../api/generated/model'
import { NameForm } from '../../components/NameForm'
import { useRefreshStationTypes } from './queries'

type Props = { opened: boolean; station?: Station; onClose: () => void }

/** Renames one station, e.g. "Manicure 2" to "Przy oknie". */
export function StationNameModal({ opened, station, onClose }: Props) {
  const { t } = useTranslation()

  return (
    <Modal opened={opened} onClose={onClose} title={t('stations.stationForm.title')}>
      {station && <StationNameForm station={station} onDone={onClose} />}
    </Modal>
  )
}

function StationNameForm({ station, onDone }: { station: Station; onDone: () => void }) {
  const { t } = useTranslation()
  const refresh = useRefreshStationTypes()
  const rename = useStationsUnitsPartialUpdate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: () => {
        notifications.show({ color: 'green', message: t('stations.notifications.saved') })
        void refresh()
        onDone()
      },
    },
  })

  return (
    <NameForm
      label={t('stations.stationForm.name')}
      initialName={station.name}
      pending={rename.isPending}
      error={rename.error}
      onCancel={onDone}
      onSubmit={(name) => rename.mutate({ id: station.id, data: { name } })}
    />
  )
}
