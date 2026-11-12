import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { scoreLabel } from "./scoreLabels";
type ComparisonData = { before_id: string; after_id: string; deltas: Record<string, number>; before_scores: Record<string, number | null>; after_scores: Record<string, number | null>; simulated: boolean; tip: string; tip_source: string; relevance_basis?: "topic_match" | "rubric"; relevance_comparable?: boolean };
export default function Comparison({ answerId }: { answerId: string }) {
  const [data, setData] = useState<ComparisonData | null>(null);
  const pending = useRef<{ id: string; promise: Promise<{ comparison: ComparisonData | null }> }>();
  useEffect(() => {
    let active = true;
    if (pending.current?.id !== answerId) pending.current = { id: answerId, promise: api(`/answers/${encodeURIComponent(answerId)}/comparison`) };
    void pending.current.promise.then((response) => { if (active) setData(response.comparison); }).catch(() => { if (active) setData(null); });
    return () => { active = false; };
  }, [answerId]);
  if (!data) return null;
  return <section className="rounded-3xl bg-white p-6 shadow-card" aria-label="Retry comparison"><h2 className="text-2xl font-bold">Before / After</h2><p className="mt-3 text-amber-800">{data.simulated ? "Simulated score comparison · not evidence of actual voice improvement" : "Measured score comparison"}</p>
    {data.relevance_comparable === false && <p className="mt-3 text-sm text-slate-600">Topic match and rubric relevance use different assessments, so no relevance delta is shown.</p>}
    <div className="mt-4 overflow-x-auto"><table className="w-full text-left"><thead><tr><th className="p-2">Skill</th><th className="p-2">Before</th><th className="p-2">After</th><th className="p-2">Delta</th></tr></thead><tbody>{Object.entries(data.deltas).map(([skill, delta]) => <tr key={skill}><td className="p-2">{scoreLabel(skill, data.relevance_basis)}</td><td className="p-2">{data.before_scores[skill]}</td><td className="p-2">{data.after_scores[skill]}</td><td className="p-2">{delta > 0 ? "+" : ""}{delta}</td></tr>)}</tbody></table></div><p className="mt-4">{data.tip}</p><p className="mt-2 text-sm text-slate-600">Tip: {data.tip_source.replace(/_/g, " ")}</p></section>;
}
