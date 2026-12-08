import React, { useEffect, useMemo, useRef, useState } from 'react';
import { ChevronDown, Search, X } from 'lucide-react';

export interface SearchableSelectOption {
  value: string;
  label: string;
  sublabel?: string;
  searchText?: string;
}

interface SearchableSelectProps {
  options: SearchableSelectOption[];
  value: string;
  onChange: (value: string) => void;
  placeholder: string;
  ariaLabel?: string;
  testId?: string;
  loading?: boolean;
  error?: string | null;
  emptyMessage?: string;
  noResultsMessage?: string;
  disabled?: boolean;
  className?: string;
}

export const SearchableSelect: React.FC<SearchableSelectProps> = ({
  options,
  value,
  onChange,
  placeholder,
  ariaLabel,
  testId,
  loading = false,
  error = null,
  emptyMessage = 'No records available',
  noResultsMessage = 'No matching records',
  disabled = false,
  className = '',
}) => {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const containerRef = useRef<HTMLDivElement>(null);

  const selected = useMemo(
    () => options.find((opt) => opt.value === value) ?? null,
    [options, value]
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return options;
    return options.filter((opt) => {
      const hay = `${opt.label} ${opt.sublabel ?? ''} ${opt.searchText ?? ''}`.toLowerCase();
      return hay.includes(q);
    });
  }, [options, query]);

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  return (
    <div ref={containerRef} className={`relative ${className}`} data-testid={testId}>
      <button
        type="button"
        disabled={disabled}
        aria-label={ariaLabel || placeholder}
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className="w-full flex items-center justify-between gap-2 px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-left text-white disabled:opacity-50"
      >
        <span className={`truncate ${selected ? 'text-white' : 'text-slate-400'}`}>
          {selected ? selected.label : placeholder}
        </span>
        <span className="flex items-center gap-1 shrink-0">
          {selected && !disabled && (
            <span
              role="button"
              tabIndex={-1}
              aria-label={`Clear ${ariaLabel || placeholder}`}
              onClick={(e) => {
                e.stopPropagation();
                onChange('');
                setQuery('');
              }}
              className="text-slate-400 hover:text-white"
            >
              <X className="w-3 h-3" />
            </span>
          )}
          <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
        </span>
      </button>

      {open && (
        <div className="absolute z-40 mt-1 w-full min-w-[220px] bg-surface-card border border-surface-elevated rounded-lg shadow-xl overflow-hidden">
          <div className="flex items-center gap-1.5 px-2.5 py-1.5 border-b border-surface-elevated bg-surface-primary">
            <Search className="w-3.5 h-3.5 text-slate-400 shrink-0" />
            <input
              type="text"
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search by code or name..."
              aria-label={`Search ${ariaLabel || placeholder}`}
              className="w-full bg-transparent text-xs text-white placeholder-slate-400 focus:outline-none"
            />
          </div>

          <div className="max-h-52 overflow-y-auto divide-y divide-surface-elevated/40">
            {loading ? (
              <div className="px-3 py-2 text-xs text-slate-400">Loading options...</div>
            ) : error ? (
              <div className="px-3 py-2 text-xs text-rose-400">{error}</div>
            ) : options.length === 0 ? (
              <div className="px-3 py-2 text-xs text-slate-400">{emptyMessage}</div>
            ) : filtered.length === 0 ? (
              <div className="px-3 py-2 text-xs text-slate-400">{noResultsMessage}</div>
            ) : (
              filtered.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => {
                    onChange(opt.value);
                    setOpen(false);
                    setQuery('');
                  }}
                  className={`w-full px-3 py-2 text-left text-xs hover:bg-surface-elevated/60 ${
                    opt.value === value ? 'bg-cyan-500/10 text-cyan-300' : 'text-slate-200'
                  }`}
                >
                  <div className="font-medium truncate">{opt.label}</div>
                  {opt.sublabel && (
                    <div className="text-[11px] text-slate-400 truncate">{opt.sublabel}</div>
                  )}
                </button>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
};
