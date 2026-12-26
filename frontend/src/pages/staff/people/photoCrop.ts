/** The square of a photo that clients see, in pixels of the photo. */
export type Crop = { x: number; y: number; side: number }
export type Size = { width: number; height: number }

export const PHOTO_TYPES = ['image/jpeg', 'image/png', 'image/webp']
export const MAX_ZOOM = 4
// Twice what the server keeps, so its own resizing has something to work with.
const MAX_SENT_SIDE = 960

const clamp = (value: number, max: number) => Math.min(Math.max(value, 0), max)

const inside = (size: Size, { x, y, side }: Crop): Crop => ({
  x: clamp(x, size.width - side),
  y: clamp(y, size.height - side),
  side,
})

const largestSide = (size: Size) => Math.min(size.width, size.height)

/** The largest square, from the middle. */
export function firstCrop(size: Size): Crop {
  const side = largestSide(size)
  return { x: (size.width - side) / 2, y: (size.height - side) / 2, side }
}

export const zoomOf = (size: Size, crop: Crop) => largestSide(size) / crop.side

/** Zooms in or out around the middle of the square; 1 is the largest square. */
export function zoomTo(size: Size, crop: Crop, zoom: number): Crop {
  const side = largestSide(size) / Math.min(Math.max(zoom, 1), MAX_ZOOM)
  const shift = (crop.side - side) / 2
  return inside(size, { x: crop.x + shift, y: crop.y + shift, side })
}

export const moveBy = (size: Size, crop: Crop, x: number, y: number): Crop =>
  inside(size, { ...crop, x: crop.x + x, y: crop.y + y })

/** Rejects when the browser cannot read the file, e.g. a HEIC photo renamed to JPG. */
export async function readPhoto(url: string): Promise<HTMLImageElement> {
  const image = new Image()
  image.src = url
  await image.decode()
  return image
}

/** Only the chosen square leaves the browser, without the photo's place and time. */
export function cutPhoto(image: HTMLImageElement, crop: Crop): Promise<Blob> {
  const side = Math.round(Math.min(crop.side, MAX_SENT_SIDE))
  const canvas = document.createElement('canvas')
  canvas.width = side
  canvas.height = side
  const context = canvas.getContext('2d')
  if (!context) return Promise.reject(new Error('No canvas'))
  context.imageSmoothingQuality = 'high'
  // JPEG has no transparency; without this it would turn black.
  context.fillStyle = 'white'
  context.fillRect(0, 0, side, side)
  context.drawImage(image, crop.x, crop.y, crop.side, crop.side, 0, 0, side, side)
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error('No picture'))),
      'image/jpeg',
      0.9,
    ),
  )
}
