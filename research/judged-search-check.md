# The judged search checked through the app (#170)

Run on 2026-12-28 with `scripts/judged_search_check.py`, on the full catalog (taxonomy v8, prompt v15). The owner's ten searches went through `POST /search`, parse included. The test run they are compared with is "The final settings as a full search, and against the owner's labels" in `research/ranking-routes.md`, which is on the `ranking-eval-d2` branch when this was written.

- **Owner's labels: the same result as the test run, within a card or three.** All 344 real cards are shown (334 Exact, 10 Partly) and no wrong card is in Exact. 8 wrong cards are in Partly, against 5 in the test.
- **Digit searches: 4 real cards lost, and none of them had an attack trimmed.** They are lost to small shifts in scores and in which cards get read, not to their own shorter text. "Help me set up faster" gained more real cards than it lost.
- **How the parse words a search matters more than the trimming.** Parsed afresh, "attacks that do 200 or more damage for 2 energy or less" became "attacks that deal at least 200 damage" instead of "attacks with printed damage of at least 200", and showed 104 cards (86 real) instead of about 20. The digit searches below therefore use the test run's stored parses.

## The owner's ten labelled searches

| Search | Real: Exact / Partly / hidden | Borderline: Exact / Partly / hidden | Wrong: Exact / Partly / hidden | Shown without a label | Tokens |
|---|---|---|---|---|---|
| attackers that hurt themselves | 66 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 35 | 8,236 |
| hit their bench for damage | 51 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 7 | 65 | 11,855 |
| drag up one of their benched pokemon | 35 / 3 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 1 | 3,233 |
| prevent all damage done to my pokemon | 53 / 2 / 0 | 0 / 0 / 0 | 0 / 0 / 11 | 6 | 6,270 |
| evolve straight from the deck | 12 / 0 / 0 | 0 / 2 / 6 | 0 / 0 / 27 | 0 | 3,272 |
| take extra prize cards | 6 / 0 / 0 | 1 / 2 / 0 | 0 / 4 / 44 | 0 | 2,747 |
| attackers that do more damage the more heads they flip | 59 / 0 / 0 | 5 / 6 / 0 | 0 / 0 / 0 | 56 | 17,567 |
| stop pokemon tools from working | 1 / 0 / 0 | 0 / 0 / 1 | 0 / 3 / 56 | 1 | 8,574 |
| heal all of my pokemon | 9 / 0 / 0 | 4 / 9 / 16 | 0 / 1 / 34 | 0 | 8,193 |
| discard energy from their active pokemon | 42 / 5 / 0 | 0 / 0 / 0 | 0 / 0 / 31 | 5 | 5,957 |
| **All** | 334 / 10 / 0 | 10 / 19 / 23 | 0 / 8 / 210 | | mean 7,590 |

Ticket: real 333 / 11 / 0, wrong 1 / 5 / 212, mean 7,526 tokens.

### Real cards that are hidden

None.

### Wrong cards in Exact

None.

## The searches with a digit in them, now also without textless attacks

| Search | Shown before / now | Real before / now | Real cards lost | Other cards lost |
|---|---|---|---|---|
| stage 2 psychic pokemon that hit the bench | 3 / 3 | 2 / 2 | 0 | 0 |
| basic pokemon with 1 retreat that damage themselves | 30 / 30 | 29 / 29 | 0 | 0 |
| draw 3 or more cards | 65 / 65 | 63 / 63 | 0 | 0 |
| heal at least 100 damage | 29 / 28 | 18 / 18 | 0 | 1 |
| attacks that do 200 or more damage for 2 energy or less | 23 / 20 | 22 / 20 | 3 | 1 |
| help me set up faster on turn 1 | 241 / 249 | 134 / 135 | 1 | 6 |

### Every card that was shown before and isn't now

- heal at least 100 damage | wrong | same text as before | Virizion: Attack: Giga Drain [Grass] 30 - Heal from this Pokémon the same amount of damage you did to your opponent's Active Pokémon. / Attack: Emerald Blade [Grass/Grass/Colorless] 130 - During your next turn, this Pokémon can't use attacks.
- attacks that do 200 or more damage for 2 energy or less | real | same text as before | Blaziken ex: Ability: Seething Spirit - Once during your turn, you may attach a Basic Energy card from your discard pile to 1 of your Pokémon. / Attack: Smolder-sault [Fire/Colorless] 200 - During your next turn, this Pokémon can't attack.
- attacks that do 200 or more damage for 2 energy or less | real | same text as before | Feraligatr: Ability: Torrential Heart - Once during your turn, you may put 5 damage counters on this Pokémon. If you do, during this turn, attacks used by this Pokémon do 120 more damage to your opponent's Active Pokémon (before applying Weakness and Resistance). / Attack
- attacks that do 200 or more damage for 2 energy or less | real | same text as before | Rampardos ex: Ability: Destructive Headbutting - Once during your turn, if this Pokémon is in the Active Spot, you may use this Ability. Flip a coin. If heads, discard an Energy from your opponent's Active Pokémon. / Attack: Rowdy Hammer [Fighting/Fighting] 150 - During you
- attacks that do 200 or more damage for 2 energy or less | wrong | same text as before | Stunfisk ex: Attack: Big Bite [Fighting] 30 - During your opponent's next turn, the Defending Pokémon can't retreat. / Attack: Flopping Trap [Fighting/Colorless/Colorless] 100+ - If this Pokémon has any damage counters on it, this attack does 100 more damage.
- help me set up faster on turn 1 | real | same text as before | Lacey: Shuffle your hand into your deck. Then, draw 4 cards. If your opponent has 3 or fewer Prize cards remaining, draw 8 cards instead.
- help me set up faster on turn 1 | ok | same text as before | Deduction Kit: Look at the top 3 cards of your deck and put them back in any order, or shuffle them and put them on the bottom of your deck.
- help me set up faster on turn 1 | ok | an attack was trimmed | Drilbur: Ability: Dig Dig Dig - When you play this Pokémon from your hand onto your Bench during your turn, you may search your deck for up to 3 Basic Fighting Energy cards and discard them. Then, shuffle your deck. / Attack: Sand Spray [Fighting/Colorless] 20 -
- help me set up faster on turn 1 | wrong | same text as before | Frosmoth: Ability: Alluring Wings - Once during your turn, if this Pokémon is in the Active Spot, you may use this Ability. Each player draws a card. / Attack: Cold Cyclone [Water/Water] 90 - Move a Water Energy from this Pokémon to 1 of your Benched Pokémon.
- help me set up faster on turn 1 | ok | same text as before | Judge: Each player shuffles their hand into their deck and draws 4 cards.
- help me set up faster on turn 1 | ok | same text as before | Mr. Mime: Attack: Mimic [Psychic] - Shuffle your hand into your deck. Then, draw a card for each card in your opponent's hand. / Attack: Psy Bolt [Psychic/Colorless] 40 - Flip a coin. If heads, your opponent's Active Pokémon is now Paralyzed.
- help me set up faster on turn 1 | wrong | same text as before | Toucannon: Ability: Aerial Draw - Once during your turn, you may use this Ability. Draw a card. / Attack: Feather Rondo [Colorless] 60+ - This attack does 20 more damage for each Benched Pokémon (both yours and your opponent's).

Judging took 0.47 s a search (median), 2.54 s at most, 4 searches at a time.
