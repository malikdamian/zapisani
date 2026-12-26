import { Paper, Text } from '@mantine/core'

type Props = { when: string; names: string; details: string[] }

export function ChosenVisit({ when, names, details }: Props) {
  return (
    <Paper p="md" radius={16} bg="salon.0">
      <Text fw={700} fz={18}>
        {when}
      </Text>
      <Text>{names}</Text>
      <Text>{details.join(', ')}</Text>
    </Paper>
  )
}
