# Searches that name no kind of card, through the real search path

**Date:** 2026-12-28, `PARSE_VERSION` v20, on the full catalog, one run. For [#172](https://github.com/Di-or/ultraball/issues/172), part 3.
**Rerun:** `uv run --env-file <.env> python -m scripts.no_kind_search_check`

"Found" counts the Standard cards whose own text says they do it. "Also shown" is every other card the search showed.

| Search | Found | Also shown | Parsed tags | Tags used | The judge reads |
|---|---|---|---|---|---|
| items that recover stuff from my discard | 11 of 11 | 1 | any-card-recovery | any-card-recovery, pokemon-recovery, energy-recovery, trainer-recovery | items that recover stuff from my discard |
| pokemon that get something back from the discard pile | 42 of 42 | 2 | any-card-recovery | any-card-recovery, pokemon-recovery, energy-recovery, trainer-recovery | pokemon that get something back from the discard pile |
| abilities that search my deck | 28 of 29 | 7 | any-card-search | any-card-search, pokemon-search, energy-search, trainer-search | abilities that search my deck |
| pokemon that heals and also searches my deck | 3 of 3 | 0 | healing | healing | Remove damage from your Pokémon and search your deck; the card or cards to take are unspecified. |
| search my deck for any card | – | – | any-card-search | any-card-search | Take any card from your deck by searching for it and put it wherever the effect specifies. |
| search my deck for a supporter | – | – | trainer-search | trainer-search | Search your deck for a Supporter card and take it. |

## Missed cards

- abilities that search my deck | Pidove: pidove ability: emergency evolution - once during your turn, if this pokémon's remaining hp is 30 or less, you may search your deck for an unfezant or unfezant ex and put it onto this pidove to evolve it. then, shuffle your deck. attack: gust [colorless] 10 -

The counts are the same as in the ticket's test. Pidove searches the deck only to evolve itself.

The last two searches kept their parsed tags. "pokemon that heals and also searches my deck" got no search tag from the parse this time, so the rule had nothing to act on (a limit the ticket accepts), and it still found all three cards.
