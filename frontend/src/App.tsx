import { useEffect, useReducer, useState } from "react";
import { CardDetailModal } from "./components/CardDetailModal";
import { DeckPanel } from "./components/DeckPanel";
import { FilterPanel } from "./components/FilterPanel";
import { Pagination } from "./components/Pagination";
import { ResultsGrid } from "./components/ResultsGrid";
import { SearchBox } from "./components/SearchBox";
import { SearchLabels } from "./components/SearchLabels";
import { getRarities, getSets, search } from "./lib/api";
import type { Category, SearchResponse, SearchResult, SetSummary } from "./lib/types";
import { deckStateReducer, initialDeckState } from "./state/deckState";
import { initialSearchState, isPanelSet, searchStateReducer, visibleLabels } from "./state/searchState";

export function App() {
  const [state, dispatch] = useReducer(searchStateReducer, initialSearchState);
  const [deckState, deckDispatch] = useReducer(deckStateReducer, initialDeckState);
  const [response, setResponse] = useState<SearchResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sets, setSets] = useState<SetSummary[]>([]);
  const [rarities, setRarities] = useState<string[]>([]);
  const [selectedCard, setSelectedCard] = useState<SearchResult | null>(null);

  useEffect(() => {
    getSets()
      .then(setSets)
      .catch(() => setSets([]));
    getRarities()
      .then(setRarities)
      .catch(() => setRarities([]));
  }, []);

  useEffect(() => {
    if (!state.running) return;
    const controller = new AbortController();
    setError(null);

    search(state.running, controller.signal)
      .then((result) => {
        setResponse(result);
        dispatch({ type: "search-succeeded", textFilters: result.text_filters });
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setError(err instanceof Error ? err.message : "search failed");
        dispatch({ type: "search-failed" });
      });

    return () => controller.abort();
  }, [state.running]);

  const loading = state.running !== null;
  const labels = visibleLabels(state);

  function handleAddToDeck(card: SearchResult) {
    deckDispatch({
      type: "card-added",
      card: {
        printing_id: card.printing_id,
        name: card.name,
        // The backend serves `category` as a plain string (app/search/models.py); the
        // search gate already constrains it to one of the three deck categories.
        category: card.category as Category,
        set_code: card.set_code,
        local_id: card.local_id,
        energy_type: null,
        // This printing's art, or a same-text printing's when it has none (#144).
        image: card.image,
      },
    });
  }

  return (
    <div className="app-shell">
      <header>
        <h1>Ultraball</h1>
      </header>
      {/* Two columns (issue #149): search box and filters across the top of the main column with
          the results below, and the deck beside it, always in view while searching. */}
      <main className="split-view">
        <section className="main-column" aria-label="Search">
          {/* Disabling a fieldset locks every control in it while a search runs. */}
          <fieldset className="search-controls" disabled={loading}>
            <SearchBox
              text={state.text}
              onTextChange={(text) => dispatch({ type: "text-changed", text })}
              onSearch={() => dispatch({ type: "search-submitted" })}
              onClear={() => dispatch({ type: "search-cleared" })}
            />
            {labels && (
              <SearchLabels
                filters={labels.filters}
                off={labels.off}
                panel={state.filters}
                sets={sets}
                onToggle={(fields) => dispatch({ type: "label-toggled", fields })}
              />
            )}
            <button
              type="button"
              className="clear-filters"
              disabled={!isPanelSet(state)}
              onClick={() => dispatch({ type: "filters-cleared" })}
            >
              Clear filters
            </button>
            <FilterPanel
              filters={state.filters}
              facets={state.facets}
              sets={sets}
              rarities={rarities}
              onFilterChange={(patch) => dispatch({ type: "filter-changed", patch })}
              onFacetChange={(patch) => dispatch({ type: "facet-changed", patch })}
              onSearch={() => dispatch({ type: "search-submitted" })}
            />
          </fieldset>
          <ResultsGrid
            results={response?.results ?? []}
            total={response?.total ?? 0}
            loading={loading}
            error={error}
            anyCardFitsFilters={response?.any_card_fits_filters ?? true}
            anyCardHasTags={response?.any_card_has_tags ?? true}
            parseFailed={response?.parse_failed ?? false}
            onSelectCard={setSelectedCard}
            onAddToDeck={handleAddToDeck}
          />
          {response && (
            <fieldset disabled={loading}>
              <Pagination
                offset={state.lastSearch.offset}
                limit={state.lastSearch.limit}
                total={response.total}
                onPageChange={(offset) => dispatch({ type: "page-changed", offset })}
              />
            </fieldset>
          )}
        </section>
        <DeckPanel lines={deckState.lines} dispatch={deckDispatch} />
      </main>
      {selectedCard && (
        <CardDetailModal
          printingId={selectedCard.printing_id}
          matched={selectedCard.matched}
          onClose={() => setSelectedCard(null)}
          onAddToDeck={(card) => deckDispatch({ type: "card-added", card })}
          deckCounts={Object.fromEntries(deckState.lines.map((line) => [line.printing_id, line.count]))}
        />
      )}
    </div>
  );
}
