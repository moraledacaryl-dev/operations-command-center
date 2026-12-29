import * as React from 'react';

export type Metric = { state: 'verified' | 'reported' | 'stale' | 'unavailable'; value: number | null; observed_at: string | null };
type AgeQuantities = { submitted_adults: Metric; submitted_kids: Metric; verified_adults: Metric; verified_kids: Metric };
type Payment = { submitted: Metric; verified: Metric; admissions?: AgeQuantities };
type SecurityCategories = Record<'adults' | 'kids' | 'other_chargeable' | 'included_guests' | 'complimentary' | 'reentries' | 'visitors' | 'unclassified', Metric>;
const unavailable: Metric = {state:'unavailable',value:null,observed_at:null};
export type ParentOverview = {
  business_date: string;
  sections?: {pool:boolean;chiller:boolean;ice_cream:boolean};
  rooms: { total: Metric; registry?: {mapped: Metric; complete:boolean; names:string[] | null; catalog_verified_at:string | null; booked?:Metric; booked_names?:string[] | null} | null; available?:Metric; occupied: Metric; arrivals: Metric; departures: Metric; reported_in_house?: Metric; reported_arrivals: Metric; reported_departures: Metric };
  pool: { admissions: Metric; chargeable?: Metric; unclassified?: Metric; security_categories?: SecurityCategories | null; window_coverage?: {submitted: number; expected: number; complete: boolean; last_submitted_at: string} | null; payments: Record<'cash' | 'gcash' | 'bank' | 'other', Payment>; pending: Metric };
  chiller: { sales: Metric; pending: Metric };
  ice_cream: { sales: Metric; pending: Metric };
};

const money = new Intl.NumberFormat('en-PH', { style: 'currency', currency: 'PHP', minimumFractionDigits: 2 });
const date = new Intl.DateTimeFormat('en-PH', { timeZone: 'Asia/Manila', weekday: 'long', month: 'short', day: 'numeric', year: 'numeric' });
const time = new Intl.DateTimeFormat('en-PH', { timeZone: 'Asia/Manila', hour: 'numeric', minute: '2-digit' });

const mirrorDate = new Intl.DateTimeFormat('en-PH', { timeZone: 'Asia/Manila', month: 'short', day: 'numeric' });

function stamp(metric: Metric, withDate = false) {
  const parsed = metric.observed_at ? new Date(metric.observed_at) : null;
  if (!parsed || !Number.isFinite(parsed.getTime())) return null;
  return withDate ? mirrorDate.format(parsed) + ' · ' + time.format(parsed) : time.format(parsed);
}
function display(metric: Metric, currency = false) {
  if (metric.value === null || !Number.isFinite(metric.value) || !['reported', 'verified'].includes(metric.state)) return '—';
  return currency ? money.format(metric.value / 100) : metric.value.toLocaleString('en-PH');
}
function Status({ metric, recorded = false }: { metric: Metric; recorded?: boolean }) {
  const label = { verified: recorded ? 'Recorded' : 'Verified', reported: 'Reported only', stale: 'Out of date', unavailable: 'Not available' }[metric.state];
  const observed = stamp(metric);
  return <span className="pro-status" data-state={metric.state}>{label}{observed ? ' · ' + observed : ''}</span>;
}
function NumberCard({ label, metric, currency = false, children }: { label: string; metric: Metric; currency?: boolean; children?: React.ReactNode }) {
  return <div className="pro-number"><span className="pro-label">{label}</span><strong>{display(metric, currency)}</strong><Status metric={metric} />{children}</div>;
}
function RoomCount({ label, metric = unavailable, reason }: { label: string; metric?: Metric; reason: string }) {
  if (metric.state === 'verified' && metric.value !== null) return <NumberCard label={label} metric={metric} />;
  return <div className="pro-number">
    <span className="pro-label">{label}</span>
    <strong>Unknown</strong>
    {metric.state === 'stale' ? <Status metric={metric} /> : <span className="pro-note">{reason}</span>}
  </div>;
}
/** Scheduled movement is the primary parent-facing figure. Actual confirmation remains separate. */
function MovementCard({ label, scheduled, confirmed }: {label: string; scheduled: Metric; confirmed: Metric}) {
  return <NumberCard label={label} metric={scheduled}>
    <span className="pro-note">Scheduled in Accounting</span>
    {confirmed.state !== 'unavailable' && <span className="pro-note">Confirmed: {display(confirmed)} <Status metric={confirmed} /></span>}
  </NumberCard>;
}
function AgeBreakdown({ adults, kids }: { adults?: Metric; kids?: Metric }) {
  if (!adults || !kids || [adults.state, kids.state].every(state => state === 'unavailable')) return null;
  return <span className="pro-age">Adults {display(adults)} · Kids {display(kids)}</span>;
}
function MoneyRow({ label, payment }: { label: string; payment: Payment }) {
  return <tr><th scope="row">{label}</th><td><strong>{display(payment.submitted, true)}</strong><Status metric={payment.submitted} recorded /><AgeBreakdown adults={payment.admissions?.submitted_adults} kids={payment.admissions?.submitted_kids} /></td><td><strong>{display(payment.verified, true)}</strong><Status metric={payment.verified} /><AgeBreakdown adults={payment.admissions?.verified_adults} kids={payment.admissions?.verified_kids} /></td></tr>;
}
function showOptional(payment: Payment) { return payment.submitted.state !== 'unavailable' || payment.verified.state !== 'unavailable' || Object.values(payment.admissions || {}).some(metric => metric.state !== 'unavailable'); }

