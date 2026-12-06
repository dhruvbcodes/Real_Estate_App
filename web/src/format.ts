export const number = (v: number, digits = 0) => v.toLocaleString('en-US', { maximumFractionDigits: digits })
export const area = (v: number) => `${number(v)} m²`
export const metres = (v: number) => `${number(v, 2)} m`

/** A first sentence and whatever follows it. A full stop counts only before a space and a capital. */
export function lead(text: string): [string, string] {
  const [first, ...rest] = text.split(/(?<=\.)\s+(?=[A-Z])/)
  return [first, rest.join(' ')]
}
