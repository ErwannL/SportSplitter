import clsx from "clsx";
import {
  ArrowLeftToLine, Check, CircleHelp, CloudOff, GraduationCap, Home, MapPin, Moon, PanelLeftClose, PanelLeftOpen, ShieldCheck, SlidersHorizontal, Sun,
  Undo2, UsersRound, Volleyball,
} from "lucide-react";
import type { ReactNode } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../auth";
import { readiness } from "../lib/readiness";
import { canEditRules, usePrefs, useT } from "../prefs";
import { useStore } from "../store";
import { Flag } from "./Flag";
import { HeaderCredits } from "./HeaderCredits";
import { inIframe } from "../lib/embedded";
import { STEPS, type StepKey } from "../lib/steps";
import { Logo, LogoLoader } from "./Logo";
import { Onboarding } from "./Onboarding";
import { StepGuide } from "./StepGuide";
import { UndoToast, useUndoKey } from "./Undo";

const ICONS: Record<StepKey, ReactNode> = {
  timetable: <Home size={20} />,
  levels: <GraduationCap size={20} />,
  sports: <Volleyball size={20} />,
  places: <MapPin size={20} />,
  teachers: <UsersRound size={20} />,
};

const linkClass = (collapsed: boolean) => ({ isActive }: { isActive: boolean }) =>
  clsx(
    "group flex items-center gap-3 rounded-xl px-3 py-3 transition short:py-1.5",
    collapsed && "justify-center",
    isActive ? "bg-indigo-600 text-on shadow-lg shadow-indigo-950/40" : "hover:bg-side-hover hover:text-on",
  );

/** Lien de pied de menu, même allure que `SideButton`. */
function SideLink({ label, href, icon, collapsed }: { label: string; href: string; icon: ReactNode; collapsed: boolean }) {
  return (
    <a
      href={href}
      target="_top"
      title={label}
      aria-label={label}
      className={clsx("flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm transition short:py-1 hover:bg-side-hover hover:text-on", collapsed && "justify-center")}
    >
      {icon}
      {!collapsed && <span>{label}</span>}
    </a>
  );
}

function SideButton({ label, onClick, icon, collapsed, disabled }: { label: string; onClick: () => void; icon: ReactNode; collapsed: boolean; disabled?: boolean }) {
  return (
    <button
      disabled={disabled}
      onClick={onClick}
      title={label}
      aria-label={label}
      className={clsx("flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm transition short:py-1 enabled:hover:bg-side-hover enabled:hover:text-on disabled:opacity-40", collapsed && "justify-center")}
    >
      {icon}
      {!collapsed && <span>{label}</span>}
    </button>
  );
}

