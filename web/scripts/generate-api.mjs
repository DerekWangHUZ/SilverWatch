import { readFile, writeFile } from 'node:fs/promises'
import openapiTS, { astToString } from 'openapi-typescript'

const source = await readFile(new URL('../../docs/contracts/openapi.yaml', import.meta.url), 'utf8')
// The upstream YAML emitter uses a bare null, which YAML parses as a value
// instead of the OpenAPI 3.1 JSON Schema type name. Normalize in memory.
const normalized = source.replace(/(\btype:\s*)null\s*(?=\r?$)/gm, '$1"null"')
const ast = await openapiTS(normalized)
await writeFile(new URL('../src/api/schema.d.ts', import.meta.url),
  '// Generated from docs/contracts/openapi.yaml by npm run types:api.\n' + astToString(ast))
