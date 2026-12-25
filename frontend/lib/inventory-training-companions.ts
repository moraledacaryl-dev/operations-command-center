import 'server-only';
import { readFile, lstat } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { join, isAbsolute } from 'node:path';

type Reference = {title:string;roles:string[];group:string;file:string;sha256:string;note:string};
const REFERENCES: Record<string,Reference> = {
  "ref-inv-00": {
    "title": "Set your first password (Inventory)",
    "roles": [
      "counter",
      "receiver",
      "cook",
      "procurement",
      "reception",
      "staff",
      "housekeeping"
    ],
    "group": "staff",
    "file": "HO-27-INV-00.mp4",
    "sha256": "27f0fc2301c30aeacd86e45dde6899a9649bff78f29f6023c0656ae31caac1cf",
    "note": "Extra video for your assigned role. Watching does not count as a passed lesson."
  },
  "ref-inv-23": {
    "title": "Send shelf notes for review (Inventory)",
    "roles": [
      "counter"
    ],
    "group": "staff",
    "file": "HO-31-INV-23.mp4",
    "sha256": "6043c7c4a19e95687178f5c9f6fd9059caf536e8fd66e0271d08994e89e77a43",
    "note": "Extra video for your assigned role. Watching does not count as a passed lesson."
  },
  "ref-inv-08": {
    "title": "Report missing or damaged items (Inventory)",
    "roles": [
      "receiver",
      "procurement"
    ],
    "group": "staff",
    "file": "HO-34-INV-08.mp4",
    "sha256": "35c3525d9ec167e4ed32783e28d66e0bcc54826ca9b0ef68b9df080b866d2935",
    "note": "Extra video for your assigned role. Watching does not count as a passed lesson."
  },
  "ref-inv-21": {
    "title": "Read a recipe offline (Inventory)",
    "roles": [
      "counter",
      "cook",
      "staff"
    ],
    "group": "staff",
    "file": "HO-36-INV-21.mp4",
    "sha256": "cd6e1ad780a532381b7fcce6d1eb25443fe3e86cf50ca00e804d29a92e410d40",
    "note": "Extra video for your assigned role. Watching does not count as a passed lesson."
  },
  "ref-inv-09": {
    "title": "Suggest a recipe change (Inventory)",
    "roles": [
      "counter",
      "cook",
      "staff"
    ],
    "group": "staff",
    "file": "HO-38-INV-09.mp4",
    "sha256": "cf7c11feff62193625df15fdbd23bf4e3d41870ffa152a36308b7522ddf5a794",
    "note": "Extra video for your assigned role. Watching does not count as a passed lesson."
  },
  "ref-inv-18": {
    "title": "Make a draft purchase order (Inventory)",
    "roles": [
      "procurement"
    ],
    "group": "staff",
    "file": "HO-40-INV-18.mp4",
    "sha256": "f16929b8f99f1dea74f7542b154b925fa05ed1469f046824ddcb0efec67eac84",
    "note": "Extra video for your assigned role. Watching does not count as a passed lesson."
  },
  "ref-cx-10": {
    "title": "Check that the guest has left (Operations)",
    "roles": [
      "reception"
    ],
    "group": "staff",
    "file": "HO-62-CX-10.mp4",
    "sha256": "2bd399554ff281423e8226ed784ded2360678e2c682babaa186f18ad22914333",
    "note": "Extra video for your assigned role. Watching does not count as a passed lesson."
  },
  "ref-cx-13": {
    "title": "Add only the extra items (Operations)",
    "roles": [
      "housekeeping"
    ],
    "group": "staff",
    "file": "HO-65-CX-13.mp4",
    "sha256": "79484b4bf29a517fb140f613aa01471eaaddb270bc961acbe0d02234e51d2248",
    "note": "Extra video for your assigned role. Watching does not count as a passed lesson."
  },
  "ref-cx-18": {
    "title": "Finish the fixes and ask for a room check (Operations)",
    "roles": [
      "housekeeping"
    ],
    "group": "staff",
    "file": "HO-69-CX-18.mp4",
    "sha256": "56f449eb15cef85f41aca0930f3d4a08e6aa34cc241c7c8be1a02a6bf2c6f20e",
    "note": "Extra video for your assigned role. Watching does not count as a passed lesson."
  },
  "ref-inv-request-practice": {
    "title": "Separate practice",
    "roles": [
      "reception",
      "staff"
    ],
    "group": "staff",
    "file": "HO-73-INV-REQUEST-PRACTICE.mp4",
    "sha256": "72e339dc63239fbf3ac5b21bb1398cc36f72547b4a8eb2bf32a438b15ae72690",
    "note": "Reference for the updated department request practice only, not a scored lesson."
  },
  "ref-inv-24": {
    "title": "Match an item and ask for a new count (Inventory)",
    "roles": [
      "manager"
    ],
    "group": "manager",
    "file": "HO-41-INV-24.mp4",
    "sha256": "a79c28e828a82c3af67d08da2f9f219efcab2e7664e32557e9869daf3f55432f",
    "note": "Extra video for your assigned role. Watching does not count as a passed lesson."
  },
  "ref-inv-15": {
    "title": "Move stock between stores (Inventory)",
    "roles": [
      "manager"
    ],
    "group": "manager",
    "file": "HO-42-INV-15.mp4",
    "sha256": "71252ccd8fe7a628e04fa07b95d8a43b57f1d518703cb4d7c027d17905517576",
    "note": "Extra video for your assigned role. Watching does not count as a passed lesson."
  },
  "ref-inv-22": {
    "title": "Receive stock without a purchase order (Inventory)",
    "roles": [
      "manager"
    ],
    "group": "manager",
    "file": "HO-45-INV-22.mp4",
    "sha256": "5e74c9816c20f08738013c3dfff12bd794162bbb01fe774a00bf5db66ca316a7",
    "note": "Extra video for your assigned role. Watching does not count as a passed lesson."
  },
  "ref-inv-17": {
    "title": "Check a request to buy supplies (Inventory)",
    "roles": [
      "manager"
    ],
    "group": "manager",
    "file": "HO-48-INV-17.mp4",
    "sha256": "b7b9920e737abfa2781719a481dbbcab04ee2f21e563d6817f6e161bec2ecb03",
    "note": "Extra video for your assigned role. Watching does not count as a passed lesson."
  },
  "ref-inv-19": {
    "title": "Approve a purchase order (Inventory)",
    "roles": [
      "manager"
    ],
    "group": "manager",
    "file": "HO-49-INV-19.mp4",
    "sha256": "77d8ee95774e0ed97488560c07c41ae7abf5ce3b3478db753f6b5d2722f92936",
    "note": "Extra video for your assigned role. Watching does not count as a passed lesson."
  },
  "ref-cx-14": {
    "title": "Check past reports (Operations)",
    "roles": [
      "lead"
    ],
    "group": "manager",
    "file": "HO-66-CX-14.mp4",
    "sha256": "b9fd95f15e041ec0479c81c64ec807093a3acd26cf3b7b2f45e161f8a6203cef",
    "note": "Extra video for your assigned role. Watching does not count as a passed lesson."
  },
  "ref-cx-19": {
    "title": "Check the room again (Operations)",
    "roles": [
      "lead"
    ],
    "group": "manager",
    "file": "HO-70-CX-19.mp4",
    "sha256": "f8907fb8e6dae677280c15e081f36ccf05126f401bbe5e9fee9aeb5a60121556",
    "note": "Extra video for your assigned role. Watching does not count as a passed lesson."
  }
};
export async function approvedCompanions() {
  const state=process.env.TRAINING_STATE_DIR;
  const root=process.env.INVENTORY_TRAINING_MEDIA_ROOT ?? (state && isAbsolute(state) ? join(state,"approved-media") : undefined);
  const result: Record<string,Reference & {path:string}>={};
  if(process.env.NEXT_PUBLIC_TRAINING_MODE!=='true'||!root||!isAbsolute(root))return result;
  try {
    const folder=await lstat(root),manifest=join(root,'companion-manifest.json');
    if(!folder.isDirectory()||folder.isSymbolicLink()||(await lstat(manifest)).isSymbolicLink())return result;
    const document=JSON.parse(await readFile(manifest,'utf-8'));
    if(!['staff','manager'].includes(document.group)||!document.entries||typeof document.entries!=='object'||Array.isArray(document.entries))return result;
    for(const [key, spec] of Object.entries(REFERENCES)){
      if(spec.group!==document.group)continue;
      const entry=document.entries[key];
      if(!entry||entry.approved!==true||entry.file!==spec.file||entry.sha256!==spec.sha256)continue;
      const path=join(root,spec.file);
      try{const info=await lstat(path);if(!info.isFile()||info.isSymbolicLink())continue;
        if(createHash('sha256').update(await readFile(path)).digest('hex')===spec.sha256)result[key]={...spec,path};
      }catch{/* missing or replaced */}
    }
  }catch{/* fail closed */}
  return result;
}
