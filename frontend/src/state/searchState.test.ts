import { describe, expect, it } from "vitest";
import { EMPTY_FILTERS, type Filters } from "../lib/types";
import { initialSearchState, searchStateReducer, visibleLabels, type SearchAction, type SearchState } from "./searchState";

const NOTHING_STATED: Filters = { format: null };
const FIRE: Filters = { format: null, types: ["Fire"] };

function run(state: SearchState, ...actions: SearchAction[]): SearchState {
  return actions.reduce(searchStateReducer, state);
}

const finished = (textFilters: Filters = NOTHING_STATED): SearchAction => ({ type: "search-succeeded", textFilters });
const typed = (text: string): SearchAction => ({ type: "text-changed", text });
const SEARCH: SearchAction = { type: "search-submitted" };

/** The page once its first list has loaded. */
const idle = run(initialSearchState, finished());

describe("searchStateReducer", () => {
  it("runs the starting list by itself", () => {
    expect(initialSearchState.running).toMatchObject({ query: null, filters: EMPTY_FILTERS, facets: {}, offset: 0 });
    expect(idle.running).toBeNull();
  });

  it("runs nothing on an edit, a label click or a Clear button, and one search on Search", () => {
    const labelled = run(idle, typed("fire that heal"), SEARCH, finished(FIRE));
    const edited = run(
      labelled,
      { type: "filter-changed", patch: { stage: "Basic" } },
      { type: "facet-changed", patch: { rarity: ["Rare"] } },
      { type: "label-toggled", fields: ["types"] }
    );
    expect(edited.running).toBeNull();
    expect(run(edited, { type: "search-cleared" }).running).toBeNull();
    expect(run(edited, { type: "filters-cleared" }).running).toBeNull();

    expect(run(edited, SEARCH).running).toEqual({
      query: "fire that heal",
      filters_off: ["types"],
      filters: { format: "standard", stage: "Basic" },
      facets: { rarity: ["Rare"] },
      limit: 30,
      offset: 0,
    });
  });

  it("searches the filters alone when the box is empty or blank", () => {
    expect(run(idle, SEARCH).running?.query).toBeNull();
    expect(run(idle, typed("   "), SEARCH).running?.query).toBeNull();
  });

  it("leaves the panel to the player when the text states filters", () => {
    const panel = run(idle, { type: "filter-changed", patch: { stage: "Basic" } });
    const searched = run(panel, typed("fire"), SEARCH, finished(FIRE));

    expect(searched.filters).toEqual(panel.filters);
    expect(visibleLabels(searched)).toEqual({ filters: FIRE, off: [] });
  });

  it("ignores every edit while a search runs, and takes them again after success and failure", () => {
    const running = run(idle, typed("fire"), SEARCH);
    const edits: SearchAction[] = [
      typed("water"),
      { type: "filter-changed", patch: { stage: "Basic" } },
      { type: "facet-changed", patch: { rarity: ["Rare"] } },
      { type: "label-toggled", fields: ["types"] },
      { type: "search-cleared" },
      { type: "filters-cleared" },
      { type: "page-changed", offset: 30 },
      SEARCH,
    ];
    for (const edit of edits) expect(run(running, edit)).toBe(running);

    for (const end of [finished(), { type: "search-failed" } as const]) {
      expect(run(running, end, typed("water")).text).toBe("water");
    }
  });

  describe("paging", () => {
    it("continues the last search that ran and keeps the edits made since", () => {
      const searched = run(
        idle,
        { type: "filter-changed", patch: { stage: "Basic" } },
        typed("fire"),
        SEARCH,
        finished(FIRE),
        { type: "label-toggled", fields: ["types"] },
        SEARCH,
        finished(FIRE)
      );
      const edited = run(
        searched,
        typed("something else"),
        { type: "filter-changed", patch: { stage: "Stage 1" } },
        { type: "facet-changed", patch: { rarity: ["Rare"] } }
      );
      const paged = run(edited, { type: "page-changed", offset: 30 });

      expect(paged.running).toEqual({ ...searched.lastSearch, offset: 30 });
      expect(paged.running).toMatchObject({ query: "fire", filters_off: ["types"], filters: { stage: "Basic" }, facets: {} });
      const after = run(paged, finished(FIRE));
      expect(after).toMatchObject({ text: "something else", filters: { stage: "Stage 1" }, facets: { rarity: ["Rare"] } });
      expect(run(after, SEARCH).running).toMatchObject({ query: "something else", offset: 0 });
    });

    it("stays on the page it was on when the next one fails", () => {
      const failed = run(idle, { type: "page-changed", offset: 30 }, { type: "search-failed" });
      expect(failed.lastSearch.offset).toBe(0);
    });
  });

  describe("labels", () => {
    const searched = run(idle, typed("fire that heal"), SEARCH, finished(FIRE));
    const crossedOut = run(searched, { type: "label-toggled", fields: ["types"] });

    it("a crossed-out label stays off over searches of the same text, and can be brought back", () => {
      const again = run(crossedOut, SEARCH, finished(FIRE), typed(" Fire  that heal "), SEARCH, finished(FIRE));
      expect(visibleLabels(again)?.off).toEqual(["types"]);

      const back = run(again, { type: "label-toggled", fields: ["types"] });
      expect(visibleLabels(back)?.off).toEqual([]);
      expect(run(back, SEARCH).running?.filters_off).toEqual([]);
    });

    it("a different text starts with fresh labels, all on", () => {
      const other = run(crossedOut, typed("fire that draw"));
      expect(visibleLabels(other)).toBeNull(); // they were the old text's

      const running = run(other, SEARCH);
      expect(running.running?.filters_off).toEqual([]);
      expect(visibleLabels(run(running, finished(FIRE)))?.off).toEqual([]);
    });

    it("Clear search forgets what was crossed out, even when another page loads before the text is retyped", () => {
      const searchedOff = run(crossedOut, SEARCH, finished(FIRE), { type: "search-cleared" });
      const page: SearchAction = { type: "page-changed", offset: 30 };

      const pagedFirst = run(searchedOff, page, finished(FIRE), typed("fire that heal"));
      const retypedFirst = run(searchedOff, typed("fire that heal"), page, finished(FIRE));
      for (const state of [pagedFirst, retypedFirst]) {
        expect(visibleLabels(state)?.off ?? []).toEqual([]);
        expect(run(state, SEARCH).running?.filters_off).toEqual([]);
      }
    });

    it("a label of two fields goes on and off as one", () => {
      const energy = run(idle, typed("special energy"), SEARCH, finished({ category: "Energy", energy_type: "Special" }));
      const off = run(energy, { type: "label-toggled", fields: ["category", "energy_type"] });
      expect(visibleLabels(off)?.off).toEqual(["category", "energy_type"]);
      expect(visibleLabels(run(off, { type: "label-toggled", fields: ["category", "energy_type"] }))?.off).toEqual([]);
    });
  });

  describe("clearing", () => {
    const both = run(
      idle,
      { type: "filter-changed", patch: { format: null, types: ["Water"] } },
      { type: "facet-changed", patch: { rarity: ["Rare"] } },
      typed("fire"),
      SEARCH,
      finished(FIRE)
    );

    it("Clear search empties the text and its labels and leaves the panel", () => {
      const cleared = run(both, { type: "search-cleared" });
      expect(cleared.text).toBe("");
      expect(visibleLabels(cleared)).toBeNull();
      expect(cleared.filters).toEqual(both.filters);
      expect(run(cleared, SEARCH).running).toMatchObject({ query: null, filters: both.filters, facets: both.facets });
    });

    it("Clear filters resets the panel to Standard only and leaves the text and its labels", () => {
      const cleared = run(both, { type: "filters-cleared" });
      expect(cleared).toMatchObject({ text: "fire", filters: EMPTY_FILTERS, facets: {} });
      expect(visibleLabels(cleared)).toEqual(visibleLabels(both));
    });

    it("both, then Search, give the starting list", () => {
      const cleared = run(both, { type: "search-cleared" }, { type: "filters-cleared" }, SEARCH);
      expect(cleared.running).toEqual(initialSearchState.running);
    });
  });

  it("clears a filter field when the patch sets it to null", () => {
    const seeded = searchStateReducer(idle, {
      type: "filter-changed",
      patch: { category: "Pokemon" },
    });

    const next = searchStateReducer(seeded, { type: "filter-changed", patch: { category: null } });

    expect(next.filters.category).toBeNull();
  });

  it("a format patch of null is kept in filters and survives a later category change", () => {
    const unlocked = searchStateReducer(idle, { type: "filter-changed", patch: { format: null } });
    expect(unlocked.filters.format).toBeNull();

    const next = searchStateReducer(unlocked, { type: "filter-changed", patch: { category: "Trainer" } });
    expect(next.filters.format).toBeNull();

    const restored = searchStateReducer(next, { type: "filter-changed", patch: { format: "standard" } });
    expect(restored.filters.format).toBe("standard");
  });

  describe("changing category clears filters that can't apply", () => {
    const pokemonFilters = {
      format: "standard" as const,
      category: "Pokemon" as const,
      stage: "Basic" as const,
      types: ["Fire"],
      hp: { gte: 100 },
      retreat: { lte: 2 },
      attack: { cost: { lte: 3 }, damage: { gte: 100 } },
      sub_category: ["ex" as const, "mega" as const, "ace-spec" as const],
      set_id: "sv1",
    };
    const seed = (filters: typeof pokemonFilters | Record<string, unknown>) => ({
      ...idle,
      filters: filters as typeof pokemonFilters,
    });

    it("switching to Trainer clears the Pokemon-only fields but keeps ACE SPEC and unrelated fields", () => {
      const next = searchStateReducer(seed(pokemonFilters), {
        type: "filter-changed",
        patch: { category: "Trainer" },
      });

      expect(next.filters).toEqual({
        format: "standard",
        category: "Trainer",
        sub_category: ["ace-spec"],
        set_id: "sv1",
      });
    });

    it("switching to Energy clears the Pokemon-only fields but keeps ACE SPEC", () => {
      const next = searchStateReducer(seed(pokemonFilters), {
        type: "filter-changed",
        patch: { category: "Energy" },
      });

      expect(next.filters).toEqual({
        format: "standard",
        category: "Energy",
        sub_category: ["ace-spec"],
        set_id: "sv1",
      });
    });

    it("drops sub_category entirely when only ex/Mega were set", () => {
      const next = searchStateReducer(seed({ category: "Pokemon", sub_category: ["ex", "mega"] }), {
        type: "filter-changed",
        patch: { category: "Trainer" },
      });

      expect(next.filters.sub_category ?? null).toBeNull();
    });

    it("switching to Pokemon drops ACE SPEC but keeps a sub-category chosen in the same edit", () => {
      const next = searchStateReducer(
        seed({ format: "standard", category: "Trainer", trainer_type: "Item", sub_category: ["ace-spec"] }),
        { type: "filter-changed", patch: { category: "Pokemon", sub_category: ["ace-spec", "ex"] } }
      );

      expect(next.filters).toEqual({ format: "standard", category: "Pokemon", sub_category: ["ex"] });
    });

    it("a stage chip click after a Trainer search clears the trainer type", () => {
      const next = searchStateReducer(
        seed({ format: "standard", category: "Trainer", trainer_type: "Supporter" }),
        { type: "filter-changed", patch: { category: "Pokemon", stage: "Basic" } }
      );

      expect(next.filters).toEqual({ format: "standard", category: "Pokemon", stage: "Basic" });
    });

    it("switching to Pokemon clears trainer type and energy type", () => {
      const next = searchStateReducer(
        seed({ format: "standard", category: "Trainer", trainer_type: "Supporter", energy_type: "Fire" }),
        { type: "filter-changed", patch: { category: "Pokemon" } }
      );

      expect(next.filters).toEqual({ format: "standard", category: "Pokemon" });
    });

    it("switching to Any clears nothing", () => {
      const next = searchStateReducer(seed(pokemonFilters), {
        type: "filter-changed",
        patch: { category: null },
      });

      expect(next.filters).toEqual({ ...pokemonFilters, category: null });
    });

    // ACE SPEC is the one exception: it never applies under Pokémon, so it is dropped on any edit.
    const pokemonFiltersWithoutAceSpec = { ...pokemonFilters, sub_category: ["ex", "mega"] };

    it("re-selecting the same category clears nothing but ACE SPEC", () => {
      const next = searchStateReducer(seed(pokemonFilters), {
        type: "filter-changed",
        patch: { category: "Pokemon" },
      });

      expect(next.filters).toEqual(pokemonFiltersWithoutAceSpec);
    });

    it("editing a field without changing the category clears nothing but ACE SPEC", () => {
      const next = searchStateReducer(seed(pokemonFilters), {
        type: "filter-changed",
        patch: { stage: "Stage 1" },
      });

      expect(next.filters).toEqual({ ...pokemonFiltersWithoutAceSpec, stage: "Stage 1" });
    });

    it("a combined category-plus-field edit keeps its field", () => {
      const next = searchStateReducer(seed(pokemonFilters), {
        type: "filter-changed",
        patch: { category: "Trainer", trainer_type: "Supporter" },
      });

      expect(next.filters.category).toBe("Trainer");
      expect(next.filters.trainer_type).toBe("Supporter");
      expect(next.filters.hp ?? null).toBeNull();
    });

    it("switching from Trainer to Energy clears trainer type but keeps energy type", () => {
      const next = searchStateReducer(
        seed({ category: "Trainer", trainer_type: "Supporter", energy_type: "Fire" }),
        { type: "filter-changed", patch: { category: "Energy" } }
      );

      expect(next.filters.trainer_type ?? null).toBeNull();
      expect(next.filters.energy_type).toBe("Fire");
    });

    it("switching from Energy to Trainer clears energy type but keeps trainer type", () => {
      const next = searchStateReducer(
        seed({ category: "Energy", trainer_type: "Supporter", energy_type: "Fire" }),
        { type: "filter-changed", patch: { category: "Trainer" } }
      );

      expect(next.filters.energy_type ?? null).toBeNull();
      expect(next.filters.trainer_type).toBe("Supporter");
    });

    it("switching from Energy to Pokemon clears energy type", () => {
      const next = searchStateReducer(seed({ category: "Energy", energy_type: "Fire" }), {
        type: "filter-changed",
        patch: { category: "Pokemon" },
      });

      expect(next.filters.energy_type ?? null).toBeNull();
    });

    it("clicking Supporter after setting an HP range clears the HP range", () => {
      const next = searchStateReducer(seed({ category: "Pokemon", hp: { gte: 100 } }), {
        type: "filter-changed",
        patch: { category: "Trainer", trainer_type: "Supporter" },
      });

      expect(next.filters.hp ?? null).toBeNull();
      expect(next.filters.category).toBe("Trainer");
      expect(next.filters.trainer_type).toBe("Supporter");
    });

    it("toggling ACE SPEC with no category set leaves Category unset", () => {
      const next = searchStateReducer(seed({ format: "standard" }), {
        type: "filter-changed",
        patch: { sub_category: ["ace-spec"] },
      });

      expect(next.filters.category ?? null).toBeNull();
      expect(next.filters.sub_category).toEqual(["ace-spec"]);
    });

    it("toggling ACE SPEC while Category is Pokemon drops it, since no Pokemon card is ACE SPEC", () => {
      const next = searchStateReducer(seed({ category: "Pokemon" }), {
        type: "filter-changed",
        patch: { sub_category: ["ace-spec"] },
      });

      expect(next.filters.category).toBe("Pokemon");
      expect(next.filters.sub_category ?? null).toBeNull();
    });

    it("switching Pokemon to Any with ACE SPEC on drops the Pokemon-only filters", () => {
      const next = searchStateReducer(seed({ ...pokemonFilters, sub_category: ["ex", "mega"] }), {
        type: "filter-changed",
        patch: { category: null, sub_category: ["ex", "mega", "ace-spec"] },
      });

      expect(next.filters).toEqual({ format: "standard", category: null, sub_category: ["ace-spec"], set_id: "sv1" });
    });

    it("switching Pokemon to Any without ACE SPEC keeps the Pokemon-only filters", () => {
      const next = searchStateReducer(seed(pokemonFilters), { type: "filter-changed", patch: { category: null } });

      expect(next.filters.stage).toBe("Basic");
      expect(next.filters.hp).toEqual({ gte: 100 });
    });

    it("toggling ACE SPEC under Pokemon keeps the other sub-categories", () => {
      const next = searchStateReducer(seed({ category: "Pokemon", sub_category: ["ex"] }), {
        type: "filter-changed",
        patch: { sub_category: ["ex", "ace-spec"] },
      });

      expect(next.filters.sub_category).toEqual(["ex"]);
    });

    it("picking Item with ACE SPEC already on keeps both, so the search finds ACE SPEC Items", () => {
      const next = searchStateReducer(seed({ sub_category: ["ace-spec"] }), {
        type: "filter-changed",
        patch: { category: "Trainer", trainer_type: "Item" },
      });

      expect(next.filters.category).toBe("Trainer");
      expect(next.filters.trainer_type).toBe("Item");
      expect(next.filters.sub_category).toEqual(["ace-spec"]);
    });

    it("clicking Special Energy from a Pokémon search clears Pokémon filters and keeps energy type", () => {
      const next = searchStateReducer(seed({ category: "Pokemon", hp: { gte: 100 }, stage: "Basic" }), {
        type: "filter-changed",
        patch: { category: "Energy", energy_type: "Special" },
      });

      expect(next.filters.hp ?? null).toBeNull();
      expect(next.filters.stage ?? null).toBeNull();
      expect(next.filters.energy_type).toBe("Special");
    });
  });
});
