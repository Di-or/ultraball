import type { FormEvent } from "react";
import { KEYWORD_MAX_LENGTH } from "../lib/constants";

interface KeywordBoxProps {
  value: string | null | undefined;
  onChange: (value: string | null) => void;
  onSearch: () => void;
}

/** A filter on the words printed on the card (CONTEXT.md: Keyword search). A form of its own, so that
 * Enter searches. */
export function KeywordBox({ value, onChange, onSearch }: KeywordBoxProps) {
  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    onSearch();
  }

  return (
    <form className="keyword-box" onSubmit={handleSubmit}>
      <label>
        Card name or text{" "}
        <input
          type="text"
          maxLength={KEYWORD_MAX_LENGTH}
          value={value ?? ""}
          onChange={(event) => onChange(event.target.value || null)}
        />
      </label>
      <button type="button" aria-label="Clear keyword" disabled={!value} onClick={() => onChange(null)}>
        ×
      </button>
    </form>
  );
}
