'use client';

import Image from 'next/image';
import Link from 'next/link';
import { useState } from 'react';
import styles from './ReceptionTrainingGuide.module.css';

const questions = [
  {
    question: 'Where do you check the actual guest booking or balance?',
    choices: ['Beds24', 'The booking-sync time', 'The kitchen ticket count'],
    correct: 0,
    feedback: 'Use Beds24. The dashboard shows a booking-sync time, not the full booking list.',
  },
  {
    question: 'The Reception drawer shows expected cash. Is that cash already counted?',
    choices: ['Yes', 'No'],
    correct: 1,
    feedback: 'Expected cash is the ledger amount. Count and record cash using the approved cash procedure.',
  },
  {
    question: 'You marked an owner notice seen. Does that finish its checklist?',
    choices: ['Yes', 'No'],
    correct: 1,
    feedback: 'Mark seen only means you read it. Complete the checklist after doing the work.',
  },
] as const;

export function ReceptionTrainingGuide() {
  const [answers, setAnswers] = useState<Record<number, number>>({});
  return <section className="practice-start-here" data-testid="reception-training-guide">
    <div className={styles.guide}>
      <details>
        <summary><strong>Reception Command Center: quick lesson</strong></summary>
        <p>Learn the new read-only panels before your shift. These are made-up practice pictures, not live resort records.</p>
        <p><strong>Watch first (about 1 minute).</strong> The narrated video shows the live workflow using made-up practice details.</p>
        <video controls playsInline preload="metadata" poster="/training/reception/dashboard.jpg"
          className={styles.video} aria-label="Reception Command Center training video">
          <source src="/training/reception/quick-tutorial.webm" type="video/webm"/>
          Your device cannot play this video. Read the illustrated steps below.
        </video>
        <p>Review the steps, then answer the questions below.</p>
        <Image unoptimized loading="eager" src="/training/reception/dashboard.jpg" alt="Practice Reception dashboard: owner notice, rooms, My Shift, breakfast, daily transactions, departments and staff" width={1920} height={1080} className={styles.picture}/>
        <ol>
          <li>Sign in using your own account. Check your name at the top.</li>
          <li>Open <strong>From the Owner</strong>. Read the message. Mark seen is optional. Finish any checklist before marking it complete.</li>
          <li>Check Today&apos;s Tasks and Handover. Use My Work for the full task list.</li>
          <li>Rooms &amp; Guests shows the last linked booking sync, not all arrivals or guests. Use Beds24 for bookings and balances.</li>
          <li>Daily Transactions shows Reception drawer movements, not total sales or physical cash counted.</li>
          <li>Tap kitchen, café and bar ticket counts. Read the ticket status. Check the actual POS for the order when needed.</li>
          <li>Staff On Duty shows the published schedule and approved attendance records if available. It does not confirm someone is physically present.</li>
        </ol>
        <p><strong>Unavailable does not mean zero.</strong> Use the proper app to check missing information. The new breakfast, physical cash and Start/End Shift recording are not active yet; continue your usual approved procedure.</p>
        <div className={styles.examples}>
          <Image unoptimized loading="eager" src="/training/reception/owner-notice.jpg" alt="Practice owner notice with optional Mark seen, checklist and links" width={860} height={455} className={styles.picture}/>
          <Image unoptimized loading="eager" src="/training/reception/department-tickets.jpg" alt="Practice department drawer showing separate ticket counts for kitchen, café and bar" width={860} height={565} className={styles.picture}/>
        </div>
        <div className={styles.open}><Link href="/reception" className="practice-secondary">Open the practice dashboard →</Link></div>
        <p>The offline practice dashboard may show unavailable sources. Use the example pictures above to learn what the live panels mean. Never enter a real guest or transaction in practice.</p>
        <h3>Check your understanding</h3>
        {questions.map((q,i)=><fieldset key={q.question} className={styles.question}>
          <legend>{i+1}. {q.question}</legend>
          {q.choices.map((choice,j)=><label key={choice} className={styles.choice}>
            <input type="radio" name={'reception-training-question-'+i} checked={answers[i]===j} onChange={()=>setAnswers(old=>({...old,[i]:j}))}/> {choice}
          </label>)}
          {answers[i]!==undefined&&<p role="status">{answers[i]===q.correct?'Correct. ':'Try again. '}{q.feedback}</p>}
        </fieldset>)}
        <p>This quick check does not change your saved training results. Ask your supervisor to watch you use the practice dashboard.</p>
      </details>
    </div>
  </section>;
}
