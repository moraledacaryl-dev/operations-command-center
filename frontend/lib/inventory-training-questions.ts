import 'server-only';
import { createHash } from 'node:crypto';

type Question = [string,string,string,string];
const byLesson: Record<string,Question[]> = {
 'staff:1':[
 ['You need more soap. Do you enter the price or approve a purchase?','No. Select your assigned store, item and quantity; send the request.','Yes, make a purchase order yourself.','Yes, enter a guessed unit price.'],
 ['Can you choose an item tagged only to another team?','No. Choose your team’s approved items, including shared supplies. If missing, ask the manager.','Yes, enter a different item name.','Yes, borrow the Reception account.'],
 ['Does Send request add supplies to stock?','No. A manager checks the request first; receiving actual stock is separate.','Yes, stock increases immediately.','Yes, if you also typed a note.']],
 'owner:4':[
 ['A staff member requests soap for Housekeeping. Does approving create a receipt or payment?','No; review the need, store and quantities. Ordering, receiving and payment are separate.','Yes; approve to add stock now.','Yes; approve to pay automatically.'],
 ['A staff member cannot open Request stock. What do you do?','Check the named account’s request permission, team and store. Operations Request stock is not general Inventory access.','Share the owner login.','Tell them to enter a price in Operations.']],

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
   ['You used less salt than the recipe plan, but all other amounts stayed the same. What do you do?','Turn off Keep proportions, edit salt and enter actual servings.','Change the entire recipe automatically.','Enter only the planned servings.'],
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
 'reception:2':[
 ['Which items can Reception request?','With an explicit Request stock grant, approved supplies for any team within the assigned store and scope.','Any unapproved item or invented item.','Only housekeeping items.'],
 ['A needed item is missing. What do you do?','Ask the manager to add or classify it.','Invent a name and price.','Use a stock count to add it.']],
 'staff:0':[
 ['A staff purchase has not yet been paid. What do you report?','Unpaid, actual total, actual supplier and evidence.','Paid because a receipt exists.','Owner-ordered delivery.'],
 ['Does submission post cash or stock?','No, it awaits owner review.','Yes, both immediately.','Stock immediately, cash later.']],
 'housekeeping:0':[
 ['What belongs in room supplies usage?','Actual consumables used and required verified lot.','All reusable towels and linen.','Estimated standard room supplies.'],
 ['What happens when the cleaner confirms the supplies used?','The report records actual usage and updates stock once.','Wait for routine lead approval.','The supplier is paid.']],
 'housekeeping:1':[
 ['An unused item is physically returned after approval. What do you do?','Record a return amendment with evidence for review.','Edit the original posted record.','Ignore the returned quantity.'],
 ['Does a return report change stock before the owner approves?','No, the owner reviews the actual return.','Yes, every time.','Only if the cleaner is finished.']],
 'lead:0':[
 ['The cleaner has already confirmed supplies used. What should the lead do?','Inspect the room and check the report; do not record usage twice.','Approve and deduct the same supplies again.','Enter estimated quantities.'],
 ['If the usage report looks wrong, what should you do?','Check the report and ask for a correction; do not create another usage.','Record the same supplies again.','Increase the quantity.']],
 'owner:0':[
 ['Does purchase approval automatically pay a supplier?','No, approval queues follow-up review.','Yes, it records a payment.','Yes, if there is a receipt.'],
 ['When can Inventory record actual stock?','Verify quantities and complete the separate staff purchase stock review.','As soon as the staff proposal is submitted.','When the supplier name is present.']],
 'owner:1':[
 ['What should you review before publishing a recipe change?','Current and proposed values, source evidence and review note.','Only recipe name.','The newest proposal regardless of evidence.'],
 ['Unverified changes should be…','Declined or held for evidence; approved version stays current.','Published immediately.','Copied into an unrelated recipe.']],
 'owner:2':[
 ['Who establishes expected items and assigned receiver?','Owner before the parcel arrives.','Reception creates an owner order from guesses.','Any unassigned staff.'],
 ['What does receiver need for prepaid deliveries?','Assigned item and quantity; private financial evidence stays owner-controlled.','Full purchase price, bank account and invoice.','No assigned item or quantity.']]
,
 'counter:3':[
 ['How do you count a liquid in sealed and opened packs?','Use the label volume of sealed packs and actual measured mL or L for opened packs.','Guess the volume from its weight.','Count opened packs as full.'],
 ['If a weighing conversion is missing, what should you do?','Record the actual measurement and ask the supervisor. Staff never enter or guess density.','Enter any density that seems close.','Assume grams equal milliliters.']],
 'counter:4':[
 ['When may you submit the count?','Only after all assigned quantities are physically checked and saved.','As soon as some lines are saved.','After copying expected stock.'],
 ['May a counter approve their own count or see its expected value?','No, independent approval reviews differences; blind expected quantities remain hidden.','Yes, if the count looks correct.','Yes, when the room is busy.']],
 'manager:2':[
 ['What should a manager compare in prep review?','Actual usable yield, measured ingredients, location and lot evidence with the estimate.','Estimated recipe alone.','Only the name of the person who cooked.'],
 ['Does opening a production draft after review deduct stock?','No, actual stock posting is a separate validated action.','Yes, directly.','Only when a draft has a batch name.']],
 'manager:3':[
 ['How should damaged stock be recorded?','Use the authorized waste/adjustment process against the affected item, location and lot.','Receive it again as a new delivery.','Delete its original receipt.'],
 ['What happens after an approved write-off is posted?','Inventory decreases by the verified affected quantity once.','The quantity remains unchanged.','The same quantity should be written off again.']],
 'manager:4':[
 ['Who should review a submitted count?','An authorized independent approver, not the counter who created it.','The same counter automatically.','Any staff member who sees it.'],
 ['What does verified count approval and posting create?','An immutable stock adjustment for the verified difference, once.','A new count with expected values changed.','A second copy of the complete stock count.']],
 'procurement:0':[
 ['Is a replenishment suggestion permission to purchase?','No, check the actual need and submit a requisition for approval.','Yes, order immediately.','Yes, pay from petty cash first.'],
 ['Who should approve a purchase request?','A different authorized approver; sourcing and PO/payment are separate.','The staff member who created it.','Any receiver when goods arrive.']],
 'cook:2':[
 ['Which tutorials can staff view?','Active lessons assigned to their own named account.','Everyone’s lessons and progress.','Any unapproved owner preview.'],
 ['Does skipping forward count as observed viewing?','No; required watched portion is tracked and understanding requires a separate check.','Yes, reaching the last second is enough.','Yes, if the lesson is open in the background.']],
 'owner:3':[
 ['When should a tutorial be published?','Only after owner review; assign it to appropriate named staff.','Before verifying its content.','To shared logins and all staff by default.'],
 ['What does 0% observed playback mean?','No observed playback yet; even completion is not proof of understanding.','Staff passed the lesson.','Staff watched but the trainer does not need to check.']]
,
 'manager:5':[
 ['An item was actually used from stock. Which movement is appropriate?','An authorized issue against the exact source, item and actual positive quantity.','A receipt to replace the used item.','A count adjustment that hides usage.'],
 ['What should you do after confirming a movement?','Verify the actual resulting balance and transaction history; do not repeat it.','Record another movement to be certain.','Use stock already reserved for another task.']]

};
export function trainingQuestions(key: string, revision: string) {
  return (byLesson[key] || []).map(([question, correct, wrongA, wrongB], index) => {
    const choice = (text: string) => ({id: createHash('sha256').update(key+revision+index+text).digest('hex').slice(0,32),text});
    const choices = [correct,wrongA,wrongB].map(choice).sort((a,b) => a.id.localeCompare(b.id));
    return { public: {id:String(index),question,choices}, correct:choice(correct).id };
  });
}
