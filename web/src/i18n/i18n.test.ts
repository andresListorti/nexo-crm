import { expect, test } from 'vitest'
import en from './en.json'
import es from './es.json'
import i18n from './index'
function keys(value: object, prefix = ''): string[] { return Object.entries(value).flatMap(([key, v]) => typeof v === 'object' ? keys(v, `${prefix}${key}.`) : [`${prefix}${key}`]).sort() }
test('translations have matching keys', () => expect(keys(en)).toEqual(keys(es)))
test('language persists and updates document', async () => {
  await i18n.changeLanguage('es')
  expect(document.documentElement.lang).toBe('es')
  expect(localStorage.getItem('nexo.lang')).toBe('es')
})
