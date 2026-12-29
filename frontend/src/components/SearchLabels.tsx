import { describeLabels, isSetInPanel } from "../lib/labels";
import type { Filters, SetSummary, TextFilterField } from "../lib/types";

interface SearchLabelsProps {
  /** The filters the text states, and which of them are crossed out. */
  filters: Filters;
  off: TextFilterField[];
  panel: Filters;
  sets: SetSummary[];
  onToggle: (fields: TextFilterField[]) => void;
}

/** The filters found in the typed search (CONTEXT.md: Search label). */
export function SearchLabels({ filters, off, panel, sets, onToggle }: SearchLabelsProps) {
  const labels = describeLabels(filters, sets);
  if (labels.length === 0) return null;

  return (
    <div className="search-labels" role="group" aria-label="From your search">
      <span>From your search:</span>
      <ul>
        {labels.map(({ text, fields }) => {
          const isOff = fields.some((field) => off.includes(field));
          return (
            <li key={fields[0]}>
              {isOff ? <s>{text}</s> : text}
              <button type="button" aria-label={`Ignore ${text}`} aria-pressed={isOff} onClick={() => onToggle(fields)}>
                ×
              </button>
              {!isOff && isSetInPanel(fields, panel) && (
                <span className="filter-caption">Your text also asks for {text}. Both apply.</span>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
