import { useState } from "react";
import { TAG_FAMILIES, tagLabel } from "../lib/functionalTags";
import { toggle } from "../lib/toggle";
import { Chip } from "./Chip";

interface AdvancedFiltersProps {
  /** The picked functional tags. */
  picked: string[];
  onChange: (picked: string[]) => void;
}

/** The functional tags, by family. Closed at first; the picked ones always show. */
export function AdvancedFilters({ picked, onChange }: AdvancedFiltersProps) {
  const [open, setOpen] = useState(false);

  return (
    <section className="advanced-filters" aria-label="Advanced filters">
      <div className="chip-group">
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
          Advanced filters
        </button>
        {picked.map((tag) => (
          <button
            key={tag}
            type="button"
            className="chip chip-active"
            aria-label={`Remove ${tagLabel(tag)}`}
            onClick={() => onChange(toggle(picked, tag))}
          >
            {tagLabel(tag)} ×
          </button>
        ))}
      </div>
      {open &&
        TAG_FAMILIES.map(({ family, tags }) => (
          <div key={family} className="tag-family">
            <h3>{family}</h3>
            <div className="chip-group" role="group" aria-label={family}>
              {tags.map(({ tag, label, hint }) => (
                <Chip
                  key={tag}
                  active={picked.includes(tag)}
                  title={hint}
                  onClick={() => onChange(toggle(picked, tag))}
                >
                  {label}
                </Chip>
              ))}
            </div>
          </div>
        ))}
    </section>
  );
}
