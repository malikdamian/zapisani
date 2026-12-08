import { defineConfig } from 'orval'

// Generates the typed API client and TanStack Query hooks from the backend OpenAPI schema.
// Run `npm run api:generate` after `backend/openapi.yaml` changes.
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
      override: {
        mutator: { path: 'src/api/client.ts', name: 'apiFetch' },
        // Hooks return the response body; errors are thrown as ApiError.
        fetch: { includeHttpResponseReturnType: false },
      },
    },
  },
})
