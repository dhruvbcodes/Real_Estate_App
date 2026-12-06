import { describe, expect, it } from 'vitest'
import { lead } from './format'

describe('lead sentence', () => {
  it('splits what matters from what follows', () => {
    expect(lead('Setbacks stop you at 900 m². The tall path is closed: the road is under 10 m.'))
      .toEqual(['Setbacks stop you at 900 m².', 'The tall path is closed: the road is under 10 m.'])
  })

  it('is not fooled by the dot in the zone name or in a decimal', () => {
    expect(lead('Zone ย.9 allows 4.5 times the land')).toEqual(['Zone ย.9 allows 4.5 times the land', ''])
  })

  it('keeps every later sentence together', () => {
    expect(lead('One. Two. Three.')).toEqual(['One.', 'Two. Three.'])
  })
})
