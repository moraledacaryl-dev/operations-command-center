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
type Station = 'Counting' | 'Receiving' | 'Kitchen reference' | 'Prep log';
type Entry = { id: number; title: string; detail: string };
const BLANK_COUNTS: Record<Item, string> = { eggs: '', flour: '', cream: '' };
const stations: Station[] = ['Counting', 'Receiving', 'Kitchen reference', 'Prep log'];
const WHOLE = /^\d{1,6}$/;
const pretty = (value: number) => value.toLocaleString('en-PH');
const quantity = (value: string) => WHOLE.test(value) ? Number(value) : null;
const amount = (value: string, positive = false) => value.trim() !== '' && Number.isFinite(+value) && +value >= (positive ? 0.000001 : 0) && +value <= 999999 ? +value : null;
const round = (value: number) => String(Number(value.toFixed(6)));
const practiceRecipes = [
 {name:'Practice sauce', servings:6, rows:[{name:'Cream',qty:600,unit:'mL'}, {name:'Flour',qty:300,unit:'g'}, {name:'Salt',qty:12,unit:'g'}]},
 {name:'Practice batter', servings:4, rows:[{name:'Milk',qty:200,unit:'mL'}, {name:'Flour',qty:150,unit:'g'}, {name:'Salt',qty:2,unit:'g'}]}
] as const;
const timeNow = () => new Date(Date.now()+8*3600000).toISOString().slice(0,16);


