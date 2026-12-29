import {
  EMPTY_FACETS,
  EMPTY_FILTERS,
  type Facets,
  type Filters,
  type SearchRequest,
  type TextFilterField,
} from "../lib/types";

/** What is on screen (the search box, the labels, the Filter panel) apart from the last search that
 * ran. Edits change only the first; Search copies it into a new request. */
export interface SearchState {
  text: string;
  /** The Filter panel. Only the player changes it. */
  filters: Filters;
  facets: Facets;
  /** The filters the last searched text states, and which of them are crossed out. They belong to
   * `text` as it was searched, so `visibleLabels` hides them once the box says something else. */
  labels: { text: string; filters: Filters; off: TextFilterField[] } | null;
  /** The last search that succeeded: another page continues it, whatever was edited since. */
  lastSearch: SearchRequest;
  /** The request on its way, if any. Everything is locked until it finishes. App fetches it. */
  running: SearchRequest | null;
}

export const DEFAULT_LIMIT = 30;

const STARTING_LIST: SearchRequest = {
  query: null,
  filters_off: [],
  filters: EMPTY_FILTERS,
  facets: EMPTY_FACETS,
  limit: DEFAULT_LIMIT,
  offset: 0,
};

export const initialSearchState: SearchState = {
  text: "",
  filters: EMPTY_FILTERS,
  facets: EMPTY_FACETS,
  labels: null,
  lastSearch: STARTING_LIST,
  running: STARTING_LIST,
};

export type SearchAction =
  | { type: "text-changed"; text: string }
  | { type: "filter-changed"; patch: Partial<Filters> }
  | { type: "facet-changed"; patch: Partial<Facets> }
  // Crosses a label out, or brings it back. `fields` are the filters it stands for.
  | { type: "label-toggled"; fields: TextFilterField[] }
  | { type: "search-cleared" }
  | { type: "filters-cleared" }
  // Only these two start a request.
  | { type: "search-submitted" }
  | { type: "page-changed"; offset: number }
  | { type: "search-succeeded"; textFilters: Filters }
  | { type: "search-failed" };

/** Two texts the backend reads as the same search (`normalize_query` in app/search/parse.py). */
function isSameText(a: string, b: string): boolean {
  const normalize = (text: string) => text.trim().toLowerCase().split(/\s+/).join(" ");
  return normalize(a) === normalize(b);
}

/** The labels of the text in the search box, or null when it hasn't been searched. */
export function visibleLabels({ labels, text }: SearchState): { filters: Filters; off: TextFilterField[] } | null {
  return labels && isSameText(labels.text, text) ? { filters: labels.filters, off: labels.off } : null;
}

/** Whether Clear filters has anything to clear: something other than Standard only is set. */
export function isPanelSet({ filters, facets }: Pick<SearchState, "filters" | "facets">): boolean {
  const { format, ...rest } = filters;
  const isSet = (value: unknown) => value != null && !(Array.isArray(value) && value.length === 0);
  return format === null || Object.values({ ...rest, ...facets }).some(isSet);
}

/** No Pokémon card is ACE SPEC, so the tag can never apply under Pokémon. */
function withoutAceSpecUnderPokemon(filters: Filters): Filters {
  if (filters.category !== "Pokemon") return filters;
  const kept = filters.sub_category?.filter((s) => s !== "ace-spec");
  const result: Filters = { ...filters };
  if (kept?.length) result.sub_category = kept;
  else delete result.sub_category;
  return result;
}

/** Drops filters that can't apply to `next.category` whenever the category differs from
 * `previous`, so a leftover Pokémon-only filter can't zero out a Trainer search. */
function clearInapplicableFilters(previous: Filters, next: Filters): Filters {
  const category = next.category ?? null;
  const turnedOnAceSpec =
    next.sub_category?.includes("ace-spec") && !previous.sub_category?.includes("ace-spec");
  if (category === null && previous.category === "Pokemon" && turnedOnAceSpec) {
    // Leaving Pokémon because ACE SPEC was just turned on: Pokémon-only filters would zero out the results.
    const cleared: Filters = { ...next, sub_category: ["ace-spec"] };
    delete cleared.stage;
    delete cleared.types;
    delete cleared.hp;
    delete cleared.retreat;
    delete cleared.attack;
    return cleared;
  }
  if (category === (previous.category ?? null) || category === null) {
    return withoutAceSpecUnderPokemon(next);
  }

  const cleared: Filters = { ...next };
  if (category === "Pokemon") {
    delete cleared.trainer_type;
    delete cleared.energy_type;
  } else {
    if (category === "Trainer") delete cleared.energy_type;
    else delete cleared.trainer_type;
    delete cleared.stage;
    delete cleared.types;
    delete cleared.hp;
    delete cleared.retreat;
    delete cleared.attack;
    const kept = next.sub_category?.filter((s) => s === "ace-spec");
    if (kept?.length) cleared.sub_category = kept;
    else delete cleared.sub_category;
  }
  return withoutAceSpecUnderPokemon(cleared);
}

export function searchStateReducer(state: SearchState, action: SearchAction): SearchState {
  const { running } = state;
  if (running) {
    switch (action.type) {
      case "search-succeeded":
        return { ...state, labels: labelsAfter(state, running, action.textFilters), lastSearch: running, running: null };
      case "search-failed":
        return { ...state, running: null };
      default:
        return state; // locked
    }
  }

  switch (action.type) {
    case "text-changed":
      return { ...state, text: action.text };
    case "filter-changed":
      return {
        ...state,
        filters: clearInapplicableFilters(state.filters, { ...state.filters, ...action.patch }),
      };
    case "facet-changed":
      return { ...state, facets: { ...state.facets, ...action.patch } };
    case "label-toggled": {
      if (!state.labels) return state;
      const others = state.labels.off.filter((field) => !action.fields.includes(field));
      const isOff = others.length < state.labels.off.length;
      return { ...state, labels: { ...state.labels, off: isOff ? others : [...others, ...action.fields] } };
    }
    case "search-cleared":
      return { ...state, text: "", labels: null };
    case "filters-cleared":
      return { ...state, filters: EMPTY_FILTERS, facets: EMPTY_FACETS };
    case "search-submitted":
      return {
        ...state,
        running: {
          query: state.text.trim() || null,
          filters_off: visibleLabels(state)?.off ?? [],
          filters: state.filters,
          facets: state.facets,
          limit: DEFAULT_LIMIT,
          offset: 0,
        },
      };
    case "page-changed":
      return { ...state, running: { ...state.lastSearch, offset: action.offset } };
    default:
      return state; // a search finished that isn't running
  }
}

/** The labels once `finished` is answered: a repeat of the labelled text keeps what is crossed out, and
 * any other text (or the same one after Clear search) starts with all of them on. */
function labelsAfter(state: SearchState, finished: SearchRequest, textFilters: Filters): SearchState["labels"] {
  if (finished.query === null) return null;
  const isRepeat = state.labels !== null && isSameText(state.labels.text, finished.query);
  return { text: finished.query, filters: textFilters, off: isRepeat ? state.labels!.off : [] };
}
