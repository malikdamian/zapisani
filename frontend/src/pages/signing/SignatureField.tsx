import { Button, Group, Text } from '@mantine/core'
import { useElementSize } from '@mantine/hooks'
import { type PointerEvent, useRef } from 'react'
import { useTranslation } from 'react-i18next'

import classes from './signing.module.css'
import {
  type Drawing,
  emptyDrawing,
  extendLine,
  INK,
  linePath,
  startLine,
  unitsPerPixel,
} from './signature'

type Props = {
  label: string
  value: Drawing
  onChange: (change: (drawing: Drawing) => Drawing) => void
}

const HEIGHT = 190

export function SignatureField({ label, value, onChange }: Props) {
  const { t } = useTranslation()
  const { ref, width } = useElementSize()
  // One finger or stylus at a time: a palm on the screen must not add lines.
  const pointer = useRef<number | null>(null)
  const scale = unitsPerPixel(value, width)

  const pointsOf = (event: PointerEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect()
    const native = event.nativeEvent
    // The browser joins fast moves into one event; without the parts a signature gets corners.
    const parts = event.type === 'pointermove' ? (native.getCoalescedEvents?.() ?? []) : []
    return (parts.length ? parts : [native]).map(({ clientX, clientY }) => ({
      x: (clientX - box.left) * scale,
      y: (clientY - box.top) * scale,
    }))
  }

  const start = (event: PointerEvent<SVGSVGElement>) => {
    if (pointer.current !== null || event.button !== 0) return
    pointer.current = event.pointerId
    event.currentTarget.setPointerCapture(event.pointerId)
    const [point] = pointsOf(event)
    onChange((drawing) => startLine(drawing, width, point))
  }
  const move = (event: PointerEvent<SVGSVGElement>) => {
    if (pointer.current !== event.pointerId) return
    const points = pointsOf(event)
    onChange((drawing) => extendLine(drawing, points))
  }
  const end = (event: PointerEvent<SVGSVGElement>) => {
    if (pointer.current === event.pointerId) pointer.current = null
  }

  return (
    <div ref={ref}>
      <Group justify="space-between" mb={10} wrap="nowrap">
        <Text fw={700}>{label}</Text>
        <Button variant="default" h={60} fz={16} onClick={() => onChange(() => emptyDrawing)}>
          {t('signing.sign.clear')}
        </Button>
      </Group>
      <svg
        role="img"
        aria-label={t('signing.sign.field', { label })}
        height={HEIGHT}
        viewBox={`0 0 ${(width || 1) * scale} ${HEIGHT * scale}`}
        preserveAspectRatio="xMinYMin meet"
        className={classes.signature}
        onPointerDown={start}
        onPointerMove={move}
        onPointerUp={end}
        onPointerCancel={end}
      >
        <line
          x1="5%"
          x2="95%"
          y1="77%"
          y2="77%"
          stroke="var(--mantine-color-gray-4)"
          strokeWidth={1.5 * scale}
        />
        {value.lines.map((line, index) => (
          <path
            key={index}
            d={linePath(line)}
            fill="none"
            stroke={INK}
            strokeWidth={3}
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        ))}
      </svg>
    </div>
  )
}
