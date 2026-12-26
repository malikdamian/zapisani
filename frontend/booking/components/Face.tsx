import { Box } from '@mantine/core'
import { type ReactNode, useState } from 'react'

import classes from '../page.module.css'

/** A photo in a circle; ``children`` without one, also when it was removed a moment ago. */
export function Face({ photo, color, children }: Props) {
  const [broken, setBroken] = useState<string>()
  return (
    <Box className={classes.face} bg={color} aria-hidden>
      {photo && photo !== broken ? (
        <img src={photo} alt="" onError={() => setBroken(photo)} />
      ) : (
        children
      )}
    </Box>
  )
}

type Props = { photo?: string | undefined; color: string | undefined; children: ReactNode }
