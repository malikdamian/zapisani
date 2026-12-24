export type Point = { x: number; y: number }

/**
 * Lines in pixels of the widest field they were drawn on. A narrower field shows all of them
 * smaller, so turning the device neither cuts nor stretches the signature.
 */
export type Drawing = { width: number; lines: Point[][] }

export const emptyDrawing: Drawing = { width: 0, lines: [] }

export const INK = '#12233f'
const LINE_WIDTH = 3
const MARGIN = 8
/** Twice the size of the screen, for a sharp print, but never a huge picture. */
const SCALE = 2
const LARGEST = 1600

/** How many units of the drawing one pixel of a field ``width`` wide shows. */
export function unitsPerPixel(drawing: Drawing, width: number): number {
  return width > 0 ? Math.max(drawing.width / width, 1) : 1
}

export function startLine(drawing: Drawing, fieldWidth: number, point: Point): Drawing {
  return { width: Math.max(drawing.width, fieldWidth), lines: [...drawing.lines, [point]] }
}

export function extendLine(drawing: Drawing, points: readonly Point[]): Drawing {
  const last = drawing.lines.at(-1)
  if (!last || !points.length) return drawing
  return { ...drawing, lines: [...drawing.lines.slice(0, -1), [...last, ...points]] }
}

export function drawingLength(drawing: Drawing): number {
  let length = 0
  for (const line of drawing.lines)
    for (let i = 1; i < line.length; i++)
      length += Math.hypot(line[i].x - line[i - 1].x, line[i].y - line[i - 1].y)
  return length
}

export function linePath(line: readonly Point[]): string {
  const [first, ...rest] = line
  if (!first) return ''
  // A touch without a move is a dot, e.g. over "i".
  const others = rest.length ? rest : [{ x: first.x + 0.1, y: first.y }]
  const at = ({ x, y }: Point) => `${x.toFixed(1)} ${y.toFixed(1)}`
  return `M${at(first)}${others.map((point) => `L${at(point)}`).join('')}`
}

/** The size of the picture and where the drawing starts in it: only the signature, no empty space. */
export function pictureOf(drawing: Drawing) {
  const points = drawing.lines.flat()
  const xs = points.map((point) => point.x)
  const ys = points.map((point) => point.y)
  const left = Math.min(...xs) - MARGIN
  const top = Math.min(...ys) - MARGIN
  const width = Math.max(...xs) + MARGIN - left
  const height = Math.max(...ys) + MARGIN - top
  const scale = Math.min(SCALE, LARGEST / Math.max(width, height))
  return { left, top, scale, width: Math.ceil(width * scale), height: Math.ceil(height * scale) }
}

/** The signature as a PNG in a ``data:`` address. */
export function toPng(drawing: Drawing): string {
  const { left, top, scale, width, height } = pictureOf(drawing)
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const context = canvas.getContext('2d')
  if (!context) throw new Error('This browser cannot draw the signature.')
  context.scale(scale, scale)
  context.translate(-left, -top)
  context.strokeStyle = INK
  context.lineWidth = LINE_WIDTH
  context.lineCap = 'round'
  context.lineJoin = 'round'
  for (const line of drawing.lines) context.stroke(new Path2D(linePath(line)))
  return canvas.toDataURL('image/png')
}
