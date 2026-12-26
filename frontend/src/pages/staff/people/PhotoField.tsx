import { Avatar, Button, FileButton, Group, Stack, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconPhoto } from '@tabler/icons-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import type { StaffMember } from '../../../api/generated/model'
import {
  getStaffMembersPhotoRetrieveUrl,
  useStaffMembersPhotoCreate,
  useStaffMembersPhotoDestroy,
} from '../../../api/generated/staff/staff'
import { PHOTO_TYPES, readPhoto } from './photoCrop'
import { PhotoCropModal } from './PhotoCropModal'
import { useRefreshStaff } from './queries'

/** The photo clients see on the booking page. Saved at once, not with the rest of the profile. */
export function PhotoField({ person }: { person: StaffMember }) {
  const { t } = useTranslation()
  const refresh = useRefreshStaff()
  // The profile keeps the person it was opened with, so the new version is remembered here.
  const [version, setVersion] = useState(person.photo_version)
  const [chosen, setChosen] = useState<HTMLImageElement>()
  const [cropping, setCropping] = useState(false)
  const [problem, setProblem] = useState<string>()
  const url = chosen?.src
  useEffect(() => () => void (url && URL.revokeObjectURL(url)), [url])

  const saved = (key: 'saved' | 'removed') => (data: StaffMember) => {
    setVersion(data.photo_version)
    setCropping(false)
    notifications.show({ color: 'green', message: t(`staff.people.photo.${key}`) })
    void refresh()
  }
  const upload = useStaffMembersPhotoCreate({
    mutation: { meta: { errorHandledInline: true }, onSuccess: saved('saved') },
  })
  const remove = useStaffMembersPhotoDestroy({ mutation: { onSuccess: saved('removed') } })
  const messages = upload.error ? apiErrorMessages(upload.error) : undefined

  const choose = async (file: File | null) => {
    if (!file) return
    setProblem(undefined)
    if (file.type && !PHOTO_TYPES.includes(file.type)) {
      setProblem(t('staff.people.photo.wrongType'))
      return
    }
    const address = URL.createObjectURL(file)
    try {
      const image = await readPhoto(address)
      upload.reset()
      setChosen(image)
      setCropping(true)
    } catch {
      URL.revokeObjectURL(address)
      setProblem(t('staff.people.photo.unreadable'))
    }
  }

  return (
    <Stack gap={4}>
      <Text size="sm" fw={500}>
        {t('staff.people.photo.label')}
      </Text>
      <Group wrap="nowrap" align="center">
        <Avatar
          size={72}
          radius="xl"
          style={{ borderRadius: '50%' }}
          src={version ? `${getStaffMembersPhotoRetrieveUrl(person.id)}?v=${version}` : null}
          alt={version ? t('staff.people.photo.alt', { name: person.first_name }) : undefined}
        >
          {person.first_name.charAt(0)}
        </Avatar>
        <Stack gap={6}>
          <Group gap="xs">
            <FileButton onChange={(file) => void choose(file)} accept={PHOTO_TYPES.join(',')}>
              {(props) => (
                <Button
                  {...props}
                  size="xs"
                  variant="default"
                  leftSection={<IconPhoto size={16} />}
                >
                  {t(version ? 'staff.people.photo.change' : 'staff.people.photo.add')}
                </Button>
              )}
            </FileButton>
            {version && (
              <Button
                size="xs"
                variant="subtle"
                color="red"
                loading={remove.isPending}
                onClick={() => remove.mutate({ id: person.id })}
              >
                {t('staff.people.photo.remove')}
              </Button>
            )}
          </Group>
          <Text size="xs" c="dimmed">
            {t('staff.people.photo.hint')}
          </Text>
        </Stack>
      </Group>
      {problem && (
        <Text size="sm" c="red" role="alert">
          {problem}
        </Text>
      )}
      {chosen && (
        <PhotoCropModal
          key={chosen.src}
          opened={cropping}
          image={chosen}
          saving={upload.isPending}
          error={messages && (messages.fields.file ?? messages.message ?? t('errors.generic'))}
          onSave={(file) => upload.mutate({ id: person.id, data: { file } })}
          onClose={() => setCropping(false)}
        />
      )}
    </Stack>
  )
}
