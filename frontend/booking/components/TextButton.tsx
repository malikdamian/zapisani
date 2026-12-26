import { UnstyledButton, type UnstyledButtonProps } from '@mantine/core'
import type { ComponentProps } from 'react'

import classes from '../page.module.css'

export function TextButton(props: UnstyledButtonProps & ComponentProps<'button'>) {
  return <UnstyledButton type="button" className={classes.textButton} {...props} />
}