const independentCases = {
  'counter:0': { station: 'Counting', prompt: 'You checked eggs and found none. Flour and cream have not been checked. Save the observation as a draft; do not submit an incomplete count.' },
  'counter:1': { station: 'Counting', prompt: 'Count 9 eggs, 860 g flour, and 2 sealed 500 mL cream cartons plus 150 mL measured in opened cartons. Save and submit the complete count.' },
  'receiver:0': { station: 'Receiving', prompt: 'Six cartons were ordered. You accepted 3, rejected 2 as damaged, and one was missing. Record this delivery and verify the sample stock.' },
  'cook:0': { station: 'Prep log', prompt: 'Make a sample sauce batch using 2,000 mL cream, 1,000 g flour and 34 g salt. Keep cream and flour unchanged from the scaled plan, record 19 packed portions with label DEMO-PREP-21, and verify the record.' },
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
  const [recipeIndex, setRecipeIndex] = useState(0);
  const [scaleMode, setScaleMode] = useState<'multiplier'|'servings'|'ingredient'>('multiplier');
  const [scale, setScale] = useState('1');
  const [targetServings, setTargetServings] = useState('6');
  const [anchor, setAnchor] = useState(0);
  const [anchorAmount, setAnchorAmount] = useState('600');
  const [unit, setUnit] = useState('mL');
  const [linked, setLinked] = useState(true);
  const [recording, setRecording] = useState(false);
  const [actualAmounts, setActualAmounts] = useState<string[]>([]);
  const [estimate, setEstimate] = useState<number|null>(null);
  const [referenceFactor, setReferenceFactor] = useState(1);
  const [batchLabel, setBatchLabel] = useState('');
  const [preparedAt, setPreparedAt] = useState(timeNow);
  const [notes, setNotes] = useState('');
  const [portions, setPortions] = useState('');
  const [recordedLabels, setRecordedLabels] = useState<string[]>([]);
  const recipe = practiceRecipes[recipeIndex];
  const selected = recipe.rows[anchor];
  const units = selected.unit === 'g' ? ['g','kg'] : ['mL','L'];
  const factor = scaleMode === 'multiplier' ? Number(scale) : scaleMode === 'servings' ? Number(targetServings)/recipe.servings
      : Number(anchorAmount)*(unit === 'kg'||unit === 'L'?1000:1)/selected.qty;
  const validScale = factor >= 0.001 && factor <= 100 && Number.isFinite(factor) && (scaleMode !== 'ingredient' || units.includes(unit));
  const actualReady = actualAmounts.length === recipe.rows.length && actualAmounts.every(a=>amount(a)!==null);
  const canRecord = actualReady && quantity(portions)!==null && /^[A-Za-z0-9][A-Za-z0-9._-]{2,59}$/.test(batchLabel.trim()) && !!preparedAt;
  function selectRecipe(index:number){
    if(recording)return;
    const r=practiceRecipes[index];setRecipeIndex(index);setScale('1');setTargetServings(String(r.servings));setAnchor(0);setAnchorAmount(String(r.rows[0].qty));setUnit(r.rows[0].unit);
  }
  function beginBatch(){
    if(!validScale||recording)return;
    setActualAmounts(recipe.rows.map(row=>round(row.qty*factor)));setEstimate(recipe.servings*factor);setReferenceFactor(factor);setLinked(true);
    setRecording(true);setPortions('');setBatchLabel('');setPreparedAt(timeNow());setNotes('');
  }
  function editAmount(index:number,value:string){
    if(!linked){setActualAmounts(rows=>rows.map((row,i)=>i===index?value:row));return;}
    const parsed=amount(value,true);
    if(parsed===null){setActualAmounts(rows=>rows.map((row,i)=>i===index?value:row));return;}
    const nextFactor=parsed/recipe.rows[index].qty;
    if(nextFactor<0.001||nextFactor>100){setActualAmounts(rows=>rows.map((row,i)=>i===index?'':row));setMessage('Use a batch size from 0.001 to 100.');return;}
    setReferenceFactor(nextFactor);setEstimate(recipe.servings*nextFactor);setActualAmounts(recipe.rows.map((row,i)=>i===index?value:round(row.qty*nextFactor)));
  }
  const [log, setLog] = useState<Entry[]>([]);
  const [message, setMessage] = useState('');
  const [resetOpen, setResetOpen] = useState(false);
  const [evidence,setEvidence]=useState<{recipeIndex:number; amounts:number[]; portions:number; label:string}|null>(null);
  const [feedback,setFeedback] = useState('');
  function checkEvidence(){
    let passed=false;
    if(challenge==='counter:0') passed=!!saved && saved.eggs==='0' && saved.flour==='' && saved.cream==='' && !submitted && !dirtyCounts;
    if(challenge==='counter:1') passed=!!saved && Number(saved.eggs)===9 && Number(saved.flour)===860 && Number(saved.cream)===1150 && submitted && !dirtyCounts;
    if(challenge==='receiver:0') passed=received===3 && rejectedQty===2 && log.filter(entry=>entry.title==='Sample delivery recorded').length===1;
    if(challenge==='cook:0') passed=evidence?.recipeIndex===0 && evidence.amounts[0]===2000 && evidence.amounts[1]===1000 && evidence.amounts[2]===34 && evidence.portions===19 && evidence.label==='DEMO-PREP-21' && log.length===1;
    if(passed) onPassed?.();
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


  function addEntry(title: string, detail: string) {
    setLog(previous => [{ id: (previous[0]?.id ?? 0) + 1, title, detail }, ...previous].slice(0, 60));
  }
  function reset() {
    setRecipeIndex(0);setScaleMode('multiplier');setScale('1');setTargetServings('6');setAnchor(0);setAnchorAmount('600');setUnit('mL');setLinked(true);setRecording(false);setActualAmounts([]);setEstimate(null);setBatchLabel('');setRecordedLabels([]);setStation(scenario?.station ?? 'Counting');setEvidence(null);setFeedback(''); setCounts(BLANK_COUNTS); setSaved(null); setSubmitted(false);
    setSealed(''); setOpened(''); setAccepted(''); setRejected(''); setReceived(null); setPortions('');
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
        onClick={() => { setStation(option); setMessage(''); }}>{option === 'Prep log' ? 'Batch Prep' : option}</button>)}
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
      {(station === 'Prep log' || station === 'Kitchen reference') && <>
        <h2>{station==='Kitchen reference'?'Kitchen reference':'Batch Prep'}</h2><p>Choose a practice recipe. Previewing saves nothing.</p>
        <label>Recipe<select aria-label="Recipe" value={recipeIndex} disabled={recording} onChange={e=>selectRecipe(+e.target.value)}>{practiceRecipes.map((r,i)=><option key={r.name} value={i}>{r.name}</option>)}</select></label>
        {!recording ? <>
        <div className={styles.actions} aria-label="Scale recipe">
          {(['multiplier','servings','ingredient'] as const).map(m=><button key={m} type="button" aria-pressed={scaleMode===m} className={scaleMode===m?'':styles.secondary} onClick={()=>setScaleMode(m)}>{m==='multiplier'?'Multiplier':m==='servings'?'Servings':'Ingredient'}</button>)}
        </div>
        {scaleMode==='multiplier'?<label>Batch size (×)<input type="number" min="0.001" max="100" step="any" value={scale} onChange={e=>setScale(e.target.value)}/></label>:scaleMode==='servings'?<label>Servings to make<input type="number" min="0.001" max="600" step="any" value={targetServings} onChange={e=>setTargetServings(e.target.value)}/></label>:<>
          <label>Scale by ingredient<select aria-label="Scale by ingredient" value={anchor} onChange={e=>{const i=+e.target.value;setAnchor(i);setAnchorAmount(String(recipe.rows[i].qty));setUnit(recipe.rows[i].unit);}}>{recipe.rows.map((row,i)=><option key={row.name} value={i}>{row.name}</option>)}</select></label>
          <div className={styles.fields}><label>Amount on hand<input type="number" min="0.000001" max="999999" step="any" value={anchorAmount} onChange={e=>setAnchorAmount(e.target.value)}/></label><label>Unit<select aria-label="Unit" value={unit} onChange={e=>setUnit(e.target.value)}>{units.map(u=><option key={u}>{u}</option>)}</select></label></div>
        </>}
        {validScale?<><p>Estimated servings: {pretty(+round(recipe.servings*factor))}</p><dl className={styles.stock}>{recipe.rows.map(row=><div key={row.name}><dt>{row.name}</dt><dd>{pretty(+round(row.qty*factor))} {row.unit}</dd></div>)}</dl></>:<p>Enter a valid amount.</p>}
        <button type="button" disabled={!validScale} onClick={beginBatch}>Record Batch Prep</button>
        </>:<form onSubmit={event=>{event.preventDefault();if(!canRecord)return;const label=batchLabel.trim().toUpperCase();if(recordedLabels.includes(label)){setMessage('This batch already has a report. Check Practice activity.');return;}
          addEntry('Actual prep draft saved',label+' · '+recipe.name+' · '+recipe.rows.map((r,i)=>pretty(+actualAmounts[i])+' '+r.unit+' '+r.name).join(' · ')+' · '+portions+' usable portions · '+preparedAt+' Manila'+(notes.trim()?' · '+notes.trim():''));
          setEvidence({recipeIndex,amounts:actualAmounts.map(Number),portions:Number(portions),label});setRecordedLabels(list=>[...list,label]);setRecording(false);setMessage('Batch saved once. Stock stays the same.');}}>
          <p>Estimated servings: {estimate===null?'Unknown':pretty(+round(estimate))}. Enter what you actually made.</p>
          <label><input type="checkbox" checked={linked} onChange={e=>{setLinked(e.target.checked);if(e.target.checked)setActualAmounts(recipe.rows.map(r=>round(r.qty*referenceFactor)));}}/> Keep proportions</label>
          <p>Turn this off to change just one amount.</p>
          <div className={styles.fields}>{recipe.rows.map((row,i)=><label key={row.name}>Actual {row.name.toLowerCase()} used ({row.unit})<input type="number" min="0" max="999999" step="any" required inputMode="decimal" value={actualAmounts[i]??''} onChange={e=>editAmount(i,e.target.value)}/></label>)}
          <label>Batch label on the packs<input value={batchLabel} onChange={e=>setBatchLabel(e.target.value)} required maxLength={60} minLength={3}/></label>
          <label>Prepared at (Manila time)<input type="datetime-local" value={preparedAt} onChange={e=>setPreparedAt(e.target.value)} required/></label>
          <label>Where did you prep?<input value="Sample Kitchen" readOnly/></label>
          <label>Usable portions packed<input type="number" min="0" max="999999" step="1" inputMode="numeric" required value={portions} onChange={e=>setPortions(e.target.value)}/></label>
          <label>Notes (optional)<input value={notes} onChange={e=>setNotes(e.target.value)} maxLength={250}/></label></div>
          <div className={styles.actions}><button type="submit" disabled={!canRecord}>Save actual prep</button><button type="button" className={styles.secondary} onClick={()=>setRecording(false)}>Cancel</button></div>
        </form>}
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
