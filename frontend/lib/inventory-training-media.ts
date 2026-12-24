import 'server-only';
import { readFile, lstat } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { join, isAbsolute } from 'node:path';

type Entry = { approved: boolean; file: string; sha256: string };
export const lessonCounts: Record<string, number> = { counter: 5, receiver: 2, cook: 3, manager: 6, procurement: 1, reception: 3, staff: 2, housekeeping: 2, lead: 1, owner: 5 };
export async function approvedMedia() {
  // Native training launchers already supply their private local state root.
  // An explicit media override still wins; never search other user directories.
  const state = process.env.TRAINING_STATE_DIR;
  const root = process.env.INVENTORY_TRAINING_MEDIA_ROOT ?? (state && isAbsolute(state) ? join(state, "approved-media") : undefined);
  const result: Record<string, { revision: string; file: string }> = {};
  if (process.env.NEXT_PUBLIC_TRAINING_MODE !== 'true' || !root || !isAbsolute(root)) return result;
  try {
    const folder = await lstat(root);
    const manifest = join(root, 'manifest.json');
    if (!folder.isDirectory() || folder.isSymbolicLink() || (await lstat(manifest)).isSymbolicLink()) return result;
    const entries = JSON.parse(await readFile(manifest, 'utf-8')) as Record<string, Entry>;
    for (const [key, entry] of Object.entries(entries)) {
      const [role, step, extra] = key.split(':');
      if (extra || !Object.prototype.hasOwnProperty.call(lessonCounts, role) || !/^\d$/.test(step) || +step >= lessonCounts[role] ||
          !entry || entry.approved !== true || !/^[a-zA-Z0-9][a-zA-Z0-9_-]{0,95}\.mp4$/.test(entry.file) ||
          !/^[a-f0-9]{64}$/.test(entry.sha256)) continue;
      const file = join(root, entry.file);
      try {
        const info = await lstat(file);
        if (!info.isFile() || info.isSymbolicLink() || info.size === 0) continue;
        const digest = createHash('sha256').update(await readFile(file)).digest('hex');
        if (digest === entry.sha256) result[key] = { revision: digest, file };
      } catch { /* Missing or invalid entries are not published. */ }
    }
  } catch { /* No explicit approved local manifest. */ }
  return result;
}
