import { Alert, Box, Button, Group, Modal, Slider, Stack, Text } from '@mantine/core'
import { type KeyboardEvent, type PointerEvent, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import classes from './photo.module.css'
import { type Crop, cutPhoto, firstCrop, MAX_ZOOM, moveBy, zoomOf, zoomTo } from './photoCrop'

// How far an arrow key moves the photo: a part of the visible square.
const KEY_STEP = 0.05
const ARROWS: Record<string, readonly [number, number]> = {
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0],
  ArrowUp: [0, -1],
  ArrowDown: [0, 1],
}

type Props = {
  opened: boolean
  image: HTMLImageElement
  saving: boolean
  error: string | undefined
  onSave: (photo: Blob) => void
  onClose: () => void
}

/** Chooses the square of a photo that clients see. */
export function PhotoCropModal({ opened, image, saving, error, onSave, onClose }: Props) {
  const { t } = useTranslation()
  const size = { width: image.naturalWidth, height: image.naturalHeight }
  const [crop, setCrop] = useState<Crop>(() => firstCrop(size))
  const [failed, setFailed] = useState(false)
  const percent = (part: number) => `${(part / crop.side) * 100}%`

  const held = useRef<{ x: number; y: number }>(undefined)
  const hold = (event: PointerEvent<HTMLDivElement>) => {
    event.currentTarget.setPointerCapture(event.pointerId)
    held.current = { x: event.clientX, y: event.clientY }
  }
  const drag = (event: PointerEvent<HTMLDivElement>) => {
    if (!held.current) return
    const frame = event.currentTarget.clientWidth
    const x = (event.clientX - held.current.x) / frame
    const y = (event.clientY - held.current.y) / frame
    held.current = { x: event.clientX, y: event.clientY }
    setCrop((now) => moveBy(size, now, -x * now.side, -y * now.side))
  }
  const letGo = () => (held.current = undefined)
  const moveWithKeys = (event: KeyboardEvent) => {
    const arrow = ARROWS[event.key]
    if (!arrow) return
    event.preventDefault()
    const [x, y] = arrow
    setCrop((now) => moveBy(size, now, x * KEY_STEP * now.side, y * KEY_STEP * now.side))
  }
  const save = () => {
    setFailed(false)
    cutPhoto(image, crop).then(onSave, () => setFailed(true))
  }
  const problem = failed ? t('staff.people.photo.unreadable') : error

  return (
    <Modal
      stackId="photo"
      opened={opened}
      onClose={onClose}
      title={t('staff.people.photo.cropTitle')}
      size="sm"
    >
      <Stack>
        {problem && <Alert color="red">{problem}</Alert>}
        <Text size="sm" c="dimmed">
          {t('staff.people.photo.cropHint')}
        </Text>
        <Box
          className={classes.frame}
          role="group"
          tabIndex={0}
          aria-label={t('staff.people.photo.frame')}
          onPointerDown={hold}
          onPointerMove={drag}
          onPointerUp={letGo}
          onPointerCancel={letGo}
          onKeyDown={moveWithKeys}
        >
          <img
            src={image.src}
            alt=""
            draggable={false}
            style={{
              width: percent(size.width),
              height: percent(size.height),
              left: `-${percent(crop.x)}`,
              top: `-${percent(crop.y)}`,
            }}
          />
          <div className={classes.circle} />
        </Box>
        <Stack gap={4}>
          <Text size="sm" fw={500} aria-hidden>
            {t('staff.people.photo.zoom')}
          </Text>
          <Slider
            thumbLabel={t('staff.people.photo.zoom')}
            min={1}
            max={MAX_ZOOM}
            step={0.05}
            label={null}
            value={zoomOf(size, crop)}
            onChange={(zoom) => setCrop((now) => zoomTo(size, now, zoom))}
          />
        </Stack>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button loading={saving} onClick={save}>
            {t('staff.people.photo.save')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  )
}
