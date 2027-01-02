'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { Icon, IconName } from '@/components/Icon';
import { InteractiveTraining } from '@/components/InteractiveTraining';
import { TrainingWorkflowCoach } from '@/components/TrainingWorkflowCoach';
import { FrontDeskRoomPractice } from '@/components/FrontDeskRoomPractice';
import { RoomArrivalPractice } from '@/components/RoomArrivalPractice';
import { DepartmentShiftPractice } from '@/components/DepartmentShiftPractice';
import { IndependentShiftChallenge } from '@/components/IndependentShiftChallenge';
import { api, Entity } from '@/lib/api';
import { TrainingStorageGate } from './TrainingStorageGate';
import { Capability, hasCapability } from '@/lib/capabilities';
import { useAppShortcuts } from '@/lib/use-app-shortcuts';
import { appSwitcherEnabled } from '@/lib/app-switcher';
import { APPS_RETURN, loginPath, passwordChangePath, workspaceReturnFromLocation } from '@/lib/auth-return';
import { canOpenReception, dashboardPathForUser, landingPathForUser, clearStoredUser, DEPARTMENT_CHANGE_EVENT, getCurrentDepartmentId, getStoredUser, setCurrentDepartmentId } from '@/lib/session';

type NavItem = { href: string; label: string; shortLabel?: string; icon: IconName; badge?: number; departmentId?: number };
type AdminNavItem = NavItem & { capability?: Capability; ownerOnly?: boolean };

const homeItems: NavItem[] = [
  { href: '/', label: 'Today', icon: 'home' },
  { href: '/my-work', label: 'My Work', shortLabel: 'My Work', icon: 'check' },
  { href: '/staff-supply-purchases', label: 'Supply purchases', icon: 'request' },
  { href: '/staff-guide', label: 'Staff Guide', icon: 'book' },
  { href: '/owner-notices', label: 'From the Owner', icon: 'bell' },
];

const workItems: NavItem[] = [
  { href: '/tasks', label: 'Tasks', icon: 'tasks' },
  { href: '/projects', label: 'Projects', icon: 'projects' },
  { href: '/requests', label: 'Requests', icon: 'request' },
];

const operationsItems: NavItem[] = [
  { href: '/guests', label: 'Guest Matters', shortLabel: 'Guests', icon: 'guests' },
  { href: '/fixes', label: 'Maintenance', icon: 'maintenance' },
  { href: '/rooms', label: 'Rooms', icon: 'rooms' },
  { href: '/housekeeping', label: 'Room Cleaning', icon: 'check' },
  { href: '/shift', label: 'Shift Handover', shortLabel: 'Handover', icon: 'shift' },
];

const decisionItems: NavItem[] = [
  { href: '/review', label: 'Review', icon: 'review' },
  { href: '/approvals', label: 'Approvals', icon: 'check' },
];

const activityItems: NavItem[] = [
  { href: '/notifications', label: 'Notifications', icon: 'bell' },
  { href: '/history', label: 'History', icon: 'history' },
];

const adminItems: AdminNavItem[] = [
  { href: '/admin/appearance', label: 'Appearance', shortLabel: 'Appearance', icon: 'palette', ownerOnly: true },
  { href: '/admin/delivery-access', label: 'Receive deliveries', shortLabel: 'Delivery access', icon: 'check', ownerOnly: true },
  { href: '/admin/users', label: 'People & Access', shortLabel: 'People', icon: 'guests', capability: 'manage_accounts' },
  { href: '/admin/approve', label: 'Approval Administration', shortLabel: 'Approvals', icon: 'check', capability: 'manage_approvals' },
  { href: '/admin/health', label: 'App status', shortLabel: 'Status', icon: 'health', capability: 'view_system_health' },
];

const connectedApps = [
  ['Staff & Payroll', process.env.NEXT_PUBLIC_STAFF_PAYROLL_APP_URL],
  ['POS', process.env.NEXT_PUBLIC_POS_APP_URL],
  ['Accounting', process.env.NEXT_PUBLIC_ACCOUNTING_APP_URL],
].filter((item): item is [string, string] => Boolean(item[1]));

