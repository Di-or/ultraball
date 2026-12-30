// Mirrors app/search/models.py — keep in sync with the backend's Filters/Facets/SearchResponse.

/** An unset bound is left out, or null in the backend's answer. */
export interface IntRange {
  gte?: number | null;
  lte?: number | null;
}

/** The Attack box: one attack has to match everything set here. */
export interface AttackFilter {
  cost?: IntRange | null;
  damage?: IntRange | null;
}

export type Category = "Pokemon" | "Trainer" | "Energy";
export type SubCategory = "ex" | "mega" | "ace-spec";
export type Stage = "Basic" | "Stage 1" | "Stage 2";
export type TrainerType = "Item" | "Supporter" | "Stadium" | "Tool";

export interface Filters {
  format?: "standard" | null;
  category?: Category | null;
  sub_category?: SubCategory[] | null;
  types?: string[] | null;
  hp?: IntRange | null;
  retreat?: IntRange | null;
  attack?: AttackFilter | null;
  stage?: Stage | null;
  trainer_type?: TrainerType | null;
  energy_type?: string | null;
  set_id?: string | null;
}

export interface SetSummary {
  id: string;
  code: string;
  name: string;
  release_date: string;
}

export interface Facets {
  regulation_mark?: string[] | null;
  rarity?: string[] | null;
  /** The card has to carry all of these functional tags (`functionalTags.ts`). */
  tags?: string[] | null;
  /** Words that all have to be on the card. At most `KEYWORD_MAX_LENGTH` characters. */
  keyword?: string | null;
}

/** A filter the text can state, as `filters_off` names it: attack cost and damage are apart. */
export type TextFilterField = Exclude<keyof Filters, "attack"> | "attack.cost" | "attack.damage";

export interface SearchRequest {
  query: string | null;
  filters_off: TextFilterField[]; // the ones stated in `query` that the player crossed out
  filters: Filters; // the Filter panel
  facets: Facets;
  limit: number;
  offset: number;
}

export interface Matched {
  tags: string[];
  semantic: boolean;
}

export interface MatchedAttack {
  name: string;
  cost: number;
  damage: string | null; // as printed ("120+")
}

export type ResultGroup = "exact" | "partly";

export interface SearchResult {
  printing_id: string;
  name: string;
  category: string;
  hp: number | null;
  types: string[];
  stage: string | null;
  sub_category: string[];
  regulation_mark: string | null;
  rarity: string | null;
  set_id: string;
  set_code: string;
  local_id: string;
  is_standard_legal: boolean;
  image: string | null; // this printing's art, or another printing's when it has none; low size
  matched: Matched | null;
  group: ResultGroup | null; // null when no judge ranked the results
  matched_attacks: MatchedAttack[]; // empty when neither the text nor the panel limits attacks
}

export interface SearchResponse {
  results: SearchResult[];
  total: number;
  limit: number;
  offset: number;
  text_filters: Filters; // every filter the text states, also the ones turned off
  parse_failed: boolean; // the text was matched against card names instead
  any_card_fits_filters: boolean;
  any_card_has_tags: boolean; // whether any card carries all the picked tags, whatever the other filters
}

export const EMPTY_FILTERS: Filters = { format: "standard" };
export const EMPTY_FACETS: Facets = {};

// Mirrors app/catalog/detail_models.py — GET /cards/{printing_id}.

export interface Attack {
  name: string;
  cost?: string[];
  damage?: number | string;
  effect?: string;
}

export interface Ability {
  name: string;
  type?: string;
  effect?: string;
}

export interface Printing {
  printing_id: string;
  set_id: string;
  set_code: string;
  local_id: string;
  regulation_mark: string | null;
  rarity: string | null;
  image: string | null; // this printing's own art, high size
  deck_image: string | null; // its deck tile's art, low size, same-text art when it has none (#149)
  is_standard_legal: boolean;
}

export interface CardDetail {
  dedupe_key: string;
  printing_id: string;
  name: string;
  category: string;
  hp: number | null;
  types: string[];
  stage: string | null;
  evolve_from: string | null;
  retreat: number | null;
  regulation_mark: string | null;
  rarity: string | null;
  set_id: string;
  sub_category: string[];
  trainer_type: string | null;
  energy_type: string | null;
  attacks: Attack[];
  abilities: Ability[];
  effect: string | null; // a Trainer's or Special Energy's own text
  attack_costs: number[];
  image: string | null;
  is_standard_legal: boolean;
  tags: string[];
  printings: Printing[];
  matched: Matched | null;
}

// Mirrors app/catalog/deck_models.py and app/catalog/energy_models.py (CONTEXT.md: Deck panel).

export interface DeckEntry {
  printing_id: string;
  count: number;
}

export interface DeckValidateRequest {
  entries: DeckEntry[];
  format: "standard";
}

export interface Violation {
  code: string;
  message: string;
  cards: string[];
}

export interface Counts {
  pokemon: number;
  trainer: number;
  energy: number;
  total: number;
}

export interface DeckValidateResponse {
  legal: boolean;
  counts: Counts;
  violations: Violation[];
}

export interface DeckImportEntry {
  printing_id: string;
  count: number;
  name: string;
  category: string;
  set_code: string;
  local_id: string;
  energy_type: string | null;
  image: string | null; // tile art, same-text art when this printing has none (#149)
}

export interface DeckImportResponse {
  entries: DeckImportEntry[];
}

export interface DeckImportError {
  message: string;
  lines: string[];
}

export interface EnergyBasic {
  printing_id: string;
  name: string;
  energy_type: string | null;
  types: string[];
  image: string | null;
  set_code: string;
  local_id: string;
}

export interface EnergyBasicsResponse {
  palette: EnergyBasic[];
}