/** Presentation-only. Render only behind the dedicated viewer login and aggregate route. */
export function ParentResortOverview({ data, preview = false }: { data: ParentOverview; preview?: boolean }) {
  // Section configuration controls data availability, not whether parents
  // can see a requested daily metric. Disabled sources remain honest dashes.
  const showPool = true, showChiller = true, showIceCream = true;
  const roomOnly = false;
  const booked = data.rooms.registry?.booked ?? unavailable;
  return <main className="pro-root">
    <style>{`
      .pro-root{--pro-ink:#153b31;--pro-muted:#4c685c;--pro-edge:#d9e6df;font-family:Inter,system-ui,sans-serif;color:var(--pro-ink);background:#f3f7f4;min-height:100vh;padding:clamp(16px,2vw,26px);box-sizing:border-box}
      .pro-root *{box-sizing:border-box}.pro-wrap{max-width:1320px;margin:auto}.pro-top{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;flex-wrap:wrap;margin-bottom:18px}
      .pro-logo{font-size:12px;font-weight:750;letter-spacing:.15em;text-transform:uppercase;color:#507164}.pro-root h1{font-family:Inter,system-ui,sans-serif;font-size:clamp(28px,3vw,42px);line-height:1.04;letter-spacing:-.04em;margin:8px 0 0;color:var(--pro-ink)}.pro-root h2{margin:0 0 18px;font-size:21px;letter-spacing:-.02em;color:var(--pro-ink)}
      .pro-date{font-weight:650;background:#e2efe7;border-radius:12px;padding:12px 16px}.pro-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}.pro-grid[data-room-only=true]{grid-template-columns:minmax(0,1fr);max-width:900px;margin-inline:auto}
      .pro-card{background:#fff;border:1px solid var(--pro-edge);border-radius:20px;padding:clamp(15px,1.5vw,20px);box-shadow:0 6px 24px #153b3108;min-width:0}.pro-room-grid,.pro-sales-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
      .pro-number{display:flex;flex-direction:column;background:#f5f8f6;border-radius:12px;padding:11px;gap:5px;min-width:0}.pro-label{font-size:14px;font-weight:650;color:var(--pro-muted)}.pro-root strong{font-size:clamp(19px,2.2vw,34px);font-variant-numeric:tabular-nums;line-height:1.1;overflow-wrap:anywhere}
      .pro-status{display:block;color:#586b61;font-size:12px;line-height:1.5;font-weight:500}.pro-status[data-state=verified]{color:#206047}.pro-status[data-state=reported]{color:#785916}.pro-status[data-state=stale]{color:#963c27}.pro-note{font-size:13px;line-height:1.5;color:var(--pro-muted);margin:13px 0 0}.pro-payments{width:100%;table-layout:fixed;border-collapse:collapse;margin-top:14px;text-align:left}.pro-payments th,.pro-payments td{font-size:13px;color:var(--pro-muted);border-bottom:1px solid var(--pro-edge);padding:11px 5px;vertical-align:top;overflow-wrap:anywhere}.pro-payments td strong{font-size:clamp(15px,1.5vw,21px);color:var(--pro-ink)}.pro-payments th:first-child{width:25%}.pro-pending{margin-top:12px;display:flex;gap:8px;align-items:baseline;flex-wrap:wrap;font-size:14px}.pro-pending strong{font-size:18px}
      .pro-room-names{list-style:none;display:flex;flex-wrap:wrap;gap:6px;margin:12px 0 0;padding:0}.pro-room-names li{padding:7px 10px;background:#e2efe7;border-radius:9px;color:var(--pro-ink);font-size:13px;overflow-wrap:anywhere;max-width:100%}.pro-security-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}.pro-security-grid .pro-number{padding:10px}.pro-security-grid .pro-label{font-size:13px}.pro-security-grid strong{font-size:clamp(19px,2vw,30px)}.pro-security-detail{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));margin:9px 0;gap:5px 12px;font-size:13px}.pro-security-detail div{display:flex;justify-content:space-between;gap:6px}.pro-security-detail dt{color:var(--pro-muted);margin:0}.pro-security-detail dd{margin:0;font-weight:700;font-variant-numeric:tabular-nums}.pro-age{display:block;font-size:12px;color:var(--pro-muted);line-height:1.45}.pro-preview{background:#f6ead0;color:#5a4100;padding:12px 16px;border-radius:10px;margin-bottom:16px;font-weight:650}.pro-wide{grid-column:1/-1}
      @media(max-width:800px){.pro-grid{grid-template-columns:minmax(0,1fr)}.pro-wide{grid-column:auto}}@media(max-width:420px){.pro-room-grid,.pro-sales-grid{grid-template-columns:minmax(0,1fr)}.pro-security-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.pro-security-grid .pro-number:last-child{grid-column:1/-1}.pro-security-detail{grid-template-columns:minmax(0,1fr)}}
    `}</style>
    <div className="pro-wrap">
      <header className="pro-top"><div><div className="pro-logo">Hidden Oasis</div><h1>Resort overview</h1></div><div className="pro-date">{date.format(new Date(data.business_date + 'T12:00:00+08:00'))}</div></header>
      {preview && <div className="pro-preview">Preview · Fictional figures only</div>}
      <div className="pro-grid" data-room-only={roomOnly}>
        <section className="pro-card" aria-label="Rooms and guests">
          <h2>Rooms</h2><div className="pro-room-grid">
            <NumberCard label="Total rooms" metric={data.rooms.total}>{data.rooms.registry && !data.rooms.registry.complete && <span className="pro-note">Verified mapped rooms: {display(data.rooms.registry.mapped)} <Status metric={data.rooms.registry.mapped} /></span>}</NumberCard>
            <div className="pro-number">
              <span className="pro-label">Booked tonight</span>
              <strong>{display(booked)}</strong>
              {booked.state === 'reported' && booked.value !== null ? <>
                <span className="pro-status" data-state="reported">Reported rooms only</span>
                <span className="pro-note">Oldest sync · {stamp(booked, true)} Manila</span>
                {data.rooms.registry?.booked_names && <ul aria-label="Reported booked room names" className="pro-room-names">{data.rooms.registry.booked_names.map(name => <li key={name}>{name}</li>)}</ul>}
              </> : <Status metric={booked} />}
            </div>
            <RoomCount label="Available tonight" metric={data.rooms.available} reason="The booking list is partial. Room blocks are unverified." />
            <RoomCount label="Occupied now" metric={data.rooms.occupied} reason="Requires confirmed check-ins and check-outs." />
            <NumberCard label="Reported in-house booking groups" metric={data.rooms.reported_in_house ?? unavailable}><span className="pro-note">Linked bookings, not physical room occupancy.</span></NumberCard>
            <MovementCard label="Arrivals" scheduled={data.rooms.reported_arrivals} confirmed={data.rooms.arrivals} />
            <MovementCard label="Departures" scheduled={data.rooms.reported_departures} confirmed={data.rooms.departures} />
          </div>{data.rooms.registry && <div className="pro-room-registry">
            {data.rooms.registry.names && <ul aria-label="Verified room names" className="pro-room-names">{data.rooms.registry.names.map(name => <li key={name}>{name}</li>)}</ul>}
            <p className="pro-note">{data.rooms.registry.complete ? "Physical rooms only. Combined bookings count each room once." : "Verified mapped subset only; not the complete room total."} Room names alone do not show availability.</p>
            {data.rooms.registry.catalog_verified_at && <p className="pro-note">Catalog verified: {date.format(new Date(data.rooms.registry.catalog_verified_at))} · {time.format(new Date(data.rooms.registry.catalog_verified_at))}</p>}
          </div>}
          <p className="pro-note">Reported booking groups are not confirmed check-ins or departures.</p>
        </section>
        {showPool && <section className="pro-card" aria-label="Pool admissions and payments">
          <h2>Pool</h2>{data.sections?.pool === false && <p className="pro-note">Source not connected yet.</p>}<div className="pro-note" style={{marginTop:0,marginBottom:8}}>Security count · Adults and kids are chargeable categories, not payment proof</div>
          <div className="pro-security-grid">
            <NumberCard label="Adults" metric={data.pool.security_categories?.adults ?? unavailable} />
            <NumberCard label="Kids" metric={data.pool.security_categories?.kids ?? unavailable} />
            <NumberCard label="Total first entries" metric={data.pool.admissions} />
          </div>
          <dl className="pro-security-detail" aria-label="Other Security entry categories">
            {([["Other chargeable","other_chargeable"],["Included guests","included_guests"],["Complimentary","complimentary"],["Re-entry","reentries"],["Visitors","visitors"],["Unclassified","unclassified"]] as const).map(([label,key]) => <div key={key}><dt>{label}</dt><dd>{display(data.pool.security_categories?.[key] ?? unavailable)}</dd></div>)}
          </dl>
          {data.pool.window_coverage && <div className="pro-note">
            <strong style={{fontSize:14}}>{data.pool.window_coverage.submitted} of {data.pool.window_coverage.expected} windows submitted</strong> · {data.pool.window_coverage.complete ? 'All configured windows received' : 'Partial day, not a full-day total'}
            <div>Last submitted: {time.format(new Date(data.pool.window_coverage.last_submitted_at))}</div>
            {data.pool.chargeable && <div>Chargeable entries: <strong style={{fontSize:16}}>{display(data.pool.chargeable)}</strong></div>}
            
            <div>Original submitted first entries only; excludes re-entry, visitors and unclassified entries.</div>
          </div>}
          {data.pool.pending.state === 'reported' && <p className="pro-note"><strong style={{fontSize:15}}>Receipts so far</strong> · Awaiting the final register check.</p>}
          {data.pool.pending.state === 'verified' && data.pool.pending.value === 0 && <p className="pro-note"><strong style={{fontSize:15}}>Register reconciled</strong> · Cash and GCash checked against the original receipts.</p>}
          <table className="pro-payments"><thead><tr><th scope="col">Method</th><th scope="col">Submitted</th><th scope="col">Verified</th></tr></thead><tbody>
            <MoneyRow label="Cash" payment={data.pool.payments.cash} />
            <MoneyRow label="GCash" payment={data.pool.payments.gcash} />
            {showOptional(data.pool.payments.bank) && <MoneyRow label="Bank" payment={data.pool.payments.bank} />}
            {showOptional(data.pool.payments.other) && <MoneyRow label="Other" payment={data.pool.payments.other} />}
          </tbody></table>
          <div className="pro-pending">Receipts pending review: <strong>{display(data.pool.pending)}</strong><Status metric={data.pool.pending} recorded /></div>
          <p className="pro-note">Verified amounts are included in submitted totals. Security counts entries separately.</p>
        </section>}
        {showChiller && <section className="pro-card" aria-label="Chiller sales"><h2>Chiller</h2>{data.sections?.chiller === false && <p className="pro-note">Source not connected yet.</p>}<NumberCard label="Confirmed sales" metric={data.chiller.sales} currency /><div className="pro-pending">Pending records: <strong>{display(data.chiller.pending)}</strong><Status metric={data.chiller.pending} recorded /></div></section>}
        {showIceCream && <section className="pro-card" aria-label="Ice cream sales"><h2>Ice cream</h2>{data.sections?.ice_cream === false && <p className="pro-note">Source not connected yet.</p>}<NumberCard label="Confirmed sales" metric={data.ice_cream.sales} currency /><div className="pro-pending">Pending records: <strong>{display(data.ice_cream.pending)}</strong><Status metric={data.ice_cream.pending} recorded /></div></section>}
      </div>
      <p className="pro-note">Read-only · Philippine time · A dash means the figure is not verified or unavailable.</p>
    </div>
  </main>;
}
