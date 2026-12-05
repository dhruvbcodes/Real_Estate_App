/** Mirrors the replies of the API. */
import type { MultiPolygon, Polygon } from 'geojson'

export type BuildingType = 'condo' | 'office'
export type RegimeId = 'ordinary' | 'high_large'
export type Status = 'PASS' | 'FAIL' | 'UNKNOWN' | 'N/A'
export type LimitKind = 'far' | 'regime_cap' | 'open_space' | 'setbacks_height'

export interface Frontage { edge_indexes: number[]; road_id: string | null; width_m: number | null }

export interface RoadCandidate {
  road_id: string
  name: string | null
  width_m: number | null
  source: string
  distance_m: number
  suggested_edges: number[]
  preselected: boolean
}

export interface Zone { supported: boolean; code: string | null }
export interface RoadsReply { zone: Zone; roads: RoadCandidate[] }

export interface AnalyzeRequest {
  plot: Polygon
  building_type: BuildingType
  frontages: Frontage[]
  floor_height_m: number
}

export interface Rule {
  id: string
  label: string
  applicability: string
  value: number | null
  unit: string | null
  document: string
  source_url: string
  clause: string
  verified: boolean
  notes: string
}

export interface Check {
  id: string
  label: string
  status: Status
  required: number | null
  actual: number | null
  unit: string | null
  rule_id: string
  note: string | null
}

export interface Limits {
  regime: RegimeId
  far_m2: number
  space_m2: number
  open_space_m2: number
  cap_m2: number
  achievable_m2: number
  limit: LimitKind
}

export interface Slice { level: number; base_m: number; top_m: number; geometry: Polygon | MultiPolygon }
export interface Block { base_m: number; top_m: number; geometry: Polygon }

export interface Regime {
  id: RegimeId
  allowed: boolean
  reasons: string[]
  unknowns: string[]
  limits: Limits | null
  slices: Slice[]
}

export interface Design {
  id: string
  label: string
  regime: RegimeId
  floors: number
  height_m: number
  gfa_m2: number
  far: number
  footprint_m2: number
  open_space_m2: number
  blocks: Block[]
  checks: Check[]
  fits: boolean
}

export interface Result {
  status: 'ok' | 'unsupported_zone' | 'needs_frontage' | 'needs_road_width'
  plot_area_m2: number
  zone: Zone
  rules: Rule[]
  assumptions: string[]
  setbacks: { edge_index: number; kind: 'road' | 'neighbour'; ordinary_low_m: number; ordinary_high_m: number; high_large_m: number; rule_id: string }[]
  regimes: Regime[]
  designs: Design[]
  attempts: { id: string; reason: string }[]
  binding: (Limits & { text: string; best_design_m2: number }) | null
  what_if: { label: string; achievable_m2: number; delta_m2: number; limit: LimitKind }[]
  warnings: string[]
  rules_version: string
  data_version: string
}
