import type { Impact } from "@/lib/types";

export function ImpactPanel({ impact }: { impact: Impact }) {
  const { environmental: e, social: s, governance: g } = impact;
  return (
    <section className="card">
      <h2>Rescue scoreboard</h2>
      <div className="esg">
        <div className="esg-tile env">
          <div className="esg-label">Environmental</div>
          <div className="esg-num">{e.sets_rescued}</div>
          <div>at-risk sets rescued</div>
          <div className="muted">
            About {e.kg_saved} kg and RM {e.rm_saved}
          </div>
        </div>
        <div className="esg-tile soc">
          <div className="esg-label">Social</div>
          <div className="esg-num">
            {s.wards_covered} of {s.wards_total}
          </div>
          <div>wards covered to delivery</div>
        </div>
        <div className="esg-tile gov">
          <div className="esg-label">Governance</div>
          <div className="esg-num">
            {g.handovers_scanned} of {g.handovers_expected}
          </div>
          <div>handovers scanned</div>
          <div className="muted">{g.approved} approved by a supervisor</div>
        </div>
      </div>
      {impact.comparison.length > 0 && (
        <table className="compare">
          <thead>
            <tr>
              <th>Measure</th>
              <th>Without transfer</th>
              <th>Now</th>
            </tr>
          </thead>
          <tbody>
            {impact.comparison.map((r) => (
              <tr key={r.measure}>
                <td>{r.measure}</td>
                <td>{r.before}</td>
                <td className={r.after !== r.before ? "better" : undefined}>{r.after}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="muted small">{impact.assumptions}</p>
    </section>
  );
}
