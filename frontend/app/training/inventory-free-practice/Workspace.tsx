'use client';

import Link from 'next/link';
import { useState } from 'react';
import styles from './workspace.module.css';

const items = [
  { id: 'eggs', name: 'Eggs', unit: 'pieces', step: '1', starting: 24 },
  { id: 'flour', name: 'Flour', unit: 'g', step: '1', starting: 2000 },
  { id: 'cream', name: 'All-purpose cream', unit: 'mL', step: '1', starting: 3000 },
] as const;
type Item = typeof items[number]['id'];
type Station = 'Counting' | 'Receiving' | 'Prep log';
type Entry = { id: number; title: string; detail: string };
const BLANK_COUNTS: Record<Item, string> = { eggs: '', flour: '', cream: '' };
const stations: Station[] = ['Counting', 'Receiving', 'Prep log'];
const WHOLE = /^\d{1,6}$/;
const pretty = (value: number) => value.toLocaleString('en-PH');
const quantity = (value: string) => WHOLE.test(value) ? Number(value) : null;

const independentCases = {
  'counter:0': { station: 'Counting', prompt: 'You checked eggs and found none. Flour and cream have not been checked. Save the observation as a draft; do not submit an incomplete count.' },
  'counter:1': { station: 'Counting', prompt: 'Count 9 eggs, 860 g flour, and 2 sealed 500 mL cream cartons plus 150 mL measured in opened cartons. Save and submit the complete count.' },
  'receiver:0': { station: 'Receiving', prompt: 'Six cartons were ordered. You accepted 3, rejected 2 as damaged, and one was missing. Record this delivery and verify the sample stock.' },
  'cook:0': { station: 'Prep log', prompt: 'A batch used 525 mL of cream and made 9 usable portions. Save actual prep and verify its recorded activity.' },
} as const;
export type PracticeCase = keyof typeof independentCases;
export default function Workspace({challenge, onExit, onPassed}: {challenge?: PracticeCase; onExit?: () => void; onPassed?: () => void} = {}) {
  const scenario = challenge ? independentCases[challenge] : undefined;
  const [station, setStation] = useState<Station>(scenario?.station ?? 'Counting');
  const [counts, setCounts] = useState(BLANK_COUNTS);
  const [saved, setSaved] = useState<Record<Item, string> | null>(null);
  const [submitted, setSubmitted] = useState(false);
  const [sealed, setSealed] = useState('');
  const [opened, setOpened] = useState('');
  const [accepted, setAccepted] = useState('');
  const [rejected, setRejected] = useState('');
  const [received, setReceived] = useState<number | null>(null);
  const [cream, setCream] = useState('');
  const [portions, setPortions] = useState('');
  const [log, setLog] = useState<Entry[]>([]);
  const [message, setMessage] = useState('');
  const [resetOpen, setResetOpen] = useState(false);
  const [evidence, setEvidence] = useState<{cream:number;portions:number}|null>(null);
  const [feedback,setFeedback] = useState('');
  function checkEvidence() {
    let passed = false;
    if(challenge==='counter:0') passed=!!saved && saved.eggs==='0' && saved.flour==='' && saved.cream==='' && !submitted && !dirtyCounts;
    if(challenge==='counter:1') passed=!!saved && Number(saved.eggs)===9 && Number(saved.flour)===860 && Number(saved.cream)===1150 && submitted && !dirtyCounts;
    if(challenge==='receiver:0') passed=received===3 && rejectedQty===2 && log.filter(entry=>entry.title==='Sample delivery recorded').length===1;
    if(challenge==='cook:0') passed=evidence?.cream===525 && evidence?.portions===9 && log.length===1;
    if(passed)onPassed?.();
    setFeedback(passed?'Sample exercise passed. Show the saved result to your trainer before live work. (This result is not a saved staff grade.)':'The saved sample result does not match the task yet. Recheck actual facts and retry, or reset the sample to begin again.');
  }
  const dirtyCounts = saved === null || items.some(item => counts[item.id] !== saved[item.id]);
  const countReady = items.every(item => quantity(counts[item.id]) !== null);
  const countDraftValid = items.every(item => counts[item.id] === '' || quantity(counts[item.id]) !== null);
  const sealedQty = quantity(sealed);
  const openedQty = quantity(opened);
  const packTotal = sealedQty !== null && openedQty !== null && sealedQty * 500 + openedQty <= 999999
    ? sealedQty * 500 + openedQty : null;
  const acceptedQty = quantity(accepted);
  const rejectedQty = quantity(rejected);
  const receiptReady = acceptedQty !== null && rejectedQty !== null && acceptedQty + rejectedQty <= 6 && acceptedQty + rejectedQty > 0;
  const creamQty = quantity(cream);
  const portionQty = quantity(portions);

  function addEntry(title: string, detail: string) {
    setLog(previous => [{ id: (previous[0]?.id ?? 0) + 1, title, detail }, ...previous].slice(0, 60));
  }
  function reset() {
    setStation(scenario?.station ?? 'Counting'); setEvidence(null); setFeedback(''); setCounts(BLANK_COUNTS); setSaved(null); setSubmitted(false);
    setSealed(''); setOpened(''); setAccepted(''); setRejected(''); setReceived(null); setCream(''); setPortions('');
    setLog([]); setResetOpen(false); setMessage('Practice reset. Your lessons were not changed.');
  }

  return <main className={styles.workspace}>
    {!scenario && <nav className={styles.links} aria-label="Inventory training">
      <Link href="/training">Operations training</Link>
      <Link href="/training/inventory-practice">Inventory lessons</Link>
      <span aria-current="page">Free Practice</span>
    </nav>}
    <header className={styles.header}>
      <div><p className={styles.kicker}>INVENTORY TRAINING · SAMPLE DATA ONLY</p><h1>{scenario ? 'Independent Inventory exercise' : 'Inventory Free Practice'}</h1>
      <p>{scenario ? scenario.prompt : 'Explore in any order. This simulator is not live Inventory. Nothing is graded or sent to the resort. Reloading or leaving starts a fresh workspace.'}</p>{scenario && <p>The video and questions are closed. Use the saved sample actions, then check your result. Nothing is sent to live Inventory.</p>}</div>
      <button type="button" className={styles.secondary} onClick={() => setResetOpen(true)}>Reset practice</button>
    </header>
    {resetOpen && <section className={styles.confirm} aria-labelledby="reset-title">
      <h2 id="reset-title">Reset this practice workspace?</h2><p>Clears only these sample records. Your lessons and progress stay as they are.</p>
      <div className={styles.actions}><button type="button" onClick={reset}>Reset sample data</button>
      <button type="button" className={styles.secondary} onClick={() => setResetOpen(false)}>Keep practicing</button></div>
    </section>}
    {!scenario && <nav className={styles.stations} aria-label="Choose a workflow">
      {stations.map(option => <button type="button" key={option} aria-pressed={station === option}
        onClick={() => { setStation(option); setMessage(''); }}>{option}</button>)}
    </nav>}
    <div className={styles.layout}>
      <section className={styles.panel} aria-label={station}>
      {station === 'Counting' && <>
        <h2>Stocktake desk</h2><p>Sample Kitchen · COUNT-DEMO-01.{!scenario && " Enter zero only for an item you checked and found empty. Leave unchecked items blank."}</p>
        <form onSubmit={event => { event.preventDefault(); if (!countDraftValid || submitted || !dirtyCounts) return; setSaved({ ...counts }); setMessage('Sample count draft saved.'); }}>
          <div className={styles.fields}>{items.map(item => <label key={item.id}>{item.name} ({item.unit})
            <input type="number" min="0" max="999999" step={item.step} inputMode="numeric" disabled={submitted}
              value={counts[item.id]} onChange={event => setCounts({ ...counts, [item.id]: event.target.value })} />
          </label>)}</div>
          {!submitted && <details className={styles.pack}><summary>Count cream cartons and opened stock</summary>
            {!scenario && <p>Each sealed carton is 500 mL. Enter the measured amount remaining in all opened cartons, not their label volume.</p>}
            <div className={styles.fields}>
              <label>Sealed 500 mL cartons<input type="number" min="0" step="1" inputMode="numeric" value={sealed} onChange={event => setSealed(event.target.value)} /></label>
              <label>Measured opened amount (mL)<input type="number" min="0" step="1" inputMode="numeric" value={opened} onChange={event => setOpened(event.target.value)} /></label>
            </div>
            {packTotal !== null && <p>Total: {pretty(packTotal)} mL</p>}
            <button type="button" className={styles.secondary} disabled={packTotal === null} onClick={() => {
              if (packTotal === null) return;
              setCounts({ ...counts, cream: String(packTotal) });
              setMessage('The sample count now includes the calculated cream total. Save the count when ready.');
            }}>Use total</button>
          </details>}
          <p>{items.filter(item => saved && quantity(saved[item.id]) !== null).length} of {items.length} items saved{dirtyCounts && saved && ' · unsaved edits'}</p>
          <div className={styles.actions}><button type="submit" disabled={(!items.some(item => counts[item.id] !== '') && !saved) || !countDraftValid || !dirtyCounts || submitted}>Save my counts</button>
          <button type="button" className={styles.secondary} disabled={!countReady || dirtyCounts || submitted}
            onClick={() => {
              if (!countReady || dirtyCounts || submitted) return;
              setSubmitted(true);
              addEntry('Count submitted for review', items.map(item => item.name + ': ' + counts[item.id] + ' ' + item.unit).join(' · '));
              setMessage('Submitted for review in practice. Sample stock balances did not change.');
            }}>Submit saved count</button></div>
        </form>
      </>}
      {station === 'Receiving' && <>
        <h2>Receive a delivery</h2><p>Sample PO-DEMO-17 · six 500 mL cartons of all-purpose cream.{!scenario && " Count accepted and rejected cartons separately. Missing cartons are not received."}</p>
        <form onSubmit={event => { event.preventDefault(); if (!receiptReady || received !== null) return;
          const good = acceptedQty ?? 0, damaged = rejectedQty ?? 0;
          setReceived(good); addEntry('Sample delivery recorded', [good + ' accepted', damaged + ' rejected', (6 - good - damaged) + ' missing'].join(' · '));
          setMessage('Sample receipt saved. Only accepted cartons increased sample stock.');
        }}>
          <div className={styles.fields}>
            <label>Accepted cartons<input type="number" min="0" max="6" step="1" inputMode="numeric" required disabled={received !== null} value={accepted} onChange={e => setAccepted(e.target.value)} /></label>
            <label>Rejected cartons<input type="number" min="0" max="6" step="1" inputMode="numeric" required disabled={received !== null} value={rejected} onChange={e => setRejected(e.target.value)} /></label>
          </div>
          {acceptedQty !== null && rejectedQty !== null && acceptedQty + rejectedQty <= 6 && <p>Missing: {6 - acceptedQty - rejectedQty} cartons.</p>}
          <button type="submit" disabled={!receiptReady || received !== null}>Record sample receipt</button>
          {received !== null && <p>Receipt recorded. Open the activity list to verify it before entering anything again.</p>}
        </form>
      </>}
      {station === 'Prep log' && <>
        <h2>Record actual prep</h2><p>Sample Carbonara sauce · recipe estimate: 600 mL cream for 12 portions. Record the quantities you actually measured; they can differ from the estimate.</p>
        <form onSubmit={event => { event.preventDefault(); if (!creamQty || portionQty === null) return;
          addEntry('Actual prep draft saved', pretty(creamQty) + ' mL cream used · ' + pretty(portionQty) + ' usable portions');
          setEvidence({cream:creamQty,portions:portionQty}); setCream(''); setPortions(''); setMessage('Sample prep draft saved. Nothing was deducted from stock.');
        }}>
          <div className={styles.fields}>
            <label>Actual cream used (mL)<input type="number" min="1" max="999999" step="1" inputMode="numeric" required value={cream} onChange={e => setCream(e.target.value)} /></label>
            <label>Usable portions packed<input type="number" min="0" max="999999" step="1" inputMode="numeric" required value={portions} onChange={e => setPortions(e.target.value)} /></label>
          </div>
          <button type="submit" disabled={!creamQty || portionQty === null}>Save actual prep</button>
        </form>
      </>}
      <p className={styles.message} role="status">{message}</p>
      </section>
      <aside className={styles.panel} aria-labelledby="sample-stock">
        <h2 id="sample-stock">Sample stock</h2>
        <dl className={styles.stock}>{items.map(item => <div key={item.id}><dt>{item.name}</dt><dd>
          {pretty(item.starting + (item.id === 'cream' ? (received ?? 0) * 500 : 0))} {item.unit}</dd></div>)}</dl>
        <h2>Practice activity</h2>
        {log.length === 0 ? <p>No sample activity yet.</p> : <ol className={styles.log}>{log.map(entry =>
          <li key={entry.id}><strong>{entry.title}</strong><p>{entry.detail}</p></li>)}</ol>}
      </aside>
    </div>
    {scenario && <section className={styles.panel}><button type="button" onClick={checkEvidence}>Check saved sample work</button><p role="status">{feedback}</p><button type="button" className={styles.secondary} onClick={onExit}>Return to lesson</button></section>}
  </main>;
}
