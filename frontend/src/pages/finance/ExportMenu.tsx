import { Button, Menu } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { FinanceExpensesExportRetrieveFileType } from '../../api/generated/model'
import { useDownload } from '../../api/download'

type Props = {
  /** The address of the file in the given type. */
  url: (fileType: FinanceExpensesExportRetrieveFileType) => string
  disabled?: boolean
}

/** "Eksportuj" with a choice of XLSX or CSV. */
export function ExportMenu({ url, disabled }: Props) {
  const { t } = useTranslation()
  const download = useDownload()
  return (
    <Menu position="bottom-end">
      <Menu.Target>
        <Button variant="default" loading={download.isPending} disabled={disabled}>
          {t('finance.export.button')}
        </Button>
      </Menu.Target>
      <Menu.Dropdown>
        <Menu.Item onClick={() => download.mutate(url('xlsx'))}>
          {t('finance.export.xlsx')}
        </Menu.Item>
        <Menu.Item onClick={() => download.mutate(url('csv'))}>{t('finance.export.csv')}</Menu.Item>
      </Menu.Dropdown>
    </Menu>
  )
}
