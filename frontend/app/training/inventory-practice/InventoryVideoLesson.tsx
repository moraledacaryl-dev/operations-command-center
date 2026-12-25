'use client';
import { useState } from 'react';

type Question = {id:string;question:string;choices:{id:string;text:string}[]};
export function LocalVideo({lesson,revision,title,onEnded,referenceRole}:{lesson:string;revision:string;title:string;onEnded?:()=>void;referenceRole?:string}) {
  const [error,setError]=useState(false);
  return <><video controls playsInline preload="metadata" onEnded={onEnded} onError={()=>setError(true)}
    aria-label={title+' demonstration'} src={'/training/inventory-practice/'+(referenceRole ? 'companion/'+referenceRole+'/'+lesson : 'media/'+lesson.replace(':','/'))+'?rev='+revision}
    style={{width:'100%',maxHeight:'58vh',aspectRatio:'16/10',background:'#183136',borderRadius:12}}/>
    {error && <p role="alert">Video could not load. Ask your trainer to check the approved local package.</p>}
    <p>Actual app demonstration with fictional data. Use the player’s full-screen control to enlarge it.</p></>;
}
export default function InventoryVideoLesson({lesson,revision,title,onPractice,practiceAvailable}:{lesson:string;revision:string;title:string;onPractice:()=>void;practiceAvailable:boolean}) {
  const [ended,setEnded]=useState(false),[watched,setWatched]=useState(false),[questions,setQuestions]=useState<Question[]>([]),[answers,setAnswers]=useState<Record<string,string>>({}),[passed,setPassed]=useState(false),[note,setNote]=useState(''),[busy,setBusy]=useState(false),[showVideo,setShowVideo]=useState(true);
  async function act(action:'questions'|'check') {
    setBusy(true);setNote('');
    try {
      const response=await fetch('/training/inventory-practice/questions',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({lesson,revision,action,acknowledged:ended,answers})});
      const data=await response.json();
      if(!response.ok) throw Error(data.error||'Unable to open questions.');
      if(action==='questions'){setWatched(true);setQuestions(data.questions);setShowVideo(false);}
      else {setPassed(data.passed===true);setNote(data.feedback);}
    }catch(e){setNote(e instanceof Error?e.message:'Unable to open questions.');}finally{setBusy(false);}
  }
  return <section>
    <p><strong>Watch → Check understanding → Practice → Feedback</strong></p>
    {showVideo&&<><h3>1. Watch the workflow</h3><LocalVideo lesson={lesson} revision={revision} title={title} onEnded={()=>setEnded(true)}/></>}
    {!watched&&<button type="button" disabled={!ended||busy} onClick={()=>act('questions')}>I finished watching — questions</button>}
    {watched&&!passed&&<><h3>2. Check understanding</h3><form onSubmit={e=>{e.preventDefault();act('check')}}>
      {questions.map(row=><fieldset key={row.id} style={{margin:'1rem 0',padding:'1rem'}}><legend>{row.question}</legend>{row.choices.map(choice=><label key={choice.id} style={{display:'flex',alignItems:'center',gap:10,minHeight:44}}><input type="radio" name={'question-'+row.id} checked={answers[row.id]===choice.id} onChange={()=>setAnswers({...answers,[row.id]:choice.id})}/>{choice.text}</label>)}</fieldset>)}
      <button disabled={busy||questions.some(row=>!answers[row.id])}>Check my answers</button>
    </form></>}
    <p role="status">{note}</p>
    {passed&&<><h3>3. Independent practice</h3>{practiceAvailable?<><p>Close the video and use the separate sample workflow. Your actual saved sample actions will be checked.</p><button type="button" onClick={onPractice}>Start practice</button></>:<p>This specific workflow does not yet have a verified independent simulator. Ask the trainer to observe actual sample work; the quiz is not a practical sign-off.</p>}</>}
    {watched&&<button type="button" onClick={()=>setShowVideo(v=>!v)}>{showVideo?'Close video':'Watch again'}</button>}
    <p>Viewing is self-acknowledged; this is a local lesson session and not a saved attendance or staff performance record.</p>
  </section>;
}
