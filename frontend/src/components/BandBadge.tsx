import { StatusBadge } from "@/components/patterns/StatusBadge";
import type { Band } from "@/lib/matching/matchingApi";

/** The Band label of a Suitability_Score. A label only, never a verdict. */
export function BandBadge({ band }: { band: Band }) {
  return <StatusBadge kind="band" value={band} testId="band-badge" />;
}
