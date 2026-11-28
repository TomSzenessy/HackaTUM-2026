// Tests run under Node (Vitest); the app has no @types/node, so declare the one API tests use (#74).
declare module 'node:fs' {
  export function readFileSync(path: URL | string, encoding: 'utf8'): string
}
