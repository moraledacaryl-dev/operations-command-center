import 'server-only';
import { lstat, readFile } from 'node:fs/promises';
import { join, isAbsolute } from 'node:path';
const staff=['counter','receiver','cook','procurement','reception','staff','housekeeping'];
const manager=['manager','lead'];
export async function inventoryTrainingRoles(){
 const state=process.env.TRAINING_STATE_DIR;
 const root=process.env.INVENTORY_TRAINING_MEDIA_ROOT??(state&&isAbsolute(state)?join(state,'approved-media'):undefined);
 const expected=process.env.HO_TRAINING_ROLE_GROUP;
 if(!root||!isAbsolute(root))return expected?[]:[...staff,...manager,'owner'];
 const path=join(root,'role-package.json');
 try{
  if((await lstat(root)).isSymbolicLink()||(await lstat(path)).isSymbolicLink())return [];
  const value=JSON.parse(await readFile(path,'utf-8'));
  if(Object.keys(value).length!==1||!['staff','manager'].includes(value.group)||(expected&&expected!==value.group))return [];
  return value.group==='staff'?staff:manager;
 }catch(error){return (error as NodeJS.ErrnoException).code==='ENOENT'&&!expected?[...staff,...manager,'owner']:[];}
}
