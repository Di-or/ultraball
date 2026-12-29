import { describe, expect, it } from "vitest";
import { describeLabels, isSetInPanel } from "./labels";
import type { Filters } from "./types";

const sets = [{ id: "sv06", code: "TWM", name: "Twilight Masquerade", release_date: "2024-05-24" }];
const texts = (filters: Filters) => describeLabels(filters, sets).map((label) => label.text);

describe("describeLabels", () => {
  it("gives one label per filter, with attack cost and damage apart", () => {
    const labels = describeLabels(
      {
        format: "standard",
        category: "Pokemon",
        stage: "Stage 1",
        sub_category: ["mega"],
        types: ["Fire", "Water"],
        hp: { gte: 101 },
        retreat: { lte: 1 },
        attack: { cost: { lte: 2 }, damage: { gte: 150 } },
        set_id: "sv06",
      },
      sets
    );
    expect(labels.map(({ text, fields }) => [text, ...fields])).toEqual([
      ["Standard", "format"],
      ["Pokémon", "category"],
      ["Stage 1", "stage"],
      ["Mega", "sub_category"],
      ["Fire or Water", "types"],
      ["HP over 100", "hp"],
      ["Retreat up to 1", "retreat"],
      ["Attack cost up to 2", "attack.cost"],
      ["Attack damage 150 or more", "attack.damage"],
      ["Set: Twilight Masquerade", "set_id"],
    ]);
  });

  it("gives none for a filter the text left empty", () => {
    const unset = { gte: null, lte: null };
    expect(
      texts({ format: null, category: null, types: [], hp: unset, retreat: {}, attack: { cost: unset, damage: null } })
    ).toEqual([]);
  });

  it.each<Filters>([{ category: "Energy", energy_type: "Special" }, { energy_type: "Special" }, { category: "Energy" }])(
    "gives Special Energy one label for %j",
    (filters) => {
      const [label, ...others] = describeLabels(filters, sets);
      expect(label).toEqual({ text: "Special Energy", fields: ["category", "energy_type"] });
      expect(others).toEqual([]);
    }
  );

  it.each([
    [{ gte: 101 }, "HP over 100"],
    [{ gte: 100 }, "HP 100 or more"],
    [{ lte: 89 }, "HP under 90"],
    [{ lte: 130 }, "HP up to 130"],
    [{ gte: 100, lte: 200 }, "HP 100 to 200"],
    [{ gte: 101, lte: 200 }, "HP over 100, up to 200"],
    [{ gte: 60, lte: 60 }, "HP 60"],
  ])("words the range %j as %j", (hp, text) => {
    expect(texts({ hp })).toEqual([text]);
  });
});

describe("isSetInPanel", () => {
  it("compares attack cost and damage apart, and Standard with the checkbox", () => {
    const panel: Filters = { format: "standard", attack: { cost: null, damage: { gte: 100 } }, types: [] };
    expect(isSetInPanel(["attack.damage"], panel)).toBe(true);
    expect(isSetInPanel(["attack.cost"], panel)).toBe(false);
    expect(isSetInPanel(["types"], panel)).toBe(false);
    // Standard only is the panel's default, so there is nothing to note until it is widened.
    expect(isSetInPanel(["format"], panel)).toBe(false);
    expect(isSetInPanel(["format"], { format: null })).toBe(true);
  });
});
