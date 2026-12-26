import { defineConfig } from 'orval'

const override = (client: string) => ({
  mutator: { path: client, name: 'apiFetch' },
  // Hooks return the response body; errors are thrown as ApiError.
  fetch: { includeHttpResponseReturnType: false },
})

// Run `npm run api:generate` after `backend/openapi.yaml` or `openapi-public.yaml` changes.
export default defineConfig({
  zapisani: {
    input: '../backend/openapi.yaml',
    output: {
      target: 'src/api/generated/endpoints.ts',
      schemas: 'src/api/generated/model',
      mode: 'tags-split',
      client: 'react-query',
      httpClient: 'fetch',
      clean: true,
      formatter: 'prettier',
      override: override('src/api/client.ts'),
    },
  },
  booking: {
    input: '../backend/openapi-public.yaml',
    output: {
      target: 'booking/api/generated/endpoints.ts',
      schemas: 'booking/api/generated/model',
      mode: 'split',
      client: 'react-query',
      httpClient: 'fetch',
      clean: true,
      formatter: 'prettier',
      override: override('booking/api/client.ts'),
    },
  },
})
