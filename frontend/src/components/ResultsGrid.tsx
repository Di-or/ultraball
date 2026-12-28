import { CardPlaceholder } from "./CardPlaceholder";
import { MatchedChips } from "./MatchedChips";
import type { ResultGroup, SearchResult } from "../lib/types";

// In the order the backend ranks them: every Exact result comes before the first Partly one.
const GROUPS: { group: ResultGroup | null; heading: string | null }[] = [
  { group: "exact", heading: "Exact" },
  { group: "partly", heading: "Partly" },
  { group: null, heading: null },
];

interface ResultsGridProps {
  results: SearchResult[];
  total: number;
  loading: boolean;
  error: string | null;
  onSelectCard: (card: SearchResult) => void;
  onAddToDeck: (card: SearchResult) => void;
}

export function ResultsGrid({
  results,
  total,
  loading,
  error,
  onSelectCard,
  onAddToDeck,
}: ResultsGridProps) {
  if (error) {
    return <p role="alert">{error}</p>;
  }

  if (loading) {
    return <p aria-live="polite">Searching…</p>;
  }

  if (results.length === 0) {
    return <p>No cards match.</p>;
  }

  return (
    <div>
      <p className="results-count">{total} cards</p>
      {GROUPS.map(({ group, heading }) => {
        const cards = results.filter((card) => card.group === group);
        if (cards.length === 0) return null;
        return (
          <section key={heading}>
            {heading && <h2>{heading}</h2>}
            <ul className="results-grid" aria-label={heading ?? "Search results"}>
              {cards.map((card) => (
                <li key={card.printing_id}>
                  <button type="button" className="card-tile" onClick={() => onSelectCard(card)}>
                    {card.image ? (
                      <img src={card.image} alt={card.name} className="card-image" loading="lazy" />
                    ) : (
                      <CardPlaceholder name={card.name} />
                    )}
                    <div className="card-name">{card.name}</div>
                    <div className="card-meta">
                      {card.category}
                      {card.stage ? ` · ${card.stage}` : ""}
                      {card.hp != null ? ` · ${card.hp} HP` : ""}
                    </div>
                    {card.types.length > 0 && <div className="card-types">{card.types.join(", ")}</div>}
                    {card.matched_attacks.map((attack, index) => (
                      <div key={index} className="card-meta">
                        {attack.name} · {attack.cost} Energy{attack.damage != null ? ` · ${attack.damage}` : ""}
                      </div>
                    ))}
                    <MatchedChips matched={card.matched} />
                  </button>
                  <button type="button" className="add-to-deck" onClick={() => onAddToDeck(card)}>
                    Add to deck
                  </button>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}
