import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import type { SearchResponse } from "./lib/types";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

// App now shares its global `fetch` with the deck panel (energy tray + debounced legality)
// and the card-detail modal, so the stub routes by URL instead of a single response queue.
function stubFetch(searchResponses: SearchResponse[], options: { cardDetail?: unknown } = {}) {
  const queue = [...searchResponses];
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    void init;
    const url = typeof input === "string" ? input : input.toString();
    if (url === "/search") {
      const body = queue.shift();
      return Promise.resolve(jsonResponse(body ?? { results: [], total: 0, limit: 30, offset: 0, filters: {} }));
    }
    if (url.startsWith("/cards/")) {
      return Promise.resolve(jsonResponse(options.cardDetail ?? {}));
    }
    if (url === "/sets") {
      return Promise.resolve(jsonResponse([]));
    }
    if (url === "/energy/basics") {
      return Promise.resolve(jsonResponse({ palette: [] }));
    }
    if (url === "/decks/validate") {
      return Promise.resolve(
        jsonResponse({ legal: true, counts: { pokemon: 0, trainer: 0, energy: 0, total: 0 }, violations: [] })
      );
    }
    return Promise.reject(new Error(`unexpected fetch to ${url}`));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("App", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("submits the NL query, ticks the returned filters on, and a later chip edit sends no query", async () => {
    const fetchMock = stubFetch([
      { results: [], total: 0, limit: 30, offset: 0, filters: { format: "standard" } },
      { results: [], total: 0, limit: 30, offset: 0, filters: { format: "standard", hp: { lte: 130 } } },
      { results: [], total: 0, limit: 30, offset: 0, filters: { format: "standard", hp: { lte: 130 }, category: "Pokemon" } },
    ]);

    render(<App />);
    await waitFor(() => expect(screen.queryByText("Searching…")).not.toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("Search query"), {
      target: { value: "energy acceleration under 130 HP" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    await waitFor(() => expect(screen.getByLabelText("Maximum HP")).toHaveValue("130"));

    const parseCall = fetchMock.mock.calls.find(
      (call) => call[0] === "/search" && JSON.parse(call[1]?.body as string).query === "energy acceleration under 130 HP"
    );
    expect(parseCall).toBeDefined();

    fireEvent.click(within(screen.getByRole("group", { name: "Category" })).getByRole("button", { name: "Pokémon" }));

    await waitFor(() => {
      const lastSearchCall = fetchMock.mock.calls.filter((call) => call[0] === "/search").at(-1);
      const body = JSON.parse(lastSearchCall?.[1]?.body as string);
      expect(body.query).toBeNull();
      expect(body.filters.category).toBe("Pokemon");
    });
  });

  it("shows a removable concept indicator after an NL query, which drops the query on removal", async () => {
    const fetchMock = stubFetch([
      { results: [], total: 0, limit: 30, offset: 0, filters: { format: "standard" } },
      { results: [], total: 0, limit: 30, offset: 0, filters: { format: "standard" } },
      { results: [], total: 0, limit: 30, offset: 0, filters: { format: "standard" } },
    ]);

    render(<App />);
    await waitFor(() => expect(screen.queryByText("Searching…")).not.toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("Search query"), { target: { value: "acceleration" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    await waitFor(() => expect(screen.getByText("acceleration")).toBeInTheDocument());
    expect(screen.getByRole("status")).toHaveTextContent("Concept:acceleration");

    fireEvent.click(screen.getByRole("button", { name: "Remove concept" }));

    await waitFor(() => expect(screen.queryByRole("status")).not.toBeInTheDocument());
    const lastSearchCall = fetchMock.mock.calls.filter((call) => call[0] === "/search").at(-1);
    const lastBody = JSON.parse(lastSearchCall?.[1]?.body as string);
    expect(lastBody.query).toBeNull();
  });

  it("keeps the conceptually-ranked response after resolving, without a second fetch that would downgrade it to plain filtering", async () => {
    const fetchMock = stubFetch([
      { results: [], total: 0, limit: 30, offset: 0, filters: { format: "standard" } },
      {
        results: [
          {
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
            set_code: "swsh4",
            local_id: "1",
            is_standard_legal: true,
            image: null,
            matched: { tags: ["acceleration"], semantic: true },
            group: null,
            matched_attacks: [],
          },
        ],
        total: 1,
        limit: 30,
        offset: 0,
        filters: { format: "standard" },
      },
    ]);

    render(<App />);
    await waitFor(() => expect(screen.queryByText("Searching…")).not.toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("Search query"), { target: { value: "acceleration" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    await waitFor(() => expect(screen.getByText("acceleration")).toBeInTheDocument());
    // The conceptual match chip from the parse-driven response must still be on screen — a
    // second, `query: null` fetch would have overwritten it with an unranked, unmatched one.
    expect(screen.getByText("meaning")).toBeInTheDocument();
    expect(fetchMock.mock.calls.filter((call) => call[0] === "/search")).toHaveLength(2);
  });

  it("sets both Attack sliders from a typed search", async () => {
    stubFetch([
      { results: [], total: 0, limit: 30, offset: 0, filters: { format: "standard" } },
      {
        results: [],
        total: 0,
        limit: 30,
        offset: 0,
        filters: { format: "standard", attack: { cost: { lte: 2 }, damage: { gte: 200 } } },
      },
    ]);
    render(<App />);
    await waitFor(() => expect(screen.queryByText("Searching…")).not.toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("Search query"), {
      target: { value: "200 or more damage for 2 energy or less" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    await waitFor(() => expect(screen.getByLabelText("Maximum Energy cost")).toHaveValue("2"));
    expect(screen.getByLabelText("Minimum Damage")).toHaveValue("200");
  });

  describe("paging", () => {
    // `total` > `limit` so the pager renders; filters differ per call so a paged response that
    // leaked into the panel would show up.
    const pageable = (filters: SearchResponse["filters"]): SearchResponse => ({
      results: [],
      total: 90,
      limit: 30,
      offset: 0,
      filters,
    });

    function searchBodies(fetchMock: ReturnType<typeof stubFetch>) {
      return fetchMock.mock.calls
        .filter((call) => call[0] === "/search")
        .map((call) => JSON.parse(call[1]?.body as string));
    }

    async function submitQuery(text: string) {
      render(<App />);
      await waitFor(() => expect(screen.queryByText("Searching…")).not.toBeInTheDocument());
      fireEvent.change(screen.getByLabelText("Search query"), { target: { value: text } });
      fireEvent.click(screen.getByRole("button", { name: "Search" }));
      await waitFor(() => expect(screen.getByRole("button", { name: "Next" })).toBeEnabled());
    }

    it("resends the query on Next and Prev while the concept is showing, leaving the panel alone", async () => {
      const fetchMock = stubFetch([
        pageable({ format: "standard" }),
        pageable({ format: "standard", hp: { lte: 130 } }),
        pageable({ format: "standard" }),
        pageable({ format: "standard" }),
      ]);
      await submitQuery("energy acceleration under 130 HP");
      await waitFor(() => expect(screen.getByLabelText("Maximum HP")).toHaveValue("130"));

      fireEvent.click(screen.getByRole("button", { name: "Next" }));
      await waitFor(() => expect(screen.getByText("Page 2 of 3")).toBeInTheDocument());
      await waitFor(() => expect(screen.getByRole("button", { name: "Next" })).toBeEnabled());

      expect(searchBodies(fetchMock).at(-1)).toMatchObject({
        query: "energy acceleration under 130 HP",
        offset: 30,
      });
      expect(screen.getByLabelText("Maximum HP")).toHaveValue("130");
      expect(screen.getByRole("status")).toHaveTextContent("Concept:energy acceleration under 130 HP");

      fireEvent.click(screen.getByRole("button", { name: "Previous" }));
      await waitFor(() => expect(screen.getByText("Page 1 of 3")).toBeInTheDocument());
      await waitFor(() => expect(screen.getByRole("button", { name: "Next" })).toBeEnabled());

      expect(searchBodies(fetchMock).at(-1)).toMatchObject({
        query: "energy acceleration under 130 HP",
        offset: 0,
      });
      expect(screen.getByLabelText("Maximum HP")).toHaveValue("130");
    });

    it("a filter edit made while the submit is in flight is not overwritten by the edit's own response", async () => {
      // Hold the submit's response open so the edit lands first and aborts it.
      const fetchMock = stubFetch([pageable({ format: "standard" })]);
      const defaultImpl = fetchMock.getMockImplementation()!;
      fetchMock.mockImplementation((input, init) => {
        const body = init?.body ? JSON.parse(init.body as string) : null;
        if (input === "/search" && body?.query) return new Promise<Response>(() => {});
        if (input === "/search" && body?.filters?.category === "Pokemon") {
          return Promise.resolve(jsonResponse(pageable({ format: "standard", hp: { lte: 130 } })));
        }
        return defaultImpl(input, init);
      });

      render(<App />);
      await waitFor(() => expect(screen.queryByText("Searching…")).not.toBeInTheDocument());
      fireEvent.change(screen.getByLabelText("Search query"), { target: { value: "acceleration" } });
      fireEvent.click(screen.getByRole("button", { name: "Search" }));
      fireEvent.click(within(screen.getByRole("group", { name: "Category" })).getByRole("button", { name: "Pokémon" }));

      await waitFor(() => expect(screen.getByRole("button", { name: "Next" })).toBeEnabled());
      expect(screen.getByLabelText("Maximum HP")).not.toHaveValue("130");
    });

    it.each([
      ["a filter edit", () => fireEvent.click(within(screen.getByRole("group", { name: "Category" })).getByRole("button", { name: "Pokémon" }))],
      ["a facet edit", () => fireEvent.click(within(screen.getByRole("group", { name: "Regulation mark" })).getByRole("button", { name: "H" }))],
      ["removing the concept", () => fireEvent.click(screen.getByRole("button", { name: "Remove concept" }))],
    ])("sends no query on Next after %s", async (_label, dropConcept) => {
      const fetchMock = stubFetch([
        pageable({ format: "standard" }),
        pageable({ format: "standard" }),
        pageable({ format: "standard" }),
        pageable({ format: "standard" }),
      ]);
      await submitQuery("acceleration");

      dropConcept();
      await waitFor(() => expect(screen.queryByRole("status")).not.toBeInTheDocument());
      await waitFor(() => expect(screen.getByRole("button", { name: "Next" })).toBeEnabled());

      fireEvent.click(screen.getByRole("button", { name: "Next" }));
      await waitFor(() => expect(searchBodies(fetchMock).at(-1)).toMatchObject({ query: null, offset: 30 }));
    });
  });

  it("opens a card-detail modal by printing id, even when the dedupe_key contains a slash", async () => {
    const fetchMock = stubFetch(
      [
        {
          results: [
            {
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
              set_code: "swsh4",
              local_id: "1",
              is_standard_legal: true,
              image: null,
              matched: null,
              group: null,
              matched_attacks: [],
            },
          ],
          total: 1,
          limit: 30,
          offset: 0,
          filters: { format: "standard" },
        },
      ],
      {
        cardDetail: {
          dedupe_key: "charizard fire spin [fire/fire]",
          printing_id: "swsh4-1",
          name: "Charizard",
          category: "Pokemon",
          hp: 170,
          types: ["Fire"],
          stage: "Stage 2",
          evolve_from: "Charmeleon",
          retreat: 3,
          regulation_mark: "F",
          rarity: "Rare Holo",
          set_id: "swsh4",
          sub_category: [],
          trainer_type: null,
          energy_type: null,
          attacks: [],
          abilities: [],
          attack_costs: [4],
          image: null,
          is_standard_legal: true,
          tags: [],
          printings: [],
          matched: null,
          group: null,
        },
      }
    );

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: /Charizard/ }));

    await waitFor(() => expect(screen.getByRole("dialog")).toBeInTheDocument());
    const detailUrls = fetchMock.mock.calls
      .map(([input]) => (typeof input === "string" ? input : input.toString()))
      .filter((url) => url.startsWith("/cards/"));
    expect(detailUrls).toEqual(["/cards/swsh4-1"]);

    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("puts the printing chosen in card detail into the deck, and its set code and number into the export", async () => {
    stubFetch(
      [
        {
          results: [
            {
              printing_id: "sv03-125",
              name: "Charizard ex",
              category: "Pokemon",
              hp: 330,
              types: ["Darkness"],
              stage: "Stage 2",
              sub_category: ["ex"],
              regulation_mark: "G",
              rarity: "Double Rare",
              set_id: "sv03",
              set_code: "OBF",
              local_id: "125",
              is_standard_legal: true,
              image: null,
              matched: null,
              group: null,
              matched_attacks: [],
            },
          ],
          total: 1,
          limit: 30,
          offset: 0,
          filters: { format: "standard" },
        },
      ],
      {
        cardDetail: {
          dedupe_key: "charizard ex",
          printing_id: "sv03-125",
          name: "Charizard ex",
          category: "Pokemon",
          hp: 330,
          types: ["Darkness"],
          stage: "Stage 2",
          evolve_from: "Charmeleon",
          retreat: 2,
          regulation_mark: "G",
          rarity: "Double Rare",
          set_id: "sv03",
          sub_category: ["ex"],
          trainer_type: null,
          energy_type: null,
          attacks: [],
          abilities: [],
          attack_costs: [],
          image: null,
          is_standard_legal: true,
          tags: [],
          printings: [
            { printing_id: "sv03-125", set_id: "sv03", set_code: "OBF", local_id: "125", regulation_mark: "G", rarity: "Double Rare", image: null, deck_image: "https://assets.tcgdex.net/en/sv/sv03/125/low.webp", is_standard_legal: true },
            { printing_id: "sv03-223", set_id: "sv03", set_code: "OBF", local_id: "223", regulation_mark: "G", rarity: "Special Illustration Rare", image: null, deck_image: "https://assets.tcgdex.net/en/sv/sv03/223/low.webp", is_standard_legal: true },
          ],
          matched: null,
          group: null,
        },
      }
    );

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: /Charizard ex/ }));

    const addSir = await screen.findByRole("button", { name: "Add this version (OBF 223) to deck" });
    fireEvent.click(addSir);
    const sirRow = addSir.closest("li")!;
    expect(within(sirRow).getByText("In deck: 1")).toBeInTheDocument();
    fireEvent.click(addSir);
    expect(within(sirRow).getByText("In deck: 2")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));

    const deck = screen.getByRole("complementary", { name: "Deck" });
    expect(within(deck).getByText("OBF 223")).toBeInTheDocument();
    expect(within(deck).getByRole("img", { name: "Charizard ex OBF 223" })).toHaveAttribute(
      "src",
      "https://assets.tcgdex.net/en/sv/sv03/223/low.webp"
    );
    expect(within(deck).getByLabelText("2 copies")).toBeInTheDocument();
    fireEvent.click(within(deck).getByRole("button", { name: "Export to PTCGL" }));
    expect((within(deck).getByLabelText("PTCGL export") as HTMLTextAreaElement).value).toContain(
      "2 Charizard ex OBF 223"
    );
  });

  it("lays out search and filters on top of the main column, results below, and the deck beside them", async () => {
    stubFetch([]);
    render(<App />);
    await screen.findByText("No cards match.");

    const mainColumn = screen.getByRole("region", { name: "Search" });
    const searchBox = within(mainColumn).getByLabelText("Search query");
    const filters = within(mainColumn).getByRole("region", { name: "Filters" });
    const results = within(mainColumn).getByText("No cards match.");
    expect(searchBox.compareDocumentPosition(filters) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(filters.compareDocumentPosition(results) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    const deck = screen.getByRole("complementary", { name: "Deck" });
    expect(mainColumn.contains(deck)).toBe(false);
  });

  it("adds a search result to the deck as a tile showing the result's art", async () => {
    stubFetch([
      {
        results: [
          {
            printing_id: "sv03-125",
            name: "Charizard ex",
            category: "Pokemon",
            hp: 330,
            types: ["Darkness"],
            stage: "Stage 2",
            sub_category: ["ex"],
            regulation_mark: "G",
            rarity: "Double Rare",
            set_id: "sv03",
            set_code: "OBF",
            local_id: "125",
            is_standard_legal: true,
            image: "https://assets.tcgdex.net/en/sv/sv03/125/low.webp",
            matched: null,
            group: null,
            matched_attacks: [],
          },
        ],
        total: 1,
        limit: 30,
        offset: 0,
        filters: { format: "standard" },
      },
    ]);

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Add to deck" }));

    const deck = screen.getByRole("complementary", { name: "Deck" });
    expect(within(deck).getByRole("img", { name: "Charizard ex OBF 125" })).toHaveAttribute(
      "src",
      "https://assets.tcgdex.net/en/sv/sv03/125/low.webp"
    );
    expect(within(deck).getByLabelText("1 copy")).toHaveTextContent("×1");
  });
});
