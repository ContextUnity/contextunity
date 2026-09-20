import { readdir, readFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

import { decode, encode } from '@toon-format/toon'

const root = dirname(fileURLToPath(import.meta.url))
const corpusRoot = join(root, 'node_modules', '@toon-format', 'spec', 'tests', 'fixtures')

function equal(left, right) {
  return JSON.stringify(left) === JSON.stringify(right)
}

async function runFixtureFile(category, name) {
  const path = join(corpusRoot, category, name)
  const fixture = JSON.parse(await readFile(path, 'utf8'))
  const failures = []
  for (const [index, test] of fixture.tests.entries()) {
    try {
      const actual = category === 'encode'
        ? encode(test.input, test.options)
        : decode(test.input, { strict: true, ...test.options })
      if (test.shouldError || !equal(actual, test.expected)) {
        failures.push({ path, index, name: test.name, reason: test.shouldError ? 'accepted-invalid' : 'mismatch' })
      }
    } catch (error) {
      if (!test.shouldError) {
        failures.push({ path, index, name: test.name, reason: String(error) })
      }
    }
  }
  return failures
}

async function runCorpus() {
  const failures = []
  for (const category of ['encode', 'decode']) {
    const names = await readdir(join(corpusRoot, category))
    for (const name of names.filter((entry) => entry.endsWith('.json')).sort()) {
      failures.push(...await runFixtureFile(category, name))
    }
  }
  return { corpus: '@toon-format/spec@4.1.1', failures }
}

async function main() {
  const [command] = process.argv.slice(2)
  if (command === 'corpus') {
    const result = await runCorpus()
    process.stdout.write(`${JSON.stringify(result)}\n`)
    process.exitCode = result.failures.length === 0 ? 0 : 1
    return
  }
  const chunks = []
  for await (const chunk of process.stdin) chunks.push(chunk)
  const input = JSON.parse(Buffer.concat(chunks).toString('utf8'))
  if (command === 'encode') {
    process.stdout.write(`${JSON.stringify({ toon: encode(input) })}\n`)
    return
  }
  if (command === 'decode') {
    process.stdout.write(`${JSON.stringify({ value: decode(input.toon, { strict: true }) })}\n`)
    return
  }
  throw new Error('expected corpus, encode, or decode command')
}

await main()
