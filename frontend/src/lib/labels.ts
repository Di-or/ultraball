import type { Category, Filters, IntRange, SetSummary, SubCategory, TextFilterField } from "./types";

/** One filter the text states, as shown under the search box (CONTEXT.md: Search label). */
export interface SearchLabel {
  text: string;
  /** The filters it stands for: they go off and on together. */
  fields: TextFilterField[];
}

const CATEGORY_NAMES: Record<Category, string> = { Pokemon: "Pokémon", Trainer: "Trainer", Energy: "Special Energy" };
const SUB_CATEGORY_NAMES: Record<SubCategory, string> = { ex: "ex", mega: "Mega", "ace-spec": "ACE SPEC" };

export function hasBounds(range: IntRange | null | undefined): boolean {
  return range?.gte != null || range?.lte != null;
}

/** "HP over 100", "HP 100 or more", "HP 100 to 200". The parse turns "over 100" into 101, and HP and
 * damage come in tens (`inTens`), so 101 is worded back as the player's "over 100". */
function describeRange(name: string, { gte, lte }: IntRange, inTens: boolean): string {
  if (gte != null && gte === lte) return `${name} ${gte}`;
  const over = inTens && gte != null && gte % 10 === 1;
  const under = inTens && lte != null && lte % 10 === 9;
  if (gte != null && lte != null && !over && !under) return `${name} ${gte} to ${lte}`;
  const bounds = [];
  if (gte != null) bounds.push(over ? `over ${gte - 1}` : `${gte} or more`);
  if (lte != null) bounds.push(under ? `under ${lte + 1}` : `up to ${lte}`);
  return `${name} ${bounds.join(", ")}`;
}

/** The labels for the filters a text states. */
export function describeLabels(filters: Filters, sets: SetSummary[]): SearchLabel[] {
  const labels: SearchLabel[] = [];
  const add = (text: string | null | undefined, ...fields: TextFilterField[]) => {
    if (text) labels.push({ text, fields });
  };
  const addRange = (name: string, range: IntRange | null | undefined, inTens: boolean, field: TextFilterField) => {
    if (range && hasBounds(range)) add(describeRange(name, range, inTens), field);
  };

  add(filters.format === "standard" ? "Standard" : null, "format");
  if (filters.category === "Energy" || (filters.energy_type && !filters.category)) {
    add("Special Energy", "category", "energy_type");
  } else {
    add(filters.category && CATEGORY_NAMES[filters.category], "category");
    add(filters.energy_type && "Special Energy", "energy_type");
  }
  add(filters.stage, "stage");
  add(filters.trainer_type, "trainer_type");
  add(filters.sub_category?.map((value) => SUB_CATEGORY_NAMES[value]).join(" or "), "sub_category");
  add(filters.types?.join(" or "), "types");
  addRange("HP", filters.hp, true, "hp");
  addRange("Retreat", filters.retreat, false, "retreat");
  addRange("Attack cost", filters.attack?.cost, false, "attack.cost");
  addRange("Attack damage", filters.attack?.damage, true, "attack.damage");
  add(filters.set_id && `Set: ${sets.find((set) => set.id === filters.set_id)?.name ?? filters.set_id}`, "set_id");
  return labels;
}

/** Whether the panel sets one of these filters too. Standard only is its default, so for the format
 * that means the player has included non-Standard cards. */
export function isSetInPanel(fields: TextFilterField[], panel: Filters): boolean {
  return fields.some((field) => {
    switch (field) {
      case "format":
        return panel.format === null;
      case "hp":
      case "retreat":
        return hasBounds(panel[field]);
      case "attack.cost":
        return hasBounds(panel.attack?.cost);
      case "attack.damage":
        return hasBounds(panel.attack?.damage);
      case "types":
      case "sub_category":
        return (panel[field] ?? []).length > 0;
      default:
        return panel[field] != null;
    }
  });
}
