import type { FormEvent } from "react";

interface SearchBoxProps {
  text: string;
  onTextChange: (text: string) => void;
  onSearch: () => void;
  onClear: () => void;
}

/** Search runs the text and the Filter panel together, so it also works with an empty box. */
export function SearchBox({ text, onTextChange, onSearch, onClear }: SearchBoxProps) {
  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    onSearch();
  }

  return (
    <form onSubmit={handleSubmit} className="search-box">
      <input
        type="text"
        value={text}
        onChange={(event) => onTextChange(event.target.value)}
        placeholder="Describe what a card does…"
        aria-label="Search query"
      />
      <button type="submit">Search</button>
      <button type="button" disabled={text === ""} onClick={onClear}>
        Clear search
      </button>
    </form>
  );
}
