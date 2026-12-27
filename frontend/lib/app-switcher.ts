export const appSwitcherEnabled = process.env.NEXT_PUBLIC_OPERATIONS_APP_SWITCHER_ENABLED === 'true'
  && process.env.NEXT_PUBLIC_TRAINING_MODE !== 'true';

export type AppShortcut = { app: string; label: string; href: string };
