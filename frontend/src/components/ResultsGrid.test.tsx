import { cleanup, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ResultsGrid } from "./ResultsGrid";
import type { SearchResult } from "../lib/types";

const CHARIZARD: SearchResult = {
  printing_id: "swsh4-1",
  name: "Charizard",
  category: "Pokemon",
  hp: 170,
  types: ["Fire"],
  stage: "Stage 2",
  sub_category: [],
  regulation_mark: "F",
  rarity: "Rare Holo",
  set_id: "swsh4",
  set_code: "VIV",
  local_id: "025",
  is_standard_legal: false,
  image: "https://assets.tcgdex.net/en/swsh/swsh4/25/low.webp",
  matched: null,
  group: null,
  matched_attacks: [],
};

function renderGrid(results: SearchResult[], { anyCardFitsFilters = true, anyCardHasTags = true, parseFailed = false } = {}) {
  render(
    <ResultsGrid
      results={results}
      total={results.length}
      loading={false}
      error={null}
      anyCardFitsFilters={anyCardFitsFilters}
      anyCardHasTags={anyCardHasTags}
      parseFailed={parseFailed}
      onSelectCard={() => {}}
      onAddToDeck={() => {}}
    />,
  );
}

describe("ResultsGrid", () => {
  it("says which kind of nothing was found", () => {
    renderGrid([], { anyCardFitsFilters: false });
    expect(screen.getByText("No card fits these filters.")).toBeInTheDocument();
    cleanup();

    renderGrid([], { anyCardFitsFilters: false, anyCardHasTags: false });
    expect(screen.getByText("No card has all of these effects.")).toBeInTheDocument();
    cleanup();

    renderGrid([]);
    expect(screen.getByText("Some cards fit these filters, but none does what you typed.")).toBeInTheDocument();
    cleanup();

    renderGrid([], { parseFailed: true });
    expect(screen.getByText("Some cards fit these filters, but none has what you typed in its name.")).toBeInTheDocument();
  });

  it("says when the text was only matched against card names", () => {
    const notice = /couldn’t be read/;
    renderGrid([CHARIZARD], { parseFailed: true });
    expect(screen.getByText(notice)).toBeInTheDocument();
    cleanup();

    renderGrid([CHARIZARD]);
    expect(screen.queryByText(notice)).not.toBeInTheDocument();
  });

  it("shows a tile's card art with the card name as alt text", () => {
    renderGrid([CHARIZARD]);

    expect(screen.getByRole("img", { name: "Charizard" })).toHaveAttribute(
      "src",
      "https://assets.tcgdex.net/en/swsh/swsh4/25/low.webp",
    );
  });

  it("shows a placeholder with the card name, and no set line, when no printing has art", () => {
    renderGrid([{ ...CHARIZARD, image: null }]);

    // A tile is the whole card (all its printings), so no one set code and number is meant.
    expect(screen.getByRole("img", { name: "Charizard (no image)" })).toHaveTextContent(/^Charizard$/);
    expect(screen.queryByRole("img", { name: "Charizard" })).not.toBeInTheDocument();
  });

  it("names each attack that matched the Attack box, with and without a concept", () => {
    const matched_attacks = [
      { name: "Call for Family", cost: 1, damage: null },
      { name: "Inferno Onrush", cost: 3, damage: "210+" },
    ];
    renderGrid([
      { ...CHARIZARD, matched_attacks },
      {
        ...CHARIZARD,
        printing_id: "sv1-1",
        group: "exact",
        matched: { tags: ["draw"], semantic: true },
        matched_attacks,
      },
    ]);

    for (const list of ["Search results", "Exact"]) {
      const tile = within(screen.getByRole("list", { name: list }));
      expect(tile.getByText("Call for Family · 1 Energy")).toBeInTheDocument();
      expect(tile.getByText("Inferno Onrush · 3 Energy · 210+")).toBeInTheDocument();
    }
  });

  it("shows Exact and Partly results under their own headings", () => {
    renderGrid([
      { ...CHARIZARD, group: "exact" },
      { ...CHARIZARD, printing_id: "sv1-1", name: "Sprigatito", group: "partly" },
    ]);

    expect(screen.getAllByRole("heading").map((heading) => heading.textContent)).toEqual(["Exact", "Partly"]);
    expect(within(screen.getByRole("list", { name: "Exact" })).getByText("Charizard")).toBeInTheDocument();
    const partly = within(screen.getByRole("list", { name: "Partly" }));
    expect(partly.getByText("Sprigatito")).toBeInTheDocument();
    expect(partly.queryByText("Charizard")).not.toBeInTheDocument();
  });

  it("leaves out the heading of a group with no cards on the page", () => {
    renderGrid([{ ...CHARIZARD, group: "partly" }]);

    expect(screen.getAllByRole("heading").map((heading) => heading.textContent)).toEqual(["Partly"]);
  });

  it("shows one list without headings when the results have no groups", () => {
    renderGrid([CHARIZARD]);

    expect(screen.queryByRole("heading")).not.toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Search results" })).toBeInTheDocument();
  });
});
