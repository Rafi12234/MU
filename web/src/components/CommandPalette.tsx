import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Network, Search, ShieldAlert, X } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { apiClient } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import { runViewTransition } from "@/lib/view-transition";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

export interface CommandPaletteRoute {
  to: string;
  label: string;
}

interface PaletteEntry {
  id: string;
  group: "Navigation" | "Incidents" | "Services";
  title: string;
  subtitle: string;
  to: string;
}

export function CommandPalette({
  open,
  onClose,
  routes,
}: {
  open: boolean;
  onClose: () => void;
  routes: CommandPaletteRoute[];
}) {
  const { token } = useAuth();
  const navigate = useNavigate();
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);

  const incidents = useQuery({
    queryKey: ["incidents", token],
    queryFn: () => apiClient.getIncidents(),
    enabled: open && !!token,
  });

  const services = useQuery({
    queryKey: ["services", token],
    queryFn: apiClient.getServices,
    enabled: open && !!token,
  });

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open) {
      setQuery("");
      setActiveIndex(0);
      if (!dialog.open) {
        if (typeof dialog.showModal === "function") {
          dialog.showModal();
        } else {
          dialog.setAttribute("open", "");
        }
      }
      requestAnimationFrame(() => inputRef.current?.focus());
    } else if (dialog.open || dialog.hasAttribute("open")) {
      if (typeof dialog.close === "function") {
        dialog.close();
      } else {
        dialog.removeAttribute("open");
      }
    }
  }, [open]);

  const entries = useMemo<PaletteEntry[]>(() => {
    const list: PaletteEntry[] = [
      ...routes.map((r) => ({
        id: `nav:${r.to}`,
        group: "Navigation" as const,
        title: r.label,
        subtitle: r.to,
        to: r.to,
      })),
      ...(incidents.data ?? []).map((inc) => ({
        id: `inc:${inc.id}`,
        group: "Incidents" as const,
        title: `${inc.id} · ${inc.service}`,
        subtitle: `${inc.severity} · ${inc.status} — ${inc.summary}`,
        to: `/incidents/${encodeURIComponent(inc.id)}`,
      })),
      ...(services.data ?? []).map((svc) => ({
        id: `svc:${svc.id}`,
        group: "Services" as const,
        title: svc.name,
        subtitle: `${svc.id} · ${svc.owning_team}`,
        to: "/topology",
      })),
    ];

    const q = query.trim().toLowerCase();
    if (!q) return list;
    return list.filter(
      (item) =>
        item.title.toLowerCase().includes(q) ||
        item.subtitle.toLowerCase().includes(q) ||
        item.group.toLowerCase().includes(q),
    );
  }, [routes, incidents.data, services.data, query]);

  const clampedIndex = Math.min(activeIndex, Math.max(0, entries.length - 1));

  const go = (to: string) => {
    onClose();
    runViewTransition(() => {
      navigate(to);
    });
  };

  return (
    <dialog
      ref={dialogRef}
      aria-label="SRE Command Palette"
      data-testid="command-palette"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === dialogRef.current) onClose();
      }}
      className="modern-dialog m-auto w-[min(92vw,560px)] rounded-2xl border border-border bg-card p-0 text-card-foreground shadow-2xl"
    >
      {open && (
        <>
      <div className="flex items-center gap-2 border-b border-border/70 px-4 py-3">
        <Search className="size-4 shrink-0 text-primary" />
        <input
          ref={inputRef}
          type="search"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setActiveIndex(0);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setActiveIndex((prev) => Math.min(prev + 1, Math.max(0, entries.length - 1)));
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setActiveIndex((prev) => Math.max(prev - 1, 0));
            } else if (e.key === "Enter" && entries[clampedIndex]) {
              e.preventDefault();
              go(entries[clampedIndex].to);
            } else if (e.key === "Escape") {
              e.preventDefault();
              onClose();
            }
          }}
          placeholder="Jump to incident, service, or page…"
          aria-label="Search commands"
          className="w-full bg-transparent text-sm text-foreground placeholder:text-muted-foreground"
        />
        <button
          type="button"
          onClick={onClose}
          aria-label="Close command palette"
          className="rounded-md p-1 text-muted-foreground hover:bg-accent hover:text-foreground"
        >
          <X className="size-4" />
        </button>
      </div>

      <div className="max-h-80 overflow-y-auto p-2 space-y-1">
        {entries.length === 0 ? (
          <p className="p-4 text-center text-xs text-muted-foreground">
            No matching routes, incidents, or services.
          </p>
        ) : (
          entries.map((entry, idx) => (
            <button
              key={entry.id}
              type="button"
              onClick={() => go(entry.to)}
              onMouseEnter={() => setActiveIndex(idx)}
              className={cn(
                "flex w-full items-center justify-between gap-3 rounded-xl px-3 py-2 text-left transition-colors",
                idx === clampedIndex
                  ? "bg-primary/12 text-foreground"
                  : "hover:bg-accent/50 text-foreground",
              )}
            >
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  {entry.group === "Incidents" ? (
                    <ShieldAlert className="size-3.5 shrink-0 text-destructive" />
                  ) : entry.group === "Services" ? (
                    <Network className="size-3.5 shrink-0 text-primary" />
                  ) : (
                    <ArrowRight className="size-3.5 shrink-0 text-primary" />
                  )}
                  <span className="truncate text-sm font-medium">{entry.title}</span>
                  <Badge variant="outline" className="text-[10px]">
                    {entry.group}
                  </Badge>
                </div>
                <p className="truncate pl-5 text-xs text-muted-foreground">{entry.subtitle}</p>
              </div>
              <ArrowRight className="size-3.5 shrink-0 text-muted-foreground" />
            </button>
          ))
        )}
      </div>

      <div className="flex items-center justify-between border-t border-border/60 px-4 py-2 text-[11px] text-muted-foreground">
        <span>↑↓ navigate · Enter open · Esc close</span>
        <span className="font-mono">Ctrl+K / ⌘K</span>
      </div>
        </>
      )}
    </dialog>
  );
}
