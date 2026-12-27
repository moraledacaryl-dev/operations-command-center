// Allowlist only these exact workflow destinations. Public build switches
// control visibility, not permission; the destination always authorizes.
export function receptionShortcuts(flags: { breakfast?: string; tickets?: string; accounting?: string }) {
  return {
    breakfast: flags.breakfast === 'true' ? 'https://pos.hiddenoasis.app/breakfast' : undefined,
    tickets: flags.tickets === 'true' ? 'https://pos.hiddenoasis.app/kitchen?view=active' : undefined,
    accounting: flags.accounting === 'true' ? 'https://accounting.hiddenoasis.app/reception-transactions' : undefined,
  };
}
