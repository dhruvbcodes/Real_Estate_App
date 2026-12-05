export const number = (v: number, digits = 0) => v.toLocaleString('en-US', { maximumFractionDigits: digits })
export const area = (v: number) => `${number(v)} m²`
export const metres = (v: number) => `${number(v, 2)} m`
