import { OrbChart } from "../components/OrbChart";

export function Charts() {
  return (
    <section>
      <header className="page-head">
        <div>
          <p className="kicker">In-desk</p>
          <h1>Charts</h1>
          <p>ORB 5-minute RTH chart inside Stampfill. Enter any US ticker — Yahoo/Alpaca with offline sample fallback.</p>
        </div>
      </header>
      <OrbChart symbol="SPY" height={440} />
    </section>
  );
}
