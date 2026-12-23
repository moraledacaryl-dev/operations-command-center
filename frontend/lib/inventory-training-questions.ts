import 'server-only';
import { createHash } from 'node:crypto';

type Question = [string,string,string,string];
const byLesson: Record<string,Question[]> = {
 'counter:0':[
   ['A shelf has not been checked yet. What should you enter?','Leave its count blank until physically checked.','Enter zero so the list is complete.','Copy yesterday’s balance.'],
   ['You confirmed the carton shelf is empty. How do you record this?','Enter zero with the actual checked evidence.','Leave it blank.','Enter one carton just in case.']],
 'counter:1':[
   ['A carton is already opened. How do you record the remainder?','Measure what actually remains in the verified unit.','Count the opened carton as a full carton.','Count all cartons by estimating from memory.'],
   ['Two sealed packs have different label sizes. What should you do?','Apply each verified pack size separately.','Use one guessed size for both packs.','Record the number of packs as grams.']],
 'counter:2':[
   ['You counted while offline. What must you do after reconnecting?','Sync the saved observations and verify they were saved online.','Enter the counts again as new observations.','Assume reconnecting posted everything.'],
   ['A later sync records an observation from earlier. Which event represents the physical count?','The original checked time.','The reconnect time.','The time a manager opens the report.']],
 'receiver:0':[
   ['An approved PO expects six packs. One delivered pack is damaged. What happens?','Record accepted and rejected quantities separately against the approved PO.','Record all expected packs as accepted.','Start a second direct receipt for the damaged pack.'],
   ['Who may change purchase price during receiving?','Leave approved cost unchanged and escalate any price discrepancy.','Any staff member receiving stock.','Whoever can open the delivery screen.']],
 'receiver:1':[
   ['The screen loses connection after submitting delivery confirmation. What next?','Look for the existing receipt reference before retrying.','Create a replacement receipt immediately.','Record all goods a second time to be certain.'],
   ['A delivery includes a missing item. Which amount enters stock?','Only verified accepted quantity.','The total ordered quantity.','The delivered and missing amounts together.']],
 'cook:0':[
   ['Actual yield differs from the recipe estimate. What do you record?','Measured ingredient consumption and actual usable servings.','Only the estimated servings.','The larger amount so the stock looks better.'],
   ['Does saving a non-posting sample prep draft deduct inventory?','No; a reviewed posting decision is a separate step.','Yes, and duplicate drafts are harmless.','Only if the estimate was exactly right.']],
 'cook:1':[
   ['Your manager returns a prep draft to correct a mistake. What comes first?','Reopen the existing draft and check the source evidence.','Create another duplicate prep log.','Delete the rejected log and hide the correction history.'],
   ['You cannot verify the requested quantity. What do you do?','Escalate rather than inventing a replacement value.','Use a similar recipe to guess.','Mark the draft approved.']],
 'manager:0':[
   ['A source recipe is draft-only. Can you use this as the approved stock mapping?','No; check the approved version and explicitly verified links.','Yes, if the name sounds similar.','Yes, if the draft is newer.'],
   ['An ingredient has no verified stock item mapping. What happens?','Leave it unresolved and investigate.','Link the closest item automatically.','Deduct stock using the recipe title.']],
 'manager:1':[
   ['The options catalogue fails while reviewing a stock draft. What is safe?','Retry loading options without creating a replacement draft.','Post without seeing the options.','Duplicate the draft and try that one.'],
   ['An existing draft has been saved but a request times out. What next?','Verify the existing record before attempting another write.','Create a second new draft.','Assume nothing was saved.']],
 'reception:0':[
 ['What belongs on the reception screen?','Assigned delivery destination, item and remaining quantity.','All supplier prices and bank references.','Unassigned deliveries from every department.'],
 ['One bottle arrives damaged. What enters stock?','Only accepted quantities; record rejection separately.','Every delivered bottle.','The full ordered quantity.']],
 'reception:1':[
 ['What amount do you report for COD?','The amount actually paid, within authorization.','The authorized amount even if less was paid.','An estimated future payment.'],
 ['Payment differs from authorization. What is safe?','Record evidence and explain the discrepancy for review.','Report full amount without evidence.','Create a second payment report.']],
 'staff:0':[
 ['A staff purchase has not yet been paid. What do you report?','Unpaid, actual total, actual supplier and evidence.','Paid because a receipt exists.','Owner-ordered delivery.'],
 ['Does submission post cash or stock?','No, it awaits owner review.','Yes, both immediately.','Stock immediately, cash later.']],
 'housekeeping:0':[
 ['What belongs in room supplies usage?','Actual consumables used and required verified lot.','All reusable towels and linen.','Estimated standard room supplies.'],
 ['What happens when a cleaner saves usage?','Independent lead review is required before stock posting.','It immediately deducts inventory.','It pays the supplier.']],
 'housekeeping:1':[
 ['An unused item is physically returned after approval. What do you do?','Record a return amendment with evidence for review.','Edit the original posted record.','Ignore the returned quantity.'],
 ['Does a saved amendment change stock immediately?','No, approval must confirm the actual amendment.','Yes, regardless of review.','Only if the cleaner is finished.']],
 'lead:0':[
 ['Can a cleaner approve their own consumption record?','No, the authorized independent lead reviews actual facts.','Yes, any staff member can approve.','Yes, because the room is clean.'],
 ['An approval result is uncertain. What next?','Check/retry the same approval rather than create another usage.','Post another record.','Increase the quantity.']],
 'owner:0':[
 ['Does purchase approval automatically pay a supplier?','No, approval queues follow-up review.','Yes, it records a payment.','Yes, if there is a receipt.'],
 ['When can Inventory record actual stock?','Verify quantities and complete the separate staff purchase stock review.','As soon as the staff proposal is submitted.','When the supplier name is present.']],
 'owner:1':[
 ['What should you review before publishing a recipe change?','Current and proposed values, source evidence and review note.','Only recipe name.','The newest proposal regardless of evidence.'],
 ['Unverified changes should be…','Declined or held for evidence; approved version stays current.','Published immediately.','Copied into an unrelated recipe.']],
 'owner:2':[
 ['Who establishes expected items and assigned receiver?','Owner before the parcel arrives.','Reception creates an owner order from guesses.','Any unassigned staff.'],
 ['What does receiver need for prepaid deliveries?','Assigned item and quantity; private financial evidence stays owner-controlled.','Full purchase price, bank account and invoice.','No assigned item or quantity.']]

};
export function trainingQuestions(key: string, revision: string) {
  return (byLesson[key] || []).map(([question, correct, wrongA, wrongB], index) => {
    const choice = (text: string) => ({id: createHash('sha256').update(key+revision+index+text).digest('hex').slice(0,32),text});
    const choices = [correct,wrongA,wrongB].map(choice).sort((a,b) => a.id.localeCompare(b.id));
    return { public: {id:String(index),question,choices}, correct:choice(correct).id };
  });
}
