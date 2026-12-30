// The functional tags a player can pick (CONTEXT.md: Functional tag), by family, in players' words.
// `tests/test_tag_filter.py` checks that these are the tags of app/enrichment/taxonomy.py.

export interface FunctionalTag {
  tag: string;
  label: string;
  hint: string;
}

export const TAG_FAMILIES: { family: string; tags: FunctionalTag[] }[] = [
  {
    family: "Cards & hand",
    tags: [
      { tag: "draw", label: "Draw cards", hint: "Draws cards from your deck" },
      { tag: "pokemon-search", label: "Search Pokémon", hint: "Takes a Pokémon from your deck" },
      { tag: "energy-search", label: "Search Energy", hint: "Takes an Energy card from your deck" },
      { tag: "trainer-search", label: "Search Trainers", hint: "Takes a Trainer card from your deck" },
      { tag: "any-card-search", label: "Search any card", hint: "Takes a card of any kind from your deck" },
      { tag: "pokemon-recovery", label: "Recover Pokémon", hint: "Takes a Pokémon from your discard pile" },
      { tag: "energy-recovery", label: "Recover Energy", hint: "Takes an Energy card from your discard pile" },
      { tag: "trainer-recovery", label: "Recover Trainers", hint: "Takes a Trainer card from your discard pile" },
      { tag: "any-card-recovery", label: "Recover any card", hint: "Takes a card of any kind from your discard pile" },
    ],
  },
  {
    family: "Energy",
    tags: [
      { tag: "acceleration", label: "Attach extra Energy", hint: "Attaches Energy beyond your one per turn" },
      { tag: "energy-movement", label: "Move Energy", hint: "Moves Energy from one Pokémon to another" },
      { tag: "energy-removal", label: "Remove Energy", hint: "The opponent’s Pokémon loses Energy" },
    ],
  },
  {
    family: "Damage",
    tags: [
      { tag: "bench-reach", label: "Hit the Bench", hint: "Damages the opponent’s Benched Pokémon, or puts damage counters on them" },
      { tag: "multi-target", label: "Hit several Pokémon", hint: "Can hit more than one of the opponent’s Pokémon at once" },
      { tag: "damage-scaling", label: "Damage that grows", hint: "More damage for each Energy, damage counter, card or Pokémon it counts" },
      { tag: "damage-boost", label: "Damage boost", hint: "Attacks do a fixed amount more damage" },
      { tag: "counter-placement", label: "Place damage counters", hint: "Puts damage counters on the opponent’s Pokémon" },
      { tag: "ignore-effects", label: "Ignore protection", hint: "Attack damage goes through effects on the opponent’s Pokémon" },
      { tag: "recoil", label: "Hurt your own", hint: "Damages or Knocks Out your own Pokémon" },
    ],
  },
  {
    family: "Disruption",
    tags: [
      { tag: "hand-disruption", label: "Disrupt hand", hint: "Takes cards out of the opponent’s hand" },
      { tag: "mill", label: "Discard their deck", hint: "Discards cards from the opponent’s deck" },
      { tag: "ability-lock", label: "Block Abilities", hint: "Turns off the opponent’s Abilities" },
      { tag: "item-lock", label: "Block Items", hint: "The opponent can’t play Item cards" },
      { tag: "special-condition", label: "Special Conditions", hint: "Makes a Pokémon Asleep, Burned, Confused, Paralyzed or Poisoned" },
      { tag: "movement-lock", label: "Block retreat", hint: "The opponent can’t retreat or switch" },
    ],
  },
  {
    family: "Movement & evolution",
    tags: [
      { tag: "gust", label: "Switch opponent’s Active", hint: "The opponent’s Active Pokémon changes places with a Benched one" },
      { tag: "switch", label: "Switch your Active", hint: "Your Active Pokémon changes places with a Benched one" },
      { tag: "retreat-reduction", label: "Cheaper retreat", hint: "Lowers or removes your Retreat Cost" },
      { tag: "evolution-accel", label: "Evolve faster", hint: "Evolves early, skips a step, or evolves straight from your deck" },
    ],
  },
  {
    family: "Defense",
    tags: [
      { tag: "healing", label: "Heal", hint: "Removes damage counters from your Pokémon" },
      { tag: "condition-heal", label: "Cure conditions", hint: "Removes Special Conditions from your Pokémon" },
      { tag: "damage-reduction", label: "Reduce damage", hint: "Your Pokémon take less damage from attacks" },
      { tag: "damage-prevention", label: "Prevent damage", hint: "Your Pokémon take no damage from attacks, under some condition" },
      { tag: "effect-prevention", label: "Prevent effects", hint: "Stops effects of the opponent’s attacks or Abilities" },
      { tag: "increase-hp", label: "More HP", hint: "Gives Pokémon more HP" },
      { tag: "retaliation", label: "Punish attackers", hint: "Hurts or hinders a Pokémon that attacks yours" },
    ],
  },
  {
    family: "Prizes & stalling",
    tags: [
      { tag: "prize-manipulation", label: "Change Prizes", hint: "Changes how many Prize cards are taken" },
      { tag: "stall", label: "Stop attacks", hint: "The opponent can’t attack, can’t use one attack, might fail to, or skips a turn" },
    ],
  },
];

const LABELS = new Map(TAG_FAMILIES.flatMap(({ tags }) => tags.map(({ tag, label }) => [tag, label])));

export function tagLabel(tag: string): string {
  return LABELS.get(tag) ?? tag;
}
