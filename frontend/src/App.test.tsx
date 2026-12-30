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
      return Promise.resolve(jsonResponse(body ?? { results: [], total: 0, limit: 30, offset: 0, text_filters: {}, any_card_fits_filters: true, parse_failed: false }));
    }
    if (url.startsWith("/cards/")) {
      return Promise.resolve(jsonResponse(options.cardDetail ?? {}));
    }
    if (url === "/sets") {
      return Promise.resolve(jsonResponse([]));
    }
    if (url === "/rarities") {
      return Promise.resolve(jsonResponse(["Common", "Special illustration rare"]));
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

const NOTHING = "Some cards fit these filters, but none does what you typed.";

describe("App", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  describe("searching", () => {
    const answer = (fields: Partial<SearchResponse> = {}): SearchResponse => ({
      results: [],
      total: 0,
      limit: 30,
      offset: 0,
      text_filters: { format: null },
      parse_failed: false,
      any_card_fits_filters: true,
      ...fields,
    });

    function searchBodies(fetchMock: ReturnType<typeof stubFetch>) {
      return fetchMock.mock.calls
        .filter((call) => call[0] === "/search")
        .map((call) => JSON.parse(call[1]?.body as string));
    }

    const box = () => screen.getByLabelText("Search query");
    const searchButton = () => screen.getByRole("button", { name: "Search" });
    const type = (text: string) => fireEvent.change(box(), { target: { value: text } });
    const chip = (group: string, name: string) =>
      within(screen.getByRole("group", { name: group })).getByRole("button", { name });
    const idle = () => waitFor(() => expect(searchButton()).toBeEnabled());
    const labels = () => screen.getByRole("group", { name: "From your search" });

    async function search(text?: string) {
      if (text !== undefined) type(text);
      fireEvent.click(searchButton());
      await idle();
    }

    async function open(...answers: SearchResponse[]) {
      const fetchMock = stubFetch([answer(), ...answers]);
      render(<App />);
      await idle();
      return fetchMock;
    }

    it("shows the text's filters as labels and leaves the panel alone", async () => {
      await open(answer({ text_filters: { format: null, types: ["Fire"], hp: { gte: 101, lte: null } } }));
      await search("fire over 100 HP that heal");

      expect(within(labels()).getAllByRole("listitem").map((item) => item.textContent)).toEqual(["Fire×", "HP over 100×"]);
      expect(chip("Type", "Fire")).toHaveAttribute("aria-pressed", "false");
      expect(screen.getByLabelText("Minimum HP")).toHaveValue("0");
      expect(box()).toHaveValue("fire over 100 HP that heal");
      expect(box().compareDocumentPosition(labels()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    });

    it("runs no search on edits, slider moves, label clicks and Clear, then exactly one on Search", async () => {
      const fetchMock = await open(answer({ text_filters: { format: null, types: ["Fire"] } }));
      await search("fire that heal");
      expect(searchBodies(fetchMock)).toHaveLength(2);

      fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
      fireEvent.click(chip("Pokémon", "Basic"));
      fireEvent.click(chip("Regulation mark", "H"));
      for (const hp of ["50", "80", "100"]) {
        fireEvent.change(screen.getByLabelText("Minimum HP"), { target: { value: hp } });
      }
      fireEvent.click(screen.getByRole("button", { name: "Ignore Fire" }));
      expect(searchBodies(fetchMock)).toHaveLength(2);

      await search();
      expect(searchBodies(fetchMock)).toHaveLength(3);
      expect(searchBodies(fetchMock).at(-1)).toMatchObject({
        query: "fire that heal",
        filters_off: ["types"],
        filters: { format: "standard", category: "Pokemon", stage: "Basic", hp: { gte: 100 } },
        facets: { regulation_mark: ["H"] },
        offset: 0,
      });
    });

    it("searches on Enter, and with an empty box", async () => {
      const fetchMock = await open();
      fireEvent.click(chip("Type", "Fire"));
      fireEvent.submit(box().closest("form")!);
      await idle();
      expect(searchBodies(fetchMock).at(-1)).toMatchObject({ query: null, filters: { types: ["Fire"] } });
    });

    it("crosses a label out until the text changes, and brings it back", async () => {
      const fire = answer({ text_filters: { format: null, types: ["Fire"] } });
      const fetchMock = await open(fire, fire, fire, fire);
      await search("fire that heal");

      const cross = () => screen.getByRole("button", { name: "Ignore Fire" });
      fireEvent.click(cross());
      expect(cross()).toHaveAttribute("aria-pressed", "true");
      await search();
      expect(cross()).toHaveAttribute("aria-pressed", "true");
      expect(searchBodies(fetchMock).at(-1).filters_off).toEqual(["types"]);

      fireEvent.click(cross());
      await search();
      expect(searchBodies(fetchMock).at(-1).filters_off).toEqual([]);

      fireEvent.click(cross());
      await search("fire that draw");
      expect(searchBodies(fetchMock).at(-1).filters_off).toEqual([]);
      expect(cross()).toHaveAttribute("aria-pressed", "false");
    });

    it("notes when a label and the panel set the same thing, unless the label is off", async () => {
      await open(answer({ text_filters: { format: null, types: ["Fire"], hp: { gte: 101 } } }));
      await search("fire over 100 HP");
      const note = "Your text also asks for HP over 100. Both apply.";
      expect(screen.queryByText(note)).not.toBeInTheDocument();

      fireEvent.change(screen.getByLabelText("Maximum HP"), { target: { value: "200" } });
      expect(screen.getByText(note)).toBeInTheDocument();
      expect(screen.queryByText(/also asks for Fire/)).not.toBeInTheDocument();

      fireEvent.click(screen.getByRole("button", { name: "Ignore HP over 100" }));
      expect(screen.queryByText(note)).not.toBeInTheDocument();
    });

    it.each(["succeeds", "fails"])("locks everything while a search runs, until it %s", async (end) => {
      const fetchMock = await open(answer({ total: 90, text_filters: { format: null, types: ["Fire"] } }));
      fireEvent.click(chip("Type", "Water"));
      fireEvent.change(screen.getByLabelText("Card name or text"), { target: { value: "ball" } });
      await search("fire that heal");

      let finish = (_: Response) => {};
      const route = fetchMock.getMockImplementation()!;
      fetchMock.mockImplementation((input, init) =>
        input === "/search" ? new Promise<Response>((resolve) => (finish = resolve)) : route(input, init)
      );
      const controls = () => [
        box(),
        searchButton(),
        screen.getByRole("button", { name: "Clear search" }),
        screen.getByRole("button", { name: "Clear filters" }),
        screen.getByRole("button", { name: "Ignore Fire" }),
        chip("Type", "Water"),
        screen.getByLabelText("Card name or text"),
        screen.getByRole("button", { name: "Clear keyword" }),
        screen.getByLabelText("Minimum HP"),
        screen.getByLabelText("Set"),
        screen.getByLabelText("Include non-Standard cards"),
        screen.getByRole("button", { name: "Next" }),
      ];
      for (const control of controls()) expect(control).toBeEnabled();

      fireEvent.click(searchButton());
      for (const control of controls()) expect(control).toBeDisabled();
      await waitFor(() => expect(searchBodies(fetchMock)).toHaveLength(3));

      finish(end === "succeeds" ? jsonResponse(answer({ total: 90, text_filters: { types: ["Fire"] } })) : jsonResponse({}, 500));
      await idle();
      for (const control of controls()) expect(control).toBeEnabled();
      expect(screen.queryAllByRole("alert")).toHaveLength(end === "succeeds" ? 0 : 1);
    });

    it("pages through the last search that ran and keeps edits that weren't searched", async () => {
      const page = answer({ total: 90 });
      const fetchMock = await open(page, page, page);
      await search("acceleration");

      type("something else");
      fireEvent.click(chip("Type", "Fire"));
      fireEvent.click(screen.getByRole("button", { name: "Next" }));
      await waitFor(() => expect(screen.getByText("Page 2 of 3")).toBeInTheDocument());

      expect(searchBodies(fetchMock).at(-1)).toEqual({ ...searchBodies(fetchMock).at(-2), offset: 30 });
      expect(box()).toHaveValue("something else");
      expect(chip("Type", "Fire")).toHaveAttribute("aria-pressed", "true");

      fireEvent.click(screen.getByRole("button", { name: "Previous" }));
      await waitFor(() => expect(screen.getByText("Page 1 of 3")).toBeInTheDocument());
      expect(searchBodies(fetchMock).at(-1)).toMatchObject({ query: "acceleration", offset: 0 });
    });

    it("has a Clear button for each side, enabled only when it has something to clear", async () => {
      const fetchMock = await open(answer({ text_filters: { types: ["Fire"] } }));
      const clearSearch = () => screen.getByRole("button", { name: "Clear search" });
      const clearFilters = () => screen.getByRole("button", { name: "Clear filters" });
      expect(clearSearch()).toBeDisabled();
      expect(clearFilters()).toBeDisabled();

      fireEvent.click(screen.getByLabelText("Include non-Standard cards"));
      expect(clearFilters()).toBeEnabled();
      await search("fire that heal");

      fireEvent.click(clearSearch());
      expect(box()).toHaveValue("");
      expect(screen.queryByRole("group", { name: "From your search" })).not.toBeInTheDocument();
      expect(clearSearch()).toBeDisabled();
      await search();
      expect(searchBodies(fetchMock).at(-1)).toMatchObject({ query: null, filters: { format: null } });

      fireEvent.click(clearFilters());
      expect(clearFilters()).toBeDisabled();
      await search();
      expect(searchBodies(fetchMock).at(-1)).toEqual(searchBodies(fetchMock)[0]);
    });

    it("keeps the labels and says why when nothing is found, and when the text couldn't be read", async () => {
      await open(
        answer({ any_card_fits_filters: false, text_filters: { types: ["Fire"] } }),
        answer({ parse_failed: true })
      );
      await search("fire that heal");
      expect(screen.getByText("No card fits these filters.")).toBeInTheDocument();
      expect(labels()).toBeInTheDocument();

      await search("charizard");
      expect(screen.getByText(/couldn’t be read/)).toBeInTheDocument();
    });

    describe("the keyword box", () => {
      const keywordBox = () => screen.getByLabelText("Card name or text");
      const clearKeyword = () => screen.getByRole("button", { name: "Clear keyword" });
      const typeKeyword = (keyword: string) => fireEvent.change(keywordBox(), { target: { value: keyword } });

      it("filters with Search or Enter, not while typing", async () => {
        const fetchMock = await open();
        typeKeyword("ultra");
        typeKeyword("ultra ball");
        expect(searchBodies(fetchMock)).toHaveLength(1);

        await search();
        expect(searchBodies(fetchMock)).toHaveLength(2);
        expect(searchBodies(fetchMock).at(-1)).toMatchObject({ query: null, facets: { keyword: "ultra ball" } });

        typeKeyword("nest ball");
        fireEvent.submit(keywordBox().closest("form")!);
        await idle();
        expect(searchBodies(fetchMock)).toHaveLength(3);
        expect(searchBodies(fetchMock).at(-1)).toMatchObject({ query: null, facets: { keyword: "nest ball" } });
      });

      it("takes at most 100 characters", async () => {
        await open();
        expect(keywordBox()).toHaveAttribute("maxlength", "100");
      });

      it("is emptied by its × and by Clear filters, from the next Search on, but not by Clear search", async () => {
        const fetchMock = await open();
        expect(clearKeyword()).toBeDisabled();

        typeKeyword("ultra ball");
        await search("search my deck");
        fireEvent.click(screen.getByRole("button", { name: "Clear search" }));
        expect(keywordBox()).toHaveValue("ultra ball");

        fireEvent.click(clearKeyword());
        expect(keywordBox()).toHaveValue("");
        expect(clearKeyword()).toBeDisabled();
        expect(screen.getByRole("button", { name: "Clear filters" })).toBeDisabled();
        expect(searchBodies(fetchMock)).toHaveLength(2);
        await search();
        expect(searchBodies(fetchMock).at(-1).facets.keyword ?? null).toBeNull();

        typeKeyword("nest ball");
        fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
        expect(keywordBox()).toHaveValue("");
        expect(searchBodies(fetchMock)).toHaveLength(3);
        await search();
        expect(searchBodies(fetchMock).at(-1)).toEqual(searchBodies(fetchMock)[0]);
      });

      it("counts as nothing to clear once its text is deleted by hand", async () => {
        await open();
        typeKeyword("u");
        expect(screen.getByRole("button", { name: "Clear filters" })).toBeEnabled();
        typeKeyword("");
        expect(screen.getByRole("button", { name: "Clear filters" })).toBeDisabled();
      });

      it("keeps the searched keyword on another page", async () => {
        const page = answer({ total: 90 });
        const fetchMock = await open(page, page);
        typeKeyword("ball");
        await search();

        typeKeyword("something else");
        fireEvent.click(screen.getByRole("button", { name: "Next" }));
        await waitFor(() => expect(screen.getByText("Page 2 of 3")).toBeInTheDocument());

        expect(searchBodies(fetchMock).at(-1)).toMatchObject({ facets: { keyword: "ball" }, offset: 30 });
        expect(keywordBox()).toHaveValue("something else");
      });

      it("stays when a filter or the category changes, and leaves the filters alone", async () => {
        const fetchMock = await open();
        fireEvent.click(chip("Regulation mark", "H"));
        typeKeyword("ball");
        fireEvent.click(chip("Pokémon", "Basic"));
        await search();
        expect(searchBodies(fetchMock).at(-1)).toMatchObject({
          filters: { category: "Pokemon", stage: "Basic" },
          facets: { keyword: "ball", regulation_mark: ["H"] },
        });

        fireEvent.click(chip("Category", "Trainer"));
        expect(keywordBox()).toHaveValue("ball");
        typeKeyword("nest ball");
        await search();
        expect(searchBodies(fetchMock).at(-1)).toMatchObject({
          filters: { category: "Trainer" },
          facets: { keyword: "nest ball", regulation_mark: ["H"] },
        });
      });

      it.each(["keyword", "concept"])("stacks with a concept search when the %s comes first", async (first) => {
        const fetchMock = await open();
        if (first === "keyword") typeKeyword("ball");
        await search("search my deck");
        typeKeyword("ball");
        await search();
        expect(searchBodies(fetchMock).at(-1)).toMatchObject({ query: "search my deck", facets: { keyword: "ball" } });

        await search("draw cards");
        expect(searchBodies(fetchMock).at(-1)).toMatchObject({ query: "draw cards", facets: { keyword: "ball" } });
      });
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
          text_filters: { format: null },
          parse_failed: false,
          any_card_fits_filters: true,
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
          text_filters: { format: null },
          parse_failed: false,
          any_card_fits_filters: true,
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
    await screen.findByText(NOTHING);

    const mainColumn = screen.getByRole("region", { name: "Search" });
    const searchBox = within(mainColumn).getByLabelText("Search query");
    const filters = within(mainColumn).getByRole("region", { name: "Filters" });
    const results = within(mainColumn).getByText(NOTHING);
    expect(searchBox.compareDocumentPosition(filters) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(filters.compareDocumentPosition(results) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    const deck = screen.getByRole("complementary", { name: "Deck" });
    expect(mainColumn.contains(deck)).toBe(false);
  });

  it("offers the catalog's rarities and searches for one as it is stored", async () => {
    const fetchMock = stubFetch([]);
    render(<App />);
    await screen.findByText(NOTHING);

    const rarities = screen.getByRole("group", { name: "Rarity" });
    expect((await within(rarities).findAllByRole("button")).map((chip) => chip.textContent)).toEqual([
      "Common",
      "Special illustration rare",
    ]);
    fireEvent.click(within(rarities).getByRole("button", { name: "Special illustration rare" }));
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    await screen.findByText(NOTHING);

    const searches = fetchMock.mock.calls.filter(([url]) => url === "/search");
    expect(JSON.parse(searches[searches.length - 1][1]!.body as string).facets).toEqual({
      rarity: ["Special illustration rare"],
    });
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
        text_filters: { format: null },
          parse_failed: false,
          any_card_fits_filters: true,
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
