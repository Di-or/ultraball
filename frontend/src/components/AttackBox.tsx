import {
  ATTACK_COST_MAX,
  ATTACK_COST_MIN,
  ATTACK_COST_STEP,
  ATTACK_DAMAGE_MAX,
  ATTACK_DAMAGE_MIN,
  ATTACK_DAMAGE_STEP,
} from "../lib/constants";
import type { AttackFilter, IntRange } from "../lib/types";
import { RangeControl } from "./RangeControl";

interface AttackBoxProps {
  value: AttackFilter | null | undefined;
  onChange: (value: AttackFilter | null) => void;
}

// After a typed search the backend's answer spells unset bounds out as null.
function hasBounds(range: IntRange | null | undefined): boolean {
  return range?.gte != null || range?.lte != null;
}

/** "2 or less", "200 or more", "1 to 3" or "3"; null when neither bound is set. */
function describeRange(range: IntRange | null | undefined): string | null {
  const { gte, lte } = range ?? {};
  if (gte != null && lte != null) return gte === lte ? `${gte}` : `${gte} to ${lte}`;
  if (gte != null) return `${gte} or more`;
  if (lte != null) return `${lte} or less`;
  return null;
}

function describeAttack(attack: AttackFilter | null | undefined): string {
  const cost = describeRange(attack?.cost);
  const damage = describeRange(attack?.damage);
  if (cost && damage) return `Shows Pokémon with one attack that costs ${cost} and does ${damage}.`;
  if (cost) return `Shows Pokémon with an attack that costs ${cost}.`;
  if (damage) return `Shows Pokémon with an attack that does ${damage}.`;
  return "One attack has to match both.";
}

// The box is one filter (CONTEXT.md: Filter panel): each slider sends the whole of it, and with
// neither set it is null.
export function AttackBox({ value, onChange }: AttackBoxProps) {
  const change = (patch: AttackFilter) => {
    const next = { ...value, ...patch };
    onChange(hasBounds(next.cost) || hasBounds(next.damage) ? next : null);
  };

  return (
    <section className="attack-box" role="group" aria-label="Attack">
      <h3>Attack</h3>
      <div className="attack-ranges">
        <div>
          <h4>Energy cost</h4>
          <RangeControl
            label="Energy cost"
            min={ATTACK_COST_MIN}
            max={ATTACK_COST_MAX}
            step={ATTACK_COST_STEP}
            topLabel={`${ATTACK_COST_MAX}+`}
            value={value?.cost}
            onChange={(cost) => change({ cost })}
          />
        </div>
        <div>
          <h4>Damage</h4>
          <RangeControl
            label="Damage"
            min={ATTACK_DAMAGE_MIN}
            max={ATTACK_DAMAGE_MAX}
            step={ATTACK_DAMAGE_STEP}
            topLabel={`${ATTACK_DAMAGE_MAX}+`}
            value={value?.damage}
            onChange={(damage) => change({ damage })}
          />
        </div>
      </div>
      <p className="filter-caption">{describeAttack(value)}</p>
      <p className="filter-caption">Damage is the printed number, so “120+” counts as 120.</p>
    </section>
  );
}
