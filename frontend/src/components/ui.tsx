import clsx from "clsx";
import { ArrowUp, Check, Pencil, Plus, Trash2, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { norm } from "../lib/text";
import { useT } from "../prefs";
import { IssueBadge } from "./IssueList";

type Variant = "primary" | "secondary" | "ghost" | "danger";

export function Button({
  variant = "secondary",
  size = "md",
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md" | "lg" }) {
  return (
    <button
      className={clsx(
        "inline-flex items-center justify-center gap-2 rounded-xl font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/60 disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" && "h-8 px-3 text-sm",
        size === "md" && "h-10 px-4 text-sm",
        size === "lg" && "h-12 px-6 text-base",
        variant === "primary" && "bg-indigo-600 text-on shadow-sm shadow-indigo-600/30 hover:bg-indigo-500",
        variant === "secondary" && "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50",
        variant === "ghost" && "text-slate-600 hover:bg-slate-100",
        variant === "danger" && "text-rose-600 hover:bg-rose-50",
        className,
      )}
      {...props}
    />
  );
}

export function IconButton({ label, className, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button
      aria-label={label}
      title={label}
      className={clsx(
        "inline-flex h-8 w-8 items-center justify-center rounded-lg text-slate-400 transition hover:bg-slate-100 hover:text-slate-700",
        className,
      )}
      {...props}
    />
  );
}

export function Checkbox({ checked, onChange, label, hint }: { checked: boolean; onChange: (v: boolean) => void; label: string; hint?: string }) {
  // `relative` : sans lui, la case invisible sort du tableau et agrandit la page entière
  return (
    <label className="relative flex cursor-pointer items-center justify-between gap-3 rounded-xl px-3 py-2 transition hover:bg-slate-50" title={hint}>
      <span className="text-sm text-slate-700">{label}</span>
      <span
        className={clsx(
          "flex h-5 w-5 items-center justify-center rounded-md border transition",
          checked ? "border-indigo-600 bg-indigo-600 text-on" : "border-slate-300 bg-white",
        )}
      >
        {checked && <Check size={14} strokeWidth={3} />}
      </span>
      <input type="checkbox" className="sr-only" checked={checked} onChange={(e) => onChange(e.target.checked)} />
    </label>
  );
}

export function Segmented<T extends string>({
  value,
  options,
  onChange,
}: {
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
}) {
  return (
    <div className="inline-flex w-full rounded-xl bg-slate-100 p-1">
      {options.map((o) => (
        <button
          key={o.value}
          aria-pressed={value === o.value}
          onClick={() => onChange(o.value)}
          className={clsx(
            "flex-1 rounded-lg px-3 py-1.5 text-sm font-medium transition",
            value === o.value ? "bg-white text-indigo-700 shadow-sm" : "text-slate-500 hover:text-slate-700",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

/** Nom modifiable sur place. `taken` : noms déjà pris par les autres, refusés avec un message. */
export function InlineEdit({
  value,
  onChange,
  onDone,
  taken = [],
  editing = false,
  className,
}: {
  value: string;
  onChange: (v: string) => void;
  /** appelé quand la saisie est terminée (validée, annulée ou inchangée) */
  onDone?: () => void;
  taken?: string[];
  /** ouvre directement en saisie, tout le nom sélectionné */
  editing?: boolean;
  className?: string;
}) {
  const t = useT();
  const [draft, setDraft] = useState(value);
  const [refused, setRefused] = useState("");
  const cancelled = useRef(false);
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => setDraft(value), [value]);
  useEffect(() => {
    if (!editing) return;
    ref.current!.focus();
    ref.current!.select();
  }, [editing]);
  const commit = () => {
    const v = cancelled.current ? value : draft.trim() || value;
    cancelled.current = false;
    setDraft(value);
    if (norm(v) !== norm(value) && taken.some((x) => norm(x) === norm(v))) return setRefused(v);
    if (v !== value) onChange(v);
    onDone?.();
  };
  return (
    <span className="min-w-0 flex-1">
      <input
        ref={ref}
        value={draft}
        aria-label={t("common.name", { name: value })}
        aria-invalid={!!refused}
        title={t("common.rename")}
        onChange={(e) => {
          setDraft(e.target.value);
          setRefused("");
        }}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Escape") cancelled.current = true;
          if (e.key === "Enter" || e.key === "Escape") ref.current!.blur();
        }}
        className={clsx(
          "w-full rounded-lg border border-transparent bg-transparent px-2 py-1 outline-none transition hover:border-slate-200 focus:border-indigo-400 focus:bg-white",
          className,
        )}
      />
      {refused && <span role="alert" className="mt-1 block px-2 text-xs font-normal text-rose-600">{t("common.nameTaken", { name: refused })}</span>}
    </span>
  );
}

/** Colonne d'un tableau de bord horizontal (niveaux, sports, lieux). */
export function Column({
  id,
  title,
  onRename,
  onDelete,
  accent,
  children,
  badge,
  width = "w-72",
  taken,
  fresh = false,
}: {
  id: string;
  title: string;
  onRename: (v: string) => void;
  onDelete: () => void;
  accent?: string;
  badge?: ReactNode;
  children: ReactNode;
  width?: string;
  /** noms des autres éléments : pas de doublon */
  taken?: string[];
  /** vient d'être ajoutée : on l'amène à l'écran, prête à être nommée */
  fresh?: boolean;
}) {
  const t = useT();
  const [params] = useSearchParams();
  const focused = params.get("focus") === id;
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    if (focused || fresh) ref.current?.scrollIntoView?.({ behavior: "smooth", block: "start", inline: "center" });
  }, [focused, fresh]);
  const rename = () => {
    const input = ref.current!.querySelector<HTMLInputElement>("header input")!;
    input.focus();
    input.select();
  };
  return (
    <section
      ref={ref}
      id={`col-${id}`}
      className={clsx(
        "relative flex shrink-0 scroll-mt-(--bar) flex-col rounded-2xl border bg-white shadow-sm",
        focused ? "focus-flash border-indigo-400" : "border-slate-200",
        width,
      )}
    >
      {/* le nom reste visible quand on descend, sous la barre d'outils s'il y en a une */}
      <header className="sticky top-(--bar) z-10 flex items-center gap-1 rounded-t-2xl border-b border-slate-100 bg-white px-3 pb-3 pt-4">
        <span className="absolute inset-x-0 top-0 h-1.5 rounded-t-2xl" style={{ background: accent ?? "#6366f1" }} />
        <InlineEdit
          value={title}
          onChange={onRename}
          taken={taken}
          editing={fresh}
          className="text-lg font-semibold text-slate-900"
        />
        {badge}
        <IssueBadge id={id} />
        <IconButton label={t("common.rename")} onClick={rename}>
          <Pencil size={16} />
        </IconButton>
        <IconButton label={t("common.delete")} onClick={onDelete} className="hover:bg-rose-50 hover:text-rose-600">
          <Trash2 size={16} />
        </IconButton>
      </header>
      <div className="flex flex-1 flex-col gap-3 p-3">{children}</div>
    </section>
  );
}

export function SectionLabel({ children }: { children: ReactNode }) {
  return <div className="px-1 text-xs font-semibold uppercase tracking-wider text-slate-400">{children}</div>;
}

export function Chip({
  label,
  color,
  onRemove,
  onRename,
  taken,
  sub,
  to,
  rank,
  onUp,
}: {
  label: string;
  color?: string;
  /** place dans l'ordre de préférence : 1, 2, 3… */
  rank?: number;
  /** passe avant le précédent */
  onUp?: () => void;
  onRemove?: () => void;
  /** renomme l'élément partout, sans quitter la page */
  onRename?: (name: string) => void;
  taken?: string[];
  sub?: ReactNode;
  /** lien vers l'élément dans son onglet */
  to?: string;
}) {
  const t = useT();
  const [editing, setEditing] = useState(false);
  const small = "shrink-0 text-slate-400 transition hover:text-indigo-600 focus-visible:text-indigo-600";
  return (
    <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 transition hover:border-indigo-200">
      {rank !== undefined && <span className="w-3 shrink-0 text-center text-sm font-bold text-indigo-700">{rank}</span>}
      {color && <span className="h-3 w-3 shrink-0 rounded-full" style={{ background: color }} />}
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
      {editing ? (
        <InlineEdit value={label} onChange={onRename!} taken={taken} editing onDone={() => setEditing(false)} className="-my-1 py-0.5 text-sm font-medium" />
      ) : to ? (
        <Link to={to} title={t("common.open", { name: label })} className="truncate text-sm font-medium text-slate-700 hover:text-indigo-600 hover:underline">
          {label}
        </Link>
      ) : (
        <span className="truncate text-sm font-medium text-slate-700">{label}</span>
      )}
      {!editing && sub}
      </div>
      {!editing && onUp && (
        <button onClick={onUp} aria-label={t("common.up", { name: label })} title={t("common.up", { name: label })} className={small}>
          <ArrowUp size={16} />
        </button>
      )}
      {!editing && onRename && (
        <button onClick={() => setEditing(true)} aria-label={t("common.renameItem", { name: label })} title={t("common.rename")} className={small}>
          <Pencil size={14} />
        </button>
      )}
      {!editing && onRemove && (
        <button onClick={onRemove} aria-label={t("common.remove", { name: label })} title={t("common.remove", { name: label })} className={clsx(small, "hover:text-rose-500")}>
          <X size={16} />
        </button>
      )}
    </div>
  );
}

/** Champ d'ajout avec suggestions : choisir un élément existant ou en créer un. Reste ouvert pour en ajouter plusieurs. */
export function AddPicker({
  options,
  exclude,
  onPick,
  onCreate,
  placeholder,
}: {
  options: { id: string; name: string }[];
  exclude: string[];
  onPick: (id: string) => void;
  onCreate: (name: string) => void;
  placeholder: string;
}) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const ref = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const h = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  const avail = useMemo(
    () => options.filter((o) => !exclude.includes(o.id) && o.name.toLowerCase().includes(q.trim().toLowerCase())),
    [options, exclude, q],
  );
  const exact = options.some((o) => o.name.toLowerCase() === q.trim().toLowerCase());
  const submit = (fn: () => void) => {
    fn();
    setQ("");
    input.current!.focus();
  };

  if (!open)
    return (
      <button
        onClick={() => setOpen(true)}
        className="flex items-center justify-center gap-2 rounded-xl border-2 border-dashed border-slate-200 py-2.5 text-sm font-medium text-slate-400 transition hover:border-indigo-300 hover:text-indigo-600"
      >
        <Plus size={18} /> {t("common.add")}
      </button>
    );

  return (
    <div ref={ref} className="relative">
      <input
        ref={input}
        autoFocus
        value={q}
        onChange={(e) => setQ(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Escape") setOpen(false);
          if (e.key === "Enter" && q.trim()) {
            const match = options.find((o) => o.name.toLowerCase() === q.trim().toLowerCase());
            submit(() => (match ? onPick(match.id) : onCreate(q.trim())));
          }
        }}
        placeholder={placeholder}
        className="w-full rounded-xl border border-indigo-300 px-3 py-2.5 text-sm outline-none ring-4 ring-indigo-100"
      />
      <div className="mt-1 max-h-60 w-full overflow-auto rounded-xl border border-slate-200 bg-white p-1 shadow-lg">
        {avail.map((o) => (
          <button key={o.id} onClick={() => submit(() => onPick(o.id))} className="block w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-slate-50">
            {o.name}
          </button>
        ))}
        {q.trim() && !exact && (
          <button onClick={() => submit(() => onCreate(q.trim()))} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm text-indigo-600 hover:bg-indigo-50">
            <Plus size={14} /> {t("common.create", { name: q.trim() })}
          </button>
        )}
        {!avail.length && !q.trim() && <div className="px-3 py-2 text-sm text-slate-400">{t("common.typeName")}</div>}
      </div>
    </div>
  );
}

/** Choix rapides à cocher : un clic ajoute, un autre enlève. */
export function Pills({ label, options, value, onToggle }: { label: string; options: { id: string; name: string }[]; value: string[]; onToggle: (id: string) => void }) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-1 px-1">
      {options.map((o) => (
        <button
          key={o.id}
          aria-pressed={value.includes(o.id)}
          onClick={() => onToggle(o.id)}
          className={clsx(
            "rounded-lg px-2 py-1 text-xs font-medium transition",
            value.includes(o.id) ? "bg-indigo-600 text-on" : "bg-slate-100 text-slate-600 hover:text-slate-900",
          )}
        >
          {o.name}
        </button>
      ))}
    </div>
  );
}

export function AddColumn({ onAdd, label }: { onAdd: () => void; label: string }) {
  return (
    <button
      onClick={onAdd}
      className="flex w-56 shrink-0 flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed border-slate-200 text-slate-400 transition hover:border-indigo-300 hover:bg-indigo-50/40 hover:text-indigo-600"
    >
      <Plus size={28} />
      <span className="text-sm font-medium">{label}</span>
    </button>
  );
}

export function PageHeader({ step, title, subtitle, actions }: { step?: number; title: string; subtitle: string; actions?: ReactNode }) {
  const t = useT();
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        {step && <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-indigo-600">{t("common.step", { n: step })}</div>}
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">{title}</h1>
        <p className="mt-1 max-w-2xl text-sm text-slate-500">{subtitle}</p>
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function EmptyState({ icon, title, text, action }: { icon: ReactNode; title: string; text: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-slate-300 bg-white px-6 py-16 text-center">
      <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-600">{icon}</div>
      <h3 className="text-lg font-semibold text-slate-900">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-slate-500">{text}</p>
      {action && <div className="mt-6">{action}</div>}
    </div>
  );
}

export function Board({ children }: { children: ReactNode }) {
  return <div className="board flex min-h-[28rem] w-max gap-4">{children}</div>;
}

/** Barre d'outils qui reste en haut ; sa hauteur (`--bar`) place les noms des colonnes juste dessous. */
export function StickyBar({ children, label, className }: { children: ReactNode; label?: string; className?: string }) {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    const bar = ref.current!;
    const page = bar.parentElement!;
    const measure = () => page.style.setProperty("--bar", `${bar.offsetHeight}px`);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(bar);
    return () => {
      observer.disconnect();
      page.style.removeProperty("--bar");
    };
  }, []);
  return (
    <section ref={ref} aria-label={label} className={clsx(
        "sticky top-0 z-20 mb-4 rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-sm",
        // rien ne dépasse de chaque côté pendant le défilement
        "before:absolute before:inset-y-0 before:right-full before:w-(--pad) before:bg-slate-50 after:absolute after:inset-y-0 after:left-full after:w-(--pad) after:bg-slate-50",
        className,
      )}>
      {children}
    </section>
  );
}