export function Layout() {
  const t = useT();
  const ws = useStore((s) => s.ws);
  const save = useStore((s) => s.save);
  const undo = useStore((s) => s.undo);
  const canUndo = useStore((s) => s.past.length > 0);
  useUndoKey();
  const { collapsed, toggleCollapsed, theme, setTheme, lang, setLang, me, openOnboarding } = usePrefs();
  // Pas de déconnexion ici : la session vient d'Orqea, on y RETOURNE (Docs/ORQEA_SSO.md).
  const orqeaUrl = useAuth((a) => a.orqeaUrl);
  const status = readiness(ws);
  const path = useLocation().pathname;
  const onAdmin = path.startsWith("/admin") || path.startsWith("/configuration");

  return (
    <div className="flex h-screen overflow-hidden bg-slate-50 text-slate-900">
      <aside className={clsx("relative flex shrink-0 flex-col overflow-y-auto overflow-x-hidden bg-side text-side-text transition-[width] [scrollbar-width:none]", collapsed ? "w-20" : "w-64")}>
        <div className={clsx("flex min-h-16 items-center gap-3 py-2", collapsed ? "justify-center" : "px-5")}>
          <NavLink to="/" title={t("nav.home")} aria-label={t("nav.home")} className="group shrink-0 rounded-xl">
            <Logo size={36} mode="hover" />
          </NavLink>
          {!collapsed && (
            <div className="min-w-0">
              <NavLink to="/" className="block text-lg font-bold leading-tight tracking-tight text-on hover:text-indigo-300">
                {t("app.name")} <span className="text-xs font-normal text-side-muted">{t("app.byline")}</span>
              </NavLink>
              {/* sous le nom, menu déplié, à toute largeur ; replié : mention compacte en pied */}
              <HeaderCredits />
            </div>
          )}
        </div>

        <nav className="mt-4 flex short:mt-1 flex-1 flex-col gap-1 px-3">
          {STEPS.map((n, i) => (
            <NavLink key={n.to} to={n.to} end title={t(n.nav)} className={linkClass(collapsed)}>
              <span className="relative">
                {ICONS[n.key]}
                {collapsed && status[n.key] && (
                  <span className="absolute -right-1.5 -top-1.5 flex h-3.5 w-3.5 items-center justify-center rounded-full bg-emerald-500 text-on ring-2 ring-side">
                    <Check size={9} strokeWidth={4} />
                  </span>
                )}
              </span>
              {!collapsed && (
                <>
                  <span className="flex-1 text-sm font-medium">{t(n.nav)}</span>
                  <span
                    className={clsx(
                      "flex h-6 w-6 items-center justify-center rounded-full text-xs font-semibold",
                      status[n.key] ? "bg-emerald-500/20 text-emerald-400" : "bg-side-hover text-side-muted",
                    )}
                  >
                    {status[n.key] ? <Check size={13} strokeWidth={3} /> : i + 1}
                  </span>
                </>
              )}
            </NavLink>
          ))}
          <NavLink to="/configuration" title={t("nav.config")} className={({ isActive }) => clsx(linkClass(collapsed)({ isActive }), "mt-4")}>
            <SlidersHorizontal size={20} />
            {!collapsed && <span className="flex-1 text-sm font-medium">{t("nav.config")}</span>}
          </NavLink>
          {canEditRules(me) && (
            <NavLink to="/admin" title={t("nav.admin")} className={linkClass(collapsed)}>
              <ShieldCheck size={20} />
              {!collapsed && <span className="flex-1 text-sm font-medium">{t("nav.admin")}</span>}
            </NavLink>
          )}
        </nav>

        <div className="flex flex-col gap-1 px-3 pb-3">
          <SideButton collapsed={collapsed} label={t("nav.undo")} icon={<Undo2 size={18} />} onClick={undo} disabled={!canUndo} />
          <SideButton collapsed={collapsed} label={t("nav.help")} icon={<CircleHelp size={18} />} onClick={openOnboarding} />
          <SideButton
            collapsed={collapsed}
            label={theme === "dark" ? t("nav.theme.light") : t("nav.theme.dark")}
            icon={theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
            onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
          />
          <div className={clsx("flex items-center gap-1 rounded-xl p-1", collapsed ? "flex-col" : "bg-side-hover/60")} role="group" aria-label={t("nav.language")}>
            {(["fr", "en"] as const).map((l) => (
              <button
                key={l}
                onClick={() => setLang(l)}
                aria-pressed={lang === l}
                title={l === "fr" ? "Français" : "English"}
                className={clsx(
                  "flex flex-1 items-center justify-center gap-1.5 rounded-lg px-2 py-1 text-xs font-semibold uppercase transition",
                  lang === l ? "bg-indigo-600 text-on" : "hover:text-on",
                )}
              >
                <Flag lang={l} />
                {!collapsed && l}
              </button>
            ))}
          </div>
          {/* pied du menu replié : mention compacte (les deux lignes n'y tiennent pas) */}
          {collapsed && <HeaderCredits compact className="items-center px-1 py-1 text-center" />}
          <div className="my-1 border-t border-side-hover" />
          <div className={clsx("flex items-center gap-2 px-3 py-1.5 text-xs", collapsed && "justify-center")} title={t("save.hint")}>
            {save === "saving" && <LogoLoader size={14} />}
            {(save === "saved" || save === "idle") && <Check size={14} className="shrink-0 text-emerald-400" />}
            {save === "offline" && <CloudOff size={14} className="shrink-0 text-amber-400" />}
            {!collapsed && (
              <span className={save === "offline" ? "text-amber-400" : ""}>
                {t(save === "saving" ? "save.saving" : save === "offline" ? "save.offline" : "save.saved")}
              </span>
            )}
          </div>
          {!inIframe() && (
            <SideLink
              collapsed={collapsed}
              label={me.name ? `${t("nav.backToOrqea")} (${me.name})` : t("nav.backToOrqea")}
              icon={<ArrowLeftToLine size={18} />}
              href={orqeaUrl}
            />
          )}
          <SideButton
            collapsed={collapsed}
            label={collapsed ? t("nav.expand") : t("nav.collapse")}
            icon={collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
            onClick={toggleCollapsed}
          />
        </div>
      </aside>

      {/* un seul défilement, dans les deux sens ; `relative` garde dedans tout ce qui est positionné */}
      <main className="@container relative min-w-0 flex-1 overflow-auto">
        <div className="page mx-auto max-w-[1600px] px-(--pad) py-6 [--bar:0px] [--pad:1.5rem] lg:[--pad:2.5rem]">
          {!onAdmin && <StepGuide />}
          <Outlet />
        </div>
      </main>
      <UndoToast />
      <Onboarding />
    </div>
  );
}