function SignInRequired({next}: {next?: string | null}) {
  return (
    <main className="login-screen">
      <section className="login-card">
        <div className="logo big">HO</div>
        <p className="eyebrow">Hidden Oasis Operations</p>
        <h1>Sign in to continue</h1>
        <Link className="btn" href={loginPath(next)}>Open sign in</Link>
      </section>
    </main>
  );
}

function isActivePath(path: string, href: string) {
  if (href === '/') return path === '/';
  if (href === '/posts') return path === '/posts';
  return path === href || path.startsWith(`${href}/`);
}

function NavLink({ item, path, onNavigate, activeOverride }: { item: NavItem; path: string; onNavigate?: () => void; activeOverride?: boolean }) {
  const active = activeOverride ?? isActivePath(path, item.href);
  return <Link className={`ops-nav-link${active ? ' active' : ''}`} href={item.href} onClick={onNavigate} aria-current={active ? 'page' : undefined} title={item.label} aria-label={item.label}>
    <Icon name={item.icon} /><span className="ops-nav-copy">{item.label}</span>
    {item.badge ? <span className="ops-badge" aria-label={`${item.badge} unread`}>{item.badge > 99 ? '99+' : item.badge}</span> : null}
  </Link>;
}

function NavGroup({ label, icon, items, path, onNavigate, onExpand }: { label: string; icon: IconName; items: NavItem[]; path: string; onNavigate: () => void; onExpand: () => void }) {
  const active = items.some(item => isActivePath(path, item.href));
  const [open, setOpen] = useState(active);
  useEffect(() => { if (active) setOpen(true); }, [active]);
  return <details className={`ops-nav-group${active ? ' has-active' : ''}`} open={open} onToggle={event => setOpen(event.currentTarget.open)}>
    <summary title={label} aria-label={label} onClick={onExpand}><Icon name={icon} /><span className="ops-nav-copy">{label}</span><Icon className="ops-chevron" name="down" /></summary>
    <div className="ops-subnav">{items.map(item => <NavLink key={item.href} item={item} path={path} onNavigate={onNavigate} />)}</div>
  </details>;
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const isReception = path === '/reception';
  const [user, setUser] = useState<Entity | null>(null);
  const [deptId, setDeptId] = useState<number | null>(null);
  const [allDepartments, setAllDepartments] = useState<Entity[]>([]);
  const canSeeAllDepartments = Boolean(user && hasCapability(user, 'view_all_operations'));
  const [mobileOpen, setMobileOpen] = useState(false);
  const [compact, setCompact] = useState(false);
  const sidebarRef = useRef<HTMLElement>(null);
  const menuRef = useRef<HTMLButtonElement>(null);
  const [signingOut, setSigningOut] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);
  const [canReceive,setCanReceive]=useState(false);
  const [canRequestStock,setCanRequestStock]=useState(false);
  useEffect(()=>{if(isReception||!user?.id||isNaN(Number(user.id))){setCanRequestStock(false);return;}let stale=false;const refresh=()=>api.stockRequestAccess().then(x=>{if(!stale)setCanRequestStock(x.enabled)}).catch(()=>{if(!stale)setCanRequestStock(false)});void refresh();window.addEventListener('focus',refresh);return()=>{stale=true;window.removeEventListener('focus',refresh)}},[user?.id,path,isReception]);
  useEffect(()=>{if(isReception||!user?.id||isNaN(Number(user.id))){setCanReceive(false);return;}let stale=false;const refresh=()=>api.deliveryGrant().then(()=>{if(!stale)setCanReceive(true)}).catch(()=>{if(!stale)setCanReceive(false)});void refresh();window.addEventListener('focus',refresh);return()=>{stale=true;window.removeEventListener('focus',refresh);};},[user?.id,path,isReception]);
  useEffect(() => { try { setCompact(localStorage.getItem('ops-sidebar-compact') === 'true'); } catch { /* Storage is optional. */ } }, []);
  const isLogin = path === '/login' || path === '/change-password';
  const shortcutAccount = isLogin || isReception || path === APPS_RETURN || user?.must_change_password ? undefined : user?.id;
  const {links: appLinks} = useAppShortcuts(shortcutAccount, true);
  // The Apps page loads its own links. Keep its breadcrumb and active item
  // while the server checks the session, without a second request.
  const showApps = appSwitcherEnabled && (path === APPS_RETURN || Boolean(appLinks?.length));
  const trainingMode = process.env.NEXT_PUBLIC_TRAINING_MODE === 'true';
  // Preserve the exact existing visibility grants; Dashboard does not grant Reception access.
  const canOpenReceptionNav = canSeeAllDepartments || user?.departments?.some((department: Entity) => department.name === 'Front Desk');
  const dashboardHref = !trainingMode && user ? dashboardPathForUser(user, deptId) : '/';
  const dashboardItem: NavItem = trainingMode ? homeItems[0] : { href: dashboardHref, label: 'Dashboard', icon: 'home' };
  const receptionNav: NavItem[] = [
    ...(canOpenReceptionNav && (trainingMode || dashboardHref !== '/reception') ? [{ href: '/reception', label: trainingMode ? 'Dashboard' : 'Front Desk', icon: 'rooms' as const }] : []),
    ...(canReceive ? [{ href: '/expected-deliveries', label: 'Expected deliveries', icon: 'check' as const }] : []),
  ];
  // Today is a distinct existing summary for department staff. Owners' Dashboard
  // already opens the same '/' page, so do not create two links to one route.
  const todayNavigation: NavItem[] = !trainingMode && dashboardHref !== '/' ? [homeItems[0]] : [];
  const homeNavigationItems: NavItem[] = [...(trainingMode ? [{href:'/training',label:'Hands-on Training',icon:'check' as const}] : []), dashboardItem, ...todayNavigation, homeItems[1], ...receptionNav, ...(canRequestStock?[{href:"/stock-requests",label:"Request stock",icon:"request" as const}]:[]), ...homeItems.slice(2), ...(showApps ? [{ href: APPS_RETURN, label: 'Apps', icon: 'external' as const }] : [])];
  const isKnownRoute = ['/', '/reception', '/owner-notices', '/account', '/tasks', '/departments', '/projects', '/review', '/requests', '/shift', '/guests', '/fixes', '/rooms', '/housekeeping', '/expected-deliveries', '/stock-requests', '/staff-supply-purchases', '/bar', '/posts', '/history', '/notifications', '/approvals', '/approve', '/my-work', '/staff-guide', '/admin', ...(trainingMode ? ['/training'] : []), ...(appSwitcherEnabled ? [APPS_RETURN] : [])].some(route => route === '/' ? path === '/' : path === route || path.startsWith(`${route}/`));

  useEffect(() => {
    const stored = getStoredUser();
    if ((path === '/reception' || (appSwitcherEnabled && path === APPS_RETURN)) && !stored) router.replace(loginPath(path));
    if (path === '/reception' && stored && (trainingMode || !stored.must_change_password) && !canOpenReception(stored)) {
      router.replace(landingPathForUser(stored));
    }
    if (path === '/training' && trainingMode && !stored) router.replace('/login?next=/training');
    if (!trainingMode && stored?.must_change_password && path !== '/change-password' && path !== '/login') router.replace(passwordChangePath(workspaceReturnFromLocation(path)));
    setUser(stored);
    setDeptId(getCurrentDepartmentId(stored));
    setMobileOpen(false);
  }, [path, router, trainingMode]);

  useEffect(() => {
    if (!canSeeAllDepartments) { setAllDepartments([]); return; }
    let cancelled = false;
    api.meta().then(meta => { if (!cancelled) setAllDepartments(meta.departments || []); })
      .catch(() => { if (!cancelled) setAllDepartments([]); });
    return () => { cancelled = true; };
  }, [user?.id, canSeeAllDepartments]);

  useEffect(() => {
    if (isReception || !user || (user.must_change_password && !trainingMode)) { setUnreadCount(0); return; }
    let cancelled = false;
    const refresh = () => { if (document.visibilityState !== 'visible') return; return api.notifications({ unread_only: true, limit: 1 }).then(page => { if (!cancelled) setUnreadCount(Number(page.unread_count || 0)); }).catch(() => undefined); };
    void refresh();
    const timer = window.setInterval(refresh, 10_000);
    window.addEventListener('focus', refresh);
    window.addEventListener('notifications-changed', refresh);
    return () => { cancelled = true; window.clearInterval(timer); window.removeEventListener('focus', refresh); window.removeEventListener('notifications-changed', refresh); };
  }, [path, user, trainingMode, isReception]);

  useEffect(() => {
    function syncDepartment() { setDeptId(getCurrentDepartmentId(getStoredUser())); }
    window.addEventListener(DEPARTMENT_CHANGE_EVENT, syncDepartment);
    window.addEventListener('storage', syncDepartment);
    return () => {
      window.removeEventListener(DEPARTMENT_CHANGE_EVENT, syncDepartment);
      window.removeEventListener('storage', syncDepartment);
    };
  }, []);

  useEffect(() => {
    if (!mobileOpen) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const previousFocus = document.activeElement as HTMLElement | null;
    const focusFrame = requestAnimationFrame(() => {
      // The desktop brand row is intentionally hidden in the mobile overlay.
      // Focus the first *visible* drawer control rather than a hidden link.
      const firstVisible = Array.from(
        sidebarRef.current?.querySelectorAll<HTMLElement>('a, button, select, summary') || [],
      ).find(node => node.getClientRects().length > 0 && !node.hasAttribute('disabled'));
      firstVisible?.focus();
    });
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMobileOpen(false);
      if (event.key !== 'Tab') return;
      const controls = Array.from(sidebarRef.current?.querySelectorAll<HTMLElement>('a, button, select, summary') || []).filter(node => node.getClientRects().length && !node.hasAttribute('disabled'));
      const first = controls[0], last = controls[controls.length - 1];
      if (!sidebarRef.current?.contains(document.activeElement)) { event.preventDefault(); first?.focus(); }
      else if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.body.style.overflow = previous;
      cancelAnimationFrame(focusFrame);
      previousFocus?.focus();
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [mobileOpen]);

  const deptOptions = user?.departments || [];
  const workspaceOptions = [...deptOptions, ...allDepartments.filter(department =>
    !deptOptions.some((member: Entity) => Number(member.id) === Number(department.id)))];
  const currentDept = workspaceOptions.find((d: Entity) => Number(d.id) === Number(deptId)) || deptOptions[0];
  const fixedMarketingWorkspace = path.startsWith('/posts');
  const workspaceName = fixedMarketingWorkspace ? 'Marketing' : currentDept?.name || 'Hidden Oasis';
  const role = String(user?.role || '').toLowerCase();
  const visibleAdminItems = adminItems.filter(item => (!item.ownerOnly || role === 'owner') && (!item.capability || hasCapability(user, item.capability)));
  const canOpenMarketing = hasCapability(user, 'view_all_operations') || deptOptions.some((department: Entity) => String(department.name || '').toLowerCase().includes('marketing'));
  const contentItems: NavItem[] = canOpenMarketing ? [
    { href: '/posts', label: 'Marketing', icon: 'marketing' },
    { href: '/posts/editor', label: 'Edit image', shortLabel: 'Studio', icon: 'edit' },
  ] : [];
  const teamItems: NavItem[] = workspaceOptions.flatMap((department: Entity) => {
    const name = String(department.name || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
    if (!['bar', 'cafe', 'kitchen'].includes(name)) return [];
    const href = name === 'bar' ? '/bar' : `/departments?dept=${Number(department.id)}`;
    if (!trainingMode && href === dashboardHref) return [];
    return [{ href,
      label: name === 'cafe' ? 'Café' : name === 'kitchen' ? 'Kitchen' : 'Bar',
      icon: 'guests' as const, departmentId: Number(department.id) }];
  });
  if (hasCapability(user, 'view_all_operations') && !teamItems.some(item => item.label === 'Bar')) {
    teamItems.push({ href: '/bar', label: 'Bar', icon: 'guests' });
  }
  const propertyItems = operationsItems.filter(item =>
    item.href !== '/fixes' && (item.href !== '/housekeeping' ||
      ['owner', 'admin', 'manager'].includes(role) || deptOptions.some((d: Entity) =>
        ['Front Desk', 'Housekeeping'].includes(String(d.name)) )));
  const peopleItems: NavItem[] = [{ href: '/departments', label: 'Departments', icon: 'guests' }];
  const closeMobile = () => setMobileOpen(false);

  function changeDept(value: string): boolean {
    const id = Number(value);
    if (!Number.isSafeInteger(id) || id < 1 || !workspaceOptions.some((department: Entity) => Number(department.id) === id) || Number(currentDept?.id) === id) return false;
    // Switching departments remounts the current workspace. Other pages can
    // contain unsaved task, purchase, account, or editor input; never silently
    // discard it. The two read-only overview routes need no interruption.
    if (!trainingMode && path !== '/' && path !== '/departments' &&
        !window.confirm('Switch workspace? Unsaved changes on this page will be lost.')) return false;
    setCurrentDepartmentId(id);
    if (!trainingMode && user && !['owner', 'admin', 'manager'].includes(String(user.role).toLowerCase())) {
      router.push(dashboardPathForUser(user, id));
    } else if (path.startsWith('/departments')) router.push(`/departments?dept=${id}`);
    return true;
  }

  async function logout() {
    if (signingOut) return;
    setSigningOut(true);
    try { await api.logout(); }
    finally {
      clearStoredUser();
      setUser(null);
      setMobileOpen(false);
      setSigningOut(false);
      router.replace('/login');
    }
  }

  if (isLogin) return <>{children}</>;
  if (user?.must_change_password && !trainingMode) return null;
  if (!isKnownRoute) return <>{children}</>;
  if (!user) return <SignInRequired next={workspaceReturnFromLocation(path)} />;
  if (isReception) return <div id="operations-app-root" className="ops-reception-root">
    {trainingMode && <div className="ops-demo-banner" role="note" aria-label="Practice only"><strong>PRACTICE ONLY</strong> · Use made-up guest details</div>}
    <TrainingPracticeBoundary enabled={trainingMode} user={user}>{children}</TrainingPracticeBoundary>
  </div>;

  const allNavItems = [...homeNavigationItems, ...teamItems, ...workItems, ...operationsItems, ...decisionItems, ...contentItems, ...peopleItems, ...activityItems, ...visibleAdminItems];
  const dashboardActive = dashboardHref.startsWith('/departments?dept=') ? path === '/departments' && dashboardHref === `/departments?dept=${deptId}` : isActivePath(path, dashboardHref);
  const currentTeam = path === '/departments' ? teamItems.find(item => item.href !== '/bar' && item.departmentId === deptId) : undefined;
  const currentPage = path==='/expected-deliveries' ? 'Expected deliveries' : path==='/staff-supply-purchases' ? 'Supply purchases' : (!trainingMode && dashboardActive ? 'Dashboard' : undefined) || currentTeam?.label || [...allNavItems].sort((a, b) => b.href.length - a.href.length).find(item => isActivePath(path, item.href))?.label || 'Account';
  function toggleCompact() {
    const next = !compact;
    setCompact(next);
    try { localStorage.setItem('ops-sidebar-compact', String(next)); } catch { /* Storage is optional. */ }
  }
  const expand = () => { if (compact) { setCompact(false); try { localStorage.setItem('ops-sidebar-compact', 'false'); } catch { /* Storage is optional. */ } } };

  return (
    <div id="operations-app-root" className={`app ops-app${compact ? ' ops-compact' : ''}`}>
      <a className="ops-skip" href="#workspace-main">Skip to content</a>
      <header className="mobile-header">
        <Link className="ops-brand" href={dashboardHref}><span className="ops-mark"><Icon name="leaf" /></span><span><strong>Hidden Oasis</strong><small>Operations</small></span></Link>
        <button ref={menuRef} className="ops-icon-button" type="button" aria-label={mobileOpen ? 'Close navigation' : 'Open navigation'} aria-expanded={mobileOpen} aria-controls="mobile-sidebar" onClick={() => setMobileOpen(open => !open)}><Icon name={mobileOpen ? 'close' : 'menu'} /></button>
      </header>
      {mobileOpen && <button className="sidebar-scrim" aria-label="Close navigation" onClick={closeMobile} />}
      <aside ref={sidebarRef} id="mobile-sidebar" className={`sidebar ops-sidebar ${mobileOpen ? 'open' : ''}`} aria-label="Workspace navigation">
        <div className="ops-brand-row"><Link className="ops-brand" href={dashboardHref} aria-label="Hidden Oasis Operations" onClick={closeMobile}><span className="ops-mark"><Icon name="leaf" /></span><span className="ops-brand-copy"><strong>Hidden Oasis</strong><small>Operations</small></span></Link><button className="ops-mobile-close ops-icon-button" aria-label="Close navigation" onClick={closeMobile}><Icon name="close" /></button></div>
        <div className="ops-workspace-picker">
          {fixedMarketingWorkspace ? <span><span className="ops-status-dot" />Marketing workspace</span> : workspaceOptions.length > 1 ? <label><span>Workspace</span><select aria-label="Workspace" title={workspaceName} value={currentDept?.id || ''} onChange={e => { if (!changeDept(e.target.value)) e.currentTarget.value = String(currentDept?.id || ''); }}>{workspaceOptions.map((dept: Entity) => <option key={dept.id} value={dept.id}>{dept.name}</option>)}</select></label> : <span><span className="ops-status-dot" /><span className="ops-workspace-name" title={workspaceName}>{workspaceName}</span></span>}
        </div>
        <nav className="ops-nav" aria-label="Main navigation">
          {homeNavigationItems.map(item => <NavLink key={item.href} item={item} path={path} onNavigate={closeMobile} activeOverride={item === dashboardItem ? dashboardActive : undefined} />)}
          <NavLink item={decisionItems[0]} path={path} onNavigate={closeMobile} />
          <span className="ops-nav-label">Workspace</span>
          {teamItems.map(item => <NavLink key={item.href} item={item} path={path} onNavigate={closeMobile}
            activeOverride={item.href === '/bar' ? undefined : path === '/departments' && item.departmentId === deptId} />)}
          {workItems.map(item => <NavLink key={item.href} item={item} path={path} onNavigate={closeMobile} />)}
          <NavLink item={operationsItems[1]} path={path} onNavigate={closeMobile} />
          <NavGroup label="Property" icon="rooms" items={propertyItems} path={path} onNavigate={closeMobile} onExpand={expand} />
          {contentItems.length ? <NavGroup label="Marketing" icon="marketing" items={contentItems} path={path} onNavigate={closeMobile} onExpand={expand} /> : null}
          <NavLink item={peopleItems[0]} path={path} onNavigate={closeMobile} activeOverride={path === '/departments' && (currentTeam || (!trainingMode && dashboardActive)) ? false : undefined} />
          <NavGroup label="Activity" icon="history" items={[decisionItems[1], ...activityItems.map(item => item.href === '/notifications' ? { ...item, badge: unreadCount } : item)]} path={path} onNavigate={closeMobile} onExpand={expand} />
          {visibleAdminItems.length ? <NavGroup label="Administration" icon="settings" items={visibleAdminItems} path={path} onNavigate={closeMobile} onExpand={expand} /> : null}
          {connectedApps.length > 0 ? <details className="ops-nav-group"><summary title="Connected apps" onClick={expand}><Icon name="external" /><span className="ops-nav-copy">Connected apps</span><Icon className="ops-chevron" name="down" /></summary><div className="ops-subnav">{connectedApps.map(([label, href]) => <a className="ops-nav-link" href={href} key={label} rel="noreferrer" target="_blank"><Icon name="external" /><span>{label}</span></a>)}</div></details> : null}
        </nav>
        <div className="ops-profile"><Link href="/account" onClick={closeMobile} title="Your account" aria-label="Your account"><span className="ops-avatar">{String(user.name || 'U').slice(0, 1).toUpperCase()}</span><span className="ops-profile-copy"><strong title={user.name || 'User'}>{user.name || 'User'}</strong><small title={String(user.role || '')}>{user.role}</small></span></Link><button className="ops-icon-button" title="Sign out" aria-label="Sign out" disabled={signingOut} onClick={logout}><Icon name="logout" /></button></div>
      </aside>
      <div className="ops-stage">
        <header className="ops-topbar"><div className="ops-breadcrumb"><button className="ops-icon-button ops-collapse" type="button" aria-label={compact ? 'Expand sidebar' : 'Collapse sidebar'} aria-expanded={!compact} aria-controls="mobile-sidebar" onClick={toggleCompact}><Icon name="panel" /></button><span className="ops-breadcrumb-workspace" title={workspaceName}>{workspaceName}</span><span aria-hidden="true">/</span><strong>{currentPage}</strong></div><Link className="ops-icon-button ops-notifications" href="/notifications" aria-label={`Notifications${unreadCount ? `, ${unreadCount} unread` : ''}`}><Icon name="bell" />{unreadCount > 0 && <span className="ops-unread-dot" />}</Link></header>
        {process.env.NEXT_PUBLIC_TRAINING_MODE === 'true' ? <div className="ops-demo-banner" role="note" aria-label="Practice only"><strong>PRACTICE ONLY</strong> · Use made-up guest details</div> : process.env.NEXT_PUBLIC_DEMO_PREVIEW === 'true' ? <div className="ops-demo-banner"><span>Demo workspace</span> Sample data</div> : null}
        <TrainingPracticeBoundary enabled={trainingMode} user={user}>
        {trainingMode ? <TrainingWorkflowCoach user={user} path={path} /> : null}
        {trainingMode ? <FrontDeskRoomPractice user={user} path={path} /> : null}
        {trainingMode ? <RoomArrivalPractice user={user} path={path} /> : null}
        {trainingMode ? <DepartmentShiftPractice user={user} path={path} /> : null}
        {/* All training instructions stay above the real work page. */}
        {trainingMode ? <InteractiveTraining user={user} path={path} /> : null}
        <main id="workspace-main" tabIndex={-1} className="main" key={deptId ?? 'no-department'}>
          {trainingMode ? <IndependentShiftChallenge user={user} path={path} /> : null}
          {children}
        </main>
        </TrainingPracticeBoundary>
      </div>
      <nav className="mobile-bottom-nav" aria-label="Quick navigation">
        {(trainingMode ? [homeNavigationItems[0], homeNavigationItems[1], workItems[0], decisionItems[0]] : [dashboardItem, homeItems[1], workItems[0], decisionItems[0]]).map(item => <NavLink key={item.href} item={item} path={path} onNavigate={closeMobile} activeOverride={item === dashboardItem ? dashboardActive : undefined} />)}
        <button type="button" aria-label="Open all navigation" onClick={() => setMobileOpen(true)}><Icon name="menu" /><small>More</small></button>
      </nav>
    </div>
  );
}

function TrainingPracticeBoundary({enabled,user,children}:{enabled:boolean;user:Entity;children:React.ReactNode}) {
  return enabled ? <TrainingStorageGate user={user}>{children}</TrainingStorageGate> : children;
}
