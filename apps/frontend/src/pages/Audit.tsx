import { useEffect, useState } from "react";
import { api, AuditRow } from "../api";
import { EmptyState, ErrorBanner } from "../components/States";
import { when } from "../format";

export function Audit() {
  const [rows, setRows] = useState<AuditRow[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .audit()
      .then((payload) => setRows(payload.events))
      .catch((err: Error) => setError(err.message));
  }, []);

  return (
    <section>
      <header className="page-head">
        <div>
          <p className="kicker">Append-only</p>
          <h1>Audit</h1>
        </div>
      </header>
      <ErrorBanner message={error} />
      {rows.length === 0 && !error && <EmptyState title="No audit events" detail="Approvals, edits, and risk decisions land here." />}
      <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>When</th>
            <th>Actor</th>
            <th>Action</th>
            <th>Entity</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id}>
              <td>{when(row.created_at)}</td>
              <td>{row.actor}</td>
              <td>{row.action}</td>
              <td>
                {row.entity_type} {row.entity_id}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      </div>
    </section>
  );
}
